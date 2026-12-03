"""Capture backend `pipe360` (contract 15, lane t5-a stage 5): the 360 player is the frame source.

Instead of a screen grabber, ffmpeg reads raw NV12 1920x1080 frames on stdin (`Player360.input_args()`), and
encodes them with the same encoder arguments as the desktop. The probe of an encoder uses ffmpeg's own test
picture (the sender passes source 'test'), so no grabber and no player run while the encoders are tried.
Capture-only fields (`monitor`, `scale`, zero-copy `adapter_luid`) do not apply; the framing is Annex-B and the
pts of each access unit is the moment the player rendered that view (`RenderPts`, contract 7).
"""
from capture_base import CaptureBackend, Pipeline

PIPE360 = 'pipe360'
RENDER_CLOCK = 'render360'     # stats['capture_clock'] while the player is the source: a trusted capture time


class Pipe360Backend(CaptureBackend):
    name = PIPE360
    framing = 'annexb'

    def candidates(self, analysis):
        a = analysis
        encoders = [a.want_encoder] if a.want_encoder else a.encoders
        for encoder in encoders:
            if a.check_adapters and not a.want_encoder and not a.encoder_possible(encoder):
                a.log('  skip %-10s: no %s graphics adapter'
                      % (encoder, getattr(a, 'vendors', {}).get(encoder, 'matching')))
                continue
            fps = a.software_fps if encoder == 'libx264' else 100
            ok, err = a.probe(PIPE360, encoder, fps, False)
            a.log('  try %-8s + %-10s: %s' % (PIPE360, encoder, 'ok' if ok else 'no (%s)' % (err[:160] or 'failed')))
            if ok:
                yield Pipeline(capture=PIPE360, scale='', encoder=encoder, framing='annexb')

    def command(self, pipeline, options):
        import eyepiece_pc
        o = dict(options)
        return eyepiece_pc.encoder_command(
            o['ffmpeg'], 'desktop', o['fps'], o['mbit'], 0, o['keyframe_s'], frames=o.get('frames', 0),
            encoder=pipeline.encoder, capture=PIPE360, out=o.get('out', 'pipe:1'),
            x264_threads=o.get('x264_threads', 1), framing='annexb', pipe_input=o['pipe_input'])


class RenderPts:
    """pts of the n-th access unit = `player.capture_time(n)` (perf_counter us of that render), kept strictly
    increasing by `clock` (an annexb.PtsClock). One frame in, one access unit out (vfr, no B-frames); a frame
    whose time is not known yet (or too old for the ring) gets the read time instead."""

    def __init__(self, player, clock):
        self.player = player
        self.clock = clock
        self.n = 0
        self.fallbacks = 0

    def next(self):
        n = self.n
        self.n += 1
        t = self.player.capture_time(n)
        if t is None:
            self.fallbacks += 1
            return self.clock.next()
        return self.clock.at(t)

    def at(self, t_us):
        return self.clock.at(t_us)
