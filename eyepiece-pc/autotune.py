"""Automatic tuning (lane t2-b): options, linked limits and the preset table.

Everything here is plain data and pure functions, so the T3 window can drive it with no new logic.
``Options`` fields are None = automatic. ``limits(options)`` fills every numeric field from the preset,
applies the goggles caps and records one note per change (the caller logs them).
"""
from dataclasses import dataclass, field, replace
from typing import List, Optional

WIDTH, HEIGHT = 1920, 1080
MAX_FPS = 100
MAX_MBIT = 60
MAX_IDR_BYTES = 1 << 20
ALLOWED_FPS = (50, 100)

# preset: fps, Mbit/s, VBV in frames, IDR period in seconds, Mbit/s cap of the preset
PRESETS = {
    'latency': dict(fps=100, mbit=30, vbv_frames=1, keyframe_s=1, mbit_cap=30),
    'fps': dict(fps=100, mbit=30, vbv_frames=2, keyframe_s=1, mbit_cap=30),
    'quality': dict(fps=100, mbit=50, vbv_frames=2, keyframe_s=1, mbit_cap=MAX_MBIT),
}


@dataclass
class Options:
    preset: Optional[str] = None
    monitor: Optional[str] = None
    fps: Optional[int] = None
    mbit: Optional[float] = None
    vbv_frames: Optional[int] = None
    keyframe_s: Optional[int] = None
    encoder: Optional[str] = None
    capture: Optional[str] = None
    notes: List[str] = field(default_factory=list, compare=False)

    @property
    def bpp(self):
        """Bits per pixel at 1920x1080 for the current fps and Mbit/s (None while either is auto)."""
        if not self.fps or not self.mbit:
            return None
        return self.mbit * 1_000_000 / (WIDTH * HEIGHT * self.fps)


def default_preset(hybrid):
    """`fps` on hybrid laptops (iGPU draws the screen, a discrete GPU runs the game), else `latency`."""
    return 'fps' if hybrid else 'latency'


def limits(options, hybrid=False):
    """Return a new Options with every number filled and capped; ``notes`` lists what was changed.

    Rules: fps above 100 -> 100; a lowered fps keeps the preset's Mbit/s (the preset cap wins, so bits per
    pixel rise: 50 fps at 30 Mbit/s = 0.29); Mbit/s above 60 -> 60; a Mbit/s above the preset's own cap is
    allowed up to 60 only when asked by hand. A manual encoder or capture beats the plan (one note)."""
    notes = list(options.notes)
    name = options.preset
    if name is None:
        name = default_preset(hybrid)
    if name not in PRESETS:
        notes.append('Unknown preset %r; using %s.' % (name, default_preset(hybrid)))
        name = default_preset(hybrid)
    p = PRESETS[name]

    fps = options.fps if options.fps else p['fps']
    if fps > MAX_FPS:
        notes.append('--fps %s is above the goggles limit; using %d.' % (fps, MAX_FPS))
        fps = MAX_FPS
    if fps < 1:
        fps = p['fps']

    if options.mbit is None or options.mbit <= 0:
        mbit = min(p['mbit'], p['mbit_cap'])
        if fps != p['fps']:
            notes.append('%d fps keeps %g Mbit/s (cap of the %s preset): %.2f bits per pixel.'
                         % (fps, mbit, name, mbit * 1_000_000 / (WIDTH * HEIGHT * fps)))
    else:
        mbit = options.mbit
        if mbit > MAX_MBIT:
            notes.append('--mbit %g is above the goggles limit; using %d Mbit/s.' % (mbit, MAX_MBIT))
            mbit = MAX_MBIT

    if options.encoder:
        notes.append('Encoder %s chosen by hand; the automatic plan is not used for it.' % options.encoder)
    if options.capture:
        notes.append('Capture %s chosen by hand; the automatic plan is not used for it.' % options.capture)

    return replace(options, preset=name, fps=fps, mbit=mbit,
                   vbv_frames=options.vbv_frames or p['vbv_frames'],
                   keyframe_s=options.keyframe_s or p['keyframe_s'], notes=notes)


def fit_start_bitrate(mbit, largest_idr_bytes_at, max_steps=20):
    """Lower the start bitrate by 10 % steps until the largest IDR seen by the probe fits in 1 MiB.

    ``largest_idr_bytes_at(mbit)`` returns the probe's largest IDR at that rate (a scale-by-rate model is
    fine for the caller). The cap itself is enforced at runtime by the sender's guard."""
    for _ in range(max_steps):
        if largest_idr_bytes_at(mbit) <= MAX_IDR_BYTES:
            break
        mbit = mbit * 0.9
    return mbit


# ---------------------------------------------------------------- monitor choice (stage 2, issue #4)
#
# Rule, checked on the test laptop with the bundled ffmpeg 9.1 essentials (2026-12-03, one frame each,
# `-frames:v 1`): ddagrab enumerates the outputs of the adapter of its D3D11 device only, and `output_idx`
# is the DXGI output index on that adapter. Without a device the adapter is DXGI adapter 0 (the adapter
# of the desktop primary). Another adapter is chosen with `-init_hw_device d3d11va=dda:<adapter index>
# -filter_hw_device dda` in a `-filter_complex` graph (the d3d11va index is the DXGI EnumAdapters
# order); with `-f lavfi -i ddagrab=...` the filter device is ignored and adapter 0 is used. ffmpeg 9.1
# has no `adapter=` option on ddagrab. So the DXGI pair (adapter a, output o) -> ddagrab output_idx=o,
# plus the device arguments when a != 0.

class MonitorNotFound(ValueError):
    """`--monitor` names no monitor; the message lists the monitors (the caller exits with code 2)."""


def _aspect_hint(width, height):
    """One line for monitors wider than 16:9: how the picture lands in the 1920x1080 goggles."""
    if not width or not height or width * 9 <= height * 16 * 1.05:
        return None
    shown = int(round(WIDTH * height / width / 2.0)) * 2
    ratio = '21:9' if width * 9 < height * 21 * 1.1 else '%d:9' % round(9.0 * width / height)
    return '%s shows as %dx%d in the goggles; `--zoom` crops the sides' % (ratio, WIDTH, shown)


def ddagrab_target(monitor):
    """{'adapter': DXGI adapter index, 'output_idx': ddagrab output_idx, 'device_args': [ffmpeg args]}."""
    a = int(monitor.get('adapter_index') or 0)
    o = int(monitor.get('output_index') or 0)
    dev = [] if a == 0 else ['-init_hw_device', 'd3d11va=dda:%d' % a, '-filter_hw_device', 'dda']
    return {'adapter': a, 'output_idx': o, 'device_args': dev}


def _enrich(analysis):
    labels = {}
    for a in analysis.get('adapters') or ():
        for o in a.get('outputs') or ():
            labels[(a.get('index'), o.get('index'))] = o.get('label')
    for m in analysis.get('monitors') or ():
        m.setdefault('label', labels.get((m.get('adapter_index'), m.get('output_index'))))
        t = ddagrab_target(m)
        m['ddagrab_adapter'], m['ddagrab_output_idx'] = t['adapter'], t['output_idx']
        m['hint'] = _aspect_hint(m.get('width'), m.get('height'))
    return analysis


def analyse(**fake_layers):
    """`gpu_probe.analyze()` plus, per monitor, its label, the ddagrab pair and the aspect hint.

    ``fake_layers`` (platform, dxgi, nvml, runner) go to `gpu_probe.analyze` for tests."""
    import gpu_probe
    return _enrich(gpu_probe.analyze(**fake_layers))


def default_monitor(monitors):
    """The primary monitor (Windows does not promise it is output 0); the first one when none says so."""
    for m in monitors:
        if m.get('primary'):
            return m
    return monitors[0] if monitors else None


def monitor_lines(analysis):
    """`--list-monitors` text: index, size, refresh, adapter, primary; the numbers of the JSON."""
    lines = []
    for m in analysis.get('monitors') or ():
        hz = ('%d Hz' % m['refresh_hz']) if m.get('refresh_hz') else '? Hz'
        name = m.get('name') or ''
        if m.get('label'):
            name += ' (%s)' % m['label']
        lines.append('%d  %dx%d  %s  %s  %s%s' % (m['index'], m.get('width') or 0, m.get('height') or 0, hz,
                                                 m.get('adapter') or '?', name,
                                                 '  primary' if m.get('primary') else ''))
        if m.get('hint'):
            lines.append('   %s' % m['hint'])
    if not lines:
        lines.append('No monitors found%s' % ((': ' + '; '.join(analysis.get('reasons') or ()))
                                              if analysis.get('reasons') else ''))
    return lines


def _short(name):
    n = str(name or '').strip().lower()
    return n[4:] if n.startswith('\\\\.\\') else n


def resolve_monitor(analysis, text=None):
    """`--monitor N|NAME` -> the monitor dict (with `ddagrab_target`); None -> the primary monitor.

    N is the index of `--list-monitors`. NAME matches the device name (`\\\\.\\DISPLAY2` or `DISPLAY2`)
    or the monitor's own name, case-insensitive. Unknown -> `MonitorNotFound` listing the monitors."""
    monitors = list(analysis.get('monitors') or ())
    if text is None or str(text).strip() == '':
        m = default_monitor(monitors)
        if m is None:
            raise MonitorNotFound('No monitors found.')
        return m
    t = str(text).strip()
    if t.isdigit() and int(t) < len(monitors):
        return monitors[int(t)]
    if not t.isdigit():
        for m in monitors:
            if _short(t) in (_short(m.get('name')), _short(m.get('label'))):
                return m
    raise MonitorNotFound('Monitor %r not found. Monitors:\n%s' % (t, '\n'.join(monitor_lines(analysis))))


def start_on_monitor(text, start, analysis=None, out=print):
    """Resolve `--monitor` first; unknown -> the list, exit code 2, `start` never called.

    Otherwise `start(monitor, target)` runs and its result is returned (one hint line before it)."""
    if analysis is None:
        analysis = analyse()
    try:
        m = resolve_monitor(analysis, text)
    except MonitorNotFound as e:
        out(str(e))
        return 2
    if m.get('hint'):
        out(m['hint'])
    return start(m, ddagrab_target(m))


# ---- messages for the user (issue #3) ---------------------------------------------------------------

NVENC_MIN_DRIVER = 'NVENC API 13.0, driver 570 or newer'
HW_ENCODERS = ('h264_nvenc', 'h264_amf', 'h264_qsv')
_VENDOR_ENCODER = {'nvidia': 'h264_nvenc', 'amd': 'h264_amf', 'intel': 'h264_qsv'}


def _result(probe_results, encoder):
    """(state, error) of one probe entry: state is 'ok', 'failed', 'skipped' or None (not probed).

    An entry is ``(ok, error)``, ``{'ok': bool, 'error': str, 'skipped': bool}`` or True/False."""
    r = (probe_results or {}).get(encoder)
    if r is None:
        return None, ''
    if isinstance(r, dict):
        ok, err, skipped = r.get('ok'), r.get('error') or '', r.get('skipped')
    elif isinstance(r, (tuple, list)):
        ok, err, skipped = r[0], (r[1] if len(r) > 1 else ''), False
    else:
        ok, err, skipped = bool(r), '', False
    return ('skipped' if skipped else 'ok' if ok else 'failed'), err


def _first_error(err):
    return (err or '').split(' | ')[0].strip()


def _adapter_of(analysis, vendor):
    for a in analysis.get('adapters') or ():
        if a.get('vendor') == vendor and not a.get('software'):
            return a
    return None


def explain(analysis, probe_results, selected=None):
    """Plain messages for the user, one per case that applies, each with what the program does.

    ``selected`` is an optional ``{'encoder': name, 'monitor': index}`` of the plan; it enables case (f).
    No message carries a latency number: it is only known from `--tune-full`."""
    analysis = analysis or {}
    msgs = []
    adapters = [a for a in analysis.get('adapters') or () if not a.get('software')]
    monitors = analysis.get('monitors') or []
    state = {e: _result(probe_results, e) for e in HW_ENCODERS}
    owners = {m.get('adapter_index') for m in monitors}
    owner = next((a for a in adapters if a.get('index') in owners), None)
    discrete = [a for a in adapters if a.get('outputs') == [] and a.get('vendor') in ('nvidia', 'amd')]

    # (a) the integrated GPU owns the screen, the discrete one has no monitor
    if owner and owner.get('vendor') == 'intel' and discrete:
        d = discrete[0]
        if state['h264_qsv'][0] in ('ok', None):
            tail = 'Using Intel Quick Sync: the %s stays free for the game.' % d['name']
        else:
            tail = 'Intel Quick Sync did not open, so the next encoder is used instead.'
        msgs.append('This laptop draws the screen on %s. The %s has no monitor attached, so encoding there '
                    'costs two extra copies. %s' % (owner['name'], d['name'], tail))

    # (b) the game's GPU is the only hardware encoder that works
    working = [e for e in HW_ENCODERS if state[e][0] == 'ok']
    if len(working) == 1:
        a = _adapter_of(analysis, next(v for v, e in _VENDOR_ENCODER.items() if e == working[0]))
        if a and a.get('vendor') in ('nvidia', 'amd'):
            msgs.append('Encoding on %s next to the game; if the game stutters, choose the Simulator fps '
                        'preset.' % a['name'])

    # (c) NVENC failed to open
    if state['h264_nvenc'][0] == 'failed':
        first = _first_error(state['h264_nvenc'][1])
        msgs.append('NVENC did not open%s. The NVIDIA driver may be too old for this ffmpeg (needs %s), or '
                    'the GPU is asleep (laptop power saving). Using the next encoder.'
                    % ((': ' + first) if first else '', NVENC_MIN_DRIVER))

    # (d) AMF skipped
    if state['h264_amf'][0] == 'skipped' or (state['h264_amf'][0] and not _adapter_of(analysis, 'amd')
                                              and state['h264_amf'][0] != 'ok'):
        msgs.append('No AMD graphics found, so the AMD encoder is not tried.')

    # (e) only software encoding
    probed = [e for e in HW_ENCODERS if state[e][0] is not None]
    if probed and not working:
        msgs.append('No hardware encoder opened: 50 fps, higher CPU load.')

    # (f) the monitor and the encoder sit on different adapters
    sel = selected or {}
    vendor = next((v for v, e in _VENDOR_ENCODER.items() if e == sel.get('encoder')), None)
    enc_ad = _adapter_of(analysis, vendor) if vendor else None
    mon = next((m for m in monitors if m.get('index') == sel.get('monitor')), None)
    if enc_ad and mon and mon.get('adapter_index') != enc_ad.get('index'):
        msgs.append('The chosen monitor is drawn by %s but encoding runs on %s, so every frame is copied '
                    'between the two GPUs (two extra copies).' % (mon.get('adapter'), enc_ad['name']))
    return msgs
