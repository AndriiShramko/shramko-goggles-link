"""Delay of the goggles behind the PC screen, from a film that shows both: the measuring part.

Part of Shramko Goggles Link (AGPL-3.0-or-later). Developer tool, not in the installer; needs numpy.

Taken from the camera stand of December 2026 (branch wip/latcam-stand-analyzer, tools/latcam/analyze.py at 8b8b643a), which
measured the Integra on 05.12.2026. The functions are unchanged; left out are its staircase, its picture and its command
line, and `measure()` is its main part working on frames that are already decoded. film_read.py uses it for each run of a
film.

How, and why this way:
1. The film is a small grey grid (96 blocks wide). A block's brightness over time is a series; nothing depends on sharp
   detail or on fixed places, because the eyepiece is often a blurred disc of light in which no digit can be read.
2. The whole screen flips between black and white at random times that the log knows. Every block is correlated with that
   sequence over all lags. Blocks that follow it are the screen (earliest lag) or the eyepiece (later).
3. For each flip the 50 % crossing in both regions, between two frames by interpolation. The difference is one delay.
4. A rolling shutter reads row r later by r x readout; the delay is corrected for the height difference of the two regions.

What the number is: how much later the goggles show a change than the PC screen shows it. The screen's own delay is not
in it, so compare runs filmed with the same screen.
"""
import numpy as np

OPTS = {
    'grid_w': 96,
    'rho_min': 0.6,
    'min_blocks': 2,
    'lag_tol_frames': 3,
    'sep_ms': 8.0,
    'max_delay_ms': 1500.0,
    'readout_ms': 3.75,
    'snr_min': 5.0,
    'smooth_frames': 5,
    'shake_max_blocks': 1.5,
    'move_max_blocks': 0.6,
}


class Refuse(Exception):
    def __init__(self, code, reason, hint):
        super().__init__(reason)
        self.code, self.reason, self.hint = code, reason, hint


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
    # The eyepiece = the heaviest later component that stands apart from the monitor. Light the goggles
    # spill on the desk lags like the eyepiece and touches the desk lit by the monitor (live run-01,
    # 01.12.2026); stray dim blocks at a similar lag (the shelf, run-07) are lighter. Both are ignored.
    # Components are connected over all later lags, so the eyepiece with its rim is one component.
    near = dilate(mon, 1)
    apart = [m for _lg, m in gog_cands if not (near & m).any()]
    if not apart:
        raise Refuse('regions_touch', 'the eyepiece light touches the monitor in the picture',
                     'move the goggles (or the camera) so a dark gap separates the eyepiece from the '
                     'monitor')
    r2 = rho.reshape(shape)
    gog = max(apart, key=lambda m: float(r2[m].sum())).copy()
    for _lg, m in gog_cands:
        other |= m
    other &= ~gog
    return mon, gog, other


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


def measure(frames, fps, doc, **kw):
    """One run of the pattern `doc` (t_ns, level, phase) in `frames` (N, rows, columns). Raises Refuse, else a dict:
    delay_ms per flip, the two masks and lags, the signals' levels, and the film frame of a log time (frame_of)."""
    o = dict(OPTS, **kw)
    gh, gw = frames.shape[1:]
    X = frames.reshape(len(frames), -1)
    tpl, t_lo, t = template(doc, fps)
    # Box over ~2 panel periods (5 frames at 240 fps / 100 Hz): removes the beat of a low-persistence panel against the
    # camera exposure; symmetric, so 50 % crossings stay put.
    sm = int(o['smooth_frames'])
    Xs = box(X, sm)
    rho, lag = ncc_peaks(Xs, tpl)
    mon, gog, other = find_regions(rho, lag, (gh, gw), fps, o)
    sig_m, row_m = region_signal(Xs, mon, rho, (gh, gw))
    sig_g, row_g = region_signal(Xs, gog, rho, (gh, gw))
    lag_m, lag_g = float(np.median(lag[mon.ravel()])), float(np.median(lag[gog.ravel()]))
    # blocks that follow the pattern later (eyepiece, goggles light on the desk) would move the monitor's light centroid at
    # every flip and read as shake (live run-01, 01.12.2026)
    shake = motion_check(frames, mon, int(gog.sum()), sig_m, tpl, lag_m, o, exclude=dilate(gog | other, 1) & ~mon)
    lm, lg = stable_levels(sig_m, tpl, lag_m), stable_levels(sig_g, tpl, lag_g)
    if lm is None or lg is None:
        raise Refuse('weak_signal', 'too few stable light/dark frames in a region', 'film the whole test')
    snr_g = (lg[1] - lg[0]) / lg[2]
    if snr_g < o['snr_min']:
        raise Refuse('weak_signal', 'the eyepiece signal is too weak (light/dark step %.1f x noise)' % snr_g,
                     'bring the eyepiece closer to the camera or raise the brightness of the goggles')
    mid_m, mid_g = 0.5 * (lm[0] + lm[1]), 0.5 * (lg[0] + lg[1])
    ph, lv, rel = doc['phase'], doc['level'], t - t_lo
    edges = [i for i, c in enumerate(ph) if c == 'e' and lv[i] != lv[i - 1]]
    rows = []
    for i in edges:
        up = lv[i] > lv[i - 1]
        hb, ha = (rel[i] - rel[i - 1]) * fps, (rel[i + 1] - rel[i]) * fps
        fm = lag_m + rel[i] * fps
        tm = crossing(sig_m, fm - 0.4 * hb, fm + 0.4 * ha, up, mid_m, sm // 2 + 1)
        if tm is None:
            continue
        fg = tm + (lag_g - lag_m)
        tg = crossing(sig_g, fg - 0.45 * hb, fg + 0.45 * ha, up, mid_g, sm // 2 + 1)
        if tg is not None:
            rows.append((i, tm, tg))
    if len(rows) < max(5, len(edges) // 3):
        raise Refuse('weak_signal', 'only %d of %d flips were seen in both regions' % (len(rows), len(edges)),
                     'check that the eyepiece shows the PC screen during the whole test')
    corr = (row_g - row_m) * o['readout_ms']
    off = float(np.median([tm - rel[i] * fps for i, tm, _tg in rows]))
    t0 = doc['t_ns'][0]
    return dict(delay_ms=np.array([(tg - tm) * 1000.0 / fps + corr for _i, tm, tg in rows]), flip=[i for i, _m, _g in rows],
                screen_frame=np.array([tm for _i, tm, _g in rows]), flip_ns=np.array([doc['t_ns'][i] for i, _m, _g in rows]),
                flips=len(edges), monitor=mon, eyepiece=gog, other=other, snr=float(snr_g), step=float(lg[1] - lg[0]),
                shutter_ms=float(corr), shake=shake, frame_of=lambda ns: off + ((ns - t0) / 1e9 - t_lo) * fps)
