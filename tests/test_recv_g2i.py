"""lane 181-recv-g2i: Goggles 2 / Integra through a bridge (gui/recv/g2i.py) in the "Goggles -> PC" tab.

No goggles, no bridge, no network: the settings checks, the ffmpeg command, the access-unit cutter on real H.264
bytes made here, the source's restart and the ReceiveApi connection with a fake ffmpeg process. The end-to-end run
against a real ffmpeg SRT sender (stand-in for YStreamer) is test_the_source_receives_from_a_real_srt_sender, which
needs SHRAMKO_FFMPEG with libsrt and libx264."""
import io
import os
import queue
import shutil
import subprocess
import threading
import time

import pytest
from settings_guard import real_settings_untouched, real_settings_watch  # noqa: F401

from gui.recv import api as api_mod
from gui.recv import g2i
from gui.recv import h264
from gui.recv import session as session_mod
from gui.recv.source import Source

SC4, SC3 = b'\x00\x00\x00\x01', b'\x00\x00\x01'


# ---- the settings: only a local bridge, a URL built here, ffmpeg held to network protocols --------------------------

@pytest.mark.parametrize('host', ['192.168.1.50', '10.0.0.7', '172.20.3.4', '169.254.10.2', '100.101.102.103',
                                  '127.0.0.1', 'ystreamer.local', 'YStreamer.Local', 'localhost', ' pi-4.local '])
def test_a_local_bridge_address_is_taken(host):
    assert g2i.check_host(host) == host.strip().lower()


@pytest.mark.parametrize('host', ['8.8.8.8', '1.1.1.1', '172.32.0.1', '0.0.0.0', '255.255.255.255', '::1', 'fe80::1',
                                  'example.com', 'ystreamer.local.evil.com', 'a.b.local', '-x.local', 'file',
                                  'C:/Windows/win.ini', '../x', '192.168.1.5:554', 'user@192.168.1.5', '',
                                  '192.168.1.5/stream', 'ystreamer.local?x=1', 'host name.local'])
def test_anything_else_is_refused_before_ffmpeg_starts(host):
    with pytest.raises(g2i.BridgeError):
        g2i.check_host(host)


def test_the_url_is_built_from_checked_parts():
    assert g2i.bridge_url('rtsp', 'ystreamer.local') == 'rtsp://ystreamer.local:554/stream'
    assert g2i.bridge_url('RTSP', '192.168.1.50', '8554', '/live/cam_1') == 'rtsp://192.168.1.50:8554/live/cam_1'
    assert g2i.bridge_url('srt', '192.168.1.50') == \
        'srt://192.168.1.50:9000?mode=caller&latency=200000&connect_timeout=5000'
    assert 'listener' not in g2i.bridge_url('srt', '10.0.0.2', 9001)      # this PC never listens


@pytest.mark.parametrize('kind, port, path', [
    ('udp', None, None), ('file', None, None), ('', None, None),
    ('rtsp', 0, None), ('rtsp', 65536, None), ('rtsp', 'abc', None), ('rtsp', True, None), ('rtsp', '-1', None),
    ('rtsp', None, 'stream'), ('rtsp', None, '/a?b=c'), ('rtsp', None, '/a b'), ('rtsp', None, '/a#b'),
    ('rtsp', None, '/a@b'), ('rtsp', None, '/' + 'x' * 121), ('rtsp', None, '/a\\b')])
def test_a_wrong_kind_port_or_path_names_what_is_wrong(kind, port, path):
    with pytest.raises(g2i.BridgeError) as err:
        g2i.bridge_url(kind, '192.168.1.50', port, path)
    assert str(err.value).startswith('the ')


def test_the_window_options_default_to_ystreamer_rtsp():
    assert g2i.settings_from({'source': 'bridge'}) == ('rtsp', 'rtsp://ystreamer.local:554/stream')
    assert g2i.settings_from({'bridge': {'kind': 'srt', 'host': '192.168.4.1', 'port': ''}}) == \
        ('srt', 'srt://192.168.4.1:9000?mode=caller&latency=200000&connect_timeout=5000')
    with pytest.raises(g2i.BridgeError):
        g2i.settings_from({'bridge': {'host': 'evil.example.com'}})
    assert g2i.wants_bridge({'source': 'bridge'}) and not g2i.wants_bridge({'record': True})
    assert not g2i.wants_bridge(None) and not g2i.wants_bridge({'source': 'Bridge'})


@pytest.mark.parametrize('kind', g2i.KINDS)
def test_the_ffmpeg_command_copies_h264_and_allows_only_network_protocols(kind):
    url = g2i.bridge_url(kind, '192.168.1.50')
    cmd = g2i.ffmpeg_command('ffmpeg.exe', kind, url)
    wl = cmd[cmd.index('-protocol_whitelist') + 1].split(',')
    assert 'file' not in wl and 'http' not in wl and 'pipe' not in wl and wl
    assert cmd.index('-protocol_whitelist') < cmd.index('-i') and cmd[cmd.index('-i') + 1] == url
    assert cmd[cmd.index('-c:v') + 1] == 'copy' and '-an' in cmd and cmd[-3:] == ['-f', 'h264', 'pipe:1']
    assert 'dump_extra=freq=keyframe' in cmd[cmd.index('-bsf:v') + 1]
    assert not [a for a in cmd if 'listen' in a]
    with pytest.raises(g2i.BridgeError):
        g2i.ffmpeg_command('ffmpeg.exe', 'udp', url)


# ---- the access-unit cutter: byte for byte, one picture per unit -----------------------------------------------------

def _nal(kind, first_mb_zero=True, size=40, sc=SC4, ref=3):
    body = bytes([(ref << 5) | kind])
    if kind in (1, 5):
        body += bytes([0x88 if first_mb_zero else 0x08]) + bytes(range(1, size))
    else:
        body += bytes(range(1, size))
    return sc + body.replace(b'\x00\x00', b'\x00\x01')


def _stream(pictures=12, slices=3):
    units = []
    for n in range(pictures):
        u = b''
        if n % 6 == 0:
            u += _nal(9) + _nal(7) + _nal(8)
            kind = 5
        else:
            u += _nal(9)
            kind = 1
        for s in range(slices):
            u += _nal(kind, first_mb_zero=(s == 0), sc=SC4 if s == 0 else SC3, size=60 + 7 * s + n)
        units.append(u)
    return units


def _cut(chunks, settle_every=0):
    au, out = g2i.AccessUnits(), []
    for i, c in enumerate(chunks):
        out += au.feed(c)
        if settle_every and i % settle_every == settle_every - 1:
            out += au.settle()
    out += au.settle()
    return au, out


@pytest.mark.parametrize('chunk', [1, 3, 7, 64, 1000, 10 ** 6])
def test_units_come_out_whole_and_byte_for_byte_at_any_chunk_size(chunk):
    units = _stream()
    data = b''.join(units)
    au, out = _cut([data[i:i + chunk] for i in range(0, len(data), chunk)])
    assert out == units
    assert [h264.pictures(u) for u in out] == [1] * len(units) and au.dropped == 0


@pytest.mark.parametrize('chunk, every', [(5, 1), (17, 2), (50, 3), (333, 1)])
def test_settling_mid_stream_never_loses_or_reorders_a_byte(chunk, every):
    units = _stream(pictures=10, slices=2)
    data = b''.join(units)
    _, out = _cut([data[i:i + chunk] for i in range(0, len(data), chunk)], settle_every=every)
    assert b''.join(out) == data


def test_settle_hands_on_the_last_picture_without_waiting_for_the_next():
    units = _stream(pictures=3, slices=1)
    au = g2i.AccessUnits()
    assert au.feed(units[0] + units[1]) == [units[0]]
    assert au.settle() == [units[1]]            # a burst ended: the picture goes on now, not a frame later
    assert au.feed(units[2]) == [] and au.settle() == [units[2]]


def test_bytes_before_the_first_start_code_are_skipped_and_junk_is_bounded():
    units = _stream(pictures=2, slices=1)
    _, out = _cut([b'\xff\x10garbage' + units[0] + units[1]])
    assert out == units
    au = g2i.AccessUnits(max_unit=1000)
    au.feed(SC4 + b'\x65\x88' + b'\x11' * 5000)
    assert len(au._buf) <= 1000 and au.dropped >= 0


def test_negative_control_without_the_first_slice_rule_pictures_merge():
    # the rule under test: a slice at macroblock 0 starts a new unit; with it off, slices of two pictures stick
    units = _stream(pictures=4, slices=2)
    data = b''.join(u.replace(_nal(9), b'') for u in units)      # no AUDs: only the first-slice rule can cut
    _, out = _cut([data])
    assert len(out) == 4 and all(h264.pictures(u) == 1 for u in out)
    original = g2i._STARTS_UNIT
    try:
        g2i._STARTS_UNIT = ()
        broken = g2i.AccessUnits()
        broken._add = lambda nal, out, self=broken: _add_without_first_slice(self, nal, out)
        merged = broken.feed(data) + broken.settle()
    finally:
        g2i._STARTS_UNIT = original
    assert len(merged) < 4


def _add_without_first_slice(self, nal, out):
    self._unit += nal
    head = 4 if nal[:4] == SC4 else 3
    if nal[head] & 0x1f in (1, 5):
        self._has_slice = True


# ---- the source: a fake ffmpeg process ------------------------------------------------------------------------------

class FakeProc:
    """Stands for ffmpeg: stdout gives the chunks, then EOF (the bridge went away) unless held open."""

    def __init__(self, chunks, hold=False, err=b''):
        self._q = queue.Queue()
        for c in chunks:
            self._q.put(c)
        if not hold:
            self._q.put(b'')
        self.stdout = self
        self.stderr = io.BytesIO(err)
        self.returncode = None
        self.killed = False

    def read1(self, n):
        c = self._q.get()
        if c == b'':
            self.returncode = 1 if self.returncode is None else self.returncode
        return c

    def end(self):
        self._q.put(b'')

    def poll(self):
        return self.returncode

    def terminate(self):
        self.killed = True
        self.returncode = -15
        self._q.put(b'')

    kill = terminate

    def wait(self, timeout=None):
        return self.returncode

    def close(self):
        pass


class Popen:
    def __init__(self, *procs):
        self.procs = list(procs)
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if not self.procs:
            raise OSError('no more fake processes')
        return self.procs.pop(0)


def _read_all(src, seconds):
    got, t0 = [], time.monotonic()
    while time.monotonic() - t0 < seconds:
        u = src.read()
        if u is not None:
            got.append(u)
    return got


def test_the_source_gives_units_and_starts_ffmpeg_again_when_the_bridge_goes(monkeypatch):
    monkeypatch.setattr(g2i, 'RETRY_S', 0.1)
    units = _stream(pictures=6, slices=2)
    first = FakeProc([b''.join(units[:3])], err=b'[in#0/mpegts @ 0000012345] Error during demuxing: I/O error\n')
    second = FakeProc([b''.join(units[3:])], hold=True)
    popen = Popen(first, second)
    src = g2i.BridgeSource('srt', g2i.bridge_url('srt', '192.168.1.50'), 'ffmpeg.exe', popen=popen)
    assert src.ready()
    src.open()
    got = _read_all(src, 1.5)
    assert got == units, (len(got), len(units))
    assert len(popen.calls) == 2 and popen.calls[0][0][0] == 'ffmpeg.exe'
    assert popen.calls[0][1]['stdin'] is subprocess.DEVNULL
    assert src.problem == 'in#0/mpegts: Error during demuxing: I/O error'
    src.close()
    assert second.killed


def test_the_last_picture_of_a_stream_is_not_lost_when_ffmpeg_ends():
    # a clock that stands still: settle() never fires, so only the end-of-stream flush can hand on the last unit
    units = _stream(pictures=3, slices=2)
    src = g2i.BridgeSource('srt', g2i.bridge_url('srt', '192.168.1.50'), 'ffmpeg.exe',
                           popen=Popen(FakeProc([b''.join(units)])), clock=lambda: 100.0)
    src.open()
    got = []
    for _ in range(10):
        u = src.read()
        if u is None:
            break
        got.append(u)
    assert got == units
    au = g2i.AccessUnits()
    assert au.feed(b''.join(units)) == units[:2] and au.flush() == [units[2]] and au.flush() == []
    src.close()


def test_without_ffmpeg_open_fails_with_the_reason_and_a_failed_start_retries(monkeypatch):
    src = g2i.BridgeSource('rtsp', g2i.bridge_url('rtsp', '192.168.1.50'), '')
    with pytest.raises(OSError):
        src.open()
    monkeypatch.setattr(g2i, 'RETRY_S', 0.05)
    popen = Popen()                                     # every start fails
    src = g2i.BridgeSource('rtsp', g2i.bridge_url('rtsp', '192.168.1.50'), 'ffmpeg.exe', popen=popen)
    src.open()
    assert 'could not start' in src.problem
    _read_all(src, 0.4)
    assert 2 <= len(popen.calls) <= 9                   # tried again, but not in a tight loop
    src.close()


def test_restart_replaces_the_process():
    a, b = FakeProc([], hold=True), FakeProc([], hold=True)
    src = g2i.BridgeSource('rtsp', g2i.bridge_url('rtsp', '10.0.0.5'), 'ffmpeg.exe', popen=Popen(a, b))
    src.open()
    src.restart()
    assert a.killed and not b.killed
    src.close()
    assert b.killed


# ---- the tab: ReceiveApi start/state with the bridge ----------------------------------------------------------------

class PC:
    def busy(self):
        return False


class NoLink(Source):
    def ready(self):
        return False

    def close(self):
        pass


@pytest.fixture
def make_api(tmp_path):
    made = []

    def make(ffmpeg='ffmpeg.exe', **kw):
        api = api_mod.ReceiveApi(PC(), None, net_status=lambda: 'needs_setup', make_source=NoLink,
                                 ffmpeg=lambda: ffmpeg, folder=tmp_path / 'videos', settings_base=tmp_path,
                                 session_options={'make_preview': lambda *a: None}, **kw)
        api._refresh_net(block=True)
        made.append(api)
        return api
    yield make
    for api in made:
        api._close(wait=10)
    assert not session_mod.receiving()


def test_the_window_refuses_a_bad_bridge_address_before_anything_starts(make_api):
    api = make_api()
    out = api.start({'source': 'bridge', 'bridge': {'host': '8.8.8.8'}})
    assert out['ok'] is False and out['message'] == g2i.MSG_BAD and '8.8.8.8' in out['detail']
    assert api.state()['phase'] == 'idle'
    out = make_api(ffmpeg=None).start({'source': 'bridge'})
    assert out['ok'] is False and out['message'] == 'shell.rx_msg_no_ffmpeg'


def test_the_bridge_source_runs_and_the_state_says_waiting_for_the_bridge(make_api, monkeypatch):
    made = []

    def fake_popen(cmd, **kw):
        made.append(cmd)
        return FakeProc([], hold=True, err=b'[tcp @ 00000abc] Connection to tcp://192.168.1.50:554 failed\n')
    monkeypatch.setattr(subprocess, 'Popen', fake_popen)
    api = make_api()
    out = api.start({'record': False, 'source': 'bridge', 'bridge': {'kind': 'rtsp', 'host': '192.168.1.50'}})
    assert out['ok'] is True, out
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not made:
        time.sleep(0.02)
    time.sleep(0.2)
    st = api.state()
    assert st['phase'] == 'waiting_picture' and st['message'] == g2i.MSG_WAITING, st
    assert st['detail'] == 'tcp: Connection to tcp://192.168.1.50:554 failed' and st['net'] == 'ready', st
    assert made and made[0][made[0].index('-i') + 1] == 'rtsp://192.168.1.50:554/stream'
    api.stop()


def test_the_cable_start_is_unchanged(make_api):
    api = make_api()
    out = api.start({'record': False})
    assert out['ok'] is True
    time.sleep(0.2)
    st = api.state()
    assert isinstance(api._rx.source, NoLink) and st['phase'] == 'waiting_link' and st['net'] == 'needs_setup', st
    api.stop()


def test_the_bridge_messages_are_in_every_language_file():
    import json
    from pathlib import Path
    folder = Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n'
    en = json.loads((folder / 'en.json').read_text(encoding='utf-8'))
    for path in sorted(folder.glob('*.json')):
        table = json.loads(path.read_text(encoding='utf-8'))
        for key in g2i.MESSAGES + ('shell.rx_msg_bridge_idle', 'shell.rx_bridge_steps'):
            assert table.get(key, '').strip(), (path.name, key)
            assert path.stem == 'en' or table[key] != en[key], (path.name, key)


# ---- end to end: a real ffmpeg sends SRT on this PC, the source pulls it ---------------------------------------------

def _ffmpeg_with_srt():
    path = os.environ.get('SHRAMKO_FFMPEG') or ''
    if not path or not os.path.isfile(path):
        return None
    try:
        out = subprocess.run([path, '-hide_banner', '-protocols'], capture_output=True, text=True, timeout=20).stdout
        enc = subprocess.run([path, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return path if ' srt' in out.replace('\n', ' ') and 'libx264' in enc else None


def test_the_source_receives_from_a_real_srt_sender():
    ffmpeg = _ffmpeg_with_srt()
    if not ffmpeg:
        pytest.skip('SHRAMKO_FFMPEG without libsrt/libx264')
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:     # SRT is UDP; Windows reserves some ranges
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    sender = subprocess.Popen(
        [ffmpeg, '-hide_banner', '-loglevel', 'error', '-re', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30',
         '-t', '20', '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-g', '30', '-bf', '0',
         '-f', 'mpegts', 'srt://127.0.0.1:%d?mode=listener' % port],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    src = g2i.BridgeSource('srt', g2i.bridge_url('srt', '127.0.0.1', port), ffmpeg)
    try:
        time.sleep(1.0)
        src.open()
        got = _read_all(src, 5.0)
    finally:
        src.close()
        sender.kill()
        sender.wait(10)
    assert len(got) >= 60, (len(got), src.problem)                          # ~30 pictures a second
    assert all(h264.pictures(u) == 1 for u in got), [h264.pictures(u) for u in got[:20]]
    idr = [u for u in got if any(n[0] & 0x1f == 5 for n in h264.nal_units(u))]
    assert idr and all(h264.has_sps(u) for u in idr)                      # SPS/PPS in front of every keyframe
    assert h264.unit_size(b''.join(idr[:1])) == (640, 360)
