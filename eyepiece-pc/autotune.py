"""Automatic tuning (lane t2-b): options, linked limits and the preset table.

Everything here is plain data and pure functions, so the T3 window can drive it with no new logic.
``Options`` fields are None = automatic. ``limits(options)`` fills every numeric field from the preset,
applies the goggles caps and records one note per change (the caller logs them).
"""
import re
from dataclasses import dataclass, field, replace
from typing import List, Optional

WIDTH, HEIGHT = 1920, 1080
MAX_FPS = 100
MAX_MBIT = 60
MAX_IDR_BYTES = 1 << 20
MAX_KEYFRAME_S = 3          # u161-quality B2: 1 runs every day, 2-3 allowed (not measured); more is cut to this
ALLOWED_FPS = (50, 100)

# preset: fps, Mbit/s, VBV in frames, IDR period in seconds, Mbit/s cap of the preset
# Lane 182-b006 (1.8.2): latency and fps keep 1.8.1's 30 Mbit/s. The lane's 50 (48 after the NVENC per-fps cap at the
# desktop's 60 Hz) was measured live on the train build (19.12.2026, ABBA against 1.8.1 build-9dba308): send->push
# p95 34.7 ms against 24.1 at Auto, and 3-5x the pictures read from ffmpeg in bursts and the late drops after them
# (docs/wip/182-b006.md, "A/B fixes 20.12"). The release rule: an encoder change is not worse than the previous release
# at p95. 50 stays the Sharpest preset (quality), as in 1.8.1. Receiver path (Goggles 3) only: the bridge models and N3
# keep their own numbers; the 0.9 MiB buffer cap, the NVENC per-fps cap and the start keyframes stay.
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
    tune_full: bool = False         # --tune-full: measure the latency of every candidate (marker strip)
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

    # u161-quality B2 (stage A section 4): settings.json takes any buffer or keyframe period > 0 (a hand-edited file).
    # Mbit/s x buffer / fps over 1 MiB makes keyframes the goggles drop (worst case 50 fps: x264 and the step-down run
    # there); after a start or a lost picture the goggles wait for a keyframe, so a long period leaves them black.
    vbv = options.vbv_frames or p['vbv_frames']
    most = max(1, int(MAX_IDR_BYTES * 8 * min(fps, 50) // (mbit * 1_000_000)))
    if vbv > most:
        notes.append('A picture buffer of %d at %g Mbit/s is over 1 MiB a picture; using %d.' % (vbv, mbit, most))
        vbv = most
    keyframe = options.keyframe_s or p['keyframe_s']
    if keyframe > MAX_KEYFRAME_S:
        notes.append('A keyframe every %d s leaves the goggles black that long after a lost picture; using %d s.'
                     % (keyframe, MAX_KEYFRAME_S))
        keyframe = MAX_KEYFRAME_S

    return replace(options, preset=name, fps=fps, mbit=mbit, vbv_frames=vbv, keyframe_s=keyframe, notes=notes)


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

# No version number here: the NVENC API level of the bundled ffmpeg is not recorded, so the text names none
# (review bb r1 #2). Put a number back only with a check of the shipped ffmpeg's nv-codec-headers.
NVENC_MIN_DRIVER = 'a recent NVIDIA driver'
# 1.6.7 (fix-a F2): ffmpeg itself names the driver its NVENC needs ("The minimum required Nvidia driver for nvenc is
# 610.00 or newer"); only then does a message carry a number. NVENC_NEEDS_DRIVER is that text of the shipped ffmpeg 9.1
# (SHA-256 ed8f66cb..., read in the file), for the lines that mean the same without a number.
NVENC_NEEDS_DRIVER = '610'
_NVENC_DRIVER = re.compile(r'minimum required nvidia driver for nvenc is (\d+)|required nvenc api version|'
                           r'cannot load cumemallocasync', re.I)


def nvenc_old_driver(text):
    """The driver number to update to ('610') when ffmpeg's words say the NVIDIA driver is too old for its NVENC;
    None when they do not say so."""
    hits = list(_NVENC_DRIVER.finditer(text or ''))
    return next((m.group(1) for m in hits if m.group(1)), NVENC_NEEDS_DRIVER) if hits else None


# Train 1.7.0 I3: a GTX 900/10-series (Kepler to Volta) card never gets that driver, so the note says what is true
# for it instead of "update" (gpu_probe.old_nvidia_card).
NVENC_OLD_CARD_NOTE = ("NVENC did not open: this program's FFmpeg needs NVIDIA driver %s or newer, and NVIDIA's drivers "
                       "for the %s end before that version, so a driver update does not help. Using the next encoder.")


def old_nvidia_card(analysis):
    """gpu_probe.old_nvidia_card of `analysis`, None when it cannot be read (only the wording depends on it)."""
    try:
        import gpu_probe
        return gpu_probe.old_nvidia_card(analysis)
    except Exception:  # noqa: BLE001
        return None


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
        first_enc = (selected or {}).get('encoder')
        if state['h264_qsv'][0] == 'failed':
            tail = 'Intel Quick Sync did not open, so the next encoder is used instead.'
        elif first_enc in (None, 'h264_qsv'):
            tail = 'Using Intel Quick Sync: the %s stays free for the game.' % d['name']
        else:                        # the plan encodes elsewhere first: name no encoder it does not use
            tail = 'The Simulator fps preset keeps the %s free for the game.' % d['name']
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
    needs = nvenc_old_driver(state['h264_nvenc'][1]) if state['h264_nvenc'][0] == 'failed' else None
    old_card = old_nvidia_card(analysis) if needs else None
    if old_card:
        msgs.append(NVENC_OLD_CARD_NOTE % (needs, old_card[0]))
    elif needs:
        msgs.append('NVENC did not open: the NVIDIA driver is older than this program needs. Update it to %s or newer '
                    '(GTX 900 and 10-series cards may not get it). Using the next encoder.' % needs)
    elif state['h264_nvenc'][0] == 'failed':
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


# ---- choice by measurement (stage 4, contract 8) -----------------------------------------------------
#
# Start budget (decision, stage 4): a normal start runs no measuring ffmpeg of its own. It costs
# `analyse()` (DXGI, 2 s budget) and one small file read (the cache); the sender's lazy open probe of the
# first plan pair is its only ffmpeg start. Measuring runs only with `--tune-full` or when the caller
# passes `probe=`: QUICK_PROBE_S per candidate, all candidates inside QUICK_BUDGET_S = 6 s (a candidate
# that would end past the budget is not probed). 1.5 s gives 150 AUs at 100 fps and at least one IDR at
# keyframe_s 1; the recon's 3 s per candidate would be 9 s for three candidates, over the 6 s target.
# Results are cached, so every later start picks by measurement at no cost.
#
# Cache key (decision): adapter vendor id + name + driver version (non-software adapters), the monitor
# (name, size, refresh) and the ffmpeg identity (file name, size, mtime: no process start). LUIDs are NOT
# in the key although the plan named them: Windows assigns adapter LUIDs per boot, so a LUID key would
# lose the `--tune-full` result at every restart. The cache lives behind `load_cache`/`save_cache` as the
# `tuning_cache` section of settings.json (stage 8, `settings.py`; the stage 4 `tuning-cache.json` is read once).

QUICK_PROBE_S = 1.5
QUICK_BUDGET_S = 6.0
TUNE_FULL_S = 5
SOFTWARE_FPS = 50
KEEP_FPS = 95              # "keeps 100 fps": a measured AU rate at or above this
CACHE_SCHEMA = 1
ENCODER_OF = dict(_VENDOR_ENCODER)
# encoder preset per plan preset (exposed for the sender's encoder command; not applied by t2-a yet)
ENCODER_PRESET = {'latency': {'h264_nvenc': 'p1 ull', 'h264_qsv': 'low_delay_brc'},
                  'fps': {},
                  'quality': {'h264_nvenc': 'p4'}}


@dataclass
class Plan:
    """Contract 8. `pipelines` is the ordered `capture_base.Pipeline` list the sender walks."""
    preset: str
    pipelines: list
    fps: int
    mbit: float
    vbv_frames: int
    keyframe_s: int
    messages: List[str] = field(default_factory=list)
    encoder_preset: dict = field(default_factory=dict)
    source: str = 'static'          # 'static' | 'probe' | 'cache'
    measurements: dict = field(default_factory=dict)
    cache_key: str = ''
    # runtime state of the stage 6 policy, shared by every plan stepped from this one (not plain data)
    policy: Optional['StepPolicy'] = field(default=None, repr=False, compare=False)
    # lane u164-vbv: True = `vbv_frames` is the user's own (settings.json, the window's manual buffer) and sizes the
    # encoder buffer; False = the preset's number, the sender uses its default (250 ms of the bitrate, under 1 MiB)
    vbv_frames_set: bool = False

    def _policy(self):
        if self.policy is None:
            enc = self.pipelines[0].encoder if self.pipelines else None
            self.policy = StepPolicy(self.fps, self.mbit, encoder=enc)
        return self.policy

    def _at(self, fps, mbit, why):
        return replace(self, fps=int(fps), mbit=round(mbit, 2), messages=list(self.messages) + [why])

    def step_down(self, stats):
        """Stage 6 policy: a new plan one step lower (fps, then bitrate), or None. See `StepPolicy`."""
        r = self._policy().down(stats, self.fps, self.mbit)
        return None if r is None else self._at(*r)

    def step_up(self, stats):
        """One step back up after 60 s stable and a cool GPU, or None."""
        r = self._policy().up(stats, self.fps, self.mbit)
        return None if r is None else self._at(*r)

    # lane u164-smooth S1: the sender's session events (the policy is shared by every plan stepped from this one)
    def session_start(self, kind=None):
        """A new session of the sender: no fps step before its picture is confirmed and STEP_WARMUP_S."""
        self._policy().session_start(kind)

    def picture_confirmed(self):
        self._policy().picture_confirmed()

    def hold_steps(self, seconds=None):
        """Browser launch or full-screen change: windows of the next `seconds` (STEP_WARMUP_S) are not judged."""
        self._policy().hold_for(STEP_WARMUP_S if seconds is None else seconds, limited=True)

    def to_dict(self):
        from dataclasses import asdict
        d = asdict(replace(self, policy=None))
        d.pop('policy', None)
        return d


# Stage 6: step-down under load (decision; thresholds checked against the stage 7 table: the NVENC rows
# under game load ran 86.5 and 69.8 fps and reached 89 C, the QSV rows held 99.6 fps).
# - Window = one stats line of the session (3 s; a new window is seen when `sent_prev` changes). Paused
#   windows (heat or idle pause) neither count as low nor as stable.
# - Low = `send_fps` below 95 % of the current target (95 at 100 fps, 47.5 at 50 fps), 2 windows in a row. Since
#   1.6.7 (fix-a, below) that bar is only for x264, for a 360 session and for windows with late pictures.
#   With `--capture native` (`stats['capture_on_change']`) the helper makes a picture when the screen changes,
#   so a low rate alone is a quiet screen (10 a second on a still desktop). There a window is low only when
#   the rate is under 95 % AND the helper was busy: `stats['helper_busy']`, the share of the window it spent
#   making pictures (its STAT lines), is >= 85 %. Then it cannot make more pictures than it does, so the PC is the
#   limit. No reading (None) = not low: a quiet screen never steps down and never blocks a step up.
# - Hot = the encoder runs on an NVIDIA GPU (h264_nvenc, the only temperatures nvml gives) and its
#   hottest reading is >= 87 C. On QSV/AMF/x264 the game's RTX heat is not ours to fix: no trigger.
#   No readable temperature (empty dict, nvml missing, an error) = not hot and not blocking a step up
#   (fail open: the fps rule still works).
# - Down steps: 100 -> 50 fps (bitrate kept: preset cap), then bitrate x0.75. The one step below that is B-132's
#   30 fps for a capture that gives far fewer than 50 (STEP_EVEN_FPS): the link is never dropped by the policy. Heat
#   steps only where the fps falls (L39-1, `_fewer_frames_left`).
# - Up: after 60 s of good windows (not low as defined above, not paused) with the GPU <= 80 C or no
#   reading, one step back. Any change (down or up) waits 30 s after the previous one.
# - `idr_over_cap` (a new count since the last call; t2-a's send guard) steps the bitrate by 10 % at once,
#   fps kept and not limited by the 30 s rule (a goggles cap, not a comfort setting), never undone.
#   Floor: these steps stop at STEP_IDR_FLOOR (x0.5) of the level's bitrate; the step that reaches it says
#   so in its reason, later counts change nothing (lowest possible: base x0.75 x0.5).
STEP_LOW_FRAC = 0.95
STEP_BUSY_FRAC = 0.85
STEP_LOW_WINDOWS = 2
STEP_WINDOW_S = 3.0
STEP_HOT_C = 87
STEP_COOL_C = 80
STEP_STABLE_S = 60.0
STEP_MIN_GAP_S = 30.0
STEP_LOW_FPS = 50
STEP_MBIT_FACTOR = 0.75
STEP_IDR_FACTOR = 0.9
STEP_IDR_FLOOR = 0.5
# Lane u164-smooth (laptop run 2, 06.12: every 360 session stepped 100 -> 50 about 5 s after start, judged on
# the two windows of the browser launch; W0 then held 100.2 fps, late 0).
# - S1 warm-up: the fps rule ignores a window until the session's picture is confirmed (`picture_confirmed`) and
#   any window that began before a hold: STEP_WARMUP_S after `session_start` and after each `hold_for` (browser
#   launch, full-screen change). The temperature and the 1 MiB rules are not held.
# - S1: a 360 session (kind in SMOOTH_KINDS) needs STEP_LOW_WINDOWS_360 low windows in a row for a down step.
# - S3 bits before frames: a 360 session steps the bitrate x0.75 first, then 100 -> 50; step-up mirrors it.
STEP_WARMUP_S = 15.0
STEP_LOW_WINDOWS_360 = 4
STEP_REARM_MIN_S = 60.0
SMOOTH_KINDS = ('web360', 'play360')
# Lane u165-tune (Mac 1.6.4 testers in #153, 07.12: avfoundation sends a steady 89.5 at 100 asked, so 100 -> 50,
# 60 s later 50 -> 100, 30 s later down again: 3 downs and 2 ups in 5 min, each one an encoder restart).
# - A step up has failed when the next step down returns to the level it left within STEP_UP_HOLD_S, for low send
#   fps, and that level had been entered for low send fps as well (the same reason twice). Heat steps never count:
#   they keep their own 87/80 C hysteresis. The 30 s gap makes the earliest such down come 30 s after the up, so
#   the window is longer than that; 60 s = as long as the lower level had to prove itself (STEP_STABLE_S). A rate
#   that held a full minute and then dropped is a new load: that down is an ordinary one (and an up that held
#   clears the count of its level).
# - Lead decision m1 (review 36): after the first failed up one late try, STEP_RETRY_S after the failed down (a
#   single dip after a good up must not pin the lower level for a long session); after STEP_UP_TRIES failed ups no
#   step up returns to that level in this connection. The failing step-down's reason says which, in one line.
STEP_UP_HOLD_S = 60.0
STEP_RETRY_S = 300.0
# Lane fix-a of 1.6.7 (P-16, ten PCs in four days: 100 -> 50 on a healthy PC). ddagrab gives a picture when the screen
# changed and repeats the last one after a wait: 100 asked of an idle desktop gives 64/s (measured with the shipped
# ffmpeg), a menu or a game drawing less than 95/s stays under the bar as well. Nothing is late there, and half the
# rate or fewer bits make no game faster. So a desktop window on a hardware encoder is low only when
# - the rate is under STEP_FLOOR_FPS while more than STEP_LOW_FPS is asked (the step to 50 takes nothing away), or
# - it is under 95 % AND `stale_dropped` grew in that window (the sender or the link is late; a late ENCODER does
#   not show there, the default annexb framing counts a picture's age from the moment it was read).
# libx264 (fewer pictures do relieve the processor), QUEUED_GRABBERS and 360 sessions keep the 95 % bar. At 50 asked a low rate with
# nothing late is no reason for fewer bits, but it is not "stable" either: more pictures asked would bring none.
STEP_FLOOR_FPS = 55.0
# Review of fix-a: these grabbers are ffmpeg INPUTS. When the scale or the encoder is slower than the asked rate,
# ffmpeg's input queues stay full and every picture leaves old, with nothing counted as late. Measured (ffmpeg 9.1,
# an input paced like a grabber, an encoder able to do 58/s): 100 asked = 58/s, pictures 175 ms old; 50 asked =
# 50/s, 23 ms. ddagrab is a filter and has no such queue (26 against 29 ms). avfoundation is an input too, but its
# own steady 89.5/s (#153) is fine and must not step: its bar is STEP_MAC_FRAC (not measured on a Mac that is slow).
QUEUED_GRABBERS = ('gdigrab', 'x11grab', 'pipewire')
STEP_MAC_FRAC = 0.80
STEP_UP_TRIES = 2
# B-132 (1.10.4; a report of 1.10.0, Intel HD Graphics 5500, 4 threads): at 50 asked only 2.2 to 49 pictures a second
# came out of the capture and all of them were sent. The policy stood still there: 50 was the lowest rate of `steps()`,
# and at 50 a low rate with nothing late is no reason for fewer bits (fix-a above). An even 30 is better than that.
# The step to STEP_EVEN_FPS is no level of `steps()` (those tables stay as they are): it lowers only the rate, at the
# bitrate of the level it is at, because fewer bits make no capture faster. It is taken only when
# - a desktop session runs at STEP_LOW_FPS with a grabber of EVEN_GRABBERS: these give the asked rate on a still screen
#   too, so a low rate is a slow capture. The native helper and pipewire give a picture when the screen changes; the
#   others and the 360 sessions keep today's steps (not measured);
# - `stats['captured_fps']`, the pictures out of ffmpeg before the sender or the link can lose one (its capture and its
#   encoder cannot be told apart, so the sentence names both), was under
#   STEP_EVEN_FRAC of 50 in STEP_EVEN_WINDOWS judged windows in a row, one of them excepted (18 s: a level that loads
#   or a change to full screen is over by then), and under STEP_EVEN_FLOOR on average. As with STEP_FLOOR_FPS the step
#   then takes nothing away: a steady 34 or 40 stays at 50.
# 30 and not 25 or 33: it is the rate Goggles 3 took in live runs (eyepiece_pc.PROVEN_RATES; docs/wip/train-164/
# u164-hz.md, A3). A picture leaves when the next one is there, so at 30 it waits 33 ms instead of 20 (M2 there): no
# step for a PC that can do more. A smaller picture is no step either: the panel has no scaler, the stream is always
# 1920x1080 (docs/ARCHITECTURE.md). Back up by the rules of `up`. Not checked on an Intel HD 5500 and not on goggles.
STEP_EVEN_FPS = 30
STEP_EVEN_FRAC = 0.80
STEP_EVEN_FLOOR = 33.0
STEP_EVEN_WINDOWS = 6
EVEN_GRABBERS = ('ddagrab', 'gdigrab')
EVEN = 'even'               # its key where the policy keeps numbers per level


def _default_temps():
    # cached: the policy runs on the frame-sending thread, NVML may take up to gpu_probe.BUDGET_S
    try:
        import gpu_probe
        return gpu_probe.cached_temps()
    except Exception:
        return {}


class StepPolicy:
    """State of the step-down/step-up policy across one session. `temps` -> {gpu name: C};
    `clock` -> seconds. Both injectable for tests."""

    def __init__(self, base_fps, base_mbit, encoder=None, temps=None, clock=None):
        import time
        self.base_fps, self.base_mbit, self.encoder = int(base_fps), float(base_mbit), encoder
        self.temps = temps or _default_temps
        self.clock = clock or time.monotonic
        self.level = 0              # 0 = base, 1 = first step, 2 = second step
        self.idr_factor = 1.0
        self.last_change = None
        self.low_windows = 0
        self.stable_since = None
        self.window_id = object()
        self.window_t = None
        self.idr_seen = 0
        self.hot = False
        self.temp = None
        self.on_change = False      # the last window came from a capture that follows the screen (native helper)
        self.kind = 'desktop'       # S1/S3: 'web360' | 'play360' = a 360 session (set by session_start)
        self.picture = True         # S1: False from session_start until picture_confirmed (no call = old rule)
        self.hold_until = None      # S1: a window that began before this clock time is not judged
        self.rearmed_at = None      # m: clock time of the last limited re-arm
        self.low_rates = []         # S2: send fps of the current run of low windows
        self.low_bar, self.low_late = 0.0, False     # fix-a: the bar of the last judged window; late pictures in it
        self.stale_seen = 0         # fix-a: `stale_dropped` at the last window
        self.entered_by = {}        # u165-tune: level -> 'low' | 'heat', why the last step down reached it
        self.last_up = None         # u165-tune: (clock time, level it left) of the last step up
        self.up_fails = {}          # u165-tune: level -> failed step ups to it in a row (STEP_UP_TRIES pins it)
        self.retry_at = {}          # u165-tune: level -> clock time of its late try (STEP_RETRY_S)
        self.even = False           # B-132: at STEP_EVEN_FPS, on top of `level`
        self.captured = []          # B-132: `captured_fps` of the last STEP_EVEN_WINDOWS judged windows at 50 asked

    @property
    def smooth360(self):
        return self.kind in SMOOTH_KINDS

    def session_start(self, kind=None, now=None):
        """S1: a new streaming session (the sender's `session()`): windows are not judged until
        `picture_confirmed()` nor during STEP_WARMUP_S. `kind` 'web360'/'play360' = a 360 session."""
        if kind:
            self.kind = str(kind)
        self.picture = False
        # u165-tune m2: the failed-up count stays: in-process `session()` re-entries are capture-pipeline restarts of
        # the same connection (eyepiece_pc `_stream_one`, reason 'restart'); a reconnect builds a new plan and policy
        self.hold_for(STEP_WARMUP_S, now)

    def picture_confirmed(self, now=None):
        """S1: the goggles show the session's picture; a window that began before now is still not judged."""
        if not self.picture:
            self.picture = True
            self.hold(self.clock() if now is None else now)

    def hold_for(self, seconds=STEP_WARMUP_S, now=None, limited=False):
        """S1: `hold(now + seconds)` (browser launch, full-screen change). `limited` (m): such a re-arm happens
        at most once per STEP_REARM_MIN_S, so a flapping page cannot hold the fps rule for ever."""
        now = self.clock() if now is None else now
        if limited:
            if self.rearmed_at is not None and now - self.rearmed_at < STEP_REARM_MIN_S:
                return
            self.rearmed_at = now
        self.hold(now + float(seconds))

    def hold(self, until):
        """S1: a window that began before clock time `until` neither counts as low nor as stable; the run of
        low windows starts again. A later hold wins, an earlier one changes nothing."""
        if self.hold_until is None or until > self.hold_until:
            self.hold_until = float(until)
        self.low_windows, self.stable_since, self.low_rates, self.captured = 0, None, [], []

    def _held(self, now):
        return not self.picture or (self.hold_until is not None and now - STEP_WINDOW_S < self.hold_until)

    def low_needed(self):
        return STEP_LOW_WINDOWS_360 if self.smooth360 else STEP_LOW_WINDOWS

    def steps(self):
        """[(fps, mbit)] per level, before the IDR factor. Desktop: fps first, then bitrate; a 360 session
        (S3): bitrate first, then fps."""
        out = [(self.base_fps, self.base_mbit)]
        if self.base_fps > STEP_LOW_FPS:
            if self.smooth360:
                out.append((self.base_fps, self.base_mbit * STEP_MBIT_FACTOR))
            else:
                out.append((STEP_LOW_FPS, self.base_mbit))
        out.append((min(self.base_fps, STEP_LOW_FPS), self.base_mbit * STEP_MBIT_FACTOR))
        return out

    def numbers(self, level=None):
        fps, mbit = self.steps()[self.level if level is None else level]
        if self.even and level is None:
            fps = min(fps, STEP_EVEN_FPS)
        return fps, mbit * self.idr_factor

    def _read_temp(self):
        if self.encoder not in (None, 'h264_nvenc'):
            return None
        try:
            t = self.temps() or {}
            vals = [float(v) for v in t.values() if v is not None]
        except Exception:
            return None
        return max(vals) if vals else None

    def _late(self, stats):
        """fix-a: True when pictures were dropped as late since the last window (a new encoder starts the count at 0)."""
        n = int(stats.get('stale_dropped') or 0)
        seen, self.stale_seen = self.stale_seen, n
        return n > (seen if n >= seen else 0)

    def _bar(self, fps, late, encoder, capture=None):
        """fix-a: the send rate under which a window is low (0 = no rate is)."""
        if late or self.smooth360 or encoder == 'libx264' or capture in QUEUED_GRABBERS:
            return STEP_LOW_FRAC * fps
        if fps <= STEP_LOW_FPS:
            return 0.0
        return STEP_MAC_FRAC * fps if capture == 'avfoundation' else min(STEP_LOW_FRAC * fps, STEP_FLOOR_FPS)

    def _observe(self, stats, fps):
        """Count a new window from `stats`; returns True when one was seen."""
        now = self.clock()
        wid = stats.get('sent_prev')
        if wid is None:
            if self.window_t is not None and now - self.window_t < STEP_WINDOW_S:
                return False
        elif wid == self.window_id:
            return False
        if stats.get('send_fps') is None:
            return False
        self.window_id, self.window_t = wid, now
        self.temp = self._read_temp()
        self.hot = self.temp is not None and self.temp >= STEP_HOT_C
        good_temp = self.temp is None or self.temp <= STEP_COOL_C
        late = self._late(stats)
        if stats.get('paused') or self._held(now):
            self.low_windows, self.stable_since, self.low_rates, self.captured = 0, None, [], []
            return True
        got = stats.get('captured_fps')
        if got is None or fps != STEP_LOW_FPS or self.smooth360 or stats.get('capture') not in EVEN_GRABBERS:
            self.captured = []
        else:
            self.captured = (self.captured + [float(got)])[-STEP_EVEN_WINDOWS:]
        rate = float(stats['send_fps'])
        self.on_change = bool(stats.get('capture_on_change'))
        if self.on_change:              # native helper: says itself whether it is the limit
            busy = stats.get('helper_busy')
            bar = STEP_LOW_FRAC * fps if busy is not None and float(busy) >= STEP_BUSY_FRAC else 0.0
        else:
            # the encoder in use: the sender may be on x264 after the plan's first choice did not open
            bar = self._bar(fps, late, stats.get('encoder') or self.encoder, stats.get('capture'))
        low = rate < bar
        if low:
            self.low_bar, self.low_late = bar, late
        self.low_windows = self.low_windows + 1 if low else 0
        self.low_rates = (self.low_rates + [rate]) if low else []
        if low or not good_temp or (not self.on_change and fps <= STEP_LOW_FPS and rate < STEP_LOW_FRAC * fps):
            self.stable_since = None
        elif self.stable_since is None:
            self.stable_since = now
        return True

    def _fewer_frames_left(self):
        """L39-1: heat steps only to a level with fewer pictures (M1: heat is relieved by fewer frames, not by
        bitrate). At the lowest fps a heat window makes no step: on the owner's hybrid laptop (RTX 3070 Laptop,
        Liftoff, NVENC) the RTX read 95-96 C before and after both heat steps, each step froze the goggles for
        about 1.5 s (encoder restart), and the bitrate step left 30 Mbit/s set at 10-14 Mbit/s real."""
        steps = self.steps()
        return any(f < steps[self.level][0] for f, _ in steps[self.level + 1:])

    def _gap_ok(self):
        return self.last_change is None or self.clock() - self.last_change >= STEP_MIN_GAP_S

    def _changed(self):
        self.last_change = self.clock()
        self.low_windows, self.stable_since, self.captured = 0, None, []

    def _capture_short(self):
        """B-132: True when the capture gave far fewer than the 50 asked in the last STEP_EVEN_WINDOWS windows."""
        c = self.captured
        return (not self.even and len(c) == STEP_EVEN_WINDOWS and sum(c) / len(c) < STEP_EVEN_FLOOR
                and sum(r < STEP_EVEN_FRAC * STEP_LOW_FPS for r in c) >= STEP_EVEN_WINDOWS - 1)

    @staticmethod
    def _above(rung):
        """The key of what a step up from `rung` (a level, or EVEN) returns to, in `up_fails` and `retry_at`."""
        return rung if rung == EVEN else rung - 1

    def _entered(self, rung, why):
        """u165-tune: a step down reached `rung` (a level, or EVEN) for `why` ('low' | 'heat') -> how many step ups from
        it have failed in a row, the last one with this step down (0 = this is an ordinary step down)."""
        up, now = self.last_up, self.clock()
        # the last step up left `rung` and what it came back to did not hold for the same reason
        failed = (why != 'heat' and up is not None and up[1] == rung and now - up[0] <= STEP_UP_HOLD_S
                  and self.entered_by.get(rung) == 'low')
        if up is not None and now - up[0] > STEP_UP_HOLD_S:
            self.up_fails.pop(self._above(up[1]), None)     # that up held: a later failure starts the count again
        self.entered_by[rung] = why
        self.last_up = None
        if not failed:
            return 0
        over = self._above(rung)
        self.up_fails[over] = self.up_fails.get(over, 0) + 1
        self.retry_at[over] = now + STEP_RETRY_S
        return self.up_fails[over]

    @staticmethod
    def _fail_note(fails, was, stay):
        if not fails:
            return ''
        return ('; %s did not hold; next try in %.0f min' % (was, STEP_RETRY_S / 60) if fails < STEP_UP_TRIES
                else '; %s did not hold twice, staying at %s for this connection' % (was, stay))

    def _down_even(self):
        """B-132: 50 -> STEP_EVEN_FPS at the same bitrate -> (fps, mbit, reason). gui/stream.py CAPTURE_LOW_LINE reads
        the reason for the window."""
        rate = sum(self.captured) / len(self.captured)
        self.even = True
        fails = self._entered(EVEN, 'low')
        self._changed()
        nf, nm = self.numbers()
        note = self._fail_note(fails, '%d fps' % STEP_LOW_FPS, '%d fps' % nf)
        return nf, nm, ('step-down: capturing and encoding the screen gave only %.1f of %d pictures a second over %d windows of '
                        '%.0f s, an even %d looks smoother; fps %d to %d%s -> %d fps %.1f Mbit/s'
                        % (rate, STEP_LOW_FPS, STEP_EVEN_WINDOWS, STEP_WINDOW_S, nf, STEP_LOW_FPS, nf, note, nf, nm))

    def down(self, stats, fps, mbit):
        """-> (fps, mbit, reason) or None."""
        over = int(stats.get('idr_over_cap') or 0)
        if over > self.idr_seen:
            self.idr_seen = over
            if self.idr_factor <= STEP_IDR_FLOOR:
                return None          # at the floor: said once when it was reached, no further step
            self.idr_factor = max(self.idr_factor * STEP_IDR_FACTOR, STEP_IDR_FLOOR)
            self._changed()
            nf, nm = self.numbers()
            if self.idr_factor <= STEP_IDR_FLOOR:
                return nf, nm, ('step-down: picture over the 1 MiB cap, bitrate -> %.1f Mbit/s: the floor '
                                '(x%.1f), no further bitrate step for big pictures' % (nm, STEP_IDR_FLOOR))
            return nf, nm, 'step-down: picture over the 1 MiB cap, bitrate -10 %% -> %.1f Mbit/s' % nm
        self._observe(stats, fps)
        if not self._gap_ok():
            return None
        if self._capture_short():
            return self._down_even()
        if self.level >= len(self.steps()) - 1:
            return None
        need = self.low_needed()
        heat = False
        if self.low_windows >= need:
            rates = self.low_rates[-need:] or [0.0]
            # S2: the measured rate against the bar, the windows, the GPU when read (NVENC only)
            why = 'low send fps %.1f/%.0f%s over %d windows of %.0f s' % (
                sum(rates) / len(rates), self.low_bar, ' with late pictures' if self.low_late else '', need,
                STEP_WINDOW_S)
            if self.on_change:      # native helper: a low rate counts only while the helper is busy
                why += ', the capture helper busy (>= %.0f %% of the time)' % (STEP_BUSY_FRAC * 100)
            if self.temp is not None:
                why += ', GPU %.0f C' % self.temp
        elif self.hot and self._fewer_frames_left():
            why = 'temperature %.0f C (GPU, >= %d C)' % (self.temp, STEP_HOT_C)
            heat = True
        else:
            return None
        of, om = self.numbers()
        self.level += 1
        if heat:
            # u164-smooth M1: heat is relieved by fewer frames, not by bitrate: the first level with a lower fps
            steps = self.steps()
            while self.level < len(steps) - 1 and steps[self.level][0] >= of:
                self.level += 1
        fails = self._entered(self.level, 'heat' if heat else 'low')
        self._changed()
        nf, nm = self.numbers()
        what = ('bitrate x%.2f' % STEP_MBIT_FACTOR) if nf == of else ('fps %d to %d' % (of, nf))
        what += self._fail_note(fails, *(('%d fps' % of, '%d fps' % nf) if nf != of else
                                         ('%.1f Mbit/s' % om, '%.1f Mbit/s' % nm)))
        return nf, nm, 'step-down: %s; %s -> %d fps %.1f Mbit/s' % (why, what, nf, nm)

    def up(self, stats, fps, mbit):
        """-> (fps, mbit, reason) or None."""
        self._observe(stats, fps)
        if not (self.level or self.even) or not self._gap_ok() or self.stable_since is None:
            return None
        left = EVEN if self.even else self.level         # B-132: first back from 30 to 50, then the levels
        over = self._above(left)
        fails = self.up_fails.get(over, 0)               # u165-tune: failed ups to that level in a row
        if fails >= STEP_UP_TRIES or (fails and self.clock() < self.retry_at.get(over, 0.0)):
            return None
        if self.clock() - self.stable_since < STEP_STABLE_S:
            return None
        if self.even:
            self.even = False
        else:
            self.level -= 1
        self._changed()
        self.last_up = (self.clock(), left)
        nf, nm = self.numbers()
        return nf, nm, 'step-up: %.0f s stable, GPU %s -> %d fps %.1f Mbit/s' % (
            STEP_STABLE_S, 'no reading' if self.temp is None else '%.0f C' % self.temp, nf, nm)


def _pkey(p):
    """Stable key of a pipeline in measurements and the cache (no LUID, no monitor: those are in the key)."""
    return '%s|%s|%s' % (p.capture, p.scale, p.encoder)


def _hw(analysis):
    return [a for a in (analysis or {}).get('adapters') or ()
            if not a.get('software') and a.get('vendor') in ENCODER_OF]


def topology(analysis, monitor=None):
    """{'monitor', 'owner' (adapter drawing that monitor), 'game' (the GPU a game runs on), 'hybrid'}."""
    try:
        m = resolve_monitor(analysis or {}, monitor)
    except MonitorNotFound:
        m = None                     # the sender reports an unknown monitor itself (exit 2)
    adapters = _hw(analysis)
    owner = next((a for a in adapters if m is not None and a.get('index') == m.get('adapter_index')), None)
    discrete = [a for a in adapters if a.get('vendor') in ('nvidia', 'amd')]
    game = next((a for a in discrete if a is not owner), None)
    if game is None and owner is not None and owner.get('vendor') in ('nvidia', 'amd'):
        game = owner
    hybrid = bool(owner and owner.get('vendor') == 'intel' and any(not a.get('outputs') for a in discrete))
    return {'monitor': m, 'owner': owner, 'game': game, 'hybrid': hybrid}


def candidates(analysis, options=None):
    """Static order: owner encoder zero-copy -> other GPUs with owner-side scale -> x264 at 50 fps.

    Windows only; other systems return [] (the sender keeps its own order). A manual encoder or capture
    keeps only the matching candidates (a capture other than ddagrab has no GPU scale: CPU path)."""
    from capture_base import SCALE_CPU, SCALE_GPU, SCALE_OWNER, Pipeline
    o = options or Options()
    if (analysis or {}).get('platform', 'windows') != 'windows':
        return []
    t = topology(analysis, o.monitor)
    m = t['monitor'] or {}
    idx = int(m.get('ddagrab_output_idx', m.get('output_index')) or 0)
    owner = t['owner']
    out = []
    if owner is not None:
        out.append(Pipeline('ddagrab', SCALE_GPU, ENCODER_OF[owner['vendor']], owner.get('luid') or '', idx))
        for a in _hw(analysis):
            enc = ENCODER_OF[a['vendor']]
            if a is owner or any(p.encoder == enc for p in out):
                continue
            out.append(Pipeline('ddagrab', SCALE_OWNER + owner['vendor'], enc, a.get('luid') or '', idx))
    out.append(Pipeline('ddagrab', SCALE_CPU, 'libx264', '', idx))
    if o.capture and o.capture != 'ddagrab':
        seen, cpu = set(), []
        for p in out:
            if p.encoder not in seen:
                seen.add(p.encoder)
                cpu.append(Pipeline(o.capture, SCALE_CPU, p.encoder, p.adapter_luid, idx))
        out = cpu
    if o.encoder:
        out = [p for p in out if p.encoder == o.encoder] or [Pipeline(o.capture or 'ddagrab', SCALE_CPU,
                                                                     o.encoder, '', idx)]
    return out


def _on_game(p, t):
    g = t['game']
    return bool(g) and p.encoder != 'libx264' and p.encoder == ENCODER_OF.get(g.get('vendor'))


def order(cands, preset, t, measured=None):
    """Sort candidates by the preset's rule; without measurements the static rule of each preset.

    latency: lowest measured latency p95 (`--tune-full`), unknown after known, else the static order;
    fps: not on the game's GPU first, then the highest AU rate; quality: keeps 100 fps first, NVENC (p4)
    first, then the highest AU rate. Candidates that failed to open go last; x264 is always last."""
    measured = measured or {}
    inf = float('inf')

    def key(item):
        i, p = item
        r = measured.get(_pkey(p)) or {}
        failed = r.get('ok') is False
        x264 = p.encoder == 'libx264'
        rate = r.get('au_fps') or 0
        if preset == 'latency':
            lat = r.get('lat_p95_ms')
            return (failed, x264, lat if lat is not None else inf, i)
        if preset == 'quality':
            keeps = rate >= KEEP_FPS if r else True
            return (failed, x264, not keeps, p.encoder != 'h264_nvenc', -rate, i)
        return (failed, x264, _on_game(p, t), -rate, i)
    return [p for _, p in sorted(enumerate(cands), key=key)]


def ffmpeg_identity(ffmpeg):
    """'ffmpeg.exe:<size>:<mtime>' of the ffmpeg in use; '' when unknown. No process is started."""
    import os
    try:
        st = os.stat(ffmpeg)
        return '%s:%d:%d' % (os.path.basename(str(ffmpeg)).lower(), st.st_size, int(st.st_mtime))
    except (OSError, TypeError, ValueError):
        return ''


def _find_ffmpeg():
    import shutil
    import sys
    for name in ('eyepiece_pc', '__main__'):
        fn = getattr(sys.modules.get(name), 'find_ffmpeg', None)
        if fn is not None:
            try:
                return fn(None)
            except (SystemExit, Exception):
                return None
    return shutil.which('ffmpeg')


def cache_key(analysis, monitor=None, ffmpeg_id=''):
    import hashlib
    import json
    m = topology(analysis, monitor)['monitor'] or {}
    parts = {'adapters': [[a.get('vendor_id'), a.get('name'), a.get('driver') or ''] for a in _hw(analysis)],
             'monitor': [m.get('name'), m.get('width'), m.get('height'), m.get('refresh_hz')],
             'ffmpeg': ffmpeg_id or ''}
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode('utf-8')).hexdigest()[:20]


def cache_path():
    """The settings file: the cache is its `tuning_cache` section (stage 8, settings.json schema 1)."""
    import settings
    return settings.settings_path()


def load_cache(path=None):
    """{'schema': 1, 'entries': {key: {...}}} from settings.json; missing or corrupt -> empty cache."""
    import settings
    return {'schema': CACHE_SCHEMA, 'entries': settings.load(path or cache_path())['tuning_cache']}


def save_cache(cache, path=None):
    """Atomic write of the cache into settings.json; the window's options in the file stay. False, never raises."""
    import settings
    entries = dict((cache or {}).get('entries') or {})

    def put(data):
        data['tuning_cache'] = entries
    return settings.update(put, path or cache_path())


def options_from_settings(options, path=None, log=None):
    """`options` with the settings.json options filled in where the command line left None (CLI wins)."""
    import dataclasses
    import settings
    data = settings.load(path or cache_path(), log)
    merged = settings.merge_options(data['options'], dataclasses.asdict(options))
    return dataclasses.replace(options, **merged), data


def quick_probe(cands, probe, seconds=QUICK_PROBE_S, budget=QUICK_BUDGET_S, clock=None):
    """Run `probe(pipeline, seconds) -> {ok, au_fps, cpu_ms_per_frame, largest_idr, gpu_temp_c, error}`
    on each candidate while the whole run stays inside `budget`; returns {pipeline key: result}."""
    import time
    clock = clock or time.monotonic
    t0 = clock()
    out = {}
    for p in cands:
        if clock() - t0 + seconds > budget:
            break
        try:
            r = dict(probe(p, seconds) or {})
        except Exception as e:   # one failing candidate never stops the plan
            r = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
        r.setdefault('ok', bool(r.get('au_fps')))
        out[_pkey(p)] = r
    return out


def latprobe_measure(ffmpeg, fps, mbit, keyframe_s):
    """The real `--tune-full` measure: t2-c's `latprobe.measure(command, seconds, target='fake')`."""
    def measure(pipeline, seconds=TUNE_FULL_S, target='fake'):
        import sys
        from pathlib import Path
        tools = Path(__file__).resolve().parent.parent / 'tools' / 'latprobe'
        if str(tools) not in sys.path:
            sys.path.insert(0, str(tools))
        import latprobe
        from capture_win import WindowsBackend
        rate = SOFTWARE_FPS if pipeline.encoder == 'libx264' else fps
        cmd = WindowsBackend().command(pipeline, dict(ffmpeg=ffmpeg, fps=rate, mbit=mbit, keyframe_s=keyframe_s))
        return latprobe.measure(cmd, seconds=seconds, target=target, fps=rate, ffmpeg=ffmpeg)
    return measure


_TUNED = {}     # (settings file, cache key) -> entry measured by `--tune-full` in this process (never twice)


def tune_full(cands, measure, measured=None, seconds=TUNE_FULL_S, progress=None):
    """Latency p95 per candidate (marker strip in the top-left corner: never at a normal start).

    `progress(line)` is called between two candidates. The launcher runs this before any goggles contact
    (review bb r1 M1); a caller with a receiver up must not call it (no hard end per candidate here)."""
    out = {k: dict(v) for k, v in (measured or {}).items()}
    for n, p in enumerate(cands, 1):
        if progress is not None and n > 1:
            try:
                progress('Measuring the latency: candidate %d of %d (%s)...' % (n, len(cands), p.encoder))
            except Exception:
                pass
        r = out.setdefault(_pkey(p), {})
        if r.get('ok') is False:
            continue                 # did not open in the quick probe
        try:
            res = measure(p, seconds=seconds, target='fake') or {}
            a = res.get('A') or {}
            r['lat_p95_ms'] = a.get('p95')
            r['ok'] = a.get('p95') is not None
            for k in ('au_fps', 'send_fps', 'fps'):
                if res.get(k) and not r.get('au_fps'):
                    r['au_fps'] = res[k]
        except Exception as e:
            r.update(ok=False, error='%s: %s' % (type(e).__name__, str(e)[:200]))
    return out


def _probe_results(measured, cands):
    """Per encoder {ok, error} for `explain` (best entry of that encoder)."""
    res = {}
    for p in cands:
        r = measured.get(_pkey(p))
        if r is None or p.encoder == 'libx264':
            continue
        if res.get(p.encoder, {}).get('ok'):
            continue
        res[p.encoder] = {'ok': bool(r.get('ok')), 'error': r.get('error') or ''}
    return res


def plan(analysis, options=None, probe=None, measure=None, cache=None, cache_file=None, ffmpeg=None,
         clock=None, progress=None):
    """Contract 8: the ordered pipelines and the encoder numbers for this PC and preset.

    A cache hit (same adapters, drivers, monitor, ffmpeg) skips every probe. Otherwise `probe` (if given)
    measures inside QUICK_BUDGET_S, and `options.tune_full` adds the latency of each candidate through
    `measure` (default: `latprobe.measure`, target fake); measured results are written to the cache.
    Without measurements the preset's static order is used."""
    o = options or Options()
    file_notes = []
    if cache is None:                    # one read of settings.json: the window's options (CLI wins) + the cache
        o, data = options_from_settings(o, cache_file, log=file_notes.append)
        cache = {'schema': CACHE_SCHEMA, 'entries': data['tuning_cache']}
    analysis = analysis or {}
    t = topology(analysis, o.monitor)
    lim = limits(o, hybrid=t['hybrid'])
    preset = lim.preset
    cands = candidates(analysis, o)
    if ffmpeg is None:                   # always: a normal start must find the key `--tune-full` wrote
        ffmpeg = _find_ffmpeg()
    key = cache_key(analysis, o.monitor, ffmpeg_identity(ffmpeg))
    # `--tune-full` measures once per process: a redeploy round reads what this process measured
    if not o.tune_full:
        entry = (cache.get('entries') or {}).get(key)
    else:
        entry = _TUNED.get((str(cache_file or cache_path()), key))
    measured, source = {}, 'static'
    if entry and entry.get('measurements'):
        measured, source = entry['measurements'], 'cache'
    elif cands and (probe is not None or o.tune_full):
        if probe is not None:
            measured = quick_probe(cands, probe, clock=clock)
        if o.tune_full:
            measured = tune_full(cands, measure or latprobe_measure(ffmpeg, lim.fps, lim.mbit, lim.keyframe_s),
                                 measured, progress=progress)
        source = 'probe'
        cache.setdefault('schema', CACHE_SCHEMA)
        cache.setdefault('entries', {})[key] = {'measurements': measured, 'mbit': lim.mbit}
        if o.tune_full:
            _TUNED[(str(cache_file or cache_path()), key)] = cache['entries'][key]
        save_cache(cache, cache_file)

    ordered = order(cands, preset, t, measured)
    fps, mbit = lim.fps, lim.mbit
    first = ordered[0] if ordered else None
    r = measured.get(_pkey(first)) if first is not None else None
    if first is not None and first.encoder == 'libx264':
        fps = min(fps, SOFTWARE_FPS)
    elif r and preset == 'fps' and not o.fps and (r.get('au_fps') or 0) < KEEP_FPS and r.get('ok'):
        fps = SOFTWARE_FPS                       # "100, 50 when short"
    if r and r.get('largest_idr'):
        probed = (entry or {}).get('mbit') or lim.mbit
        mbit = fit_start_bitrate(mbit, lambda rate: r['largest_idr'] * rate / probed)

    msgs = file_notes + list(lim.notes)
    selected = {'encoder': first.encoder, 'monitor': (t['monitor'] or {}).get('index')} if first else None
    msgs += explain(analysis, _probe_results(measured, cands), selected)
    if (first is not None and preset == 'quality' and source == 'static' and t['hybrid']
            and first.encoder != ENCODER_OF.get((t['owner'] or {}).get('vendor'))):
        # stage 7 table: NVENC on a hybrid laptop ran 71-72 fps idle, 70-87 under load (review bb r1 #4)
        msgs.append('Quality encodes on a GPU without a monitor here; this is not measured on this PC and may '
                    'run under 100 fps (the program then steps down to 50 fps). `--tune-full` measures it.')
    if first is not None:
        how = {'static': 'fixed order; `--tune-full` measures this PC', 'probe': 'measured now',
               'cache': 'measured earlier on this PC'}[source]
        msgs.append('Automatic tuning: %s preset, %d fps %g Mbit/s, first try %s (%s).'
                    % (preset, fps, round(mbit, 1), first.encoder, how))
    return Plan(preset=preset, pipelines=ordered, fps=int(fps), mbit=round(mbit, 2), vbv_frames=lim.vbv_frames,
                keyframe_s=lim.keyframe_s, messages=msgs,
                encoder_preset=dict(ENCODER_PRESET.get(preset, {})), source=source, measurements=measured,
                cache_key=key, vbv_frames_set=bool(o.vbv_frames))
