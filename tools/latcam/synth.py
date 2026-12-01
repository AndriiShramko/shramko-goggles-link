"""Synthetic camera clips for the latency stand analyzer (tools/latcam).

Part of Shramko Goggles Link (AGPL-3.0-or-later).

A clip imitates what the GoPro sees: a sharp laptop monitor showing the pattern (pattern.py), part of
one goggles eyepiece (a small, dim, blurred disc, its light only), a lamp that flickers at 100 Hz and
does not follow the pattern, a dark room, sensor noise, the camera's rolling shutter (row r of frame k
is exposed from k/fps + r/H * readout for `exposure_ms`), optional camera shake inside the clip, an
optional camera move in the middle, and the goggles pipeline:

  the PC is captured at `stream_fps` (capture n at c_n), a frame is ready in the goggles at
  c_n + delay_ms, the 100 Hz panel shows on every tick the newest ready frame (sample and hold, or lit
  only for `persistence` of the period). `drop_at_ms` removes stream frames, `hold_at_ms` makes the
  panel repeat its previous frame on a tick (times relative to the start of the staircase).

Truth written next to the clip: per edge the real "goggles lit - monitor lit" delay, and per panel
frame the staircase step it shows, so repeats and drops are counted the same way the analyzer does.
Signals are linear in light (gamma option for experiments). numpy + ffmpeg only.
"""
import json
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pattern  # noqa: E402

FFMPEG = os.environ.get('SHRAMKO_FFMPEG') or 'ffmpeg'


def _soft_disc(xx, yy, cx, cy, r, soft):
    d = np.hypot(xx - cx, yy - cy)
    return 0.5 * (1.0 - np.tanh((d - r) / max(soft, 0.3)))


def _rect(xx, yy, box):
    x0, y0, x1, y1 = box
    fx = np.clip(np.minimum(xx - x0 + 0.5, x1 - xx + 0.5), 0, 1)
    fy = np.clip(np.minimum(yy - y0 + 0.5, y1 - yy + 0.5), 0, 1)
    return fx * fy


def make_clip(out_dir, name='clip', *, seed=1, pattern_seed=7, params=None, size=(320, 180), fps=240.0,
              exposure_ms=2.0, readout_ms=3.75, monitor=(0.05, 0.12, 0.50, 0.85),
              goggles=(0.80, 0.70, 0.045), goggles_gain=0.20, goggles_blur=0.012,
              lamp=(0.80, 0.22, 0.05), lamp_gain=0.9, noise=4.0, bg=12.0, white=200.0,
              delay_ms=300.0, mon_lag_ms=8.0, panel_hz=100.0, stream_fps=100.0, persistence=1.0,
              drop_at_ms=(), hold_at_ms=(), shake_px=0.0, move_at_s=None, move_px=(0, 0),
              foreign_pattern=False, gamma=1.0, lead_s=1.0, tail_s=1.0):
    """Render a clip. Geometry is in fractions of the frame width/height (radii of width).

    goggles=None: no eyepiece in frame. foreign_pattern=True: the screen shows a pattern with another
    seed while the log names `pattern_seed` (a clip with no usable pattern)."""
    os.makedirs(out_dir, exist_ok=True)
    params = dict(pattern.SHORT if params is None else params)
    rng = np.random.default_rng(seed)
    sched = pattern.build_schedule(pattern_seed, params)
    jit = rng.uniform(0, 0.8e6, len(sched))  # player wake-up jitter, ns
    t_ns = [int(1e12 + s[0] + j) for s, j in zip(sched, jit)]
    log_path = os.path.join(out_dir, name + '.pattern.json')
    pattern.write_log(log_path, pattern_seed, params, sched, t_ns, [0] * len(sched), 'synthetic')
    shown = pattern.build_schedule(pattern_seed + 1000, params) if foreign_pattern else sched
    p = (np.array(t_ns, dtype=np.float64) - t_ns[0]) / 1e9  # seconds, first change = 0
    if foreign_pattern:
        p = np.array([s[0] for s in shown], dtype=np.float64) / 1e9
    levels = np.array([s[1] for s in shown], dtype=np.float64)
    lin_of = (levels / 255.0) ** 2.2

    def lin_at(t):
        i = np.searchsorted(p, t, side='right') - 1
        return np.where(i >= 0, lin_of[np.clip(i, 0, None)], 0.0)

    t_end = p[-1] + tail_s
    t0 = -lead_s
    dt = 5e-5
    tg = np.arange(t0 - 0.05, t_end + 0.05, dt)

    # goggles pipeline
    cap0 = rng.uniform(0, 1 / stream_fps)
    caps = np.arange(t0 - 2.0 + cap0, t_end, 1 / stream_fps)
    ready = caps + delay_ms / 1000.0
    sidx = [i for i, s in enumerate(shown) if s[2] == 's']
    stair_t0 = p[sidx[0]] if sidx else p[-1]  # drops/holds are timed from the staircase (if any)
    keep = np.ones(len(caps), bool)
    for x in drop_at_ms:
        keep[np.argmin(np.abs(caps - (stair_t0 + x / 1000.0)))] = False
    tau0 = rng.uniform(0, 1 / panel_hz)
    tau = np.arange(t0 - 1.0 + tau0, t_end + 0.1, 1 / panel_hz)
    kept = np.nonzero(keep)[0]
    pos = np.searchsorted(ready[kept], tau, side='right') - 1
    q = np.where(pos >= 0, kept[np.clip(pos, 0, None)], 0)
    for x in hold_at_ms:
        j = int(np.argmin(np.abs(tau - (stair_t0 + delay_ms / 1000.0 + x / 1000.0))))
        q[j] = q[j - 1]
    content_t = caps[q]
    g_lin = lin_at(content_t)
    jt = np.clip(((tg - tau[0]) * panel_hz).astype(np.int64), 0, len(tau) - 1)
    on = ((tg - tau[jt]) * panel_hz) < persistence
    g_fine = g_lin[jt] * on
    m_fine = lin_at(tg - mon_lag_ms / 1000.0)
    l_fine = 1.0 + 0.3 * np.sin(2 * np.pi * 100.0 * tg)

    truth = {'edges_ms': [], 'stair': {}}
    for i, s in enumerate(sched):
        if s[2] != 'e' or foreign_pattern:
            continue
        j = int(np.nonzero(content_t >= p[i])[0][0])  # first panel tick showing the new screen
        truth['edges_ms'].append((tau[j] - (p[i] + mon_lag_ms / 1000.0)) * 1000.0)
    if sidx:
        s_lo, s_hi = p[sidx[0]], p[sidx[-1]] + params['stair_step_ms'] / 1000.0
        inside = (content_t >= s_lo) & (content_t < s_hi)
        step_no = np.searchsorted(p[sidx], content_t, side='right') - 1
        seq = step_no[inside]
        d = np.diff(seq)
        truth['stair'] = {'panel_frames': int(inside.sum()), 'repeats': int((d == 0).sum()),
                          'drops': int(np.maximum(d - 1, 0).sum())}
    truth['edges_p50_ms'] = float(np.median(truth['edges_ms'])) if truth['edges_ms'] else None

    W, H = size
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    mon_mask = _rect(xx, yy, (monitor[0] * W, monitor[1] * H, monitor[2] * W, monitor[3] * H))
    gog = np.zeros((H, W)) if goggles is None else _soft_disc(
        xx, yy, goggles[0] * W, goggles[1] * H, goggles[2] * W, goggles_blur * W)
    lmp = np.zeros((H, W)) if lamp is None else _soft_disc(
        xx, yy, lamp[0] * W, lamp[1] * H, lamp[2] * W, 1.0)
    cm, cg, cl = (np.concatenate([[0.0], np.cumsum(a) * dt]) for a in (m_fine, g_fine, l_fine))
    n_frames = int((t_end - t0) * fps)
    e = exposure_ms / 1000.0
    rows = np.arange(H) / H * readout_ms / 1000.0

    def at(c, t):
        x = (t - tg[0]) / dt
        i = np.clip(x.astype(np.int64), 0, len(c) - 2)
        f = x - i
        return c[i] + f * (c[i + 1] - c[i])

    def integ(c, start):
        return (at(c, start + e) - at(c, start)) / e

    shake = np.zeros((n_frames, 2))
    if shake_px > 0:
        raw = rng.normal(0, 1, (n_frames + 40, 2))
        ker = np.ones(12) / 12.0
        sm = np.stack([np.convolve(raw[:, i], ker, 'same') for i in range(2)], 1)[20:20 + n_frames]
        shake = sm / sm.std(0) * shake_px / np.sqrt(2)
    clip = os.path.join(out_dir, name + '.mp4')
    cmd = [FFMPEG, '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '%dx%d' % (W, H),
           '-r', str(fps), '-i', '-', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '16',
           '-pix_fmt', 'yuv420p', clip]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(n_frames):
        start = t0 + k / fps + rows
        img = (bg + white * (integ(cm, start)[:, None] * mon_mask
                             + goggles_gain * integ(cg, start)[:, None] * gog)
               + 160.0 * lamp_gain * integ(cl, start)[:, None] * lmp)
        dx, dy = int(round(shake[k, 0])), int(round(shake[k, 1]))
        if move_at_s is not None and t0 + k / fps >= move_at_s:
            dx += move_px[0]
            dy += move_px[1]
        if dx or dy:
            img = np.roll(img, (dy, dx), axis=(0, 1))
        img = img + rng.normal(0, noise, (H, W))
        if gamma != 1.0:
            img = 255.0 * (np.clip(img, 0, 255) / 255.0) ** (1 / gamma)
        proc.stdin.write(np.clip(img + 0.5, 0, 255).astype(np.uint8).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError('ffmpeg failed for %s' % clip)
    truth.update({'clip': clip, 'pattern': log_path, 'fps': fps, 'size': [W, H], 'monitor': monitor,
                  'goggles': goggles, 'lamp': lamp, 'readout_ms': readout_ms, 'delay_ms': delay_ms})
    with open(os.path.join(out_dir, name + '.truth.json'), 'w', encoding='utf-8') as f:
        json.dump(truth, f)
    return truth


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='make one synthetic latcam clip')
    ap.add_argument('out_dir')
    ap.add_argument('--name', default='clip')
    ap.add_argument('--delay-ms', type=float, default=300.0)
    ap.add_argument('--shake-px', type=float, default=0.0)
    ap.add_argument('--goggles-gain', type=float, default=0.20)
    a = ap.parse_args()
    t = make_clip(a.out_dir, a.name, delay_ms=a.delay_ms, shake_px=a.shake_px, goggles_gain=a.goggles_gain)
    print(json.dumps({k: t[k] for k in ('clip', 'pattern', 'edges_p50_ms', 'stair')}))
