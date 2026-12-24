"""Analysis of a latprobe run dir (never runs while measuring).

Run dir files (the sender's --latprobe-dir has sends, pongs, frames, meta only: A is then n=0): presents.csv (k, t_before_flush, t_present), sends.csv (i, pts, t_read, bytes, key),
decoded.csv (i, k, white, black; counter read back from the sent stream, -1 = unreadable),
frames.csv (EP_FRAME rows), pongs.csv (t_pc, t_dev, t_pc_recv), meta.json (args). Times are QPC
microseconds on the PC; goggles times are mapped with the clock fit.

Segments: A = marker shown on the PC monitor -> access unit sent (capture, scale, encode, pipe, framing),
B = send -> goggles receive, C = goggles receive -> display push, TOTAL = A + B + C.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import csv
import json
from pathlib import Path

import _lp_paths  # noqa: F401
from clockfit import fit_clock
from marker import BITS

SKIP_FACTOR = 2.5     # a captured picture further apart than this many frame periods = a skipped capture


def pct(v, p):
    if not v:
        return float('nan')
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))]


def dist(name, v, unit='ms'):
    if not v:
        return '%-34s n=0' % name
    return ('%-34s n=%-6d p50 %7.2f  p95 %7.2f  p99 %7.2f  min %7.2f  max %8.2f %s'
            % (name, len(v), pct(v, 50), pct(v, 95), pct(v, 99), min(v), max(v), unit))


def _stats(v):
    return {'n': len(v), 'p50': pct(v, 50), 'p95': pct(v, 95), 'p99': pct(v, 99)}


def load(out, name, optional=False, left_out=None):
    """The rows of a table; an empty file has none.

    optional: a missing file is an empty table (the sender's run dir has no presents/decoded).
    left_out: a dict that gets {name: 1} when the last line was incomplete (the program ended while it wrote)
    and is not in the rows. A broken line anywhere else is a ValueError with the file and the line."""
    if optional and not (Path(out) / name).exists():
        return []
    with open(Path(out) / name, newline='') as fh:
        lines = fh.readlines()
    # Every whole line has its line end. Without it even a line with all its columns can have lost digits.
    cut = bool(lines) and not lines[-1].endswith(('\n', '\r'))
    if cut:
        lines.pop()
    r = csv.reader(lines)
    header = next(r, [])
    rows = []
    for row in r:
        if len(row) < len(header) and r.line_num == len(lines) and not cut:
            cut = True
            break
        try:
            if len(row) < len(header):
                raise ValueError('%d of %d columns' % (len(row), len(header)))
            rows.append([int(float(x)) for x in row])
        except (ValueError, OverflowError) as e:
            raise ValueError('%s, line %d is broken: %s' % (name, r.line_num, e)) from None
    if cut and left_out is not None:
        left_out[name] = 1
    return rows


def analyze_data(presents, sends, decoded, frames, pongs, fps=100):
    """Return a dict of results. decoded rows are (i, k, white, black) with i = index into sends."""
    res = {'sent': len(sends), 'decoded': len(decoded), 'frames': len(frames), 'pongs': len(pongs),
           'presents': len(presents)}
    bykmod = {}
    for k, _tb, tp in presents:
        bykmod.setdefault(k % (1 << BITS), []).append((k, tp))

    def present_of(k, t_send):
        cands = [tp for _kk, tp in bykmod.get(k, []) if tp <= t_send + 2000]
        return max(cands) if cands else None

    A, unread = [], 0
    last_tp = None
    rep = skip = 0
    gap_ms = SKIP_FACTOR * 1000.0 / fps
    tp_of_send = {}
    for i, k, _w, _b in decoded:
        if i >= len(sends):
            break
        t_send = sends[i][1]
        tp = present_of(k, t_send) if k >= 0 else None
        if tp is None:
            unread += 1
            last_tp = None
            continue
        A.append((t_send - tp) / 1000)
        tp_of_send[sends[i][1]] = tp
        if last_tp is not None:
            if tp == last_tp:
                rep += 1
            elif (tp - last_tp) / 1000 > gap_ms:
                skip += 1
        last_tp = tp
    res['unread'] = unread
    res['A'] = _stats(A)
    res['repeats'] = rep
    res['skips'] = skip
    res['_A'] = A
    if len(sends) > 1:
        span = (sends[-1][1] - sends[0][1]) / 1e6
        res['send_fps'] = (len(sends) - 1) / span if span > 0 else 0.0
        res['_send_int'] = [(sends[j][1] - sends[j - 1][1]) / 1000 for j in range(1, len(sends))]
    else:
        res['send_fps'] = 0.0
        res['_send_int'] = []
    res['_present_int'] = [(presents[j][2] - presents[j - 1][2]) / 1000 for j in range(1, len(presents))]

    fit = fit_clock([(p[0], p[1], p[2]) for p in pongs])
    res['fit'] = fit
    sent_pts = {s[1] for s in sends}
    B, C, D, T, Tot, shown_int, qd = [], [], [], [], [], [], []
    seen = set()
    prev_shown = None
    for pts, tr, tsh, dus, _cus, q, _drop, _tarr in frames:
        if pts not in sent_pts or pts in seen:
            continue
        seen.add(pts)
        C.append((tsh - tr) / 1000)
        D.append(dus / 1000)
        qd.append(q)
        if prev_shown is not None:
            shown_int.append((tsh - prev_shown) / 1000)
        prev_shown = tsh
        if fit is not None:
            off = fit.offset(pts)
            B.append((tr - off - pts) / 1000)
            T.append((tsh - off - pts) / 1000)
            if pts in tp_of_send:
                Tot.append((tsh - off - tp_of_send[pts]) / 1000)
    res['reported'] = len(seen)
    for name, v in (('B', B), ('C', C), ('D', D), ('T', T), ('TOTAL', Tot)):
        res[name] = _stats(v)
        res['_' + name] = v
    res['_shown_int'] = shown_int
    res['_qd'] = qd
    return res


def summary_line(res):
    a = res['A']
    return ('A p50/p95/p99 %.1f/%.1f/%.1f ms, send fps %.1f, repeats %d, skips %d'
            % (a['p50'], a['p95'], a['p99'], res['send_fps'], res['repeats'], res['skips']))


def summary_text(name, res):
    L = ['run %s' % name,
         'sent AUs %d, decoded on PC %d, FRAME reports %d, pongs %d, marker presents %d'
         % (res['sent'], res['decoded'], res['frames'], res['pongs'], res['presents']),
         dist('marker present interval', res['_present_int']),
         'marker unreadable/unmatched frames: %d' % res['unread'],
         dist('A present->send (PC)', res['_A']),
         'repeated captures %d, skipped captures %d' % (res['repeats'], res['skips']),
         dist('send interval', res['_send_int'])]
    fit = res['fit']
    if fit is not None:
        L.append('clock fit from %d of %d pongs: drift %.1f ppm, residual max %.3f ms, best RTT/2 %.3f ms'
                 % (fit.n_used, fit.n_all, fit.drift_ppm, fit.resid_max_us / 1000, fit.rtt_min_us / 2000))
    L.append('frames sent %d, reported shown %d, never reported %d'
             % (res['sent'], res['reported'], res['sent'] - res['reported']))
    L.append(dist('B send->goggles recv', res['_B']))
    L.append(dist('C goggles recv->display push', res['_C']))
    L.append(dist('  of it decoder submit->out', res['_D']))
    L.append(dist('send->display push', res['_T']))
    L.append(dist('TOTAL present->display push', res['_TOTAL']))
    L.append(dist('display push interval', res['_shown_int']))
    if res['_qd']:
        L.append('decode queue depth at dequeue: p50 %d p99 %d max %d'
                 % (pct(res['_qd'], 50), pct(res['_qd'], 99), max(res['_qd'])))
    L.append(summary_line(res))
    return '\n'.join(L)


def analyze_run(out, fps=None):
    """Load a run dir, write summary.txt, return (results dict, text)."""
    out = Path(out)
    if fps is None:
        try:
            fps = json.loads((out / 'meta.json').read_text(encoding='utf-8'))['args']['fps']
        except (OSError, KeyError, ValueError, TypeError):
            fps = 100
    left_out = {}
    res = analyze_data(load(out, 'presents.csv', True, left_out), load(out, 'sends.csv', left_out=left_out),
                       load(out, 'decoded.csv', True, left_out), load(out, 'frames.csv', left_out=left_out),
                       load(out, 'pongs.csv', left_out=left_out), fps=fps)
    text = summary_text(out.name, res)
    for name, n in left_out.items():
        text += '\nincomplete last line left out: %d from %s' % (n, name)
    (out / 'summary.txt').write_text(text, encoding='utf-8')
    return res, text
