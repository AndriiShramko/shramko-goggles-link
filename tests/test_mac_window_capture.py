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
    listing = {'displays': [{'index': 0, 'id': 1, 'width': 3440, 'height': 1440, 'thumb': '/t/display-0.jpg'},
                            {'index': 1, 'id': 2, 'width': 1920, 'height': 1080}],
               'windows': [{'id': 9, 'app': 'Liftoff', 'title': '', 'width': 1280, 'height': 720},
                           {'id': 12, 'app': 'Safari', 'title': 'Specs', 'width': 1200, 'height': 800}]}
    s = menubar_app.build_sources(listing)
    assert [x['key'] for x in s] == ['display:0', 'display:1', 'window:9', 'window:12', 'test']
    # the main display keeps the default ffmpeg grabber; other displays and windows use the helper
    assert s[0]['args'] == [] and s[0]['thumb'] == '/t/display-0.jpg'
    assert s[1]['args'] == ['--capture', 'sck', '--display', '1']
    assert s[2]['args'] == ['--window', '9'] and s[2]['sub'] == '1280 \u00d7 720' and s[2]['thumb'] is None
    assert s[3]['title'] == 'Safari' and s[3]['sub'] == 'Specs'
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


def test_stock_status_shows_actions_and_does_not_claim_display_confirmation(tmp_path):
    pytest.importorskip('AppKit')
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app
    lines = ['MODEL: DJI Goggles 2 | path=bridge',
             'ACTION: Open More > DJI Virtual Flight on the goggles. Leave that screen open.']
    assert 'Open More > DJI Virtual Flight' in menubar_app.stream_status(lines)
    lines.append('Starting stock video: sck + h264_videotoolbox')
    assert 'Waiting' in menubar_app.stream_status(lines)
    lines.append('VIDEO SENT: DJI Goggles 2 via Virtual Flight.')
    assert menubar_app.stream_status(lines).startswith('Video is being sent.')
    assert 'Adjusting the video' in menubar_app.stream_status(lines + ['ADAPTING: lower rate'])
    lines.append('The goggles disconnected (USB). Reconnect the same goggles.')
    assert 'Reconnect' in menubar_app.stream_status(lines)
    # Long sessions must still show the latest instruction rather than the
    # first streaming line or the first 400 lines of the file.
    path = tmp_path / 'stream.log'
    path.write_text('VIDEO SENT: test\n' + 'BRIDGE STATS: sent=1\n' * 450 + lines[-1] + '\n')
    assert 'Reconnect' in menubar_app.read_status(str(path))


def test_generic_e3t_product_enables_start_with_decimal_usb_vendor_id():
    pytest.importorskip('AppKit')
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app
    assert menubar_app.usb_connected('"USB Product Name" = "e3t-123"\n"idVendor" = 11427')
    assert menubar_app.usb_connected('"idVendor" = 0x2CA3')
    assert not menubar_app.usb_connected('"idVendor" = 1452\n"USB Product Name" = "iPhone"')


def test_usb_poll_requests_properties_for_an_e3t_device():
    pytest.importorskip('AppKit')
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        # Match ioreg: without -l an e3t node has no DJI-identifying text.
        output = '+-o e3t@00100000 <class IOUSBHostDevice>'
        if '-l' in command:
            output += '\n"idVendor" = 11427\n"idProduct" = 32'
        return SimpleNamespace(returncode=0, stdout=output)

    assert menubar_app.goggles_on_usb(run=run)
    assert commands == [['/usr/sbin/ioreg', '-p', 'IOUSB', '-r', '-c', 'IOUSBHostDevice', '-l', '-w0']]


def test_slow_cleanup_keeps_child_owned_until_it_exits(monkeypatch):
    pytest.importorskip('AppKit')
    import subprocess
    from types import SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app

    class Process:
        pid = 123
        slow = True

        def poll(self):
            return None

        def wait(self, timeout):
            if self.slow:
                raise subprocess.TimeoutExpired('fake sender', timeout)

    p = Process()
    holder = SimpleNamespace(proc=p, _stopping=False, live=True, status='')
    monkeypatch.setattr(menubar_app.os, 'getpgid', lambda _: 123)
    monkeypatch.setattr(menubar_app.os, 'killpg', lambda *a: None)
    menubar_app.GogglesDelegate._kill_sender(holder)
    assert holder.proc is p and holder._stopping and not holder.live
    p.slow = False
    menubar_app.GogglesDelegate._kill_sender(holder)
    assert holder.proc is None and not holder._stopping


def test_source_and_zoom_stay_locked_until_stream_cleanup_finishes():
    pytest.importorskip('AppKit')
    from types import MethodType, SimpleNamespace
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mac'))
    import menubar_app

    class View:
        def setNeedsDisplay_(self, value):
            pass

        def setHidden_(self, value):
            pass

        def setToolTip_(self, value):
            self.tooltip = value

    running = [True]
    sources = menubar_app.build_sources({'displays': [{'index': 0, 'width': 1920, 'height': 1080}],
                                        'windows': [{'id': 42, 'app': 'Warp', 'width': 800, 'height': 600}]})
    app = SimpleNamespace(proc=SimpleNamespace(poll=lambda: None if running[0] else 0), _stopping=False,
                          connected=True, sources=sources, selected='display:0', zoom=1.0, list_error='',
                          main_button=View(), refresh_button=View(), settings_button=View(), canvas=View(),
                          zoom_buttons=[View() for _ in menubar_app.ZOOMS], tiles=[View() for _ in sources])
    for name in ('streaming', 'settings_locked', 'selected_source', 'zoom_allowed', 'sync',
                 'select', 'set_zoom', 'apply_sources'):
        setattr(app, name, MethodType(getattr(menubar_app.GogglesDelegate, name), app))
    app.sync()
    assert app.main_button.title == 'Stop' and not app.refresh_button.enabled
    assert not any(b.enabled for b in app.zoom_buttons)
    assert all('Stop' in tile.tooltip for tile in app.tiles)
    app.select('window:42')
    app.set_zoom(2.0)
    app.apply_sources([{'key': 'other', 'title': 'Other', 'sub': ''}], 'new listing')
    assert app.selected == 'display:0' and app.zoom == 1.0 and app.sources is sources

    running[0], app._stopping = False, True
    app.sync()
    app.select('window:42')
    assert app.selected == 'display:0'
    assert app.main_button.title == 'Stopping…' and not app.main_button.enabled

    app._stopping = False
    app.sync()
    assert app.main_button.title == 'Start' and app.refresh_button.enabled
    assert all(b.enabled for b in app.zoom_buttons)
    assert all(tile.tooltip is None for tile in app.tiles)
    app.set_zoom(1.5)
    app.select('window:42')
    assert app.zoom == 1.5 and app.selected == 'window:42'


def test_sck_is_a_capture_choice_on_macos_only(monkeypatch):
    monkeypatch.setattr(ep_pc, 'IS_MAC', True)
    assert ep_pc.parse_args(['--capture', 'sck']).capture == 'sck'
    monkeypatch.setattr(ep_pc, 'IS_MAC', False)
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--capture', 'sck'])
