"""windows-native/synth_check.py: the check of a --synthetic run of sgl-capture-win.

No GPU and no helper build: traces and SGLF streams are made here. Two tests need more and skip without it:
one encodes marked pictures with FFmpeg's libx264 and runs the whole check on them, and one runs the built
helper (windows-native/sgl-capture-win.exe or $SHRAMKO_NATIVE_HELPER) on a hardware encoder.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'windows-native'))
import synth_check as sc  # noqa: E402

START = b'\0\0\0\1'


def au(n, key=False):
    """A stand-in access unit: AUD, then one slice NAL whose bytes depend on n."""
    return sc.AUD + START + (b'\x65' if key else b'\x41') + bytes([n % 251]) * (40 + n)


def run_files(tmp_path, n=6, missed=(), failed=(), no_output=(), fps=60):
    """A clean trace and stream of n slots; returns (stream path, trace path, trace rows, records)."""
    rows, records, t = [], [], 1_000_000
    period = 1_000_000 // fps
    for slot in range(n):
        due = t + slot * period
        if slot in missed:
            rows.append({'slot': slot, 'scheduled_us': due, 'missed': True})
        elif slot in failed:
            rows.append({'slot': slot, 'scheduled_us': due, 'failed': True})
        elif slot in no_output:
            rows.append({'slot': slot, 'scheduled_us': due, 'encode_call_us': due + 40, 'no_output': True})
        else:
            unit = au(slot, key=not records)
            rows.append({'slot': slot, 'scheduled_us': due, 'submit_us': due + 50, 'ready_us': due + 3050,
                         'bytes': len(unit), 'idr': not records, 'nonref': False})
            records.append((sc.FLAG_KEY if not records else 0, due + 50, unit))
    return write_run(tmp_path, rows, records, fps)


def write_run(tmp_path, rows, records, fps=60, summary=None):
    header = {'sgl_synthetic_trace': 1, 'helper': 'sgl-capture-win', 'workload': 'moving', 'width': 1920,
              'height': 1080, 'fps': fps, 'bitrate': 40000000, 'keyint': 0, 'ref_every': 1, 'vbv_frames': 2,
              'encoder': 'test', 'adapter': 'none', 'clock': 'test', 'submit': 'test', 'ready': 'test'}
    done = [r for r in rows if 'ready_us' in r]
    counts = {'scheduled': len(rows), 'encoded': len(done),
              'missed': sum(1 for r in rows if r.get('missed')), 'failed': sum(1 for r in rows if r.get('failed')),
              'no_output': sum(1 for r in rows if r.get('no_output'))}
    counts['submitted'] = counts['encoded'] + counts['no_output']
    counts['stream_bytes'] = sum(len(unit) for _f, _t, unit in records)
    counts['stream_sha256'] = hashlib.sha256(b''.join(unit for _f, _t, unit in records)).hexdigest()
    counts.update(summary or {})
    trace = tmp_path / 'run.jsonl'
    trace.write_text('\n'.join(json.dumps(r) for r in [header] + rows + [{'summary': counts}]) + '\n', encoding='utf-8')
    stream = tmp_path / 'run.sglf'
    stream.write_bytes(b''.join(sc.RECORD.pack(b'SGLF', len(unit), flags, t) + unit for flags, t, unit in records))
    return stream, trace, rows, records


def reconciled(stream, trace):
    _header, slots, summary = sc.read_trace(trace)
    return sc.reconcile(slots, summary, sc.read_records(stream))


def pixels(slots):
    return bytes(235 if bit else 16 for slot in slots for bit in sc.marker_bits(slot))


# ---- the marker

@pytest.mark.parametrize('slot', [0, 1, 150, 1379, 2 ** 31, 2 ** 32 - 1])
def test_marker_round_trip(slot):
    bits = sc.marker_bits(slot)
    assert len(bits) == 40 and bits[:4] == [1, 0, 1, 0] and bits[-4:] == [0, 1, 0, 1]
    assert sc.slots_from_pixels(pixels([slot])) == [slot]


def test_marker_levels_are_read_at_the_middle():
    """A decoder may move the two levels; 126 is the line, as in macos-native/bench-vt.py."""
    row = bytes(140 if bit else 110 for bit in sc.marker_bits(77))
    assert sc.slots_from_pixels(row) == [77]


@pytest.mark.parametrize('bad', [bytes(40), bytes([235]) * 40, pixels([5])[:39], pixels([5]) + b'\x10'])
def test_unreadable_marker_is_an_error(bad):
    with pytest.raises(sc.CheckError):
        sc.slots_from_pixels(bad)


# ---- the decoded sequence against the submitted slots

def test_the_same_sequence_passes():
    sc.compare_slots([150, 151, 152], [150, 151, 152])
    sc.compare_slots([0, 2, 5], [0, 2, 5])                   # slots 1, 3 and 4 were missed: not submitted


@pytest.mark.parametrize('decoded, what', [
    ([150, 150, 152], 'duplicate'),                          # the counts agree, the pictures do not
    ([150, 999, 152], 'replaced'),
    ([150, 152, 151], 'reordered'),
    ([150, 151], 'one short'),
    ([150, 151, 152, 153], 'one more'),
])
def test_a_wrong_sequence_fails(decoded, what):
    with pytest.raises(sc.CheckError):
        sc.compare_slots(decoded, [150, 151, 152])


# ---- the trace against the records

def test_clean_run_reconciles(tmp_path):
    stream, trace, rows, _records = run_files(tmp_path)
    assert [r['slot'] for r in reconciled(stream, trace)] == [r['slot'] for r in rows]


def test_missed_failed_and_swallowed_slots_are_counted_and_have_no_record(tmp_path):
    stream, trace, _rows, records = run_files(tmp_path, n=8, missed=(2,), failed=(4,), no_output=(7,))
    assert [r['slot'] for r in reconciled(stream, trace)] == [0, 1, 3, 5, 6] and len(records) == 5
    _header, _slots, summary = sc.read_trace(trace)
    assert (summary['scheduled'], summary['submitted'], summary['encoded']) == (8, 6, 5)


def test_truncated_last_record_is_caught(tmp_path):
    """FFmpeg decodes a stream whose last access unit lost its tail and exits 0: the record framing must say it."""
    stream, trace, _rows, _records = run_files(tmp_path)
    stream.write_bytes(stream.read_bytes()[:-7])
    with pytest.raises(sc.CheckError, match='ends inside the access unit'):
        reconciled(stream, trace)
    stream.write_bytes(stream.read_bytes()[:5])
    with pytest.raises(sc.CheckError, match='ends inside the record header'):
        sc.read_records(stream)


def change(tmp_path, records=None, rows=None, summary=None):
    stream, trace, base_rows, base_records = run_files(tmp_path)
    return write_run(tmp_path, rows(base_rows) if rows else base_rows,
                     records(base_records) if records else base_records, summary=summary)[:2]


@pytest.mark.parametrize('what, kw, text', [
    ('a record is missing', dict(records=lambda r: r[:-1], summary={'stream_bytes': 0}), '5 records'),
    ('a record too many', dict(records=lambda r: r + [r[-1]], summary={'stream_bytes': 0}), '7 records'),
    ('two records swapped', dict(records=lambda r: [r[0], r[2], r[1]] + r[3:]), 'bytes in the stream'),
    ('a keyframe flag differs', dict(records=lambda r: [r[0], (sc.FLAG_KEY, r[1][1], r[1][2])] + r[2:]), 'flags'),
    ('a non-reference flag differs', dict(records=lambda r: [r[0], (sc.FLAG_NONREF, r[1][1], r[1][2])] + r[2:]), 'flags'),
    ('a record time differs', dict(records=lambda r: [r[0], (0, r[1][1] + 1, r[1][2])] + r[2:]), 'submit time'),
    ('the stream hash differs', dict(summary={'stream_sha256': '0' * 64}), 'SHA-256'),
    ('the summary count differs', dict(summary={'encoded': 5}), 'summary says encoded'),
    ('the total length differs', dict(summary={'stream_bytes': 1}), 'bytes of access units'),
    ('a slot is twice in the trace', dict(rows=lambda r: r[:2] + [dict(r[2], slot=1)] + r[3:]), 'every slot'),
    ('a slot is not in the trace', dict(rows=lambda r: r[:2] + [dict(r[2], slot=9)] + r[3:]), 'every slot'),
    ('ready before submit', dict(rows=lambda r: [dict(r[0], ready_us=r[0]['submit_us'] - 1)] + r[1:]), 'not in order'),
])
def test_a_trace_and_a_stream_that_disagree_fail(tmp_path, what, kw, text):
    stream, trace = change(tmp_path, **kw)
    with pytest.raises(sc.CheckError, match=text):
        reconciled(stream, trace)


def test_a_same_length_change_inside_an_access_unit_is_caught_by_the_hash(tmp_path):
    stream, trace, _rows, _records = run_files(tmp_path)
    data = bytearray(stream.read_bytes())
    data[-3] ^= 0x55
    stream.write_bytes(bytes(data))
    with pytest.raises(sc.CheckError, match='SHA-256'):
        reconciled(stream, trace)


def test_an_access_unit_without_aud_fails(tmp_path):
    _stream, _trace, rows, records = run_files(tmp_path)
    bare = records[1][2][len(sc.AUD):]
    rows[1]['bytes'] = len(bare)
    stream, trace = write_run(tmp_path, rows, [records[0], (0, records[1][1], bare)] + records[2:])[:2]
    with pytest.raises(sc.CheckError, match='AUD'):
        reconciled(stream, trace)


def test_not_a_trace_and_a_run_that_did_not_end(tmp_path):
    stream, trace, _rows, _records = run_files(tmp_path)
    lines = trace.read_text(encoding='utf-8').splitlines()
    trace.write_text('\n'.join(lines[:-1]) + '\n', encoding='utf-8')            # killed before the summary
    with pytest.raises(sc.CheckError, match='no summary'):
        sc.read_trace(trace)
    trace.write_text('\n'.join([lines[0].replace('"sgl_synthetic_trace": 1', '"sgl_synthetic_trace": 2')] + lines[1:]),
                     encoding='utf-8')
    with pytest.raises(sc.CheckError, match='version'):
        sc.read_trace(trace)
    assert sc.main([str(stream), str(trace)]) == 1
    trace.write_text('\n'.join(lines)[:-25], encoding='utf-8')                   # killed while writing a line
    with pytest.raises(sc.CheckError, match='killed'):
        sc.read_trace(trace)


# ---- the whole check on pictures that carry the marker (FFmpeg with libx264)

FFMPEG = shutil.which('ffmpeg')


def _x264():
    if not FFMPEG:
        return False
    r = subprocess.run([FFMPEG, '-hide_banner', '-encoders'], capture_output=True, text=True)
    return 'libx264' in (r.stdout or '')


def _marked_pictures(slots):
    """1920x1080 gray pictures: mid gray with the marker of each slot, as the helper places it."""
    out = bytearray()
    for slot in slots:
        row = b''.join(bytes([235 if bit else 16]) * 32 for bit in sc.marker_bits(slot)) + bytes([128]) * 640
        out += bytes([128]) * (1920 * 16) + row * 32 + bytes([128]) * (1920 * (1080 - 48))
    return bytes(out)


def _encode_all_intra(slots):
    """One access unit per picture, each a keyframe (so their order can be changed), with our AUD in front."""
    r = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '1920x1080',
                        '-r', '60', '-i', 'pipe:0', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '1', '-bf', '0',
                        '-x264-params', 'aud=0:repeat-headers=1:sliced-threads=0:slices=1', '-pix_fmt', 'yuv420p',
                        '-f', 'h264', '-'], input=_marked_pictures(slots), capture_output=True, timeout=120)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-300:]
    units, cur, has_slice = [], b'', False
    for nal in r.stdout.split(b'\0\0\1')[1:]:
        nal = nal.rstrip(b'\0')                 # the zero of a following 4-byte start code
        kind = nal[0] & 31
        if has_slice and kind in (1, 5, 6, 7):
            units.append(sc.AUD + cur)
            cur, has_slice = b'', False
        cur += START + nal
        has_slice = has_slice or kind in (1, 5)
    units.append(sc.AUD + cur)
    assert len(units) == len(slots)
    return units


def _run_from_units(tmp_path, slots, units):
    rows = [{'slot': i, 'scheduled_us': 1000 + i * 16666, 'submit_us': 1050 + i * 16666,
             'ready_us': 4000 + i * 16666, 'bytes': len(u), 'idr': True, 'nonref': False} for i, u in enumerate(units)]
    assert slots == list(range(len(units)))
    return write_run(tmp_path, rows, [(sc.FLAG_KEY, row['submit_us'], u) for row, u in zip(rows, units)])[:2]


@pytest.mark.skipif(not _x264(), reason='needs ffmpeg with libx264')
def test_whole_check_reads_the_markers_of_decoded_pictures(tmp_path, capsys):
    slots = list(range(6))
    units = _encode_all_intra(slots)
    stream, trace = _run_from_units(tmp_path, slots, units)
    result = sc.check(stream, trace, FFMPEG, warmup_slots=2)
    assert result['marker_sequence'] == 'PASS' and result['slots']['decoded'] == 6
    assert result['measured'] == {'from_slot': 2, 'slots': 4, 'encoded': 4, 'submitted': 4, 'missed': 0, 'failed': 0,
                                  'no_output': 0, 'late': 0,
                                  'submit_to_ready_ms': {'n': 4, 'p50': 2.95, 'p95': 2.95, 'p99': 2.95, 'max': 2.95},
                                  'mbit_per_s': result['measured']['mbit_per_s']}
    assert sc.main([str(stream), str(trace), '--ffmpeg', FFMPEG]) == 0
    out = capsys.readouterr().out
    assert '6 slots: 6/6/6 submitted/encoded/decoded, 0 missed' in out and 'marker sequence PASS' in out


@pytest.mark.skipif(not _x264(), reason='needs ffmpeg with libx264')
@pytest.mark.parametrize('order, what', [((0, 1, 1, 3, 4, 5), 'duplicate'), ((0, 2, 1, 3, 4, 5), 'reordered')])
def test_whole_check_fails_on_pictures_that_are_not_the_submitted_ones(tmp_path, capsys, order, what):
    """The stream and the trace agree with each other (lengths, hash); only the pictures tell."""
    units = _encode_all_intra(list(range(6)))
    stream, trace = _run_from_units(tmp_path, list(range(6)), [units[i] for i in order])
    with pytest.raises(sc.CheckError, match='shows slot'):
        sc.check(stream, trace, FFMPEG)
    assert sc.main([str(stream), str(trace), '--ffmpeg', FFMPEG]) == 1
    assert 'FAIL' in capsys.readouterr().err


# ---- the built helper on a hardware encoder (a developer's PC)

def _helper():
    forced = os.environ.get('SHRAMKO_NATIVE_HELPER', '')
    path = Path(forced) if forced else ROOT / 'windows-native' / 'sgl-capture-win.exe'
    return str(path) if sys.platform == 'win32' and path.is_file() else None


@pytest.mark.skipif(not (_helper() and FFMPEG), reason='needs the built sgl-capture-win.exe and ffmpeg')
@pytest.mark.parametrize('extra', [[], ['--ref-every', '2', '--keyint', '30']])
def test_the_helper_synthetic_run_passes_its_check(tmp_path, extra):
    stream, trace = tmp_path / 'run.sglf', tmp_path / 'run.jsonl'
    with open(stream, 'wb') as out:
        r = subprocess.run([_helper(), '--synthetic', '--fps', '60', '--bitrate', '40000000', '--frames', '90',
                            '--trace', str(trace)] + extra, stdout=out, stderr=subprocess.PIPE, timeout=120)
    err = r.stderr.decode('utf-8', 'replace')
    if r.returncode and 'no hardware H.264 encoder' in err:
        pytest.skip('no hardware H.264 encoder on this PC')
    assert r.returncode == 0 and 'RESULT' in err, err[-400:]
    result = sc.check(stream, trace, FFMPEG, warmup_slots=30)
    assert result['marker_sequence'] == 'PASS'
    s = result['slots']
    assert s['scheduled'] == 90 and s['decoded'] == s['encoded'] == s['submitted'] - s['no_output']
    assert s['encoded'] + s['missed'] + s['failed'] + s['no_output'] == 90
