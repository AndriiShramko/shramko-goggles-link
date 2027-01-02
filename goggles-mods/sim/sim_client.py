"""Drive the goggles simulator (or real goggles) with synthetic frames and report the display timing.

Test tool for the low-latency receiver patches (goggles-mods/patches/natartos-f51ba1d). It speaks the Eyepiece
protocol like the sender, but sends small synthetic H.264 access units (an AUD and one slice NAL with the
right nal_ref_idc, padded to --bytes) at a fixed rate, so receiver-side queueing can be measured without
an encoder. Every time below is on the receiver's own clock (EP_FRAME t_recv, EP_LATCH t_push/t_latch),
so no PC/goggles clock fit is needed.

    python goggles-mods/sim/sim_client.py --fps 100.3 --seconds 20
    python goggles-mods/sim/sim_client.py --fps 240 --ref-every 2 --pacing 3 --seconds 20
    python goggles-mods/sim/sim_client.py --stream 2304x1296 --view-ppd 44 --dump run.json   (bridge -X)

The simulator's frames are not decodable pictures: do not point this at real goggles unless you know the
bridge runs with the null decoder (-N); a real VC8000D would reject them.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import json
import os
import socket
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'eyepiece-pc'))
import ep_protocol as ep  # noqa: E402

START = b'\x00\x00\x00\x01'
AUD = START + b'\x09\xf0'


def synthetic_au(key, ref, size):
    """AUD + (SPS/PPS stand-ins on keys) + one slice NAL with nal_ref_idc set, padded to `size` bytes."""
    if key:
        head = AUD + START + b'\x67\x64\x00\x28' + START + b'\x68\xee\x3c\x80' + START + b'\x65\x88'
    else:
        head = AUD + START + (b'\x41' if ref else b'\x01') + b'\x9a'
    pad = max(0, size - len(head))
    return head + bytes([0x55]) * pad          # 0x55 never forms a start code


def pct(vals, q):
    if not vals:
        return float('nan')
    s = sorted(vals)
    return s[min(len(s) - 1, int(q * len(s)))]


class Results:
    def __init__(self):
        self.lock = threading.Lock()
        self.recv = {}          # pts -> t_recv (goggles clock)
        self.latch = {}         # pts -> (t_push, t_latch)
        self.credit = None
        self.credits = 0
        self.needkey = 0
        self.info = None
        self.logs = []
        self.poses = []         # (t_dev, yaw, pitch) from EP_POSE
        self.latches = []       # full EP_LATCH entries


def reader(sock, res, stop):
    rd = ep.Reader()
    while not stop.is_set():       # blocking recv: a timeout here would also apply to sendall
        try:
            data = sock.recv(65536)
        except OSError:
            break
        if not data:
            break
        for mtype, _f, payload in rd.feed(data):
            with res.lock:
                if mtype == ep.EP_FRAME:
                    fr = ep.parse_frame(payload)
                    res.recv[fr['pts']] = fr['t_recv']
                elif mtype == ep.EP_LATCH:
                    for la in ep.parse_latches(payload):
                        res.latches.append(la)
                        if la['pts'] and not la.get('flags', 0) & ep.EP_LATCH_REPUSH:
                            res.latch[la['pts']] = (la['t_push'], la['t_latch'])
                elif mtype == ep.EP_POSE:
                    po = ep.parse_pose(payload)
                    res.poses.append((po['t_dev_us'], po['yaw'], po['pitch']))
                elif mtype == ep.EP_CREDIT:
                    res.credit = ep.parse_credit(payload)
                    res.credits += 1
                elif mtype == ep.EP_NEEDKEY:
                    res.needkey += 1
                elif mtype == ep.EP_INFO:
                    res.info = ep.parse_info(payload)
                elif mtype == ep.EP_LOG:
                    res.logs.append(payload.decode('utf-8', 'replace'))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, required=True,
                   help='port of the simulated bridge; never %d, the goggles port that adb forward maps to the PC' % ep.EP_PORT)
    p.add_argument('--fps', type=float, default=100.0, help='send rate (e.g. 100.3: a PC clock a bit fast)')
    p.add_argument('--seconds', type=float, default=15.0)
    p.add_argument('--bytes', type=int, default=30000, help='size of each access unit')
    p.add_argument('--ref-every', type=int, default=1,
                   help='1 = every picture is a reference (today); N = one reference, then N-1 disposable')
    p.add_argument('--pacing', type=int, default=0, help='EP_OP_PACING window (0 = off)')
    p.add_argument('--jitter-ms', type=float, default=0.0, help='uniform send jitter added to each frame')
    p.add_argument('--keyint', type=int, default=0, help='IDR every N frames (0 = only the first)')
    p.add_argument('--stream', default='1920x1080', help='EP_STREAM size (larger than the panel for bridge -X)')
    p.add_argument('--view-ppd', type=float, default=0.0,
                   help='send EP_VIEW tags (the newest EP_POSE) with this many pixels per degree (0 = none)')
    p.add_argument('--view-lag-ms', type=float, default=0.0,
                   help='tag pictures with the pose this much older than the newest (a slower PC pipeline)')
    p.add_argument('--dump', help='write poses, views and latches to this JSON file (window_check.py)')
    args = p.parse_args(argv)
    if args.port == ep.EP_PORT:
        p.error('port %d is the goggles port: this client must never reach real goggles' % ep.EP_PORT)
    if args.fps <= 0:
        p.error('--fps must be greater than 0')
    sw, sh = (int(v) for v in args.stream.lower().split('x'))
    views = {}

    sock = None
    for _ in range(50):
        try:
            sock = socket.create_connection((args.host, args.port), timeout=2)
            break
        except OSError:
            time.sleep(0.1)
    if sock is None:
        raise SystemExit('cannot connect to %s:%d' % (args.host, args.port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(None)
    res, stop = Results(), threading.Event()
    th = threading.Thread(target=reader, args=(sock, res, stop), daemon=True)
    th.start()
    sock.sendall(ep.stream_msg(sw, sh, int(round(args.fps)) & 0xFF))
    sock.sendall(ep.ctrl_msg(ep.EP_OP_LATCH, 1))
    if args.pacing:
        sock.sendall(ep.ctrl_msg(ep.EP_OP_PACING, args.pacing))
    t0 = time.perf_counter()
    period = 1.0 / args.fps
    n = sent = held = 0
    import random
    rnd = random.Random(1)
    while True:
        due = t0 + n * period + (rnd.random() * args.jitter_ms / 1000.0 if args.jitter_ms else 0.0)
        now = time.perf_counter()
        if now - t0 > args.seconds:
            break
        if due > now:
            time.sleep(due - now)
        key = n == 0 or (args.keyint and n % args.keyint == 0)
        ref = key or (n % max(1, args.ref_every) == 0)
        if args.pacing and res.credit is not None and sent - res.credit['consumed'] >= res.credit['window'] \
                and not key:
            # no credit: skip this "capture" (a real sender skips the capture, never an encoded reference)
            held += 1
            n += 1
            continue
        pts = 1_000_000 + n * 1000              # unique, increasing, not a time
        if args.view_ppd:
            with res.lock:
                pose = None
                if res.poses:
                    t_want = res.poses[-1][0] - int(args.view_lag_ms * 1000)
                    for cand in reversed(res.poses):
                        if cand[0] <= t_want:
                            pose = cand
                            break
            if pose is not None:                # the "picture" is made for the newest pose
                views[pts] = (pose[1], pose[2])
                sock.sendall(ep.view_msg(pts, pose[1], pose[2], args.view_ppd, args.view_ppd))
        sock.sendall(ep.video_msg(synthetic_au(key, ref, args.bytes), pts, key))
        sent += 1
        n += 1
    time.sleep(0.5)
    stop.set()
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    sock.close()
    th.join(1.0)

    with res.lock:
        both = [(pts, res.recv[pts], *res.latch[pts]) for pts in res.latch if pts in res.recv]
    r2l = [(tl - tr) / 1000.0 for _, tr, _, tl in both]
    p2l = [(tl - tp) / 1000.0 for _, _, tp, tl in both]
    print('sent %d frames at %.2f fps for %.0f s (%d captures skipped for credit)' % (sent, args.fps, args.seconds, held))
    print('info: %s' % (res.info,))
    print('shown (latched) %d = %.1f%% of sent; reported by EP_FRAME %d' % (len(res.latch), 100.0 * len(res.latch) / max(sent, 1), len(res.recv)))
    if both:
        print('receive -> latch ms: p50 %.2f  p95 %.2f  max %.2f  mean %.2f'
              % (pct(r2l, .5), pct(r2l, .95), max(r2l), statistics.mean(r2l)))
        print('push    -> latch ms: p50 %.2f  p95 %.2f  max %.2f  mean %.2f'
              % (pct(p2l, .5), pct(p2l, .95), max(p2l), statistics.mean(p2l)))
    if res.credit is not None:
        print('credits: %d messages, last %s, EP_NEEDKEY %d' % (res.credits, res.credit, res.needkey))
    repushes = sum(1 for la in res.latches if la.get('flags', 0) & ep.EP_LATCH_REPUSH)
    if repushes:
        print('re-pushed pictures latched (-Y): %d' % repushes)
    if args.dump:
        with open(args.dump, 'w') as f:
            json.dump({'stream': [sw, sh], 'ppd': args.view_ppd, 'poses': res.poses,
                       'views': {str(k): v for k, v in views.items()}, 'latches': res.latches,
                       'info': res.info}, f)
    return dict(r2l=r2l, p2l=p2l, sent=sent, shown=len(res.latch))


if __name__ == '__main__':
    main()
