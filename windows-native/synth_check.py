"""Check a --synthetic run of sgl-capture-win: its records against its trace, then the decoded pictures.

    sgl-capture-win --synthetic --fps 60 --bitrate 40000000 --frames 1380 --warmup-slots 180 --trace run.jsonl > run.sglf
    python windows-native/synth_check.py run.sglf run.jsonl [--ffmpeg PATH] [--json]

1. Trace and records. Every slot is in the trace once, and every line is one kind: a written access
   unit, a missed slot, a refused picture, a picture that never came out, or an undecided one. There is
   one SGLF record for each access unit line, in the order of au_index, with the same length, keyframe and
   non-reference flags and time. Every access unit starts with an AUD. The total length and the SHA-256
   of the access units are those of the trace's summary.
2. Pictures. FFmpeg decodes the access units, and the slot marker of every decoded picture must give the
   slots of the access unit lines, in order: [150, 150, 152] for [150, 151, 152] fails although the counts
   agree. The marker is the one macos-native/vtbench.swift draws and bench-vt.py reads (40 blocks of 32x32
   luma at (0,16): 1010, the slot as 32 bits, 0101), and it is read with the same FFmpeg filter.
3. The whole run. The encoder confirmed its drain at the end of the input, every access unit was paired
   with its slot, no accepted picture is left undecided, and a run with a planned length reached it.
4. Result. Counts, submit -> bitstream-ready times and the real bit rate of the slots after the warm-up
   (the trace's warmup_slots, or --warmup-slots), as one line or as JSON. An access unit counts in the
   part of its slot, also when it came out during the drain; the times of the paced and of the drain
   output are also given apart. The two endpoints and the drain are named in the trace's first line.

Exit 0: the run passed. Exit 1: it did not; the first difference is on stderr. FFmpeg 5.1 or later.
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import hashlib
import json
import struct
import subprocess
import sys

RECORD = struct.Struct('<4sIBQ')            # "SGLF", length, flags, time in microseconds: then the access unit
FLAG_KEY, FLAG_NONREF = 1, 2
AUD = b'\0\0\0\1\x09\xf0'
MARK_BLOCKS, MARK_THRESHOLD = 40, 126
MARK_FILTER = 'crop=1280:32:0:16,scale=40:1:flags=area,format=gray'      # one gray pixel per marker block
TRACE_VERSION = 2
UNIT_INTS = ('au_index', 'ready_us', 'bytes')                # of every access unit line
UNIT_BOOLS = ('idr', 'nonref', 'during_drain')
SUMMARY_COUNTS = ('scheduled', 'submitted', 'encoded', 'missed', 'failed', 'no_output', 'pending', 'unpaired')


class CheckError(Exception):
    """The run did not pass; the text says what differs."""


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def marker_bits(slot):
    """The 40 bits of a slot's marker, as the helper draws them."""
    return [1, 0, 1, 0] + [(slot >> k) & 1 for k in range(31, -1, -1)] + [0, 1, 0, 1]


def slots_from_pixels(pixels):
    """Slots read from MARK_FILTER's output: 40 gray pixels for each decoded picture."""
    if len(pixels) % MARK_BLOCKS:
        raise CheckError('the decoded marker rows are incomplete')
    slots = []
    for i in range(len(pixels) // MARK_BLOCKS):
        bits = [int(v >= MARK_THRESHOLD) for v in pixels[i * MARK_BLOCKS:(i + 1) * MARK_BLOCKS]]
        if bits[:4] != [1, 0, 1, 0] or bits[-4:] != [0, 1, 0, 1]:
            raise CheckError('decoded picture %d has no readable slot marker' % i)
        slots.append(int(''.join(map(str, bits[4:-4])), 2))
    return slots


def compare_slots(decoded, written):
    """The decoded pictures must show the slots of the written access units, in order. None in `written` is an
    access unit that the helper could not pair with a slot: its picture is not compared."""
    for i, (got, want) in enumerate(zip(decoded, written)):
        if want is not None and got != want:
            raise CheckError('decoded picture %d shows slot %d, the trace has slot %d there' % (i, got, want))
    if len(decoded) != len(written):
        raise CheckError('FFmpeg decoded %d pictures, the trace has %d access units' % (len(decoded), len(written)))


def line_kind(row):
    """What a slot line says: 'encoded', 'missed', 'failed', 'no_output' or 'pending' (accepted, undecided)."""
    said = [name for name in ('missed', 'failed', 'no_output') if row.get(name)]
    unit = 'au_index' in row
    if row['accepted']:
        if unit and not said:
            return 'encoded'
        if said == ['no_output'] and not unit:
            return 'no_output'
        if not said and not unit:
            return 'pending'
    elif len(said) == 1 and said[0] != 'no_output' and not unit:
        return said[0]
    raise CheckError('the line of slot %d contradicts itself: %r' % (row['slot'], row))


def read_trace(path):
    """(header, lines in file order, summary) of a --trace file."""
    with open(path, encoding='utf-8') as f:
        try:
            rows = [json.loads(line) for line in f if line.strip()]
        except ValueError as e:
            raise CheckError('the trace is not whole JSON lines (a run that was killed leaves it cut): %s' % e)
    if len(rows) < 2 or not all(isinstance(row, dict) for row in rows) \
            or rows[0].get('sgl_synthetic_trace') != TRACE_VERSION:
        raise CheckError('not a --synthetic trace of version %d' % TRACE_VERSION)
    if not isinstance(rows[-1].get('summary'), dict):
        raise CheckError('the trace has no summary: the run did not end by itself')
    header, lines, summary = rows[0], rows[1:-1], rows[-1]['summary']
    if not is_int(header.get('fps')) or header['fps'] < 1:
        raise CheckError('the trace header has no fps')
    if not is_int(header.get('warmup_slots')) or header['warmup_slots'] < 0:
        raise CheckError('the trace header has no warmup_slots (0 for none)')
    planned = header.get('scheduled_slots', 0)
    if planned is not None and (not is_int(planned) or planned < 1):
        raise CheckError('the trace header has no scheduled_slots (null for a run without a planned end)')
    for row in lines:
        if 'au_index' in row:
            if not all(is_int(row.get(k)) for k in UNIT_INTS) or not all(isinstance(row.get(k), bool) for k in UNIT_BOOLS):
                raise CheckError('an access unit line lacks a field: %r' % (row,))
        if row.get('slot') is None:
            if 'slot' not in row or 'au_index' not in row:
                raise CheckError('a trace line has no slot and is not an access unit: %r' % (row,))
            continue
        if not is_int(row['slot']) or not is_int(row.get('scheduled_us')) or not isinstance(row.get('accepted'), bool):
            raise CheckError('a trace line has no slot, no scheduled time or no accepted: %r' % (row,))
        if line_kind(row) == 'encoded' and not is_int(row.get('submit_us')):
            raise CheckError('the access unit line of slot %d has no submit time' % row['slot'])
    return header, lines, summary


def read_records(path):
    """[(flags, time in microseconds, access unit)] of an SGLF stream."""
    with open(path, 'rb') as f:
        data = f.read()
    records, pos = [], 0
    while pos < len(data):
        if len(data) - pos < RECORD.size:
            raise CheckError('record %d: the stream ends inside the record header' % len(records))
        magic, length, flags, t_us = RECORD.unpack_from(data, pos)
        pos += RECORD.size
        if magic != b'SGLF':
            raise CheckError('record %d: %r where SGLF should be' % (len(records), magic))
        if len(data) - pos < length:
            raise CheckError('record %d: the stream ends inside the access unit (%d of %d bytes)'
                             % (len(records), len(data) - pos, length))
        records.append((flags, t_us, data[pos:pos + length]))
        pos += length
    return records


def reconcile(lines, summary, records):
    """Check the trace against itself and against the records; returns the access unit lines in stream order."""
    slots = [row for row in lines if row.get('slot') is not None]
    units = [row for row in lines if 'au_index' in row]
    kinds = [line_kind(row) for row in slots]
    counts = {name: kinds.count(name) for name in ('encoded', 'missed', 'failed', 'no_output', 'pending')}
    counts['scheduled'] = len(slots)
    counts['submitted'] = sum(1 for row in slots if row['accepted'])
    counts['unpaired'] = len(units) - counts['encoded']
    for name in SUMMARY_COUNTS:
        if summary.get(name) != counts[name] or not is_int(summary.get(name)):
            raise CheckError('the summary says %s %r, the trace lines give %d' % (name, summary.get(name), counts[name]))
    if not isinstance(summary.get('drain_complete'), bool):
        raise CheckError('the summary does not say whether the drain was complete')
    if sorted(row['slot'] for row in slots) != list(range(len(slots))):
        raise CheckError('the trace does not have every slot from 0 to %d once' % (len(slots) - 1))
    # only a confirmed drain with every access unit paired can say that a picture never came out
    settled = summary['drain_complete'] and not counts['unpaired']
    if counts['no_output'] and not settled:
        raise CheckError('the trace says of a picture that it never came out, without a confirmed drain')
    if counts['pending'] and settled:
        raise CheckError('the trace leaves a picture undecided after a confirmed drain')
    if [row['au_index'] for row in units] != list(range(len(units))):
        raise CheckError('the access unit lines are not au_index 0 to %d in order' % (len(units) - 1))
    order = [row['slot'] for row in units if row.get('slot') is not None]
    if order != sorted(order):
        raise CheckError('the encoded slots are not in rising order in the trace')
    if len(records) != len(units):
        raise CheckError('%d records in the stream, %d access units in the trace' % (len(records), len(units)))
    digest, total = hashlib.sha256(), 0
    for row, (flags, t_us, au) in zip(units, records):
        paired = row.get('slot') is not None
        where = 'record %d (%s)' % (row['au_index'], 'slot %d' % row['slot'] if paired else 'no slot')
        if len(au) != row['bytes']:
            raise CheckError('%s: %d bytes in the stream, %d in the trace' % (where, len(au), row['bytes']))
        if bool(flags & FLAG_KEY) != row['idr'] or bool(flags & FLAG_NONREF) != row['nonref']:
            raise CheckError('%s: flags %d disagree with the trace' % (where, flags))
        if paired:
            if t_us != row['submit_us']:
                raise CheckError('%s: time %d in the stream, submit time %d in the trace' % (where, t_us, row['submit_us']))
            if not row['scheduled_us'] <= row['submit_us'] <= row['ready_us']:
                raise CheckError('%s: scheduled, submit and ready times are not in order' % where)
        elif t_us != row['ready_us']:
            raise CheckError('%s: time %d in the stream, ready time %d in the trace' % (where, t_us, row['ready_us']))
        if not au.startswith(AUD):
            raise CheckError('%s: the access unit does not start with an AUD' % where)
        digest.update(au)
        total += len(au)
    if total != summary.get('stream_bytes'):
        raise CheckError('%d bytes of access units, the summary has %r' % (total, summary.get('stream_bytes')))
    if digest.hexdigest() != summary.get('stream_sha256'):
        raise CheckError('the SHA-256 of the access units is not the one in the summary')
    return units


def whole_run(header, summary):
    """The run is whole: every access unit paired, the drain confirmed, nothing undecided, the planned end reached."""
    if summary['unpaired']:
        raise CheckError('%d access unit(s) could not be paired with a slot' % summary['unpaired'])
    if not summary['drain_complete']:
        raise CheckError('the encoder did not confirm its drain: %d accepted picture(s) are undecided' % summary['pending'])
    planned = header['scheduled_slots']
    if planned is not None and summary['scheduled'] != planned:
        raise CheckError('the run visited %d of its %d planned slots (it ended by: %s)'
                         % (summary['scheduled'], planned, summary.get('stop_reason')))


def decode_markers(ffmpeg, access_units):
    """Decode with FFmpeg (errors are fatal) and return the marker pixels of every picture."""
    cmd = [ffmpeg, '-nostdin', '-hide_banner', '-v', 'error', '-xerror', '-err_detect', 'explode', '-threads', '1',
           '-f', 'h264', '-i', 'pipe:0', '-map', '0:v:0', '-fps_mode', 'passthrough', '-filter_threads', '1',
           '-vf', MARK_FILTER, '-f', 'rawvideo', '-']
    try:
        r = subprocess.run(cmd, input=b''.join(access_units), capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        raise CheckError('FFmpeg did not run: %s' % e)
    if r.returncode:
        raise CheckError('FFmpeg could not decode the stream: %s'
                         % (r.stderr.decode('utf-8', 'replace').strip()[-300:] or 'exit %d' % r.returncode))
    return r.stdout


def percentile(ordered, q):
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))] if ordered else None


def times_ms(rows):
    """Submit -> bitstream ready of access unit lines, in milliseconds."""
    times = sorted((row['ready_us'] - row['submit_us']) / 1000.0 for row in rows)
    return {'n': len(times), 'p50': percentile(times, 0.50), 'p95': percentile(times, 0.95),
            'p99': percentile(times, 0.99), 'max': times[-1] if times else None}


def check(stream, trace, ffmpeg='ffmpeg', warmup_slots=None):
    """Run all checks; returns the result (a dict) or raises CheckError. warmup_slots None: the trace's own."""
    header, lines, summary = read_trace(trace)
    records = read_records(stream)
    units = reconcile(lines, summary, records)
    decoded = slots_from_pixels(decode_markers(ffmpeg, [au for _flags, _t, au in records]))
    compare_slots(decoded, [row.get('slot') for row in units])
    whole_run(header, summary)
    fps = header['fps']
    half_slot_us = 500000.0 / fps
    warmup = header['warmup_slots'] if warmup_slots is None else warmup_slots
    measured = [row for row in lines if row.get('slot') is not None and row['slot'] >= warmup]
    done = [row for row in measured if 'au_index' in row]
    times = times_ms(done)
    times['paced'] = times_ms([row for row in done if not row['during_drain']])
    times['during_drain'] = times_ms([row for row in done if row['during_drain']])
    return {
        'result': 'sgl-synthetic-check', 'version': 2, 'kind': 'encoder_only',
        'workload': header.get('workload'), 'width': header.get('width'), 'height': header.get('height'), 'fps': fps,
        'bitrate_requested': header.get('bitrate'), 'keyint': header.get('keyint'),
        'ref_every': header.get('ref_every'), 'vbv_frames': header.get('vbv_frames'),
        'encoder': header.get('encoder'), 'adapter': header.get('adapter'),
        'endpoints': {'clock': header.get('clock'), 'submit': header.get('submit'), 'ready': header.get('ready'),
                      'drain': header.get('drain')},
        'slots': {'planned': header['scheduled_slots'], 'scheduled': summary['scheduled'],
                  'submitted': summary['submitted'], 'encoded': summary['encoded'], 'decoded': len(decoded),
                  'missed': summary['missed'], 'failed': summary['failed'], 'no_output': summary['no_output'],
                  'pending': summary['pending'], 'unpaired': summary['unpaired'],
                  'during_drain': sum(1 for row in units if row['during_drain'])},
        'drain_complete': summary['drain_complete'], 'stop_reason': summary.get('stop_reason'),
        'measured': {
            'from_slot': warmup, 'slots': len(measured), 'encoded': len(done),
            'submitted': sum(1 for row in measured if row['accepted']),
            'missed': sum(1 for row in measured if row.get('missed')),
            'failed': sum(1 for row in measured if row.get('failed')),
            'no_output': sum(1 for row in measured if row.get('no_output')),
            'during_drain': times['during_drain']['n'],
            # late as vtbench.swift counts it: given to the encoder after the middle of its slot
            'late': sum(1 for row in done if row['submit_us'] - row['scheduled_us'] > half_slot_us),
            'submit_to_ready_ms': times,
            'mbit_per_s': sum(row['bytes'] for row in done) * 8.0 * fps / len(measured) / 1e6 if measured else None,
        },
        'marker_sequence': 'PASS', 'stream_bytes': summary['stream_bytes'], 'stream_sha256': summary['stream_sha256'],
    }


def one_line(result):
    m, t = result['measured'], result['measured']['submit_to_ready_ms']
    # the pictures were checked over the whole run, so every encoded slot of the measured part decoded
    return ('v%d | %s | %s | %dx%d at %d fps | %.1f Mbit/s requested | %d slots: %d/%d/%d submitted/encoded/decoded, '
            '%d missed, %d failed, %d without output | marker sequence %s | drain complete, %d during the drain | '
            'submit -> bitstream_ready p50 %s p95 %s p99 %s max %s ms | %s Mbit/s actual | %s'
            % (result['version'], result['kind'], result['workload'], result['width'], result['height'], result['fps'],
               result['bitrate_requested'] / 1e6, m['slots'], m['submitted'], m['encoded'], m['encoded'],
               m['missed'], m['failed'], m['no_output'], result['marker_sequence'], m['during_drain'],
               *('%.2f' % v if v is not None else '-' for v in (t['p50'], t['p95'], t['p99'], t['max'])),
               '%.2f' % m['mbit_per_s'] if m['mbit_per_s'] is not None else '-', result['encoder']))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Check a --synthetic run of sgl-capture-win.')
    parser.add_argument('stream', help='the SGLF records the helper wrote to stdout')
    parser.add_argument('trace', help='the --trace file of the same run')
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--warmup-slots', type=int, default=None,
                        help='slots at the start that the times and the bit rate leave out (the checks cover all); '
                             'default: the warmup_slots of the trace')
    parser.add_argument('--json', action='store_true', help='print the whole result as JSON, not one line')
    args = parser.parse_args(argv)
    if args.warmup_slots is not None and args.warmup_slots < 0:
        parser.error('--warmup-slots must not be negative')
    try:
        result = check(args.stream, args.trace, args.ffmpeg, args.warmup_slots)
    except CheckError as e:
        print('FAIL: %s' % e, file=sys.stderr)
        return 1
    except OSError as e:
        print('FAIL: %s' % e, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2) if args.json else one_line(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
