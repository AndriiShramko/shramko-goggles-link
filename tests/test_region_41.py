"""#41: `--region WxH+X+Y` on the Goggles 2 / Integra path (orchestrator/screen_region.py). No goggles, no Windows:
the monitor list is a fake one and the run is the simulated one of test_integra_native."""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'eyepiece-pc', ROOT / 'orchestrator', ROOT, Path(__file__).resolve().parent):
    sys.path.insert(0, str(p))

import bridge_goggles2 as bridge  # noqa: E402
import screen_region as sr  # noqa: E402
import shramko_goggles_link as launcher  # noqa: E402
import test_bridge_161_f1c as f1c  # noqa: E402
import test_integra_native as sim  # noqa: E402

BRIDGE = '--experimental-bridge'
GOOD = '1920x1080+320+180'
DDA = ':video_size=1920x1080:offset_x=320:offset_y=180'
S100 = dict(fps=100, bitrate_mbps=32, windows=True, encoder='nvenc')
# goggles-bridge f153064, engine.encoder_command, gfxcapture
GFX = 'gfxcapture=monitor_idx=0:max_framerate=100:width=1920:height=1080:resize_mode=scale_aspect:scale_mode=bicubic'


def monitors(*sizes):
    return {'monitors': [dict(index=i, name='\\\\.\\DISPLAY%d' % (i + 1), width=w, height=h, adapter_index=0,
                              output_index=i, primary=i == 0) for i, (w, h) in enumerate(sizes)]}


ONE = monitors((2560, 1440))


def settings(region=None, **kw):
    return types.SimpleNamespace(region=region, **dict(S100, **kw))


# ---- the string ---------------------------------------------------------------------------------------------------
def test_parse():
    assert sr.parse(GOOD) == (1920, 1080, 320, 180)


@pytest.mark.parametrize('bad', ['', '1920x1080', '1920x1080+0', '1920X1080+0+0', '1920x1080+-5+0', '1920x1080-5+0',
                                 ' 1920x1080+0+0', '1920x1080+0+0\n', '1920x1080+0+0:draw_mouse=0', '1920x1080+0+0,null',
                                 'center', '٣٢٠x1080+0+0', '0x0+0+0', '159x90+0+0', '160x89+0+0', '100000x1080+0+0'])
def test_parse_refuses(bad):
    with pytest.raises(sr.RegionError):
        sr.parse(bad)


@pytest.mark.parametrize('text', [GOOD, '1920x1080+0+600', '1920x1080', '1920x1080-5+0', 'center'])
def test_the_same_strings_as_on_linux(text):
    import eyepiece_pc
    try:
        cmd = eyepiece_pc.encoder_command('ffmpeg', 'desktop', 60, 20, 0, 1, encoder='libx264', capture='x11grab',
                                          region=text)
    except SystemExit:
        with pytest.raises(sr.RegionError):
            sr.parse(text)
    else:
        w, h, x, y = sr.parse(text)
        assert '%dx%d' % (w, h) in cmd and any(c.endswith('+%d,%d' % (x, y)) for c in cmd)


def test_option_forms():
    assert sr.option([BRIDGE]) is None
    assert sr.option([BRIDGE, '--region', GOOD]) == sr.option(['--region=' + GOOD]) == GOOD
    for bad in (['--region'], ['--region='], ['--region', '--fps=60'], ['--region', GOOD, '--region=' + GOOD]):
        with pytest.raises(sr.RegionError):
            sr.option(bad)


# ---- the monitor --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('text, ok', [('2560x1440+0+0', True), ('1920x1080+640+360', True), ('1920x1080+641+360', False),
                                      ('1920x1080+640+361', False), ('2561x1440+0+0', False)])
def test_bounds(text, ok):
    if ok:
        assert sr.fit(text, ONE).mon_w == 2560
    else:
        with pytest.raises(sr.RegionError, match='does not fit the monitor .*2560x1440'):
            sr.fit(text, ONE)


def test_the_monitor_is_the_grabbed_one_not_the_primary():
    a = monitors((1280, 720), (3840, 2160))
    a['monitors'][0]['primary'], a['monitors'][1]['primary'] = False, True
    with pytest.raises(sr.RegionError):
        sr.fit(GOOD, a)
    a['monitors'][0]['adapter_index'] = 1                 # nothing on output 0 of adapter 0
    with pytest.raises(sr.RegionError, match='could not be read'):
        sr.fit(GOOD, a)


@pytest.mark.parametrize('analysis', [None, {}, {'monitors': []}])
def test_no_monitor_list_is_a_refusal(analysis):
    with pytest.raises(sr.RegionError, match='could not be read'):
        sr.fit(GOOD, analysis)


# ---- options that do not go with it -------------------------------------------------------------------------------
@pytest.mark.parametrize('other', [['--monitor=1'], ['--monitor', '1'], ['--match-display'],
                                   ['--experimental-integra-native-capture']])
def test_refused_together(other):
    with pytest.raises(sr.RegionError, match='cannot be combined with ' + other[0].partition('=')[0]):
        sr.from_argv([BRIDGE, '--region', GOOD] + other, lambda: ONE)


def test_allowed_together_and_no_monitor_read_without_it():
    argv = [BRIDGE, '--region', GOOD, '--match-display=auto', '--no-match-display', '--capture=gfxcapture', '--fps=60']
    assert sr.from_argv(argv, lambda: ONE)[:4] == (1920, 1080, 320, 180)
    assert sr.from_argv([BRIDGE], lambda: pytest.fail('monitors read')) is None


def test_gfxcapture_only_with_one_monitor():
    two = monitors((2560, 1440), (2560, 1440))
    with pytest.raises(sr.RegionError, match='ddagrab'):
        sr.from_argv(['--region', GOOD, '--capture=gfxcapture'], lambda: two)
    assert sr.from_argv(['--region', GOOD], lambda: two).monitors == 2


# ---- the ffmpeg command -------------------------------------------------------------------------------------------
@pytest.mark.parametrize('mode', ['new', '160', 'new60'])
def test_ddagrab(mode):
    raw = f1c.cmd_of(settings())
    plain = bridge.bridge_command(raw, settings(), mode)
    cut = bridge.bridge_command(raw, settings(sr.fit(GOOD, ONE)), mode)
    assert [c.replace(DDA, '') for c in cut] == plain and ' '.join(cut).count(DDA) == 1


@pytest.mark.parametrize('mode', ['new', '160'])
def test_gfxcapture_crops_before_it_scales(mode):
    raw = [GFX if c.startswith('ddagrab=') else c for c in f1c.cmd_of(settings())]
    cut = bridge.bridge_command(raw, settings(sr.fit('1920x1080+300+100', ONE)), mode)
    assert GFX + ':crop_left=300:crop_top=100:crop_right=340:crop_bottom=260' in cut


PACE = "select='gte(pts,ld(0)+1/100,0)',setpts=N/(100*TB):strip_fps=1"
CROP = ':crop_left=640:crop_top=360:crop_right=640:crop_bottom=360'


def gfx_cmd(vf=PACE):
    raw = [GFX if c.startswith('ddagrab=') else c for c in f1c.cmd_of(settings())]
    raw[raw.index('-vf') + 1] = vf
    return raw


@pytest.mark.parametrize('download', ['', sr.GFX_DOWNLOAD + ','])      # NVENC, AMF
@pytest.mark.parametrize('mode', ['new', '160'])
def test_gfxcapture_does_not_scale_a_cropped_picture(mode, download):
    cut = bridge.bridge_command(gfx_cmd(download + PACE), settings(sr.fit('1280x720+640+360', ONE)), mode)
    assert 'gfxcapture=monitor_idx=0:max_framerate=100' + CROP in cut
    vf = cut[cut.index('-vf') + 1]
    assert vf == PACE + ',' + sr.GFX_FIT and vf.count('hwdownload') == 1 and 'scale=1920:1080:' in vf


@pytest.mark.parametrize('text', [GOOD, '2560x1440+0+0'])      # nothing to scale; nothing to crop
def test_gfxcapture_keeps_its_scaling_where_it_is_good(text):
    cut = bridge.bridge_command(gfx_cmd(), settings(sr.fit(text, ONE)))
    assert any(c.startswith(GFX + ':crop_left=') for c in cut) and cut[cut.index('-vf') + 1] == PACE


def test_gfxcapture_scaled_after_with_intel_and_x264():
    up = types.SimpleNamespace(engine=types.SimpleNamespace(
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(**kw)))
    region = sr.fit('1280x720+640+360', ONE)
    s = bridge.make_settings(up, {'encoder': 'qsv', 'capture': 'gfxcapture', 'region': region}, 'x.dll', 'ffmpeg')
    cmd = bridge.bridge_command(gfx_cmd(sr.GFX_DOWNLOAD + ',' + PACE), s)
    graph = cmd[cmd.index('-filter_complex') + 1]
    assert graph.endswith(CROP + ',' + PACE + ',' + sr.GFX_FIT + '[v]') and graph.count('hwdownload') == 1
    s = settings(region, x264=True, x264_fps=30)
    cmd = bridge.bridge_command(gfx_cmd(), s)
    vf = cmd[cmd.index('-vf') + 1]
    assert 'libx264' in cmd and 'N/(30*TB)' in vf and vf.endswith(sr.GFX_FIT)


def test_gfxcapture_without_the_known_filters_is_refused():
    with pytest.raises(sr.RegionError):
        sr.grab(['ffmpeg', '-i', GFX, '-c:v', 'h264_nvenc'], sr.fit('1280x720+640+360', ONE))


def test_x264_keeps_the_region_when_the_rate_goes_down():
    s = settings(sr.fit(GOOD, ONE), fps=60, x264=True, x264_fps=30, bitrate_mbps=16)
    cmd = ' '.join(bridge.bridge_command(f1c.cmd_of(s), s))
    assert 'libx264' in cmd and DDA in cmd and ':framerate=30' in cmd


@pytest.mark.parametrize('mode', ['new', '160'])
@pytest.mark.parametrize('capture, part', [
    ('ddagrab', DDA), ('gfxcapture', ':crop_left=320:crop_top=180:crop_right=320:crop_bottom=180')])
def test_intel_keeps_the_region(capture, part, mode):
    up = types.SimpleNamespace(engine=types.SimpleNamespace(
        BridgeSettings=lambda dll, ffmpeg, **kw: types.SimpleNamespace(**kw)))
    s = bridge.make_settings(up, {'encoder': 'qsv', 'capture': capture, 'region': sr.fit(GOOD, ONE)}, 'x.dll', 'ffmpeg')
    assert bridge.is_intel(s) and s.capture == capture
    raw = f1c.cmd_of(settings())
    if capture == 'gfxcapture':
        raw = [GFX if c.startswith('ddagrab=') else c for c in raw]
    cmd = bridge.bridge_command(raw, s, mode)
    assert 'h264_qsv' in cmd and ' '.join(cmd).count(part) == 1
    assert part in cmd[cmd.index('-filter_complex') + 1]


def test_an_unknown_grabber_is_refused_not_shown_whole():
    with pytest.raises(sr.RegionError):
        sr.grab(['ffmpeg', '-i', 'newgrab=0'], sr.fit(GOOD, ONE))


# ---- the run ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('sizes', [[(2560, 1440)], [(2560, 1440), (1920, 1080)]])
def test_run_every_ffmpeg_gets_the_region(tmp_path, monkeypatch, sizes):
    monkeypatch.setattr(sr, 'read_monitors', lambda: monitors(*sizes))
    r = sim.simulate(bridge, tmp_path, monkeypatch, ['--region', GOOD])
    assert r.prewarms and all(DDA in ' '.join(c) for c in r.prewarms + r.started)
    assert any('1920x1080 at 320,180 of 2560x1440' in t for t in r.said)
    assert r.engines[0].settings.region.w == 1920


def test_run_stops_before_the_goggles(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, 'read_monitors', lambda: monitors((1920, 1080)))
    with pytest.raises(bridge.BridgeError, match='does not fit.*Nothing was sent'):
        sim.simulate(bridge, tmp_path, monkeypatch, ['--region', GOOD])


# ---- the launcher -------------------------------------------------------------------------------------------------
def stop_text(argv):
    with pytest.raises(SystemExit) as e:
        launcher.main(argv, hooks=types.SimpleNamespace(instance_guard=lambda a: pytest.fail('went on')))
    return str(e.value)


@pytest.fixture
def quiet(monkeypatch):
    for name in ('start_log', 'display_check_at_start'):
        monkeypatch.setattr(launcher, name, lambda *a, **k: None)


def test_launcher_without_the_bridge_flag(quiet):
    for form in (['--region', GOOD], ['--region=' + GOOD]):
        assert launcher.check_argv(form) is None
        assert 'works only on the Goggles 2 / Integra path' in stop_text(form)


def test_launcher_stops_a_wrong_region_before_the_guard(quiet, monkeypatch):
    monkeypatch.setattr(launcher, 'bridge_run_of', lambda argv: True)
    monkeypatch.setattr(sr, 'read_monitors', lambda: monitors((1920, 1080)))
    assert 'does not fit' in stop_text([BRIDGE, '--region', GOOD])
    assert 'must look like' in stop_text([BRIDGE, '--region', 'center'])
    assert 'needs a value' in stop_text([BRIDGE, '--region'])
    assert launcher.region_option([BRIDGE, '--region', '1280x720+0+0']) is True
    assert launcher.region_option([BRIDGE]) is False
