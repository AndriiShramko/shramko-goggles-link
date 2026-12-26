"""Reads the slow-motion film of film_show.py: delay of the goggles in each run, does the picture move, does it leave trails.

Part of Shramko Goggles Link (AGPL-3.0-or-later). Developer tool, not in the installer. Needs numpy and FFmpeg
(SHRAMKO_FFMPEG or PATH); with Pillow it also writes pictures of the eyepiece to look at.

  python -X utf8 tools/latcam/film_read.py --film FILM.MOV --log DIR/film-log.json --out DIR

Use the file as the phone recorded it (no edited or shared copy: those change the speed of parts of it). The speed written in
the file is only a first guess: the flips of the PC screen, whose times are in the log, give the film's real speed.

Delay: light_delay.py, one value per flip of the screen. A value under NEAR_MS is no delay of the goggles: it is the light of
the PC screen in the lens, so the goggles showed nothing of ours then. Such values are counted and left out; many of them
mean that the stream had ended or stood still (seen in the first of the runs of 05.12.2026).
Motion: at each place of the eyepiece a bar passes once a second. The part of the light that repeats with every bar, and the
bars that do not come, say whether the picture moves. Trail: the light just behind a bar against the light just before it,
as a share of the bar; the same number for the PC screen is taken off. A blurred eyepiece hides thin trails, so the
pictures are there to be looked at.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import light_delay as ld  # noqa: E402

NEAR_MS = 20.0
GRID_W = 96
FOUND = 0.85                       # correlation from which a run counts as found; the real films gave 0.99
PLACES = 150                       # of a region are enough for the motion part
MOVES, STANDS = 0.6, 0.3           # share of the light that repeats with the bars


# ---------------------------------------------------------------- the film

def tool(name):
    own = os.environ.get('SHRAMKO_FFMPEG')
    if own:
        path = os.path.join(os.path.dirname(own), name + os.path.splitext(own)[1])
        if os.path.isfile(path):
            return path
    return shutil.which(name) or name


def probe(film):
    """(width, height, the speeds the file names)"""
    out = subprocess.run([tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=width,height,r_frame_rate,avg_frame_rate:format_tags', '-of', 'json', film],
                         capture_output=True, text=True, encoding='utf-8', check=True).stdout
    doc = json.loads(out)
    s, tags = doc['streams'][0], doc.get('format', {}).get('tags', {})
    speeds = []
    for word in (tags.get('com.android.capture.fps'), s.get('r_frame_rate'), s.get('avg_frame_rate')):
        num, _, den = str(word or '0').partition('/')
        if float(den or 1) and float(num) / float(den or 1) > 0:
            speeds.append(float(num) / float(den or 1))
    return int(s['width']), int(s['height']), speeds


def decode(film, w, h):
    """All pictures of the film as a small grey grid, none doubled or left out, rows as the camera reads them."""
    gh = max(4, round(GRID_W * h / w))
    raw = subprocess.run([tool('ffmpeg'), '-v', 'error', '-noautorotate', '-i', film, '-fps_mode', 'passthrough', '-vf',
                          'scale=%d:%d:flags=area,format=gray16le' % (GRID_W, gh), '-f', 'rawvideo', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype='<u2').reshape(-1, gh, GRID_W)


def candidates(speeds):
    """Speeds to try: a phone writes 30 for a film of 240, or the true one."""
    out = []
    for f in [s for s in speeds if s > 100] + [240.0, 120.0]:
        if all(abs(f - g) / g > 0.005 for g in out):
            out.append(f)
    return out


def flip_doc(run):
    """The flips of one run as light_delay takes them."""
    n = run['phase'].index('m')
    return dict(t_ns=run['t_ns'][:n], level=run['level'][:n], phase=run['phase'][:n])


def coarse(frames):
    """The film as 8 x 6 large blocks."""
    n, gh, gw = frames.shape
    ys, xs = np.linspace(0, gh, 7).astype(int), np.linspace(0, gw, 9).astype(int)
    return np.stack([frames[:, a:b, c:d].reshape(n, -1).mean(1) for a, b in zip(ys, ys[1:]) for c, d in zip(xs, xs[1:])], 1)


def locate(big, fps, doc):
    """(best correlation, film picture of the first flip) of one run anywhere in the film, on every 4th picture."""
    step = max(1, round(fps / 60))
    tpl, _lo, _t = ld.template(doc, fps / step)
    x = big[::step]
    if len(x) <= len(tpl):
        return 0.0, 0.0
    rho, lag = ld.ncc_peaks(x, tpl)
    k = int(np.argmax(rho))
    # the PC screen, not the eyepiece: the earliest of the blocks that follow the flips well at this place of the film
    near = (rho >= max(FOUND, 0.75 * rho[k])) & (np.abs(lag - lag[k]) <= fps / step)
    return float(rho[k]), float((lag[near].min() if near.any() else lag[k]) * step)


def find_runs(frames, runs, speeds):
    """(film speed, {run name: film picture of its first flip}). The speed is fitted to the runs' own times."""
    big = coarse(frames)
    best = (0.0, None, {})
    for fps in candidates(speeds):
        hits = {}
        for r in runs:
            rho, at = locate(big, fps, flip_doc(r))
            if rho >= FOUND:
                hits[r['name']] = (rho, at)
        score = sum(h[0] for h in hits.values())
        if score > best[0]:
            best = (score, fps, hits)
    _score, fps, hits = best
    if not hits:
        raise ld.Refuse('no_pattern', 'no run of the log was found in the film',
                        'is it the film of this log, with the PC screen in it and as the phone recorded it?')
    first = {r['name']: r['t_ns'][r['phase'].index('c')] / 1e9 for r in runs if r.get('phase')}
    names = sorted(hits, key=lambda n: first[n])
    if len(names) > 1:
        t, at = np.array([first[n] for n in names]), np.array([hits[n][1] for n in names])
        slope, zero = np.polyfit(t - t[0], at, 1)
        if abs(slope / fps - 1) > 0.02 or np.abs(at - zero - slope * (t - t[0])).max() > 0.05 * fps:
            raise ld.Refuse('speed', 'the runs are not at the times of the log: the film changes its speed or is cut',
                            'use the file from the phone itself, not an edited or shared copy')
        fps = float(slope)
    return fps, {n: hits[n][1] for n in names}


# ---------------------------------------------------------------- motion and trail

def fold(x, a, period, turns):
    """(turns, points): the series cut into turns of the bars, from film picture `a`."""
    points = int(round(period))
    at = a + (np.arange(turns)[:, None] + np.arange(points)[None, :] / points) * period
    return np.interp(at.ravel(), np.arange(len(x)), x).reshape(turns, points)


def trail(cycle):
    """Light behind the bar minus light before it, as a share of the bar, from one mean turn; None without a clear bar."""
    n = len(cycle)
    lo, hi = np.percentile(cycle, 10), np.percentile(cycle, 97)
    if hi - lo <= 0:
        return None
    c = np.roll(cycle, n // 2 - int(np.argmax(np.convolve(np.r_[cycle, cycle], np.ones(n // 6), 'same')[n // 2:n // 2 + n]))
                - n // 2)                                # the bar in the middle
    up = c > (lo + hi) / 2
    if not up[n // 2]:
        return None
    left = n // 2 - int(np.argmin(up[n // 2::-1]))
    right = n // 2 + int(np.argmin(up[n // 2:]))
    if right - left > 0.45 * n:
        return None
    before = np.take(c, np.arange(left - int(0.30 * n), left - int(0.12 * n)), mode='wrap').mean()
    behind = np.take(c, np.arange(right + int(0.12 * n), right + int(0.30 * n)), mode='wrap').mean()
    peak = c[left:right].max()
    return None if peak - before <= 0 else float((behind - before) / (peak - before))


def motion(frames, mask, a, period, turns, step=None):
    """The motion part at the places of `mask`: how much of the light repeats, turns without a bar, trail, size."""
    idx = np.nonzero(mask.ravel())[0]
    idx = idx[np.linspace(0, len(idx) - 1, min(len(idx), PLACES)).astype(int)]
    X = ld.box(frames.reshape(len(frames), -1)[:, idx], 5)
    share, size, trails = [], [], []
    score = np.zeros(turns)
    weight = 0.0
    for b in range(X.shape[1]):
        y = fold(X[:, b].astype(np.float64), a, period, turns)
        mean = y.mean(0)
        total = ((y - y.mean()) ** 2).mean()
        if total <= 0:
            continue
        # unbiased: the mean of `turns` noisy turns holds 1/turns of the noise
        noise = ((y - mean) ** 2).mean() * turns / max(1, turns - 1)
        share.append(max(0.0, 1.0 - noise / total))
        size.append(float(np.percentile(mean, 97) - np.percentile(mean, 10)))
        m = mean - mean.mean()
        power = float((m ** 2).sum())
        if share[-1] > 0.5:
            score += ((y - y.mean(1, keepdims=True)) @ m)
            weight += power
            v = trail(mean)
            if v is not None:
                trails.append(v)
    missing = int((score / weight < 0.5).sum()) if weight else turns
    return dict(repeats=float(np.median(share)) if share else 0.0, turns=turns, turns_without_bar=missing,
                size=float(np.median(size)) if size else 0.0, size_of_flip=None if not step else float(np.median(size) / step),
                trail=float(np.median(trails)) if len(trails) >= 3 else None, trail_places=len(trails))


def moves_word(m):
    if m['repeats'] >= MOVES and m['turns_without_bar'] == 0:
        return 'yes'
    if m['repeats'] >= MOVES:
        return 'stands still at times'
    return 'no' if m['repeats'] < STANDS else 'not clear'


# ---------------------------------------------------------------- the whole film

def read_run(frames, fps, at, run, doc, masks):
    """One run. `at`: film picture of its first flip; `masks`: eyepiece and screen of an earlier run, for a run in which the
    goggles show nothing."""
    first = run['t_ns'][run['phase'].index('c')]
    a = max(0, int(at - (first - run['t_ns'][0]) / 1e9 * fps - 0.5 * fps))
    b = int(at + (run['t_ns'][-1] - first) / 1e9 * fps + 1.0 * fps)
    part = frames[a:b]
    row = dict(name=run['name'], label=run['label'], start_s=round(a / fps, 1), said=run.get('said', []))
    opts = dict(readout_ms=900.0 / fps, max_delay_ms=800.0)
    m, delay = None, 0.0
    try:
        m = ld.measure(part, fps, flip_doc(run), **opts)
        d = m['delay_ms']
        good = d[d >= NEAR_MS]
        row.update(flips=m['flips'], used=len(good), near_zero=int((d < NEAR_MS).sum()), shutter_ms=round(m['shutter_ms'], 2),
                   snr=round(m['snr'], 1))
        if row['near_zero'] > len(d) // 4 or len(good) < 5:
            raise ld.Refuse('screen_light', '%d of %d flips came with no delay: the light of the PC screen in the lens, the '
                            'goggles showed nothing of ours then' % (row['near_zero'], len(d)), 'look at the log of the program')
        rng = np.random.default_rng(0)
        half = np.percentile(np.median(rng.choice(good, (1000, len(good))), 1), [2.5, 97.5])
        delay = float(np.median(good))
        row['delay_ms'] = dict(ld.stats(good), ci95=[round(float(v), 1) for v in half], each=[round(float(v), 1) for v in d])
        masks = (m['eyepiece'], m['monitor'])
    except ld.Refuse as e:
        row.update(refused=e.code, note='%s (%s)' % (e.reason, e.hint))
    if masks is None:
        row['moves'] = 'no' if row.get('refused') == 'screen_light' else 'not clear'
        return row, masks, a
    zero = run['phase'].index('c')
    start = m['frame_of'](run['motion_t0_ns']) if m else (run['motion_t0_ns'] - run['t_ns'][zero]) / 1e9 * fps + at - a
    end = start + (run['t_ns'][run['phase'].index('m') + 1] - run['motion_t0_ns']) / 1e9 * fps
    period = fps / doc['bar_hz']
    skip = 0.5 * fps + (delay or 100.0) / 1000.0 * fps
    turns = int((min(end, len(part)) - start - skip) // period)
    if turns < 3:
        row.update(moves='not clear', note=(row.get('note', '') + ' the motion part is not in the film').strip())
        return row, masks, a
    eye = motion(part, masks[0], start + skip, period, turns, m and m['step'])
    screen = motion(part, masks[1], start + skip, period, turns)
    row.update(eyepiece=eye, screen=screen, moves=moves_word(eye))
    if 'refused' in row:            # what repeats there may be the light of the PC screen
        row['moves'] = 'no' if row['refused'] == 'screen_light' or eye['repeats'] < STANDS else 'not clear'
    if eye['trail'] is not None and screen['trail'] is not None and row['moves'].startswith(('yes', 'stands')):
        row['trail'] = round(eye['trail'] - screen['trail'], 3)
    row['look_at'] = [int(a + start + skip + period * k / 4) for k in range(4, 12)]
    return row, masks, a


def read_film(frames, speeds, doc):
    """The report of a decoded film. Raises light_delay.Refuse when no run is found."""
    runs = [r for r in doc['runs'] if r.get('phase') and 'm' in r['phase']]
    if not runs:
        raise ld.Refuse('no_runs', 'the log has no finished run', 'see the notes in film-log.json')
    fps, at = find_runs(frames, runs, speeds)
    rep = dict(film_fps=round(fps, 3), pictures=len(frames), runs=[], what='goggles later than the PC screen; the delay of '
               'the PC screen itself is not in it, so only the difference between runs is free of it')
    masks, seen = None, {}
    for r in runs:
        if r['name'] not in at:
            rep['runs'].append(dict(name=r['name'], label=r['label'], moves='not clear', refused='not_in_film',
                                    note='this run was not found in the film'))
            continue
        row, masks, _a = read_run(frames, fps, at[r['name']], r, doc, masks)
        if not r.get('ok', True):          # film_show.py: not the run of its label, or it ended too early
            row.update(refused=row.get('refused', 'marked'), note='; '.join(filter(None, (r.get('note'), row.get('note')))))
        rep['runs'].append(row)
        if masks is not None:
            seen[r['name']] = masks
    for r in doc['runs']:
        if r not in runs:
            rep['runs'].append(dict(name=r['name'], label=r['label'], moves='no', refused='not_run', note=r.get('note', '')))
    base = next((r for r in rep['runs'] if 'delay_ms' in r), None)
    for r in rep['runs']:
        if base is not None and 'delay_ms' in r:
            r['later_than_first_ms'] = round(r['delay_ms']['p50'] - base['delay_ms']['p50'], 1)
            half = [(x['delay_ms']['ci95'][1] - x['delay_ms']['ci95'][0]) / 2 for x in (r, base)]
            r['later_plus_minus_ms'] = 0.0 if r is base else round(float(np.hypot(*half)), 1)
    rep['ok'] = all('refused' not in r for r in rep['runs'])
    return rep, seen


def table(rep):
    lines = ['film: %d pictures at %.2f a second' % (rep['pictures'], rep['film_fps']),
             '%-10s %-22s %8s %8s %14s %-22s %s' % ('run', 'delay p50 (95 % sure)', 'p95', 'flips', 'than run 1', 'moves', 'trail')]
    for r in rep['runs']:
        d = r.get('delay_ms')
        lines.append('%-10s %-22s %8s %8s %14s %-22s %s' % (
            r['name'], '%.0f ms (%.0f to %.0f)' % (d['p50'], *d['ci95']) if d else '-', '%.0f' % d['p95'] if d else '-',
            '%d/%d' % (r['used'], r['flips']) if 'flips' in r else '-',
            '%+.0f +- %.0f ms' % (r['later_than_first_ms'], r['later_plus_minus_ms']) if d else '-', r['moves'],
            '%.1f %% of a bar' % (100 * r['trail']) if 'trail' in r else '-'))
        if r.get('note'):
            lines.append('           ' + r['note'])
        lines += ['           the program said in this run: ' + x[:200] for x in r.get('said', ())]
    lines.append(rep['what'])
    return '\n'.join(lines)


def pictures(film, rep, seen, out_dir, w, h):
    """eyepiece-<run>.png: 8 moments of the motion part, the eyepiece at full size. Returns the files."""
    from PIL import Image
    made = []
    for r in rep['runs']:
        if not r.get('look_at') or r['name'] not in seen:
            continue
        ys, xs = np.nonzero(ld.dilate(seen[r['name']][0], 1))
        s = w / GRID_W
        x0, y0 = int(xs.min() * s), int(ys.min() * s)
        cw, ch = min(w, int((xs.max() + 1) * s)) - x0, min(h, int((ys.max() + 1) * s)) - y0
        want = '+'.join('eq(n,%d)' % n for n in r['look_at'])
        raw = subprocess.run([tool('ffmpeg'), '-v', 'error', '-noautorotate', '-i', film, '-fps_mode', 'passthrough', '-vf',
                              "select='%s',crop=%d:%d:%d:%d,format=rgb24" % (want, cw, ch, x0, y0), '-f', 'rawvideo', '-'],
                             capture_output=True, check=True).stdout
        shots = np.frombuffer(raw, np.uint8).reshape(-1, ch, cw, 3)
        sheet = Image.new('RGB', (4 * cw, 2 * ch))
        for k, shot in enumerate(shots[:8]):
            sheet.paste(Image.fromarray(shot), (k % 4 * cw, k // 4 * ch))
        path = os.path.join(out_dir, 'eyepiece-%s.png' % r['name'])
        sheet.save(path)
        made.append(path)
    return made


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--film', required=True)
    ap.add_argument('--log', required=True, help='film-log.json of film_show.py')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    try:
        with open(a.log, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        print('film_read: %s: %s' % (a.log, e))
        return 2
    if doc.get('format') != 'latcam-film/1':
        ap.error('not a log of film_show.py: %s' % a.log)
    os.makedirs(a.out, exist_ok=True)
    w, h, speeds = probe(a.film)
    try:
        rep, seen = read_film(decode(a.film, w, h), speeds, doc)
    except ld.Refuse as e:
        print('REFUSED: %s. %s' % (e.reason, e.hint))
        return 2
    try:
        rep['pictures_of_eyepiece'] = pictures(a.film, rep, seen, a.out, w, h)
    except Exception as e:  # noqa: BLE001 - the pictures help, the numbers must not be lost with them
        rep['pictures_error'] = str(e)
    with open(os.path.join(a.out, 'film-report.json'), 'w', encoding='utf-8') as f:
        json.dump(rep, f, indent=1)
    print(table(rep))
    return 0 if rep['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
