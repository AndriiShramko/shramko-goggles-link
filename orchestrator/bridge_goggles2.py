"""Stock Virtual Flight video for Goggles 2 / Integra, on Windows and macOS.

No ADB, receiver deployment or writes to the goggles' filesystem. Wire formats
and handshake are pinned goggles-bridge code (see stock_bridge/). Capture uses
our existing ffmpeg / native ScreenCaptureKit pipelines. AGPL-3.0-or-later.
"""
import os
import queue
import re
import subprocess
import threading
import time

import goggles_connection
import goggles_usb
from stock_bridge.control import V1Stream
from stock_bridge.pc_video import PcVideoPacketizer
from stock_bridge.session import ControlSession, SessionError, SessionLost
from eyepiece_pc import StreamError

MAX_FRAME_BYTES = 56_000
# A 1080p keyframe has to fit the same 56,000 bytes as any other picture, so it is the coarsest picture
# of the stream and every keyframe shows as a short drop in sharpness. The native helper never sends an
# oversized picture, so nothing needs a keyframe to recover from: send them less often.
NATIVE_KEYFRAME_S = 3
_NAL = re.compile(rb'\x00\x00\x00\x01|\x00\x00\x01')
OPEN_FLIGHT = 'ACTION: Open More > DJI Virtual Flight on the goggles. Leave that screen open.'
REOPEN_FLIGHT = ('ACTION: Exit DJI Virtual Flight and open More > DJI Virtual Flight again '
                 'to start a new session.')


class FrameSizeError(StreamError):
    """All bounded encoder settings still produced pictures too large for stock video."""


def bitrate_steps(initial):
    return [initial] + [rate for rate in (12, 8, 5, 3) if rate < initial]


def native_budget_pipeline(args, capture, encoder):
    import eyepiece_pc
    return ((capture == 'sck' and args.source != 'test') or
            (eyepiece_pc.IS_MAC and args.source == 'test' and encoder == 'h264_videotoolbox'))


class FrameGuard:
    """Never send an oversized picture, or a reference to a skipped picture."""
    def __init__(self):
        self.need_idr = True
        self.oversize = 0
        self.oversize_streak = 0
        self.rejected_max = 0

    def accept(self, au):
        from annexb import is_idr
        starts = list(_NAL.finditer(au))
        frame = b''.join(au[m.start():starts[i + 1].start() if i + 1 < len(starts) else len(au)]
                         for i, m in enumerate(starts)
                         if m.end() < len(au) and (au[m.end()] & 31) not in (9, 12))
        if len(frame) > MAX_FRAME_BYTES:
            self.oversize += 1
            self.oversize_streak += 1
            self.rejected_max = max(self.rejected_max, len(frame))
            self.need_idr = True
            return None
        if not frame or (self.need_idr and not is_idr(frame)):
            return None
        self.need_idr = False
        if is_idr(frame):
            self.oversize_streak = 0
            self.rejected_max = 0
        return frame


def encoder_command(args, ffmpeg, capture, encoder, fps, mbit):
    import eyepiece_pc
    cmd = eyepiece_pc.encoder_command(ffmpeg, args.source, fps, mbit, args.display, 1,
                                    encoder=encoder, capture=capture, zoom=args.zoom, window=args.window)
    if native_budget_pipeline(args, capture, encoder) and args.source == 'test':
        cmd = eyepiece_pc.sck_command(fps, mbit, args.display, 1) + ['--test-pattern']
    if '-bufsize' in cmd:
        i = cmd.index('-bufsize') + 1
        cmd[i] = str(min(int(cmd[i]), MAX_FRAME_BYTES * 8))
    if native_budget_pipeline(args, capture, encoder):
        cmd[cmd.index('--keyint') + 1] = str(fps * NATIVE_KEYFRAME_S)
        cmd += ['--max-frame-bytes', str(MAX_FRAME_BYTES)]
    return cmd


def write_wire(link, wire):
    # DJI's USB library has a 64 KiB transfer boundary; preserve packet order
    # while keeping each write comfortably below it, as in goggles-bridge.
    for offset in range(0, len(wire), 16_384):
        link.write(wire[offset:offset + 16_384], timeout_ms=1000)


def stream_link(link, profile, args, command, fps, log=print, *, process_factory=None,
                clock=time.monotonic, retry_commands=(), keyframe_s=1):
    """One USB connection; wait for Virtual Flight before starting the encoder.

    Only the main thread writes USB, so control and video share one sequence
    allocator. A blocking reader keeps DJI driver timeouts off the video path.
    """
    import eyepiece_pc
    from annexb import PtsClock
    if profile.path != 'bridge' or profile.code not in ('zv900', 'zv901'):
        raise ValueError('Stock video is allowed only for identified Goggles 2 / Integra.')
    process_factory = process_factory or subprocess.Popen
    stop = threading.Event()
    incoming, errors = queue.Queue(maxsize=256), queue.Queue()
    decoder, packetizer, guard = V1Stream(), PcVideoPacketizer(), FrameGuard()
    models = {profile.code.upper(): profile.name}
    control = ControlSession(models=models)
    frames = eyepiece_pc.FreshQueue(fps, keyframe_s)
    stats = {'filler_bytes': 0}
    process = stderr = encoder_thread = None
    retries = iter(retry_commands)
    encoder_first_frame = True
    active_command = command
    capture_restarts = 0
    sent = 0
    payload_bytes = previous_bytes = previous_sent = largest_sent = 0
    native_report = None
    previous_hint, previous_time = None, 0
    last_frame = last_stats = clock()
    link.open()

    def read_usb():
        try:
            while not stop.is_set():
                data = link.read(65536, 500)
                if data:
                    incoming.put(data, timeout=1)
                elif link.kind == 'libusb1':
                    # PyUSB/libusb on macOS leaves the endpoint halted after a
                    # timed-out transfer (also handled by pinned goggles-bridge).
                    link.dev.clear_halt(link.ep_in)
        except Exception as exc:  # noqa: BLE001 - delivered to the main thread
            if not stop.is_set():
                errors.put(exc)

    reader = threading.Thread(target=read_usb, daemon=True)

    def stop_encoder():
        nonlocal process, stderr, encoder_thread
        if process is not None:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=.5)
            if encoder_thread is not None:
                encoder_thread.join(timeout=.2)
                if encoder_thread.is_alive():
                    raise StreamError('Video capture did not stop. Close and reopen the app.')
            if stderr is not None:
                stderr.join(timeout=.2)
            for pipe in (process.stdout, process.stderr):
                pipe.close()
        process = stderr = encoder_thread = None

    def start_encoder(next_command):
        nonlocal process, stderr, encoder_thread, frames, guard, last_frame, encoder_first_frame, active_command
        active_command = next_command
        frames = eyepiece_pc.FreshQueue(fps, keyframe_s)
        guard = FrameGuard()  # a fresh decoder reference chain must begin at an IDR
        stats.pop('reader_err', None)
        process = process_factory(next_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  stdin=subprocess.DEVNULL, bufsize=0, creationflags=eyepiece_pc.NO_WINDOW)
        stderr = eyepiece_pc.StderrTail(process.stderr)
        stderr.start()
        encoder_thread = threading.Thread(target=eyepiece_pc.encoder_reader,
            args=(process.stdout, frames, eyepiece_pc.PileUpGuard(), stats, PtsClock()), daemon=True)
        encoder_thread.start()
        last_frame, encoder_first_frame = clock(), True

    try:
        reader.start()
        while True:
            if not errors.empty():
                raise errors.get_nowait()
            try:
                while True:
                    data = incoming.get_nowait()
                    for reply in decoder.feed(data):
                        for packet in control.receive(reply, clock()):
                            write_wire(link, packet.serialize())
            except queue.Empty:
                pass
            except SessionError as exc:
                if control.identity and ('0b/1a' in str(exc)):
                    hint = REOPEN_FLIGHT
                else:
                    raise
                if hint != previous_hint:
                    log(hint)
                    previous_hint = hint
                if process is not None:
                    raise SessionLost(str(exc)) from exc
                # Retry without a storm of simulator requests. Sequence numbers
                # continue, so delayed replies cannot complete a new handshake.
                time.sleep(1)
                control = ControlSession(models=models, sequence=control.sequence)
                continue
            try:
                for packet in control.poll(clock()):
                    write_wire(link, packet.serialize())
            except SessionLost as exc:
                if process is not None:
                    raise
                hint = OPEN_FLIGHT if 'Virtual Flight' in str(exc) else (
                    'ACTION: The goggles are not answering. Switch them on and keep Virtual Flight open.')
                if hint != previous_hint:
                    log(hint)
                    previous_hint = hint
                time.sleep(1)
                control = ControlSession(models=models, sequence=control.sequence)
                continue
            if control.state != 'ready':
                time.sleep(.005)
                continue
            if process is None:
                log('Virtual Flight connected: %s. Starting the video...' % profile.name)
                start_encoder(command)
            got = frames.get(timeout=.002)
            if got is frames.END:
                reason = stats.get('reader_err') or stderr.text()[-500:]
                interrupted = any(s in reason.lower() for s in
                                  ('application connection being interrupted', 'screen capture stopped'))
                if interrupted and capture_restarts < 2:
                    capture_restarts += 1
                    log('RECOVERING: Reconnecting to the selected window. Please wait...')
                    log('Capture restart %d: %s' % (capture_restarts, reason))
                    stop_encoder()
                    start_encoder(active_command)
                    continue
                raise eyepiece_pc.StreamError('Video capture ended: %s' % reason)
            if got is not None:
                (au, _pts), _key = got
                last_frame = clock()
                frame = guard.accept(au)
                if guard.oversize_streak >= 3:
                    replacement = next(retries, None)
                    if replacement is None:
                        raise FrameSizeError('Encoded frames exceed the Virtual Flight size limit '
                                             'after automatic adjustment.')
                    next_command, rate = replacement
                    log('ADAPTING: Adjusting the video to fit these goggles. Please wait...')
                    log('Encoder retry: %d Mbit/s; USB session stays connected; largest rejected AU=%d bytes.'
                        % (rate, guard.rejected_max))
                    stop_encoder()
                    start_encoder(next_command)
                    continue
                if frame is not None:
                    write_wire(link, b''.join(packetizer.packetize(frame, control.reserve_sequence)))
                    sent += 1
                    payload_bytes += len(frame)
                    largest_sent = max(largest_sent, len(frame))
                    if encoder_first_frame:
                        log('VIDEO SENT: %s via Virtual Flight. Check the picture inside the goggles.' % profile.name)
                        encoder_first_frame = False
                        previous_time = clock()
                    if args.frames and sent >= args.frames:
                        return sent
            now = clock()
            if now - last_frame > 15 or frames.need_restart(now) or frames.pileup:
                raise eyepiece_pc.StreamError('Video capture stalled. Try another source or encoder.')
            if now - last_stats >= 5 and not encoder_first_frame:
                interval = max(now - last_stats, .001)
                log('BRIDGE STATS: sent=%d, fps=%.1f, mbit=%.2f, max_frame=%d, skipped=%d, oversized=%d. '
                    'Video delivery has no display acknowledgement.' %
                    (sent, (sent - previous_sent) / interval, (payload_bytes - previous_bytes) * 8 / interval / 1e6,
                     largest_sent, frames.dropped, guard.oversize))
                reports = [line for line in stderr.text().splitlines() if line.startswith('FRAME_BUDGET ')]
                if reports and reports[-1] != native_report:
                    native_report = reports[-1]
                    log(native_report)
                previous_sent, previous_bytes = sent, payload_bytes
                last_stats = now
            if not sent and now - previous_time > 5:
                log('Starting the video: waiting for a keyframe within the Virtual Flight size limit...')
                previous_time = now
    finally:
        stop.set()
        try:
            stop_encoder()
        finally:
            reader.join(timeout=2)
            link.close()


def run(args, connection, log=print, *, reconnect=True):
    import eyepiece_pc
    expected_code = connection.profile.code
    if connection.profile.path != 'bridge' or expected_code not in ('zv900', 'zv901'):
        raise ValueError('Stock video is allowed only for identified Goggles 2 / Integra.')
    log('Stock USB video (experimental in this app; hardware validation pending).')
    log(OPEN_FLIGHT)
    log('Goggles 2 / Integra on Mac: use a USB-A to USB-C data cable, with a USB-C to USB-A adapter if needed.')
    log('Head tracking is unavailable through this connection. Stop: leave DJI Virtual Flight on the goggles.')
    log('Automatic idle dimming is unavailable on stock USB video. Stop the stream when finished.')
    ffmpeg = eyepiece_pc.find_ffmpeg(args.ffmpeg)
    if eyepiece_pc.IS_MAC and args.source != 'test' and not args.capture and os.path.exists(eyepiece_pc.find_sck()):
        # Only the native helper fits every picture into the frame limit one by one; ffmpeg can only
        # lower the bitrate of the whole stream. So here the main display goes through the helper too.
        args.capture = 'sck'
    failed = {}
    pipelines = list(eyepiece_pc.working_pipelines(ffmpeg, args.source, args.display,
                      args.encoder, args.capture, log=log, failed=failed))
    if not pipelines:
        raise eyepiece_pc.StreamError('No screen capture / encoder works on this computer: %s' % failed)
    while True:
        g = connection.goggles
        if g is None:
            connection = goggles_connection.wait_for_connection(log, bus_name=connection.bus_name,
                                                                 port=connection.port)
            if connection.profile.code != expected_code:
                raise SystemExit('A different goggles model appeared. Restart the app to choose its connection.')
            g = connection.goggles
        links = [link for link in g.links if link.iface == 4]
        if len(links) != 1:
            raise SystemExit('A single MI04 video interface is required for the selected goggles.')
        try:
            for index, (capture, encoder) in enumerate(pipelines):
                fps = min(args.fps or (50 if encoder == 'libx264' else 100), 100)
                native = native_budget_pipeline(args, capture, encoder)
                mbit = min(args.mbit, min(40, fps * 400_000 // 1_000_000) if native else (20 if fps >= 90 else 10))
                log('Starting stock video: %s + %s, 1080p%d, %d Mbit/s.' % (capture, encoder, fps, mbit))
                cmd = encoder_command(args, ffmpeg, capture, encoder, fps, mbit)
                retries = [] if native else [(encoder_command(args, ffmpeg, capture, encoder, fps, rate), rate)
                                             for rate in bitrate_steps(mbit)[1:]]
                try:
                    stream_link(links[0], connection.profile, args, cmd, fps, log, retry_commands=retries,
                                keyframe_s=NATIVE_KEYFRAME_S if native else 1)
                    return
                except eyepiece_pc.StreamError as exc:
                    if index + 1 == len(pipelines):
                        raise
                    log(str(exc))
                    log(REOPEN_FLIGHT)
        except goggles_usb.UsbBusy:
            if not reconnect:
                raise
            log('ACTION: Quit DJI Assistant 2 or the other program using the goggles, then try again.')
            connection.goggles = None
            time.sleep(1)
        except (goggles_usb.UsbGone, SessionLost) as exc:
            if not reconnect:
                raise
            log('The goggles disconnected (%s). Reconnect the same goggles, then reopen DJI Virtual Flight.' % exc)
            connection.goggles = None
            time.sleep(1)
        finally:
            log('ACTION: When stopping or changing the source, leave DJI Virtual Flight and reopen it for the next stream.')
