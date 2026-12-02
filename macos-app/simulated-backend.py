#!/usr/bin/env python3
"""Folder-local Simulation backend for the macOS SwiftUI development app.

This is a device-free test fixture, not a sender. It produces synthetic payloads sized to the
requested bitrate at the requested frame rate, writes them over a local socket pair to a simulated
peer thread that acknowledges each one, and reports the app's JSON telemetry records on stdout.

It does no screen capture, encoding, Eyepiece protocol, network, USB or ADB access. A display or
window selection is only echoed back so the app's typed request can be checked end to end. The
combined native backend replaces this file once it lands (see INTEGRATION.md).

Python 3.9 or later, standard library only. Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""

import argparse
import json
import os
import signal
import socket
import statistics
import struct
import sys
import threading
import time

FAULTS = ("none", "startup-hang", "exit", "crash", "disconnect")
FAULT_AFTER_FRAMES = 30
SAMPLE_SECONDS = 1.0
ACK_GRACE_SECONDS = 2.0
STOP_ACK_GRACE_SECONDS = 0.25
DISCONNECT_WAIT_SECONDS = 10.0
WIDTH, HEIGHT = 1920, 1080

stopping = threading.Event()


def emit(kind, **fields):
    print(json.dumps(dict(event=kind, **fields), separators=(",", ":")), flush=True)


def note(message):
    print("Simulation: " + message, flush=True)


class Parser(argparse.ArgumentParser):
    """Report argument errors as a typed record before the usual usage exit."""

    def error(self, message):
        emit("sender_error", message="Invalid Simulation request: " + message)
        self.exit(2)


def bounded(low, high):
    def parse(text):
        value = int(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError("%s is outside %d-%d" % (text, low, high))
        return value
    return parse


def parse_args(argv):
    p = Parser(description=__doc__.split("\n\n")[0])
    p.add_argument("--source", choices=("test", "display", "window"), required=True)
    p.add_argument("--source-id", type=bounded(0, 2**32 - 1))
    p.add_argument("--fps", type=int, choices=(60, 100), required=True)
    p.add_argument("--mbit", type=bounded(1, 100), required=True)
    limit = p.add_mutually_exclusive_group()
    limit.add_argument("--frames", type=bounded(1, 30000))
    limit.add_argument("--seconds", type=bounded(1, 300))
    p.add_argument("--fault", choices=FAULTS, default="none",
                   help="inject a failure after %d frames, or withhold readiness" % FAULT_AFTER_FRAMES)
    p.add_argument("--pid-file", help="test hook: record this process ID")
    p.add_argument("--watch-supervisor", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if (args.source == "test") != (args.source_id is None):
        p.error("--source-id is required for display and window sources only")
    return args


def peer(sock, fault, received):
    """Simulated receiver: read length-prefixed payloads and acknowledge each with its index."""
    header = struct.Struct("<II")
    try:
        sock.sendall(struct.pack("<HH", WIDTH, HEIGHT))
        while True:
            head = recv_exact(sock, header.size)
            if head is None:
                return
            index, length = header.unpack(head)
            if recv_exact(sock, length) is None:
                return
            received[0] += 1
            if fault == "disconnect" and received[0] >= FAULT_AFTER_FRAMES:
                return
            sock.sendall(struct.pack("<I", index))
    except OSError:
        return
    finally:
        sock.close()


def recv_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(min(size - len(data), 1 << 16))
        if not chunk:
            return None
        data += chunk
    return bytes(data)


class Meter:
    """Session counters plus the current telemetry sample."""

    def __init__(self, fps):
        self.fps = fps
        self.started = time.monotonic()
        self.sent = self.acked = self.bytes = self.missed = 0
        self.peak = None
        self.sample_start = self.started
        self.sample_frames = self.sample_bytes = 0
        self.sample_latency = []

    def record(self, size, latency):
        self.sent += 1
        self.bytes += size
        self.sample_frames += 1
        self.sample_bytes += size
        self.sample_latency.append(latency * 1000)

    def elapsed(self):
        return max(time.monotonic() - self.started, 1e-6)

    def average_mbps(self):
        return self.bytes * 8 / self.elapsed() / 1e6

    def maybe_report(self, force=False):
        now = time.monotonic()
        seconds = now - self.sample_start
        if not force and seconds < SAMPLE_SECONDS:
            return
        if seconds <= 0:
            return
        rate = self.sample_bytes * 8 / seconds / 1e6
        if seconds >= SAMPLE_SECONDS:
            self.peak = rate if self.peak is None else max(self.peak, rate)
        latency = sorted(self.sample_latency)
        encoder = dict(encode_fps=round(self.sample_frames / seconds, 2),
                       avg_encode_fps=round(self.sent / self.elapsed(), 2),
                       missed_slots=self.missed, elapsed_seconds=round(self.elapsed(), 3))
        if latency:
            encoder.update(latency_ms=round(statistics.median(latency), 3),
                           latency_p95_ms=round(latency[min(len(latency) - 1, int(len(latency) * 0.95))], 3))
        emit("encoder", **encoder)
        emit("transport", send_fps=round(self.sample_frames / seconds, 2), bitrate_mbps=round(rate, 3),
             average_mbps=round(self.average_mbps(), 3), peak_mbps=None if self.peak is None else round(self.peak, 3),
             sample_seconds=round(seconds, 3), sent=self.sent, frame_reports=self.acked, dropped=0)
        self.sample_start = now
        self.sample_frames = self.sample_bytes = 0
        self.sample_latency = []

    def summary(self):
        emit("session_average", send_fps=round(self.sent / self.elapsed(), 2),
             average_mbps=round(self.average_mbps(), 3), peak_mbps=None if self.peak is None else round(self.peak, 3),
             sent=self.sent, frame_reports=self.acked, dropped=0, elapsed_seconds=round(self.elapsed(), 3))


def drain_acks(sock, meter, wait=0.0):
    if wait > 0 and meter.acked >= meter.sent:
        return True
    sock.settimeout(wait if wait > 0 else 0.0)
    pending = b""
    try:
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                return False
            pending += chunk
            meter.acked += len(pending) // 4
            pending = pending[len(pending) // 4 * 4:]
            if wait <= 0:
                continue
            if meter.acked >= meter.sent:
                return True
    except (BlockingIOError, socket.timeout):
        return True
    finally:
        sock.settimeout(None)


def describe(args):
    source = "synthetic test pattern" if args.source == "test" else "%s %d (selection only, not captured)" % (
        args.source, args.source_id)
    limit = ("%d frames" % args.frames if args.frames else
             "%d s" % args.seconds if args.seconds else "continuous until Stop")
    return "%s at %d FPS, %d Mbit/s payload target, %s; fixture peer only" % (source, args.fps, args.mbit, limit)


def run(args):
    if args.pid_file:
        with open(args.pid_file, "w") as handle:
            handle.write(str(os.getpid()))
    note(describe(args))
    if args.fault != "none":
        note("fault injection '%s' requested" % args.fault)
    if args.fault == "startup-hang":
        while not stopping.wait(0.05):
            pass
        return 0

    host, remote = socket.socketpair()
    received = [0]
    worker = threading.Thread(target=peer, args=(remote, args.fault, received), daemon=True)
    worker.start()
    try:
        width, height = struct.unpack("<HH", recv_exact(host, 4) or b"\0\0\0\0")
        emit("receiver", fb_w=width, fb_h=height)
        meter = Meter(args.fps)
        emit("ready", elapsed_seconds=0.0)
        size = max(64, args.mbit * 1_000_000 // 8 // args.fps)
        payload = memoryview(bytearray(size))
        interval = 1.0 / args.fps
        deadline = meter.started + args.seconds if args.seconds else None
        next_slot = meter.started
        index = 0
        connected = True
        while not stopping.is_set():
            if args.frames and index >= args.frames:
                break
            now = time.monotonic()
            if deadline is not None and now >= deadline:
                break
            if now < next_slot:
                stopping.wait(next_slot - now)
                continue
            if now - next_slot > interval:
                meter.missed += 1
                next_slot = now
            try:
                host.sendall(struct.pack("<II", index, size))
                host.sendall(payload)
            except OSError:
                connected = False
                break
            meter.record(size, time.monotonic() - next_slot)
            index += 1
            next_slot += interval
            if not drain_acks(host, meter):
                connected = False
                break
            meter.maybe_report()
            if index == FAULT_AFTER_FRAMES and args.fault in ("exit", "crash"):
                meter.maybe_report(force=True)
                if args.fault == "crash":
                    os.kill(os.getpid(), signal.SIGKILL)
                emit("sender_error", message="Simulated backend failure (fault injection).")
                return 3

        if not connected:
            meter.maybe_report(force=True)
            emit("disconnected", message="Simulated peer closed the connection.")
            stopping.wait(DISCONNECT_WAIT_SECONDS)
            meter.summary()
            return 4
        finite = not stopping.is_set()
        drain_acks(host, meter, wait=ACK_GRACE_SECONDS if finite else STOP_ACK_GRACE_SECONDS)
        meter.maybe_report(force=True)
        meter.summary()
        if finite:
            emit("sender_complete", sent=meter.sent, frame_reports=meter.acked, dropped=0)
        return 0
    finally:
        host.close()


def watch_supervisor():
    # No data is sent. EOF means the app's writer closed, including after SIGKILL.
    # Exit directly even if the main thread is blocked in the simulated transport.
    try:
        while os.read(0, 1):
            pass
    finally:
        os._exit(1)


def main(argv=None):
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stopping.set())
    try:
        args = parse_args(argv)
        if args.watch_supervisor:
            threading.Thread(target=watch_supervisor, daemon=True).start()
        return run(args)
    except BrokenPipeError:
        # The app closed its end of the pipe; nobody is left to report to.
        os._exit(1)


if __name__ == "__main__":
    sys.exit(main())
