"""Check bridge -X (scan-out window steering) in the goggles simulator.

Joins the simulator's latch trace (SIM_TRACE: the window each refresh showed) with what sim_client.py
saw (--dump: the head poses from EP_POSE and the pose each picture was tagged with in EP_VIEW), and
measures, for every refresh, how far the picture on the panel is from where it should be for the head
pose at the moment the frame is mid-panel (latch + half a refresh):

    steered    the window the bridge chose (prediction from the two newest MCU samples)
    unsteered  the centre of the same picture, i.e. no -X (today: the PC's pan only)

Both errors are in degrees of head angle (pixels / px-per-degree). Simulation only: the MCU timing,
its age at the bridge and the panel's scan-out are modelled, not measured.

    python goggles-mods/sim/window_check.py TRACE DUMP [--refresh-us 10000]

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import bisect
import json
import math
import sys


def interp(ts, vs, t):
    """Linear interpolation of the sampled pose at time t (None outside the samples)."""
    i = bisect.bisect_left(ts, t)
    if i == 0 or i >= len(ts):
        return None
    t0, t1 = ts[i - 1], ts[i]
    if t1 == t0:
        return vs[i]
    return vs[i - 1] + (vs[i] - vs[i - 1]) * (t - t0) / (t1 - t0)


def stats(errs):
    if not errs:
        return 'n=0'
    a = sorted(abs(e) for e in errs)
    rms = math.sqrt(sum(e * e for e in errs) / len(errs))
    return 'n=%d  rms %.3f  p50 %.3f  p95 %.3f  max %.3f deg' % (
        len(a), rms, a[len(a) // 2], a[min(len(a) - 1, int(0.95 * len(a)))], a[-1])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('trace')
    p.add_argument('dump')
    p.add_argument('--refresh-us', type=int, default=10000)
    p.add_argument('--win', default='1920x1080', help='panel window size (bridge -s)')
    args = p.parse_args(argv)
    # A refresh takes the next RefreshUs on: at zero or less every refresh would be the
    # first one, and the run would never end.
    if args.refresh_us <= 0:
        p.error('--refresh-us must be greater than 0')
    ww, wh = (int(v) for v in args.win.lower().split('x'))
    d = json.load(open(args.dump))
    ppd = d['ppd']
    if not ppd:
        raise SystemExit('the dump has no EP_VIEW tags (sim_client --view-ppd)')
    poses = sorted(d['poses'])
    ts = [p[0] for p in poses]
    yaws = [p[1] for p in poses]
    pitches = [p[2] for p in poses]
    views = {int(k): v for k, v in d['views'].items()}

    rows = []
    bad, plain = 0, 0
    with open(args.trace) as f:
        for line in f:
            parts = line.split()
            if len(parts) < 9:
                continue
            t_latch, pts, _t_push, _depth, loff, _uvoff, w, h, stride = (int(v) for v in parts[:9])
            if (w, h) != (ww, wh):
                bad += 1
                continue
            rows.append((t_latch, pts, loff, stride))
    rows.sort()

    # Every refresh counts: a latched frame stays on the panel (same window) until the next latch.
    err_x, err_y, err_x0, err_y0, err_xr = [], [], [], [], []
    windowed, edge, held_refreshes = 0, 0, 0
    pw, ph = d['stream']
    cx, cy = (pw - ww) / 2.0, (ph - wh) / 2.0
    for i, (t_latch, pts, loff, stride) in enumerate(rows):
        if pts not in views:
            plain += 1
            continue
        t_end = rows[i + 1][0] if i + 1 < len(rows) else t_latch + args.refresh_us
        x, y = loff % stride, loff // stride
        vyaw, vpitch = views[pts]
        repushed = i > 0 and rows[i - 1][1] == pts
        k = 0
        while t_latch + k * args.refresh_us < t_end - args.refresh_us // 4:
            t_mid = t_latch + k * args.refresh_us + args.refresh_us // 2
            yaw = interp(ts, yaws, t_mid)
            pitch = interp(ts, pitches, t_mid)
            k += 1
            if yaw is None or pitch is None:
                continue
            windowed += 1
            if k > 1:
                held_refreshes += 1          # no new push for this refresh: the old window stays
            dyaw = (yaw - vyaw + 180.0) % 360.0 - 180.0
            ux, uy = cx + dyaw * ppd, cy - (pitch - vpitch) * ppd
            ix = min(max(ux, 0.0), pw - ww)          # ideal window, clamped like the bridge
            iy = min(max(uy, 0.0), ph - wh)
            if ix != ux or iy != uy:
                edge += 1                            # beyond the margin: nothing can follow there
            err_x.append((x - ix) / ppd)
            err_y.append((y - iy) / ppd)
            err_x0.append((cx - ix) / ppd)
            err_y0.append((cy - iy) / ppd)
            if repushed and k == 1:
                err_xr.append((x - ix) / ppd)
    print('refreshes with a window: %d, of them without a new push: %d (latches without a view tag: %d, '
          'wrong size: %d)' % (windowed, held_refreshes, plain, bad))
    print('ideal window beyond the margin (errors below are inside it): %d = %.1f%%'
          % (edge, 100.0 * edge / max(windowed, 1)))
    print('yaw   steered:   ' + stats(err_x))
    print('yaw   unsteered: ' + stats(err_x0))
    print('pitch steered:   ' + stats(err_y))
    print('pitch unsteered: ' + stats(err_y0))
    if err_xr:
        print('yaw   steered, same picture as the refresh before (-Y re-push): ' + stats(err_xr))
    return 0 if windowed and not bad else 1


if __name__ == '__main__':
    sys.exit(main())
