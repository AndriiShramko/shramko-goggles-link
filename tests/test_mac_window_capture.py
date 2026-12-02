"""macOS: one window or another display through the native capture helper ('sck' grabber).
Commands are only built; the helper is not run.
"""
import sys
from pathlib import Path

import pytest

import eyepiece_pc as ep_pc


def test_sck_command_for_a_display_a_zoom_and_a_window(monkeypatch):
    monkeypatch.setenv('SHRAMKO_SCK', '/x/sgl-capture')
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 1, 1, encoder='h264_videotoolbox', capture='sck')
    assert cmd == ['/x/sgl-capture', '--annexb', '--fps', '100', '--bitrate', '40000000', '--keyint', '100',
                   '--display', '1']
    zoomed = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture='sck', zoom=1.5, frames=6)
    assert zoomed[-6:] == ['--display', '0', '--zoom', '1.5', '--frames', '6']
    win = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, capture='sck', zoom=2.0, window=4321)
    assert win[-2:] == ['--window', '4321'] and '--zoom' not in win and '--display' not in win


def test_test_pattern_never_uses_the_helper():
    cmd = ep_pc.encoder_command('ffmpeg', 'test', 100, 40, 0, 1, encoder='libx264', capture='sck')
    assert cmd[0] == 'ffmpeg'


def test_sck_is_paired_only_with_its_own_encoder(monkeypatch):
    tried = []

    def probe(ffmpeg, source, capture, encoder, fps, display):
        tried.append((capture, encoder, fps))
        return True, ''

    monkeypatch.setattr(ep_pc, 'probe', probe)
    monkeypatch.setattr(ep_pc, '_adapter_names', lambda: [])
    got = list(ep_pc.working_pipelines('ffmpeg', 'desktop', 0, want_encoder='libx264', want_capture='sck',
                                       log=lambda s: None))
    assert got == [('sck', 'h264_videotoolbox')] and tried == [('sck', 'h264_videotoolbox', 100)]


def test_probe_says_when_the_helper_is_not_built(monkeypatch, tmp_path):
    monkeypatch.setenv('SHRAMKO_SCK', str(tmp_path / 'missing'))
    ok, err = ep_pc.probe('ffmpeg', 'desktop', 'sck', 'h264_videotoolbox', 100, 0)
    assert not ok and 'macos-native/build.sh' in err


def test_window_option_selects_the_helper(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_MAC', True)
    args = ep_pc.parse_args(['--window', '77'])
    assert args.window == 77 and args.capture == 'sck'
    assert ep_pc.parse_args([]).window == 0
    monkeypatch.setattr(ep_pc, 'IS_MAC', False)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--window', '77'])


def test_sources_from_the_helpers_list():
    pytest.importorskip('AppKit')
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app
    listing = {'displays': [{'index': 0, 'id': 1, 'width': 3440, 'height': 1440, 'thumb': '/t/display-0.jpg'}],
               'windows': [{'id': 9, 'app': 'Liftoff', 'title': '', 'width': 1280, 'height': 720},
                           {'id': 12, 'app': 'Safari', 'title': 'Specs', 'width': 1200, 'height': 800}]}
    s = menubar_app.build_sources(listing)
    assert [x['key'] for x in s] == ['display:0', 'window:9', 'window:12', 'test']
    assert s[0]['args'] == ['--capture', 'sck', '--display', '0'] and s[0]['thumb'] == '/t/display-0.jpg'
    assert s[1]['args'] == ['--window', '9'] and s[1]['sub'] == '1280 \u00d7 720' and s[1]['thumb'] is None
    assert s[2]['title'] == 'Safari' and s[2]['sub'] == 'Specs'
    # no list (helper missing, no permission): the main screen through ffmpeg and the test pattern stay
    sources, err = menubar_app.list_targets(helper='/nonexistent/sgl-capture')
    assert [x['key'] for x in sources] == ['screen', 'test'] and sources[0]['args'] == [] and 'build.sh' in err


def test_status_line_follows_the_streamer_output():
    pytest.importorskip('AppKit')
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app
    assert menubar_app.stream_status([]).startswith('Looking for the goggles')
    assert 'step 3 of 6' in menubar_app.stream_status(['Goggles found', '[1/6] SELinux', '[3/6] push loader'])
    assert menubar_app.stream_status(['[6/6] x', 'PICTURE IN GOGGLES: 30 frames']) == 'The picture is in the goggles.'
    assert 'switched on' in menubar_app.stream_status(['The goggles are connected but not answering yet (x)'])
