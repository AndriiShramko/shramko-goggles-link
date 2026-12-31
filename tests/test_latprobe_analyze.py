"""latprobe analysis on a committed small run dir (first 200 AUs of the recon fake run 20261201-133813,
fake receiver clock offset +123 456 789 us, fixed 3 ms receive->push, 2.5 ms decode).

Expected numbers come from the prototype's own analysis of the same files (U:/Temp/goggles-video/
recon-1201/L4b/latprobe.py): A p50 359.62, p95 459.96, p99 497.71 ms.
"""
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'latprobe'))

from analyze import analyze_run, summary_line  # noqa: E402
from marker import cell_centres, counter_bits, read_counter  # noqa: E402

FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'latprobe', 'run-small')


def run(tmp_path):
    d = tmp_path / 'run'
    shutil.copytree(FIXTURE, d)
    return analyze_run(d)


def test_segment_a_percentiles(tmp_path):
    res, text = run(tmp_path)
    a = res['A']
    assert a['n'] == 199
    assert abs(a['p50'] - 359.62) <= 0.1
    assert abs(a['p95'] - 459.96) <= 0.1
    assert abs(a['p99'] - 497.71) <= 0.1
    assert (tmp_path / 'run' / 'summary.txt').read_text(encoding='utf-8') == text


def test_goggles_segments_use_the_clock_fit(tmp_path):
    res, _ = run(tmp_path)
    assert abs(res['C']['p50'] - 3.0) <= 0.1 and abs(res['C']['p95'] - 3.0) <= 0.1
    assert abs(res['B']['p50'] - 0.40) <= 0.1 and abs(res['B']['p95'] - 0.80) <= 0.1
    assert abs(res['TOTAL']['p50'] - 363.14) <= 0.1
    assert res['fit'].n_used == 5


def test_summary_line_and_repeats(tmp_path):
    res, _ = run(tmp_path)
    line = summary_line(res)
    assert line.startswith('A p50/p95/p99 359.6/460.0/497.7 ms, send fps ')
    assert 'repeats 91,' in line     # 91 repeated captures in the prototype's histogram
    assert res['skips'] > 0


def test_marker_counter_roundtrip():
    for k in (1, 5, 4095, 4096, 4097):
        lum = [255, 0] + [255 if b else 0 for b in counter_bits(k)]
        assert read_counter(lum)[0] == k % 4096
    assert read_counter([100, 90] + [0] * 12)[0] == -1       # references too close: unreadable


def cut_run(tmp_path, name, change):
    """A copy of the sample run with the bytes of one file changed."""
    d = tmp_path / 'run'
    shutil.copytree(FIXTURE, d)
    (d / name).write_bytes(change((d / name).read_bytes()))
    return d


@pytest.mark.parametrize('name, key', [('frames.csv', 'frames'), ('pongs.csv', 'pongs')])
@pytest.mark.parametrize('how', ['half', 'digit', 'column'])
def test_incomplete_last_line_is_left_out_and_named(tmp_path, name, key, how):
    def change(data):
        body = data.rstrip(b'\r\n')
        start = body.rindex(b'\n') + 1
        if how == 'half':
            return body[:start + (len(body) - start) // 2]
        if how == 'digit':       # all the columns, but the last number is cut: only the line end tells
            return body[:-1] + b'0'
        return body[:body.rindex(b',')] + b'\n'       # a line end, but a column is missing

    whole, whole_text = run(tmp_path / 'whole')
    res, text = analyze_run(cut_run(tmp_path, name, change))
    assert res[key] == whole[key] - 1
    assert res['A'] == whole['A']
    assert res['C']['n'] == whole['C']['n'] - (key == 'frames')
    assert text.splitlines()[-1] == 'incomplete last line left out: 1 from %s' % name
    assert (tmp_path / 'run' / 'summary.txt').read_text(encoding='utf-8') == text
    assert 'left out' not in whole_text


def test_empty_file_is_a_table_with_no_rows(tmp_path):
    res, text = analyze_run(cut_run(tmp_path, 'presents.csv', lambda data: b''))
    assert res['presents'] == 0 and res['A']['n'] == 0
    assert res['sent'] == 200 and res['C']['n'] == 200
    assert 'left out' not in text


@pytest.mark.parametrize('broken', [b'211129873039,2112', b'211129873039,x,1,1,1,1,1,1'])
def test_broken_line_in_the_middle_stops_with_file_and_line(tmp_path, broken):
    def change(data):
        lines = data.splitlines(keepends=True)
        lines[4] = broken + b'\n'
        return b''.join(lines)

    with pytest.raises(ValueError, match=r'frames\.csv, line 5 '):
        analyze_run(cut_run(tmp_path, 'frames.csv', change))


def test_cell_centres():
    centres = cell_centres(1.0)
    assert centres == [20, 60, 100, 140, 180, 220, 260, 300, 340, 380, 420, 460, 500, 540]
    assert len(centres) == 14
    assert all(a < b for a, b in zip(centres, centres[1:]))

    half = cell_centres(0.5)
    assert half == [10, 30, 50, 70, 90, 110, 130, 150, 170, 190, 210, 230, 250, 270]
    assert len(half) == 14
    assert all(a < b for a, b in zip(half, half[1:]))
