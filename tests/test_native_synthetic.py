"""windows-native/synth_check.py: the check of a --synthetic run of sgl-capture-win.

No GPU and no helper build: traces and SGLF streams are made here. Some tests need more and skip without it:
some encode marked pictures with FFmpeg's libx264 and run the whole check on them, and some run the built
helper (windows-native/sgl-capture-win.exe or $SHRAMKO_NATIVE_HELPER), two of them on a hardware encoder.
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


def run_files(tmp_path, n=6, missed=(), failed=(), no_output=(), pending=(), drain=(), fps=60, **kw):
    """A trace and a stream of n slots, as the helper writes them: the access units in output order, then
    the accepted pictures without one. Returns (stream path, trace path, trace rows, records)."""
    rows, tail, records, t = [], [], [], 1_000_000
    period = 1_000_000 // fps
    for slot in range(n):
        due = t + slot * period
        if slot in missed:
            rows.append({'slot': slot, 'scheduled_us': due, 'accepted': False, 'missed': True})
        elif slot in failed:
            rows.append({'slot': slot, 'scheduled_us': due, 'accepted': False, 'failed': True})
        elif slot in no_output:
            tail.append({'slot': slot, 'scheduled_us': due, 'accepted': True, 'encode_call_us': due + 40,
                         'no_output': True})
        elif slot in pending:
            tail.append({'slot': slot, 'scheduled_us': due, 'accepted': True, 'encode_call_us': due + 40})
        else:
            unit = au(slot, key=not records)
            rows.append({'slot': slot, 'scheduled_us': due, 'accepted': True, 'au_index': len(records),
                         'submit_us': due + 50, 'ready_us': due + 3050, 'bytes': len(unit), 'idr': not records,
                         'nonref': False, 'during_drain': slot in drain})
            records.append((sc.FLAG_KEY if not records else 0, due + 50, unit))
    return write_run(tmp_path, rows + tail, records, fps, **kw)


def write_run(tmp_path, rows, records, fps=60, summary=None, header=None):
    slots = [r for r in rows if r.get('slot') is not None]
    units = [r for r in rows if 'au_index' in r]
    head = {'sgl_synthetic_trace': 2, 'helper': 'sgl-capture-win', 'workload': 'moving', 'width': 1920,
            'height': 1080, 'fps': fps, 'bitrate': 40000000, 'keyint': 0, 'ref_every': 1, 'vbv_frames': 2,
            'warmup_slots': 0, 'scheduled_slots': len(slots), 'encoder': 'test', 'adapter': 'none',
            'clock': 'test', 'submit': 'test', 'ready': 'test', 'drain': 'test'}
    head.update(header or {})
    for name in [k for k, v in head.items() if v is KeyError]:      # header={'fps': KeyError}: without that field
        del head[name]
    counts = {'scheduled': len(slots), 'submitted': sum(1 for r in slots if r.get('accepted')),
              'encoded': sum(1 for r in slots if 'au_index' in r),
              'missed': sum(1 for r in slots if r.get('missed')), 'failed': sum(1 for r in slots if r.get('failed')),
              'no_output': sum(1 for r in slots if r.get('no_output'))}
    counts['pending'] = counts['submitted'] - counts['encoded'] - counts['no_output']
    counts['unpaired'] = len(units) - counts['encoded']
    counts['drain_complete'] = not counts['pending']
    counts['stop_reason'] = 'planned_end'
    counts['stream_bytes'] = sum(len(unit) for _f, _t, unit in records)
    counts['stream_sha256'] = hashlib.sha256(b''.join(unit for _f, _t, unit in records)).hexdigest()
    counts.update(summary or {})
    for name in [k for k, v in counts.items() if v is KeyError]:
        del counts[name]
    trace = tmp_path / 'run.jsonl'
    trace.write_text('\n'.join(json.dumps(r) for r in [head] + rows + [{'summary': counts}]) + '\n', encoding='utf-8')
    stream = tmp_path / 'run.sglf'
    stream.write_bytes(b''.join(sc.RECORD.pack(b'SGLF', len(unit), flags, t) + unit for flags, t, unit in records))
    return stream, trace, rows, records


def reconciled(stream, trace):
    _header, lines, summary = sc.read_trace(trace)
    return sc.reconcile(lines, summary, sc.read_records(stream))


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


# ---- the decoded sequence against the written access units

def test_the_same_sequence_passes():
    sc.compare_slots([150, 151, 152], [150, 151, 152])
    sc.compare_slots([0, 2, 5], [0, 2, 5])                   # slots 1, 3 and 4 were missed: not submitted
    sc.compare_slots([150, 151, 152], [150, None, 152])      # an access unit without a slot: not compared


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
    _header, _lines, summary = sc.read_trace(trace)
    assert (summary['scheduled'], summary['submitted'], summary['encoded']) == (8, 6, 5)
    assert (summary['no_output'], summary['pending'], summary['drain_complete']) == (1, 0, True)


def test_an_accepted_picture_is_left_undecided_when_the_drain_was_not_confirmed(tmp_path):
    """Accepted, no access unit, no confirmed drain: the line says neither 'no_output' nor anything else."""
    stream, trace, _rows, _records = run_files(tmp_path, n=8, missed=(2,), pending=(6, 7))
    assert [r['slot'] for r in reconciled(stream, trace)] == [0, 1, 3, 4, 5]
    header, lines, summary = sc.read_trace(trace)
    assert (summary['submitted'], summary['encoded'], summary['pending'], summary['drain_complete']) == (7, 5, 2, False)
    assert [sc.line_kind(r) for r in lines] == ['encoded', 'encoded', 'missed', 'encoded', 'encoded', 'encoded',
                                                'pending', 'pending']
    with pytest.raises(sc.CheckError, match='did not confirm its drain: 2 accepted'):
        sc.whole_run(header, summary)


def test_access_units_of_the_drain_keep_their_slot_and_their_place(tmp_path):
    stream, trace, _rows, _records = run_files(tmp_path, drain=(4, 5))
    units = reconciled(stream, trace)
    assert [(r['slot'], r['au_index'], r['during_drain']) for r in units][-3:] == [(3, 3, False), (4, 4, True),
                                                                                   (5, 5, True)]
    header, _lines, summary = sc.read_trace(trace)
    sc.whole_run(header, summary)


def test_an_access_unit_without_a_slot_is_in_the_stream_and_fails_the_run(tmp_path):
    """The encoder handed out an access unit that the helper could not pair: its record carries the ready
    time, the picture that still waits stays undecided, and the run is not whole."""
    _stream, _trace, rows, records = run_files(tmp_path, pending=(5,))
    extra = au(99)
    rows.insert(5, {'slot': None, 'au_index': 5, 'ready_us': 1_090_000, 'bytes': len(extra), 'idr': False,
                    'nonref': False, 'during_drain': True})
    stream, trace = write_run(tmp_path, rows, records + [(0, 1_090_000, extra)],
                              summary={'drain_complete': True})[:2]
    units = reconciled(stream, trace)
    assert [r.get('slot') for r in units] == [0, 1, 2, 3, 4, None]
    header, _lines, summary = sc.read_trace(trace)
    assert (summary['encoded'], summary['unpaired'], summary['pending']) == (5, 1, 1)
    with pytest.raises(sc.CheckError, match='1 access unit.s. could not be paired'):
        sc.whole_run(header, summary)


@pytest.mark.parametrize('planned, reason, text', [
    (6, 'planned_end', None),
    (None, 'interrupted', None),                             # no planned end: Ctrl+C ends it, and it is whole
    (10, 'interrupted', 'visited 6 of its 10 planned slots .it ended by: interrupted.'),
    (10, 'waiting_bound', 'visited 6 of its 10 planned slots .it ended by: waiting_bound.'),
])
def test_a_run_with_a_planned_length_must_reach_it(tmp_path, planned, reason, text):
    _stream, trace, _rows, _records = run_files(tmp_path, header={'scheduled_slots': planned},
                                                summary={'stop_reason': reason})
    header, _lines, summary = sc.read_trace(trace)
    if text is None:
        sc.whole_run(header, summary)
    else:
        with pytest.raises(sc.CheckError, match=text):
            sc.whole_run(header, summary)


def test_truncated_last_record_is_caught(tmp_path):
    """FFmpeg decodes a stream whose last access unit lost its tail and exits 0: the record framing must say it."""
    stream, trace, _rows, _records = run_files(tmp_path)
    stream.write_bytes(stream.read_bytes()[:-7])
    with pytest.raises(sc.CheckError, match='ends inside the access unit'):
        reconciled(stream, trace)
    stream.write_bytes(stream.read_bytes()[:5])
    with pytest.raises(sc.CheckError, match='ends inside the record header'):
        sc.read_records(stream)


def change(tmp_path, records=None, rows=None, summary=None, header=None, **kw):
    stream, trace, base_rows, base_records = run_files(tmp_path, **kw)
    return write_run(tmp_path, rows(base_rows) if rows else base_rows,
                     records(base_records) if records else base_records, summary=summary, header=header)[:2]


def without(row, *names):
    return {k: v for k, v in row.items() if k not in names}


@pytest.mark.parametrize('what, kw, text', [
    ('a record is missing', dict(records=lambda r: r[:-1], summary={'stream_bytes': 0}), '5 records'),
    ('a record too many', dict(records=lambda r: r + [r[-1]], summary={'stream_bytes': 0}), '7 records'),
    ('two records swapped', dict(records=lambda r: [r[0], r[2], r[1]] + r[3:]), 'bytes in the stream'),
    ('a keyframe flag differs', dict(records=lambda r: [r[0], (sc.FLAG_KEY, r[1][1], r[1][2])] + r[2:]), 'flags'),
    ('a non-reference flag differs', dict(records=lambda r: [r[0], (sc.FLAG_NONREF, r[1][1], r[1][2])] + r[2:]), 'flags'),
    ('a record time differs', dict(records=lambda r: [r[0], (0, r[1][1] + 1, r[1][2])] + r[2:]), 'submit time'),
    ('the stream hash differs', dict(summary={'stream_sha256': '0' * 64}), 'SHA-256'),
    ('the summary count differs', dict(summary={'encoded': 5}), 'summary says encoded'),
    ('the summary pending differs', dict(summary={'pending': 1}), 'summary says pending'),
    ('the summary has no unpaired', dict(summary={'unpaired': KeyError}), 'summary says unpaired'),
    ('a count is true, not 1', dict(summary={'missed': True}, missed=(2,)), 'summary says missed'),
    ('the summary has no drain_complete', dict(summary={'drain_complete': KeyError}), 'whether the drain'),
    ('the total length differs', dict(summary={'stream_bytes': 1}), 'bytes of access units'),
    ('a slot is twice in the trace', dict(rows=lambda r: r[:2] + [dict(r[2], slot=1)] + r[3:]), 'every slot'),
    ('a slot is not in the trace', dict(rows=lambda r: r[:2] + [dict(r[2], slot=9)] + r[3:]), 'every slot'),
    ('ready before submit', dict(rows=lambda r: [dict(r[0], ready_us=r[0]['submit_us'] - 1)] + r[1:]), 'not in order'),
    ('an au_index is twice', dict(rows=lambda r: r[:2] + [dict(r[2], au_index=1)] + r[3:]), 'au_index 0 to 5'),
    ('the au_index starts at 1', dict(rows=lambda r: [dict(x, au_index=x['au_index'] + 1) for x in r]), 'au_index 0 to 5'),
    ('a line has no accepted', dict(rows=lambda r: [without(r[0], 'accepted')] + r[1:]), 'no accepted'),
    ('an access unit that was not accepted', dict(rows=lambda r: [dict(r[0], accepted=False)] + r[1:]), 'contradicts itself'),
    ('missed and accepted', dict(rows=lambda r: r[:2] + [dict(r[2], accepted=True)] + r[3:], missed=(2,)), 'contradicts itself'),
    ('missed and failed', dict(rows=lambda r: r[:2] + [dict(r[2], failed=True)] + r[3:], missed=(2,)), 'contradicts itself'),
    ('not accepted and nothing else', dict(rows=lambda r: r[:2] + [without(r[2], 'missed')] + r[3:], missed=(2,)), 'contradicts itself'),
    ('no output and an access unit', dict(rows=lambda r: [dict(r[0], no_output=True)] + r[1:]), 'contradicts itself'),
    ('an access unit line lacks during_drain', dict(rows=lambda r: [without(r[0], 'during_drain')] + r[1:]), 'lacks a field'),
    ('an access unit line lacks the submit time', dict(rows=lambda r: [without(r[0], 'submit_us')] + r[1:]), 'no submit time'),
    ('never came out, drain not confirmed', dict(summary={'drain_complete': False}, no_output=(5,)), 'without a confirmed drain'),
    ('undecided after a confirmed drain', dict(summary={'drain_complete': True}, pending=(5,)), 'undecided after a confirmed drain'),
    ('the header has no warmup_slots', dict(header={'warmup_slots': KeyError}), 'warmup_slots'),
    ('the header has no scheduled_slots', dict(header={'scheduled_slots': KeyError}), 'scheduled_slots'),
    ('the header has no fps', dict(header={'fps': KeyError}), 'no fps'),
])
def test_a_trace_and_a_stream_that_disagree_fail(tmp_path, what, kw, text):
    stream, trace = change(tmp_path, **kw)
    with pytest.raises(sc.CheckError, match=text):
        reconciled(stream, trace)


def test_the_record_of_an_access_unit_without_a_slot_must_carry_its_ready_time(tmp_path):
    _stream, _trace, rows, records = run_files(tmp_path)
    extra = au(99)
    rows.append({'slot': None, 'au_index': 6, 'ready_us': 1_200_000, 'bytes': len(extra), 'idr': False,
                 'nonref': False, 'during_drain': False})
    stream, trace = write_run(tmp_path, rows, records + [(0, 1_200_001, extra)])[:2]
    with pytest.raises(sc.CheckError, match='record 6 .no slot.: time 1200001 in the stream, ready time 1200000'):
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
    assert '"sgl_synthetic_trace": 2' in lines[0]
    trace.write_text('\n'.join([lines[0].replace('"sgl_synthetic_trace": 2', '"sgl_synthetic_trace": 1')] + lines[1:]),
                     encoding='utf-8')                                           # the first form of the trace
    with pytest.raises(sc.CheckError, match='version 2'):
        sc.read_trace(trace)
    assert sc.main([str(stream), str(trace)]) == 1
    trace.write_text('\n'.join(lines)[:-25], encoding='utf-8')                   # killed while writing a line
    with pytest.raises(sc.CheckError, match='killed'):
        sc.read_trace(trace)
    trace.write_text('[1]\n[2]\n[3]\n', encoding='utf-8')                        # JSON lines of another kind
    with pytest.raises(sc.CheckError, match='version 2'):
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


def _run_from_units(tmp_path, slots, units, drain=(), **kw):
    rows = [{'slot': i, 'scheduled_us': 1000 + i * 16666, 'accepted': True, 'au_index': i,
             'submit_us': 1050 + i * 16666, 'ready_us': (9000 if i in drain else 4000) + i * 16666, 'bytes': len(u),
             'idr': True, 'nonref': False, 'during_drain': i in drain} for i, u in enumerate(units)]
    assert slots == list(range(len(units)))
    return write_run(tmp_path, rows, [(sc.FLAG_KEY, row['submit_us'], u) for row, u in zip(rows, units)], **kw)[:2]


NO_TIMES = {'n': 0, 'p50': None, 'p95': None, 'p99': None, 'max': None}


@pytest.mark.skipif(not _x264(), reason='needs ffmpeg with libx264')
def test_whole_check_reads_the_markers_of_decoded_pictures(tmp_path, capsys):
    slots = list(range(6))
    units = _encode_all_intra(slots)
    stream, trace = _run_from_units(tmp_path, slots, units)
    result = sc.check(stream, trace, FFMPEG, warmup_slots=2)
    assert result['marker_sequence'] == 'PASS' and result['slots']['decoded'] == 6
    assert (result['version'], result['drain_complete'], result['stop_reason']) == (2, True, 'planned_end')
    paced = {'n': 4, 'p50': 2.95, 'p95': 2.95, 'p99': 2.95, 'max': 2.95}
    assert result['measured'] == {'from_slot': 2, 'slots': 4, 'encoded': 4, 'submitted': 4, 'missed': 0, 'failed': 0,
                                  'no_output': 0, 'during_drain': 0, 'late': 0,
                                  'submit_to_ready_ms': dict(paced, paced=paced, during_drain=NO_TIMES),
                                  'mbit_per_s': result['measured']['mbit_per_s']}
    assert sc.main([str(stream), str(trace), '--ffmpeg', FFMPEG]) == 0
    out = capsys.readouterr().out
    assert '6 slots: 6/6/6 submitted/encoded/decoded, 0 missed' in out and 'marker sequence PASS' in out
    assert 'drain complete, 0 during the drain' in out


@pytest.mark.skipif(not _x264(), reason='needs ffmpeg with libx264')
def test_the_warm_up_comes_from_the_trace_and_drain_output_is_told_apart(tmp_path):
    """Slots 4 and 5 came out during the drain: they count in the measured part (their slots are after the
    warm-up), in the bit rate and in the pictures, and their times are also given apart."""
    slots = list(range(6))
    units = _encode_all_intra(slots)
    stream, trace = _run_from_units(tmp_path, slots, units, drain=(4, 5), header={'warmup_slots': 2})
    result = sc.check(stream, trace, FFMPEG)
    m = result['measured']
    assert (m['from_slot'], m['slots'], m['encoded'], m['during_drain']) == (2, 4, 4, 2)
    assert result['slots']['during_drain'] == 2 and result['slots']['decoded'] == 6
    t = m['submit_to_ready_ms']
    assert (t['n'], t['p50'], t['max']) == (4, 7.95, 7.95)
    assert t['paced'] == {'n': 2, 'p50': 2.95, 'p95': 2.95, 'p99': 2.95, 'max': 2.95}
    assert t['during_drain'] == {'n': 2, 'p50': 7.95, 'p95': 7.95, 'p99': 7.95, 'max': 7.95}
    assert m['mbit_per_s'] == pytest.approx(sum(len(u) for u in units[2:]) * 8 * 60 / 4 / 1e6)
    assert sc.check(stream, trace, FFMPEG, warmup_slots=0)['measured']['slots'] == 6      # the option overrides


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


@pytest.mark.skipif(not _x264(), reason='needs ffmpeg with libx264')
@pytest.mark.parametrize('kw, text', [
    (dict(summary={'drain_complete': False}), 'did not confirm its drain'),
    (dict(header={'scheduled_slots': 9}, summary={'stop_reason': 'interrupted'}), 'visited 6 of its 9 planned slots'),
])
def test_whole_check_fails_on_a_run_that_is_not_whole_although_every_picture_is_right(tmp_path, capsys, kw, text):
    units = _encode_all_intra(list(range(6)))
    stream, trace = _run_from_units(tmp_path, list(range(6)), units, **kw)
    with pytest.raises(sc.CheckError, match=text):
        sc.check(stream, trace, FFMPEG)
    assert sc.main([str(stream), str(trace), '--ffmpeg', FFMPEG]) == 1
    assert 'FAIL' in capsys.readouterr().err


# ---- the built helper (a developer's PC)

def _helper():
    forced = os.environ.get('SHRAMKO_NATIVE_HELPER', '')
    path = Path(forced) if forced else ROOT / 'windows-native' / 'sgl-capture-win.exe'
    return str(path) if sys.platform == 'win32' and path.is_file() else None


@pytest.mark.skipif(not _helper(), reason='needs the built sgl-capture-win.exe')
@pytest.mark.parametrize('args, ok', [
    (['--synthetic', '--frames', '10', '--warmup-slots', '9'], True),
    (['--synthetic', '--frames', '10', '--warmup-slots', '10'], False),      # nothing left to measure
    (['--synthetic', '--seconds', '1', '--fps', '60', '--warmup-slots', '60'], False),
    (['--synthetic', '--warmup-slots', '100000'], True),                     # no planned end
    (['--synthetic', '--warmup-slots', '-1'], False),
    (['--warmup-slots', '5'], False),                                        # only with --synthetic
])
def test_the_helper_checks_its_warm_up_option(args, ok):
    r = subprocess.run([_helper(), '--check-options'] + args, capture_output=True, timeout=30)
    assert r.returncode == (0 if ok else 2), r.stderr.decode('utf-8', 'replace')[-300:]


# A synthetic run makes its pictures as NV12 (no conversion) and writes its times to --trace (no STAT lines):
# these options would change nothing there, so the helper refuses them, as it refuses --control and --pan.
UNUSED_BY_SYNTHETIC = [
    (['--synthetic', '--chroma-shift', '2.25,0.5'], False),
    (['--synthetic', '--chroma-shift', '0,0'], True),                        # the plain position: nothing ignored
    (['--synthetic', '--convert', 'vp'], False),
    (['--synthetic', '--convert', 'shader'], False),
    (['--synthetic', '--convert', 'auto'], True),
    (['--synthetic', '--stats-ms', '500'], False),
    (['--chroma-shift', '2.25,0.5', '--convert', 'shader', '--stats-ms', '500'], True),     # a session
]


def test_the_source_refuses_what_a_synthetic_run_would_not_use():
    cpp = (ROOT / 'windows-native' / 'sgl-capture-win.cpp').read_text(encoding='utf-8')
    checks = cpp[cpp.index('    if (o.synthetic) {'):cpp.index('    } else if (!o.trace.empty() || o.warmup_slots) {')]
    assert 'if (o.chroma_dx != 0 || o.chroma_dy != 0 || o.convert != "auto" || o.stats_ms) {' in checks
    assert '--synthetic takes no --chroma-shift, --convert or --stats-ms' in checks
    readme = (ROOT / 'windows-native' / 'README.md').read_text(encoding='utf-8')
    row = next(ln for ln in readme.splitlines() if ln.startswith('| `--synthetic` |'))
    assert all(name in row for name in ('`--chroma-shift`', '`--convert`', '`--stats-ms`'))


@pytest.mark.skipif(not _helper(), reason='needs the built sgl-capture-win.exe')
@pytest.mark.parametrize('args, ok', UNUSED_BY_SYNTHETIC)
def test_the_helper_refuses_what_a_synthetic_run_would_not_use(args, ok):
    r = subprocess.run([_helper(), '--check-options'] + args, capture_output=True, timeout=30)
    assert r.returncode == (0 if ok else 2), r.stderr.decode('utf-8', 'replace')[-300:]


@pytest.mark.skipif(not (_helper() and FFMPEG), reason='needs the built sgl-capture-win.exe and ffmpeg')
@pytest.mark.parametrize('extra', [[], ['--ref-every', '2', '--keyint', '30']])
def test_the_helper_synthetic_run_passes_its_check(tmp_path, extra):
    stream, trace = tmp_path / 'run.sglf', tmp_path / 'run.jsonl'
    with open(stream, 'wb') as out:
        r = subprocess.run([_helper(), '--synthetic', '--fps', '60', '--bitrate', '40000000', '--frames', '90',
                            '--warmup-slots', '30', '--trace', str(trace)] + extra,
                           stdout=out, stderr=subprocess.PIPE, timeout=120)
    err = r.stderr.decode('utf-8', 'replace')
    if r.returncode and 'no hardware H.264 encoder' in err:
        pytest.skip('no hardware H.264 encoder on this PC')
    assert r.returncode == 0 and 'RESULT' in err, err[-400:]
    result = sc.check(stream, trace, FFMPEG)                 # passing means: drained, paired, nothing undecided
    assert result['marker_sequence'] == 'PASS' and result['drain_complete'] is True
    s = result['slots']
    assert (s['planned'], s['scheduled'], s['pending'], s['unpaired']) == (90, 90, 0, 0)
    assert s['decoded'] == s['encoded'] == s['submitted'] - s['no_output']
    assert s['encoded'] + s['missed'] + s['failed'] + s['no_output'] == 90
    assert result['measured']['from_slot'] == 30 and result['measured']['slots'] == 60
