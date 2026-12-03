"""t2-a stage 2: the ddagrab command keeps the grabber from running ahead of the filter.

Measured on the test laptop (Intel iGPU owns the 2560x1440 screen, NVENC on the RTX, latprobe fake):
`-f lavfi -i ddagrab ... -vf hwdownload,scale` (product 1.3.2) queued frames in the lavfi demuxer's
demux->decode->filter queues: A (screen -> send) p95 409-417 ms. ddagrab as the source filter of ONE
-filter_complex graph is pulled by the encoder and skips desktop frames instead of queueing them:
A p95 60-72 ms. In ffmpeg 7 every filter graph runs in its own thread, so a second graph (`-vf`
next to the graph, or a second -filter_complex) would bring back a queue between threads; it is pinned
out here. `-filter_complex_threads 1` was measured worse (single-threaded CPU scale, A p95 91-105 ms)
and is not used.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
import eyepiece_pc as ep_pc  # noqa: E402


def _cmd(**kw):
    args = dict(encoder='h264_nvenc', capture='ddagrab')
    args.update(kw)
    return ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 1, 1, **args)


def _graph(cmd):
    assert cmd.count('-filter_complex') == 1, cmd
    return cmd[cmd.index('-filter_complex') + 1]


def _assert_one_graph_no_demuxer(cmd):
    assert '-i' not in cmd, 'ddagrab must not be a demuxer input: %r' % cmd
    assert 'lavfi' not in cmd, cmd
    for opt in ('-vf', '-filter:v', '-filter', '-filter_script', '-filter_complex_script'):
        assert opt not in cmd, 'second filter graph %s: %r' % (opt, cmd)
    for opt in ('-filter_threads', '-filter_complex_threads'):
        assert opt not in cmd, cmd
    g = _graph(cmd)
    assert g.startswith('ddagrab=output_idx=1:framerate=100:'), g
    assert ';' not in g, 'one chain, one output: %r' % g
    assert g.count('ddagrab=') == 1 and g.endswith('[v]'), g
    assert cmd[cmd.index('-map') + 1] == '[v]', cmd


def test_stream_command_is_one_source_filter_graph():
    cmd = _cmd()
    _assert_one_graph_no_demuxer(cmd)
    g = _graph(cmd)
    assert ',hwdownload,format=bgra,scale=1920:1080:' in g, g
    assert g.index('hwdownload') < g.index('scale=') < g.index('pad=1920:1080') < g.index('format=nv12[v]')
    # train-1 rules stay: vfr (not passthrough), raw H.264 on stdout, packets flushed
    assert cmd[cmd.index('-fps_mode') + 1] == 'vfr'
    assert cmd[-3:] == ['-f', 'h264', 'pipe:1'] and '-flush_packets' in cmd


def test_probe_command_has_the_same_shape():
    cmd = _cmd(frames=6, out='null')
    _assert_one_graph_no_demuxer(cmd)
    assert cmd[cmd.index('-frames:v') + 1] == '6' and cmd[-3:] == ['-f', 'null', '-']


def test_every_encoder_and_zoom_keep_the_shape():
    for enc in ('h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264'):
        _assert_one_graph_no_demuxer(_cmd(encoder=enc))
    g = _graph(_cmd(zoom=2.0))
    assert 'hwdownload,format=bgra,crop=iw/2:ih/2,scale=' in g, g


def test_fallback_grabber_unchanged():
    cmd = _cmd(capture='gdigrab')
    assert cmd[cmd.index('-f') + 1] == 'gdigrab' and '-vf' in cmd and '-filter_complex' not in cmd
