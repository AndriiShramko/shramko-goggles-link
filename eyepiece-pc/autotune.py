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
