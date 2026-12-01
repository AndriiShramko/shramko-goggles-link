"""Analyzer of the camera latency stand: «goggles later than the monitor by X ms».

Part of Shramko Goggles Link (AGPL-3.0-or-later).

Input: a camera clip (GoPro HERO13 at 240 fps) that shows the laptop monitor playing pattern.py and,
in the same frame, some of one goggles eyepiece (often out of focus: only its light), plus the pattern
log JSON. Output: report.json and regions.png (one frame, the measured regions outlined).

How, and why this way:
1. Decode with ffmpeg to a small grey grid (default 96 blocks wide, area averaging, 16-bit so a dim
   eyepiece keeps sub-DN steps). Each grid cell is a block; its brightness over time is a series.
   Nothing depends on sharp detail or fixed coordinates.
2. Template = the calibrate + edges part of the log (black/white) resampled at the camera frame rate.
   Normalised cross-correlation of every block with it over all lags (FFT, local variance by cumsum).
   Blocks with a correlation peak >= `rho_min` follow the pattern; their peak lag says when.
3. Regions: the earliest lag cluster is the monitor (the camera sees the screen before the goggles show
   it); blocks with a later lag (by `sep_ms` .. `max_delay_ms`) are the goggles. Blocks that follow
   nothing (the lamp, the room) are ignored. Refusals, each with a plain reason and a hint: no block
   follows the pattern; only one region; the regions touch; the eyepiece signal too weak; the camera
   moved or shook (monitor centroid tracked over the light frames).
4. Per edge of the pattern: 50 % crossing in each region's mean signal with linear sub-frame
   interpolation (local levels around the edge, hysteresis). A frame of a box exposure crosses 50 % at
   its exposure centre, the same for both regions, so exposure length cancels.
   Rolling shutter: row r is read `r * readout` later, so delay = (t_g - t_m) + (row_g - row_m) *
   readout. Default readout 3.75 ms = 0.9 of a 240 fps frame: the HERO13's real value is not
   published; it must be under one frame period at 240 fps. The report gives the correction applied and
   how much it would change if the readout were 0; put both regions at the same height to make it 0.
5. Staircase (only in logs made before the eye-safety change; pattern.py no longer plays it, see its
   docstring; a log without it gives staircase = {'error': 'no staircase in the log'}): the key gives the brightness of each of the 8 grey levels in the eyepiece. Changes in the
   eyepiece fix the panel period and phase (fit near `panel_hz`); in the middle of every panel period
   the nearest sample is matched to a level. Same level as the previous panel frame = repeated frame;
   skipped levels = dropped frames (mod 8, so up to 6 drops in one gap are unambiguous).

Before correlation and edge timing the block series get a centred 5-frame box (~2 periods of a
100 Hz panel): a low-persistence panel beats against the exposure otherwise and its eyepiece is lost.

Limits found on synthetic clips (320x180, sensor noise 4 DN, 1/240 exposure, scratch sweep 01.12):
delay p50 within 0.05 ms of truth for an eyepiece step of 12 DN; still found with a 1 DN step (gain
0.005 of a 200 DN monitor, SNR 8) and with a 3 px radius eyepiece blurred to ~6 px; the staircase
needs about a 12 DN step and ~100 blocks. Shake of 1 grid block rms leaves the delay within 0.1 ms but
spoils the staircase counts. A panel lit 30 % of its period: delay off by ~3 ms, no staircase.
1/480 exposure: per-edge error p95 1.3 ms vs 0.4 ms at 1/240 (shorter exposure -> no ramp to
interpolate), so record at a 1/240 shutter.

What the number is: how much later the goggles show a change than the laptop screen shows it, which is
what a pilot notices next to a normal screen. It does not include the monitor's own latency (PC present
-> laptop panel light) nor anything before the screen; it is not an end-to-end latency.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pattern  # noqa: E402

FFMPEG = os.environ.get('SHRAMKO_FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'

OPTS = {
    'grid_w': 96,
    'rho_min': 0.6,
    'min_blocks': 2,
    'lag_tol_frames': 3,
    'sep_ms': 8.0,
    'max_delay_ms': 1500.0,
    'readout_ms': 3.75,
    'panel_hz': 100.0,
    'snr_min': 5.0,
    'smooth_frames': 5,
    'shake_max_blocks': 1.5,
    'move_max_blocks': 0.6,
}

NOT_INCLUDED = [
    "the monitor's own latency (PC present -> light on the laptop panel): the number is relative to "
    "the laptop screen",
    'anything before the screen (game, compositor)',
]
WHAT = 'goggles later than the monitor (camera at 240 fps sees both); not end-to-end latency'


class Refuse(Exception):
    def __init__(self, code, reason, hint):
        super().__init__(reason)
        self.code, self.reason, self.hint = code, reason, hint


# ---------------------------------------------------------------- decoding

def probe(clip):
    ffprobe = os.path.join(os.path.dirname(FFMPEG), 'ffprobe' + os.path.splitext(FFMPEG)[1])
    if not os.path.exists(ffprobe):
        ffprobe = shutil.which('ffprobe') or 'ffprobe'
    out = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=width,height,r_frame_rate', '-of', 'json', clip],
                         capture_output=True, text=True, check=True).stdout
    s = json.loads(out)['streams'][0]
    num, den = s['r_frame_rate'].split('/')
    return int(s['width']), int(s['height']), float(num) / float(den)


def decode(clip, grid_w):
    w, h, fps = probe(clip)
    gw = grid_w
    gh = max(4, int(round(grid_w * h / w)))
    raw = subprocess.run([FFMPEG, '-v', 'error', '-i', clip, '-vf',
                          'scale=%d:%d:flags=area,format=gray16le' % (gw, gh), '-f', 'rawvideo', '-'],
                         capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, dtype='<u2').reshape(-1, gh, gw)
    return fr, fps, (w, h)


# ---------------------------------------------------------------- correlation

def template(doc, fps):
    t = (np.array(doc['t_ns'], dtype=np.float64) - doc['t_ns'][0]) / 1e9
    ph = doc['phase']
    lv = np.array(doc['level'], dtype=np.float64)
    ce = [i for i, c in enumerate(ph) if c in 'ce']
    first, last = ce[0], ce[-1]
    t_lo, t_hi = t[first], t[last + 1]
    n = int((t_hi - t_lo) * fps)
    tt = t_lo + np.arange(n) / fps
    i = np.searchsorted(t, tt, side='right') - 1
    return (lv[i] / 255.0), t_lo, t


def ncc_peaks(X, tpl, chunk=384):
    """X: (N, B) series, tpl: (T,). Returns peak rho (B,) and lag (B,) over lags 0..N-T."""
    N, B = X.shape
    T = len(tpl)
    if N <= T:
        raise Refuse('clip_short', 'the clip is shorter than the pattern',
                     'start the camera before the pattern and stop it after the pattern ends')
    tz = tpl - tpl.mean()
    tn = np.sqrt((tz ** 2).sum())
    nfft = 1 << int(np.ceil(np.log2(N + T)))
    TF = np.conj(np.fft.rfft(tz, nfft))
    L = N - T + 1
    rho = np.zeros(B)
    lag = np.zeros(B, dtype=np.int64)
    for b0 in range(0, B, chunk):
        x = X[:, b0:b0 + chunk].astype(np.float64)
        c = np.fft.irfft(np.fft.rfft(x, nfft, axis=0) * TF[:, None], nfft, axis=0)[:L]
        cs = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x, 0)])
        cs2 = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x * x, 0)])
        s1 = cs[T:T + L] - cs[:L]
        s2 = cs2[T:T + L] - cs2[:L]
        var = np.maximum(s2 - s1 * s1 / T, 1e-9)
        r = c / (np.sqrt(var) * tn)
        lag[b0:b0 + chunk] = np.argmax(r, 0)
        rho[b0:b0 + chunk] = r.max(0)
    return rho, lag


def components(mask):
    lab = np.zeros(mask.shape, dtype=np.int64)
    n = 0
    H, W = mask.shape
    for y in range(H):
        for x in range(W):
            if mask[y, x] and not lab[y, x]:
                n += 1
                stack = [(y, x)]
                lab[y, x] = n
                while stack:
                    cy, cx = stack.pop()
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            yy, xx = cy + dy, cx + dx
                            if 0 <= yy < H and 0 <= xx < W and mask[yy, xx] and not lab[yy, xx]:
                                lab[yy, xx] = n
                                stack.append((yy, xx))
    return lab, n


def dilate(mask, r=1):
    out = mask.copy()
    H, W = mask.shape
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            sh = np.zeros_like(mask)
            sh[max(dy, 0):H + min(dy, 0), max(dx, 0):W + min(dx, 0)] = \
                mask[max(-dy, 0):H + min(-dy, 0), max(-dx, 0):W + min(-dx, 0)]
            out |= sh
    return out


def find_regions(rho, lag, shape, fps, o):
    gh, gw = shape
    strong = (rho >= o['rho_min']).reshape(shape)
    lagg = lag.reshape(shape)
    if strong.sum() < o['min_blocks']:
        raise Refuse('no_pattern', 'no part of the picture follows the pattern (best correlation %.2f)'
                     % rho.max(), 'check that the monitor playing the pattern is in the frame and the '
                     'camera recorded while the pattern played; exposure locked, monitor not blown out')
    tol = o['lag_tol_frames']
    # earliest lag shared by enough strong blocks = the monitor
    # Enough = a connected group, not scattered blocks: three stray blocks with an early lag made the
    # monitor region empty and the run crash (live run-03, 01.12.2026).
    # Small connected groups of dim blocks (the shelf above the monitor) can also peak early at a
    # random lag (live run-05): a group counts only if it has at least a quarter of the blocks of the
    # largest group found at any lag; the earliest such group is the monitor.
    wins = []
    for v in np.unique(lagg[strong]):
        lab, n = components(strong & (lagg >= v) & (lagg <= v + 2 * tol))
        sizes = [int((lab == i).sum()) for i in range(1, n + 1)]
        if sizes:
            k = int(np.argmax(sizes))
            wins.append((sizes[k], lab == k + 1))
    need = max(o['min_blocks'], 3, max((s for s, _ in wins), default=0) / 4.0)
    l_mon = next((float(np.median(lagg[m])) for s, m in wins if s >= need), None)
    if l_mon is None:
        raise Refuse('no_pattern', 'only isolated blocks follow the pattern',
                     'bring the monitor into the frame, larger')
    # components inside each lag class, so an eyepiece touching the monitor stays a separate region;
    # blocks earlier than the monitor follow nothing real and are ignored
    early = strong & (lagg <= l_mon + tol) & (lagg >= l_mon - tol)
    strong = strong & (lagg >= l_mon - tol)
    comps = []
    for cls in (early, strong & ~early):
        lab, n = components(cls)
        for i in range(1, n + 1):
            m = lab == i
            if m.sum() >= o['min_blocks']:
                comps.append((float(np.median(lagg[m])), m))
    sep = o['sep_ms'] * fps / 1000.0
    maxd = o['max_delay_ms'] * fps / 1000.0
    mon = np.zeros(shape, bool)
    gog_cands = []
    other = np.zeros(shape, bool)
    for lg, m in comps:
        if l_mon - tol <= lg <= l_mon + tol:
            mon |= m
        elif lg >= l_mon + sep and lg <= l_mon + maxd:
            gog_cands.append((lg, m))
        else:
            other |= m
    if not gog_cands:
        raise Refuse('one_region', 'found the monitor only; no eyepiece light follows the pattern later',
                     'move the camera or the goggles so the lit eyepiece is in the frame (its light is '
                     'enough, it may be out of focus), not covered and not touching the monitor')
    # cluster goggles components by lag, keep the heaviest cluster
    gog_cands.sort(key=lambda c: c[0])
    clusters = []
    for lg, m in gog_cands:
        if clusters and lg - clusters[-1][0] <= tol:
            clusters[-1][1].append(m)
        else:
            clusters.append([lg, [m]])
    best = max(clusters, key=lambda c: sum(float(rho.reshape(shape)[m].sum()) for m in c[1]))
    # Light the goggles spill on the desk lags like the eyepiece and may touch the desk lit by the
    # monitor (live run-01, 01.12.2026). Keep only the parts of the cluster that stand apart from the
    # monitor when there are any; an eyepiece that itself touches the monitor is still refused below.
    near = dilate(mon, 1)
    apart = [m for m in best[1] if not (near & m).any()]
    if apart:
        for m in best[1]:
            if not any(m is a for a in apart):
                other |= m
        best[1] = apart                # in place: `best` is matched by identity below
    gog = np.zeros(shape, bool)
    for m in best[1]:
        gog |= m
    for c in clusters:
        if c is not best:
            for m in c[1]:
                other |= m
    if (dilate(mon, 1) & gog).any():
        raise Refuse('regions_touch', 'the eyepiece light touches the monitor in the picture',
                     'move the goggles (or the camera) so a dark gap separates the eyepiece from the '
                     'monitor')
    return mon, gog, other


# ---------------------------------------------------------------- signals

def region_signal(X, mask, rho, shape):
    idx = np.nonzero(mask.ravel())[0]
    xs = X[:, idx].astype(np.float64)
    amp = xs.std(0)
    w = rho[idx] ** 2 * amp
    sig = xs @ (w / w.sum())
    gh = shape[0]
    rows = (idx // shape[1] + 0.5) / gh
    row = float((rows * w).sum() / w.sum())
    return sig, row


def stable_levels(sig, tpl, off):
    """Light/dark levels and noise of a region where the template (shifted by off frames) is stable."""
    k = np.arange(len(sig))
    j = k - int(round(off))
    ok = (j >= 3) & (j < len(tpl) - 3)
    jj = np.clip(j, 3, len(tpl) - 4)
    lo_n = np.minimum.reduce([tpl[jj + d] for d in range(-3, 4)])
    hi_n = np.maximum.reduce([tpl[jj + d] for d in range(-3, 4)])
    light = ok & (lo_n > 0.5)
    dark = ok & (hi_n < 0.5)
    if light.sum() < 10 or dark.sum() < 10:
        return None
    hi, lo = float(np.median(sig[light])), float(np.median(sig[dark]))
    dev = np.concatenate([sig[light] - hi, sig[dark] - lo])
    noise = float(1.4826 * np.median(np.abs(dev))) + 1e-6
    return lo, hi, noise, light, dark


def box(X, n):
    """Centred moving average over n frames (time axis 0); ends left as they are."""
    if n <= 1:
        return X
    c = np.cumsum(np.vstack([np.zeros((1,) + X.shape[1:]), X.astype(np.float64)]), 0)
    out = X.astype(np.float32).copy()
    h = n // 2
    out[h:len(X) - h] = ((c[n:] - c[:-n]) / n).astype(np.float32)[:len(X) - 2 * h]
    return out


def crossing(sig, a, b, up, mid, ramp=1):
    """First 50 % crossing in [a, b] in the given direction with hysteresis; sub-frame index.
    `ramp`: half-width of the edge ramp in frames (box smoothing widens it); the local levels are
    taken outside it."""
    g = ramp + 2
    a = max(int(a), g + 8)
    b = min(int(b), len(sig) - g - 8)
    s = 1.0 if up else -1.0
    for k in range(a + 1, b):
        if s * (sig[k] - mid) >= 0 > s * (sig[k - 1] - mid) and s * (np.median(sig[k:k + 3]) - mid) >= 0:
            lo_l = np.median(sig[k - g - 5:k - g])
            hi_l = np.median(sig[k + g:k + g + 5])
            m2 = 0.5 * (lo_l + hi_l)
            for kk in range(k - g, k + g + 1):
                if s * (sig[kk] - m2) >= 0 > s * (sig[kk - 1] - m2):
                    return kk - 1 + (m2 - sig[kk - 1]) / (sig[kk] - sig[kk - 1])
            return k - 1 + (mid - sig[k - 1]) / (sig[k] - sig[k - 1])
    return None


def motion_check(frames, mon, gog_blocks, sig_m, tpl, off_m, o, exclude=None):
    gh, gw = mon.shape
    ys, xs = np.nonzero(dilate(mon, 3))
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    lv = stable_levels(sig_m, tpl, off_m)
    if lv is None:
        return {'shake_rms_blocks': None, 'drift_blocks': None}
    light, dark = lv[3], lv[4]
    di = np.nonzero(dark)[0]
    li = np.nonzero(light)[0]
    di = di[np.linspace(0, len(di) - 1, min(len(di), 200)).astype(int)]
    li = li[np.linspace(0, len(li) - 1, min(len(li), 800)).astype(int)]
    ref = np.median(frames[di, y0:y1, x0:x1].astype(np.float64), 0)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    keep = np.ones((y1 - y0, x1 - x0)) if exclude is None else (~exclude[y0:y1, x0:x1]).astype(np.float64)
    cs = []
    for k in li:
        d = np.clip(frames[k, y0:y1, x0:x1].astype(np.float64) - ref, 0, None) * keep
        s = d.sum()
        cs.append(((d * xx).sum() / s, (d * yy).sum() / s))
    c = np.array(cs)
    n = len(c)
    q = max(n // 5, 1)
    drift = float(np.hypot(*(np.median(c[-q:], 0) - np.median(c[:q], 0))))
    hp = []
    for i in range(n):
        lo, hi = max(0, i - 7), min(n, i + 8)
        hp.append(c[i] - np.median(c[lo:hi], 0))
    shake = float(np.sqrt((np.array(hp) ** 2).sum(1).mean()))
    # Shake limit: on synthetic clips 1 block rms did not move the delay p50 by 0.5 ms, because blocks
    # are weighted by their correlation. What breaks first is the eyepiece region sliding off its mask,
    # so the limit is 30 % of the eyepiece radius, at most `shake_max_blocks`.
    limit = min(o['shake_max_blocks'], 0.3 * np.sqrt(gog_blocks / np.pi))
    res = {'shake_rms_blocks': round(shake, 3), 'shake_limit_blocks': round(float(limit), 3),
           'drift_blocks': round(drift, 3)}
    if drift > o['move_max_blocks']:
        raise Refuse('camera_moved', 'the camera moved during the clip (monitor shifted by %.2f grid '
                     'blocks = %.1f %% of the frame width)' % (drift, 100 * drift / gw),
                     'fix the camera and the goggles firmly, do not touch them while recording, repeat')
    if shake > limit:
        raise Refuse('camera_shake', 'the camera shakes during the clip (%.2f grid blocks rms, limit %.2f)'
                     % (shake, limit),
                     'put the camera on a firm tripod away from fans and the desk being typed on, repeat')
    return res


def stats(v):
    v = np.asarray(v, dtype=np.float64)
    return {'count': int(len(v)), 'p50': round(float(np.percentile(v, 50)), 2),
            'p95': round(float(np.percentile(v, 95)), 2), 'min': round(float(v.min()), 2),
            'max': round(float(v.max()), 2), 'mean': round(float(v.mean()), 2),
            'std': round(float(v.std()), 2)}


def stair_analysis(sig_g, doc, t, f_g, fps, noise, o):
    ph = doc['phase']
    codes = doc['stair_codes']
    K = len(codes)
    key = [i for i, c in enumerate(ph) if c == 'k']
    st = [i for i, c in enumerate(ph) if c == 's']
    if len(key) != K or len(st) < 20:
        return {'error': 'no staircase in the log'}
    vals = []
    for i in key:
        a, b = f_g(t[i]), f_g(t[i + 1])
        seg = sig_g[int(a + 0.3 * (b - a)):int(a + 0.8 * (b - a))]
        if len(seg) < 3:
            return {'error': 'staircase key outside the clip'}
        vals.append(float(np.median(seg)))
    vals = np.array(vals)
    spacing = np.diff(vals)
    if (spacing <= 3 * noise).any():
        return {'error': 'grey levels not separable in the eyepiece (steps %s, noise %.2f)'
                % (np.round(spacing, 2).tolist(), noise), 'key_levels': np.round(vals, 2).tolist()}
    a = int(f_g(t[st[0]]) + 0.1 * fps)
    b = int(f_g(t[st[-1]] + doc['params']['stair_step_ms'] / 1000.0) - 0.1 * fps)
    x = sig_g
    th = 0.35 * spacing.min()
    inst = []
    k = a + 1
    while k < b:
        if abs(x[k] - x[k - 1]) > th:
            k1 = k
            while k1 + 1 < b and abs(x[k1 + 1] - x[k1]) > th and np.sign(x[k1 + 1] - x[k1]) == np.sign(x[k] - x[k - 1]):
                k1 += 1
            before, after = x[k - 1], x[k1]
            mid = 0.5 * (before + after)
            tk = None
            for kk in range(k, k1 + 1):
                if (x[kk] - mid) * (after - before) >= 0:
                    tk = kk - 1 + (mid - x[kk - 1]) / (x[kk] - x[kk - 1])
                    break
            inst.append(tk if tk is not None else k - 0.5)
            k = k1 + 1
        else:
            k += 1
    if len(inst) < 10:
        return {'error': 'the eyepiece shows almost no staircase changes', 'changes': len(inst)}
    tm = np.array(inst) * 1000.0 / fps  # ms
    P0 = 1000.0 / o['panel_hz']
    best = (0, P0)
    for P in np.arange(P0 * 0.96, P0 * 1.04, 0.0005):
        r = abs(np.exp(2j * np.pi * tm / P).mean())
        if r > best[0]:
            best = (r, P)
    R, P = best
    ph0 = np.angle(np.exp(2j * np.pi * tm / P).mean()) / (2 * np.pi) * P
    n_i = np.round((tm - ph0) / P)
    A = np.vstack([n_i, np.ones_like(n_i)]).T
    P, ph0 = np.linalg.lstsq(A, tm, rcond=None)[0]
    j0 = int(np.ceil((a * 1000.0 / fps - ph0) / P))
    j1 = int(np.floor((b * 1000.0 / fps - ph0) / P)) - 1
    seq, resid = [], []
    for j in range(j0, j1):
        # samples whose exposure centre lies inside this panel period; at least one is not mixed
        # with the neighbour frame when exposure <= period - frame time. Take the one nearest a level.
        k_lo = int(np.ceil((ph0 + j * P) * fps / 1000.0))
        k_hi = int(np.floor((ph0 + (j + 1) * P) * fps / 1000.0))
        kk = int(round((ph0 + (j + 0.5) * P) * fps / 1000.0))
        kk = min(max(kk, k_lo), k_hi)
        v = x[kk]
        i = int(np.argmin(np.abs(vals - v)))
        gap = spacing[min(i, K - 2)]
        resid.append((v - vals[i]) / gap)
        seq.append(i if abs(vals[i] - v) <= o.get('stair_tol', 0.4) * gap else None)
    reps = drops = unknown = 0
    change_at = []
    big = 0
    for n in range(1, len(seq)):
        if seq[n] is None or seq[n - 1] is None:
            unknown += 1
            continue
        d = (seq[n] - seq[n - 1]) % K
        if d == 0:
            reps += 1
        else:
            drops += d - 1
            change_at.append(n)
            if d == K - 1:
                big += 1
    iv = np.diff(change_at) * P if len(change_at) > 2 else np.array([P])
    hist = {}
    for v in np.round(np.diff(change_at)).astype(int) if len(change_at) > 2 else []:
        hist[str(v)] = hist.get(str(v), 0) + 1
    dur_s = len(seq) * P / 1000.0
    return {
        'panel_hz_fit': round(1000.0 / P, 3), 'phase_lock': round(float(R), 3),
        'panel_frames': len(seq), 'unknown_frames': unknown, 'repeats': reps, 'drops': drops,
        'ambiguous_jumps': big, 'new_frames_per_s': round(len(change_at) / dur_s, 1) if dur_s else None,
        'interval_ms': {'p50': round(float(np.percentile(iv, 50)), 2),
                        'p95': round(float(np.percentile(iv, 95)), 2), 'max': round(float(iv.max()), 2)},
        'interval_hist_panel_frames': hist,
        'key_levels': np.round(vals, 2).tolist(),
        'level_resid': {'std': round(float(np.std(resid)), 3),
                        'noise_std': round(float(noise / spacing.min()), 3),
                        'hist': np.histogram(np.abs(resid), [0, .1, .2, .3, .4, .5])[0].tolist()},
        'meaning': 'repeats = goggles panel frames that showed no new picture; drops = pattern steps '
                   '(one per displayed PC frame) never shown in the goggles',
    }


# ---------------------------------------------------------------- picture

def draw_png(clip, frame_idx, masks, size, out_png, labels):
    from PIL import Image, ImageDraw
    tmp = out_png + '.raw.png'
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-i', clip, '-vf',
                    'select=eq(n\\,%d),scale=960:-2' % max(frame_idx, 0), '-frames:v', '1', tmp],
                   check=True)
    im = Image.open(tmp).convert('RGB')
    os.remove(tmp)
    dr = ImageDraw.Draw(im)
    W, H = im.size
    for (mask, col), lab in zip(masks, labels):
        gh, gw = mask.shape
        sx, sy = W / gw, H / gh
        for y, x in zip(*np.nonzero(mask)):
            x0, y0, x1, y1 = x * sx, y * sy, (x + 1) * sx, (y + 1) * sy
            if y == 0 or not mask[y - 1, x]:
                dr.line([(x0, y0), (x1, y0)], fill=col, width=2)
            if y == gh - 1 or not mask[y + 1, x]:
                dr.line([(x0, y1), (x1, y1)], fill=col, width=2)
            if x == 0 or not mask[y, x - 1]:
                dr.line([(x0, y0), (x0, y1)], fill=col, width=2)
            if x == gw - 1 or not mask[y, x + 1]:
                dr.line([(x1, y0), (x1, y1)], fill=col, width=2)
        if mask.any() and lab:
            ys, xs = np.nonzero(mask)
            dr.text((xs.min() * sx + 3, max(ys.min() * sy - 14, 0)), lab, fill=col)
    im.save(out_png)


# ---------------------------------------------------------------- main

def analyze(clip, pattern_json, out_dir=None, **kw):
    o = dict(OPTS, **kw)
    doc = pattern.load_log(pattern_json)
    rep = {'what': WHAT, 'not_included': NOT_INCLUDED, 'clip': str(clip), 'pattern': str(pattern_json),
           'options': o, 'ok': False}
    frames, fps, size = decode(clip, o['grid_w'])
    gh, gw = frames.shape[1:]
    rep['camera'] = {'fps': round(fps, 3), 'size': list(size), 'frames': int(len(frames)),
                     'grid': [gw, gh]}
    X = frames.reshape(len(frames), -1)
    mon = gog = other = None
    png_frame = len(frames) // 2
    try:
        tpl, t_lo, t = template(doc, fps)
        # Box over ~2 panel periods (5 frames at 240 fps / 100 Hz): removes the beat of a
        # low-persistence panel against the camera exposure; symmetric, so 50 % crossings stay put.
        sm = int(o['smooth_frames'])
        Xs = box(X, sm)
        rho, lag = ncc_peaks(Xs, tpl)
        rep['best_correlation'] = round(float(rho.max()), 3)
        mon, gog, other = find_regions(rho, lag, (gh, gw), fps, o)
        sig_m, row_m = region_signal(Xs, mon, rho, (gh, gw))
        sig_g, row_g = region_signal(Xs, gog, rho, (gh, gw))
        sig_g_raw = region_signal(X, gog, rho, (gh, gw))[0]
        del Xs
        lag_m = float(np.median(lag[mon.ravel()]))
        lag_g = float(np.median(lag[gog.ravel()]))
        # blocks that follow the pattern later (eyepiece, goggles light on the desk) would move the
        # monitor's light centroid at every edge and read as shake (live run-01, 01.12.2026)
        rep['motion'] = motion_check(frames, mon, int(gog.sum()), sig_m, tpl, lag_m, o,
                                     exclude=dilate(gog | other, 1) & ~mon)
        lm = stable_levels(sig_m, tpl, lag_m)
        lg = stable_levels(sig_g, tpl, lag_g)
        if lm is None or lg is None:
            raise Refuse('weak_signal', 'too few stable light/dark frames in a region',
                         'record the whole pattern: start the camera first, stop it 2 s after the end')
        snr_m = (lm[1] - lm[0]) / lm[2]
        snr_g = (lg[1] - lg[0]) / lg[2]
        rep['regions'] = {
            'monitor': {'blocks': int(mon.sum()), 'row': round(row_m, 3), 'lag_frames': lag_m,
                        'snr': round(snr_m, 1), 'rho_median': round(float(np.median(rho[mon.ravel()])), 3),
                        'bbox_frac': _bbox(mon)},
            'goggles': {'blocks': int(gog.sum()), 'row': round(row_g, 3), 'lag_frames': lag_g,
                        'snr': round(snr_g, 1), 'rho_median': round(float(np.median(rho[gog.ravel()])), 3),
                        'bbox_frac': _bbox(gog)},
            'ignored_blocks_following_pattern': int(other.sum()),
        }
        if snr_g < o['snr_min']:
            raise Refuse('weak_signal', 'the eyepiece signal is too weak (light/dark step %.1f x noise)'
                         % snr_g, 'bring the eyepiece closer to the camera, raise the goggles brightness'
                         ' or open the camera exposure (keep the monitor below clipping)')
        mid_m, mid_g = 0.5 * (lm[0] + lm[1]), 0.5 * (lg[0] + lg[1])
        ph = doc['phase']
        lv = doc['level']
        rel = t - t_lo
        edges = [i for i, c in enumerate(ph) if c == 'e' and lv[i] != lv[i - 1]]
        rows = []
        for i in edges:
            up = lv[i] > lv[i - 1]
            hb = (rel[i] - rel[i - 1]) * fps
            ha = (rel[i + 1] - rel[i]) * fps
            fm = lag_m + rel[i] * fps
            tm = crossing(sig_m, fm - 0.4 * hb, fm + 0.4 * ha, up, mid_m, sm // 2 + 1)
            if tm is None:
                continue
            fg = tm + (lag_g - lag_m)
            tg = crossing(sig_g, fg - 0.45 * hb, fg + 0.45 * ha, up, mid_g, sm // 2 + 1)
            if tg is None:
                continue
            rows.append((i, tm, tg))
        if len(rows) < max(5, len(edges) // 3):
            raise Refuse('weak_signal', 'only %d of %d edges were seen in both regions' % (len(rows), len(edges)),
                         'check that the eyepiece shows the PC screen during the whole pattern')
        corr_ms = (row_g - row_m) * o['readout_ms']
        d = np.array([(tg - tm) * 1000.0 / fps + corr_ms for _, tm, tg in rows])
        rng = np.random.default_rng(0)
        boots = np.median(rng.choice(d, (1000, len(d))), 1)
        ci = [round(float(np.percentile(boots, 2.5)), 2), round(float(np.percentile(boots, 97.5)), 2)]
        rep['delay_ms'] = stats(d)
        rep['delay_ms']['p50_ci95'] = ci
        rep['delay_ms']['edges_expected'] = len(edges)
        rep['delay_ms']['per_edge'] = [round(float(v), 3) for v in d]
        frac = len(rows) / len(edges)
        half = (ci[1] - ci[0]) / 2
        rep['confidence'] = {
            'p50_ci95_half_ms': round(half, 2), 'edges_used_frac': round(frac, 3),
            'goggles_snr': round(snr_g, 1),
            'grade': 'good' if frac >= 0.9 and half <= 2.0 and snr_g >= 10 else
                     'fair' if frac >= 0.6 and half <= 5.0 else 'poor',
        }
        rep['rolling_shutter'] = {
            'readout_ms': o['readout_ms'], 'row_monitor': round(row_m, 3), 'row_goggles': round(row_g, 3),
            'correction_ms': round(corr_ms, 3),
            'change_if_readout_were_0_ms': round(-corr_ms, 3),
            'note': 'rows as fraction of the frame height from the top; put both regions at the same '
                    'height to make the correction vanish',
        }
        off_m = float(np.median([tm - rel[i] * fps for i, tm, _ in rows]))
        dfr = float(np.median([tg - tm for _, tm, tg in rows]))

        def f_g(tt):
            return off_m + (tt - t_lo) * fps + dfr
        lgr = stable_levels(sig_g_raw, tpl, lag_g)
        rep['staircase'] = stair_analysis(sig_g_raw, doc, t, f_g, fps, lgr[2] if lgr else lg[2], o)
        light_edge = next(i for i, *_ in rows if lv[i] == 255)
        png_frame = int(off_m + (rel[light_edge] + 0.1) * fps)
        rep['ok'] = True
        rep['summary'] = ('goggles later than the monitor by %.1f ms (p50; p95 %.1f, n=%d, 95%% CI of p50 '
                          '%.1f..%.1f); monitor latency not included; not end-to-end'
                          % (rep['delay_ms']['p50'], rep['delay_ms']['p95'], len(d), ci[0], ci[1]))
    except Refuse as r:
        rep['refused'] = {'code': r.code, 'reason': r.reason, 'hint': r.hint}
        rep['summary'] = 'REFUSED (%s): %s. Hint: %s' % (r.code, r.reason, r.hint)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, 'report.json'), 'w', encoding='utf-8') as f:
            json.dump(rep, f, indent=1)
        masks, labels = [], []
        z = np.zeros((gh, gw), bool)
        dms = rep.get('delay_ms', {}).get('p50')
        for m, col, lab in ((mon, (0, 255, 0), 'monitor'),
                            (gog, (255, 60, 60), 'goggles +%s ms' % dms if dms is not None else 'goggles'),
                            (other, (255, 220, 0), 'ignored')):
            masks.append((z if m is None else m, col))
            labels.append(lab)
        try:
            draw_png(clip, png_frame, masks, size, os.path.join(out_dir, 'regions.png'), labels)
        except Exception as e:  # the picture is a help, never a reason to lose the report
            rep['png_error'] = str(e)
    return rep


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    gh, gw = mask.shape
    return [round(xs.min() / gw, 3), round(ys.min() / gh, 3), round((xs.max() + 1) / gw, 3),
            round((ys.max() + 1) / gh, 3)]


def main(argv=None):
    ap = argparse.ArgumentParser(description='latcam analyzer: goggles later than the monitor by X ms')
    ap.add_argument('--clip', required=True)
    ap.add_argument('--pattern', required=True, help='pattern log JSON written by pattern.py')
    ap.add_argument('--out', required=True, help='output dir for report.json and regions.png')
    ap.add_argument('--readout-ms', type=float, default=OPTS['readout_ms'])
    ap.add_argument('--grid-w', type=int, default=OPTS['grid_w'])
    ap.add_argument('--max-delay-ms', type=float, default=OPTS['max_delay_ms'])
    ap.add_argument('--panel-hz', type=float, default=OPTS['panel_hz'])
    a = ap.parse_args(argv)
    rep = analyze(a.clip, a.pattern, a.out, readout_ms=a.readout_ms, grid_w=a.grid_w,
                  max_delay_ms=a.max_delay_ms, panel_hz=a.panel_hz)
    print(rep['summary'])
    if rep.get('staircase') and 'repeats' in rep['staircase']:
        s = rep['staircase']
        print('goggles pacing: %s new frames/s, repeats %d, drops %d of %d panel frames'
              % (s['new_frames_per_s'], s['repeats'], s['drops'], s['panel_frames']))
    return 0 if rep['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
