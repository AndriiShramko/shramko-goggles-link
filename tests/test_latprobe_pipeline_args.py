"""t2-c stage 2w: latprobe measures the pipeline as the product builds it.

The command for each key set equals eyepiece_pc.encoder_command with the same arguments (G9 needs no
scratch wrapper), the CLI keys --gpu-path/--owner-scale/--framing reach it, and a run dir written by the
sender (RunDirWriter, an flv run: wire pts = capture time, not the send time) is analysed.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'latprobe'))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))

import capture_base  # noqa: E402
import eyepiece_pc  # noqa: E402
import latprobe  # noqa: E402
from analyze import analyze_run  # noqa: E402

KEYS = [
    dict(),
    dict(gpu_path=True),
    dict(owner_scale='intel'),
    dict(owner_scale='nvidia', encoder='h264_nvenc'),
    dict(framing='flv', stamp_epoch=1700000000),
    dict(gpu_path=True, framing='flv', stamp_epoch=1700000000),
    dict(encoder='libx264', owner_scale='intel', framing='flv', stamp_epoch=5),
]


def reference(**kw):
    kw = dict(kw)
    encoder = kw.pop('encoder', 'h264_nvenc')
    return eyepiece_pc.encoder_command('ff', 'desktop', 100, 40.0, 0, 1.0, encoder=encoder, capture='ddagrab', **kw)


@pytest.mark.parametrize('kw', KEYS)
def test_arguments_equal_encoder_command(kw):
    got = latprobe.product_pipeline('ff', **kw)
    assert got == reference(**kw)


def test_keys_change_the_command():
    base = latprobe.product_pipeline('ff')
    assert latprobe.product_pipeline('ff', gpu_path=True) != base
    assert latprobe.product_pipeline('ff', framing='flv', stamp_epoch=1) != base
    assert 'flv' in latprobe.product_pipeline('ff', framing='flv', stamp_epoch=1)


@pytest.mark.parametrize('scale,enc,framing', [
    (capture_base.SCALE_CPU, 'h264_nvenc', 'annexb'),
    (capture_base.SCALE_GPU, 'h264_nvenc', 'flv'),
    (capture_base.SCALE_OWNER + 'intel', 'h264_nvenc', 'annexb'),
])
def test_contract6_pipeline_object(scale, enc, framing):
    pl = capture_base.Pipeline(capture='ddagrab', scale=scale, encoder=enc, monitor=2, framing=framing)
    got = latprobe.product_pipeline('ff', stamp_epoch=7, pipeline=pl)
    want = eyepiece_pc.encoder_command('ff', 'desktop', 100, 40.0, 2, 1.0, encoder=enc, capture='ddagrab',
                                       gpu_path=pl.gpu_path, owner_scale=pl.owner_scale, framing=framing,
                                       stamp_epoch=7)
    assert got == want


@pytest.mark.parametrize('argv,kw', [
    ([], dict()),
    (['--gpu-path'], dict(gpu_path=True)),
    (['--owner-scale', 'intel'], dict(owner_scale='intel')),
    (['--framing', 'flv'], dict(framing='flv')),
    (['--gpu-path', '--framing', 'flv'], dict(gpu_path=True, framing='flv')),
])
def test_cli_keys_reach_the_command(monkeypatch, argv, kw):
    seen = {}

    def fake_measure(pipe, seconds, target, **k):
        seen.update(cmd=pipe, **k)
        return {'A': {'p50': 1.0, 'p95': 2.0, 'p99': 3.0}, 'send_fps': 100.0, 'repeats': 0, 'skips': 0}

    monkeypatch.setattr(latprobe, 'measure', fake_measure)
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda x: 'ff')
    assert latprobe.main(argv) == 0
    epoch = seen['stamp_epoch']
    assert (epoch != 0) == (kw.get('framing') == 'flv')
    assert seen['framing'] == kw.get('framing', 'annexb')
    assert seen['cmd'] == reference(stamp_epoch=epoch, **kw)


def test_flv_sender_run_dir_is_analysed(tmp_path):
    """The sender writes sends/pongs/frames only; an flv run has wire pts (capture time) != send time."""
    off = 123_456_789
    w = eyepiece_pc.RunDirWriter(tmp_path, dict(latprobe=1))
    for k in range(40):
        t_pc = 1_000_000 + k * 50_000
        w.pong(t_pc, t_pc + 500 + off, t_pc + 1000)
    for k in range(100):
        t_send = 2_000_000 + k * 10_000
        wire = t_send - 30_000                         # capture time, 30 ms before the send
        w.sent(wire, t_send, 5000, k == 0)
        w.frame(dict(pts=wire, t_recv=t_send + off + 400, t_shown=t_send + off + 3400, decode_us=2500,
                     convert_us=0, queue_depth=1, dropped=0), t_send + 1000)
    w.close()
    res, text = analyze_run(tmp_path)
    assert res['sent'] == 100 and res['reported'] == 100 and res['A']['n'] == 0
    assert abs(res['C']['p95'] - 3.0) <= 0.1
    assert abs(res['B']['p95'] - 0.4) <= 0.2
    assert 'send fps' in text


def _sglf(au, key=False, t_us=0, nonref=False):
    import struct
    return struct.pack('<4sIBQ', b'SGLF', len(au), (1 if key else 0) | (2 if nonref else 0), t_us) + au


AUD = b'\x00\x00\x00\x01\x09\xf0'
IDR = AUD + b'\x00\x00\x00\x01\x67\x42\x00\x28' + b'\x00\x00\x00\x01\x68\xce' + b'\x00\x00\x00\x01\x65\x88\x84'
P1 = AUD + b'\x00\x00\x00\x01\x41\x9a\x01'
P2 = AUD + b'\x00\x00\x00\x01\x01\x9a\x02'


@pytest.mark.parametrize('size', [1, 2, 3, 7, 1 << 16])
def test_au_reader_reads_native_records_in_any_chunks(size):
    """`--capture native`: the helper's SGLF records (and an SGLV view record) give one AU each, at once."""
    import struct
    view = struct.pack('<4sIBQ', b'SGLV', 16, 0, 30) + struct.pack('<4f', 1.0, -2.0, 44.0, 44.0)
    data = _sglf(IDR, key=True, t_us=10) + _sglf(P1, t_us=20) + view + _sglf(P2, t_us=30, nonref=True)
    r = latprobe.AuReader()
    got = []
    for i in range(0, len(data), size):
        got += r.feed(data[i:i + size])
    assert got == [(IDR, True, None), (P1, False, None), (P2, False, None)]


def test_au_reader_keeps_annexb_as_before():
    """Raw Annex-B (ffmpeg) is split at the next AUD exactly as AccessUnitSplitter does."""
    from annexb import AccessUnitSplitter
    data = IDR + P1 + P2
    want = [(au, latprobe.is_idr(au), None) for au in AccessUnitSplitter().feed(data)]
    r = latprobe.AuReader()
    got = r.feed(data[:2]) + r.feed(data[2:])
    assert got == want and got and got[0][1] is True


def test_capture_native_gives_the_products_helper_command(monkeypatch):
    """`--capture native` measures the command the sender would run (eyepiece_pc.encoder_command)."""
    import native_sender
    monkeypatch.setattr(native_sender, 'helper_path', lambda *a, **k: 'C:/x/sgl-capture-win.exe')
    got = latprobe.product_pipeline('ff', capture='native')
    assert got == eyepiece_pc.encoder_command('ff', 'desktop', 100, 40.0, 0, 1.0, encoder='h264_nvenc',
                                              capture='native')
    assert got[0] == 'C:/x/sgl-capture-win.exe' and '--control' not in got
