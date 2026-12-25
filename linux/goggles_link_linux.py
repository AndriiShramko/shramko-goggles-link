#!/usr/bin/env python3
"""Linux launcher for Shramko Goggles Link (DJI Goggles 3).

Does on a Mac what shramko_goggles_link.py does on Windows, minus all the Windows driver work
(winpnp.py). Linux needs no USB driver (just a udev rule, see linux/70-dji-goggles.rules): libusb-1.0 talks to the goggles directly, and
goggles_usb.Goggles.open() already has a libusb-1.0 path for macOS/Linux.

Steps:
  1. wait for the goggles on USB (VID 2CA3 PID 0020)
  2. if they are not in service (ADB) mode yet: DUML handshake + enable  (temporary root, gone on reboot)
  3. wait for adb to see them
  4. deploy the receiver onto the goggles (deploy_goggles3.deploy, same as Windows)
  5. stream the screen (eyepiece_pc: x11grab capture, or --capture pipewire on Wayland, + NVENC/VAAPI/QSV or x264)

    python3 linux/goggles_link_linux.py                # full run
    python3 linux/goggles_link_linux.py --detect       # read-only: is it the goggles, which firmware
    python3 linux/goggles_link_linux.py --source test  # stream a test pattern instead of the screen

Part of Shramko Goggles Link (AGPL-3.0-or-later). Linux port derived from the macOS port.
"""
import argparse
import errno
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    sys.path.insert(0, str(p))

import goggles_usb  # noqa: E402
import deploy_goggles3 as deploy  # noqa: E402
import device_profiles  # noqa: E402
import instance_guard  # noqa: E402
import linux_usb  # noqa: E402
import notices  # noqa: E402
import tinkerglass_guard  # noqa: E402


def say(msg):
    print(msg, flush=True)


SECOND_COPY_RC = 3      # as the Windows launcher
SECOND_COPY_TEXT = ('Shramko Goggles Link is already running on this PC (another terminal window).\n'
                    'Stop it there first, then start this one again. Nothing was sent to the goggles.')
STOP_WAIT_S = 10        # --stop-receiver: how long it waits for a copy that is ending


def take_one_copy_guard(args):
    """#69: one running copy per PC, as the Windows launcher and the Mac one. Every run takes it right after the
    options, before the first USB, adb or goggles contact: two copies would install, stop and restore the same
    goggles at once, and --detect claims the USB interface and does the handshake. -> the Guard, or None when
    --stop-receiver goes on without it."""
    if args.stop_receiver:
        # the rescue waits a little for a copy that is ending (a Stop right before it), and is never refused
        guard = instance_guard.wait_free(
            STOP_WAIT_S, lambda: say('Another copy is still running; waiting for it to end (at most %d s)...'
                                     % STOP_WAIT_S), log=say, sleep=time.sleep)
        if guard is None:
            say('The other copy is still running; stopping the receiver anyway.')
        return guard
    guard = instance_guard.acquire(log=say)
    if guard is None:
        say(notices.BUSY_OTHER_MODE.replace('{mode}', '--detect').rstrip() if args.detect else SECOND_COPY_TEXT)
        raise SystemExit(SECOND_COPY_RC)
    return guard


def wait_for_goggles(timeout_s=120):
    """Open the goggles over libusb-1.0, waiting until they appear."""
    t0, told = time.monotonic(), False
    while time.monotonic() - t0 < timeout_s:
        try:
            return goggles_usb.Goggles.open()
        except goggles_usb.NotConnected:
            if not told:
                say('Waiting for the goggles on USB... (switch them on AFTER plugging the cable in)')
                told = True
            time.sleep(1)
        except goggles_usb.UsbBusy:
            say('Another app holds the goggles (DJI Assistant 2?). Quit it and try again.')
            time.sleep(2)
        except OSError as e:             # usb.core.USBError
            if e.errno != errno.EACCES:
                raise
            raise SystemExit(no_access_text()) from None
    raise SystemExit('Goggles not found on USB. Check the cable (data, not charge-only) and power them on.')


def stream_args_or_exit(argv):
    """The sender's own parse of the stream options, before adb, USB or the goggles (as sender_args in
    shramko_goggles_link.py): a refused option, or a Wayland session about to stream black with x11grab (L5),
    stops here in one line."""
    import contextlib
    import io
    import eyepiece_pc
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            eyepiece_pc.parse_args(argv)
    except SystemExit:
        lines = [x for x in err.getvalue().splitlines() if x.strip()]
        say('%s: nothing was started' % (lines[-1] if lines else 'wrong stream option'))
        raise SystemExit(2) from None


WINDOWS_WAY = ('  Goggles Integra and Goggles 2 (experimental) work with the Windows program: button "Start Goggles 2 / Integra".\n'
               '  Progress: ' + device_profiles.ROADMAP)
CHARGING_LINE = ('  DJI Goggles 3 that were switched on by charging can show on USB like this. If these are Goggles 3,\n'
                 '  switch them on with the power button and run this again.')


NOTHING_SENT = 'Nothing was sent to them.'


def refusal_text(code, sent):
    """#112: what goggles other than Goggles 3 are told. `code` None: only their interfaces speak (Goggles 2 / Integra),
    their USB name does not. That name is never shown: an Integra's is e3t-<serial number>."""
    if code is None:
        return ('These goggles show on USB as DJI Goggles Integra or Goggles 2 (their USB name does not say which).\n'
                '  The Linux launcher works with DJI Goggles 3 only, so it stopped here. %s\n%s\n%s'
                % (sent, WINDOWS_WAY, CHARGING_LINE))
    prof = device_profiles.PROFILES[code]
    return ('%s found on USB. The Linux launcher works with DJI Goggles 3 only, so it stopped here.\n  %s\n%s'
            % (prof.name, sent, WINDOWS_WAY if code in device_profiles.bridge_codes() else '  ' + prof.why))


def no_access_text():
    """The goggles are there but Linux does not let this user open them: another model is named as such (the udev rule
    would not help its owner), Goggles 3 and unknown ones hear of the rule."""
    found = linux_usb.devices()
    if found and all(d['verdict'] == 'not_zv902' for d in found):
        return refusal_text(found[0]['code'], NOTHING_SENT)
    return linux_usb.UDEV_TEXT


def other_model_text(g, info=None):
    """The refusal for opened goggles that are not Goggles 3, None for Goggles 3 or when the model is not known.
    Without `info`: from what USB told Goggles.open() (name, interfaces), before any packet. `info`: the detect() answer,
    for goggles that only the identity request could name."""
    if info is None:
        marks = {getattr(link, 'model_code', None) for link in getattr(g, 'links', ())}
        if not marks or marks & {None, 'zv902'}:
            return None
        return refusal_text(device_profiles.code_of(sorted(marks)[0]), NOTHING_SENT)
    code = device_profiles.code_of(info.get('device_id'))
    return refusal_text(code, 'Only the identity request was sent to them.') if info.get('refused') and code else None


def refuse_other_model(g, info=None):
    text = other_model_text(g, info)
    if text:
        raise SystemExit(text)


def reach_service_mode(adb):
    g = wait_for_goggles()
    if tinkerglass_guard.present(g, log=say):   # read-only; before any adb query or DUML packet (tinkerglass_guard.py)
        raise SystemExit(tinkerglass_guard.GUARD_TEXT)
    say('Goggles found (%s).' % (g.driver or 'libusb-1.0'))
    if adb.online():        # first, also when USB shows service mode: it pins adb to the goggles (device-safety rule 2);
        say('Already in service mode.')     # a bare `adb shell` reaches whatever else answers adb on this PC
        return
    if not g.adb_mode:      # in service mode on USB, adb does not list them (yet): only wait for it below
        refuse_other_model(g)       # by its USB name and interfaces: before the first packet
        info = g.detect()
        refuse_other_model(g, info)
        say('Model: %s, firmware: %s' % (info.get('model'), info.get('firmware')))
        say('Enabling temporary service mode (undone by rebooting the goggles)...')
        if not g.enable(log=say):
            raise SystemExit('The goggles did not switch to service mode.')
    say('Waiting for adb...')
    for _ in range(60):
        time.sleep(1)
        if adb.online():
            say('adb sees the goggles.')
            return
    seen = (getattr(adb, 'seen', None) or {}).get('adb') or ()      # what find_goggles() saw: models only, never a serial
    names = sorted({product or state for _serial, state, product in seen})
    raise SystemExit('adb never saw the goggles%s. Try: adb devices'
                     % (' (it lists: %s)' % ', '.join(names) if names else ''))


def tie_before_stop(adb):
    """adb tied to the goggles by the number they have now: a replugged cable or a restarted adb server gives them
    another one, and a Stop sent to the old one reaches nothing. Not found, or two of them: the old tie stays, so
    that the Stop never becomes a bare `adb shell` that some other device on this PC answers."""
    tie = getattr(adb, 'serial', None), getattr(adb, 'transport', None)
    try:
        if (any(tie) and adb.product_of(*tie) == deploy.GOGGLES3_PRODUCT) or adb.online():
            return
    except Exception:  # noqa: BLE001 - the Stop itself says what it could not do
        pass
    adb.serial, adb.transport = tie


def main():
    p = argparse.ArgumentParser(description='Mirror the Linux screen (X11, or Wayland with --capture pipewire) '
                                            'into DJI Goggles 3.')
    p.add_argument('--detect', action='store_true', help='only identify the goggles, change nothing')
    p.add_argument('--stop-receiver', action='store_true',
                   help='stop the receiver and restore the goggles, then exit')
    p.add_argument('--adb')
    p.add_argument('--redeploy', action='store_true', help='redo the full setup even if the receiver looks ready')
    p.add_argument('--no-stream', action='store_true')
    p.add_argument('--no-restore', action='store_true',
                   help='leave the receiver installed and the watchdog running when the stream ends')
    p.add_argument('--source', choices=('desktop', 'test'), default='desktop')
    args, rest = p.parse_known_args()
    stream_argv = ['--source', args.source, '--headtrack', *rest]
    if not (args.detect or args.stop_receiver or args.no_stream):
        stream_args_or_exit(stream_argv)

    guard = take_one_copy_guard(args)
    try:
        run(args, stream_argv)
    finally:
        if guard is not None:
            guard.release()          # after the stop that gives the goggles back


def run(args, stream_argv):
    if args.detect:
        g = wait_for_goggles()
        say('Interfaces: %s' % '; '.join(g.iface_summary))
        text = other_model_text(g)      # read before detect(), which writes the identity answer on the links
        info = g.detect()
        say('Detect: %s' % info)
        text = text or other_model_text(g, info)
        if text:
            say(text)
        return

    adb = deploy.Adb(deploy.find_adb(args.adb))
    if args.stop_receiver:
        tie_before_stop(adb)
        result = deploy.stop_receiver(adb, log=say, warn=say)
        if result != 'finished':
            raise SystemExit('receiver cleanup is incomplete (%s)' % result)
        return

    # The goggles' watchdog acts when the keep-alive stops (defect D, gate 5); a receiver left by an earlier
    # run (already_deployed) has its watchdog too, so this run keeps it alive and stops it on SIGHUP as well.
    import deadman
    adopted = False
    try:
        adopted = not args.redeploy and already_deployed(adb)
        deadman.install(adb, active=lambda: adopted or deadman.session_active(deploy.SESSION), log=say)
        if adopted:
            say('Goggles already set up \u2014 starting video...')
            adb.forward(deploy.EP_PORT)      # ensure the port forward is in place (idempotent)
        else:
            reach_service_mode(adb)
            deploy.deploy(adb, log=deadman.marking(say))
        if args.no_stream:
            say('Deployed. Stream with: python3 eyepiece-pc/eyepiece_pc.py --headtrack')
            return
        say('Streaming to the goggles (Ctrl+C to stop)...')
        import eyepiece_pc

        # #69: SIGTERM and SIGHUP stay with deadman.install(): Deadman.on_signal sends the stop request to the goggles
        # at once and ends the process. Not with --no-restore: the receiver must stay (the Mac app's zoom and restart
        # end the launcher with SIGTERM and start it again), so SIGTERM unwinds like Ctrl+C and sends nothing.
        if args.no_restore:
            def _on_sigterm(*_):
                raise KeyboardInterrupt
            signal.signal(signal.SIGTERM, _on_sigterm)
        try:
            deadman.run_stream(eyepiece_pc, stream_argv)
        except KeyboardInterrupt:
            pass
        except eyepiece_pc.StreamError as e:     # e.g. the screen share refused or stopped (L5): one line
            raise SystemExit('Stream stopped: %s' % e) from None
    finally:
        # Stop only when something of ours runs, as stop_once does in shramko_goggles_link.py: a run that
        # never reached the goggles has nothing to give back and must not print the power-cycle line.
        ours = adopted or any(deploy.SESSION.get(k) for k in ('receiver_started', 'selinux_wrote', 'unrestorable'))
        if ours and not args.no_restore and not args.no_stream:
            tie_before_stop(adb)
            deploy.stop_receiver(adb, log=say, warn=say)


def already_deployed(adb):
    """True if the receiver bridge is already running on the goggles, so the slow 6-step
    deploy can be skipped and we can jump straight to streaming."""
    try:
        if not adb.online():
            return False
        tcp = adb.shell('cat /proc/net/tcp 2>/dev/null') or ''
        # u164-fix F3 (#154): the bridge's socket 127.0.0.1:42420 in state LISTEN, not just the address (a TIME_WAIT
        # or CLOSE_WAIT of an earlier session keeps it in the table while no bridge listens)
        return deploy.bridge_listening(tcp)
    except Exception:  # noqa: BLE001
        return False


if __name__ == '__main__':
    main()
