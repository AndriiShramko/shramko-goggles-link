"""Goggles -> PC from tinkerglass' Screen Cast mod (gui/recv/screencast.py), against a fake bridge on this PC.

The fake bridge speaks Screen Cast's wire format (mods/screencast/bridge/bridge.h, version 5) over TCP (tg_usb.TcpPipe)
and sends a stream built in this file from text (no binary fixture): 60 access units shaped as DJI's liveview is
described, an AUD in each, an IDR every 30 with SPS and PPS before it, non-IDR slices between. The AUD, SPS and PPS
are the real units x264 wrote for
  ffmpeg -f lavfi -i testsrc=size=1920x1080:rate=30 -t 2 -c:v libx264 -profile:v high -pix_fmt yuv420p -g 30
         -keyint_min 30 -sc_threshold 0 -x264-params repeat-headers=1:aud=1 -bsf:v h264_mp4toannexb -f h264 <file>
(High profile, level 4.0, 1920x1080), so the picture size is read from a real SPS. The slice payloads are
deterministic dummy bytes with emulation-prevention bytes put in as an encoder does (a few runs on purpose), enough
because every session here runs with ffmpeg=None and decodes nothing. The control link is
tests/fake_tg_bridge.FakeControlPipe. Nothing here touches USB, adb or the goggles.
"""
import json
import random
import re
import socket
import struct
import threading
import time
from pathlib import Path

import pytest

import shramko_goggles_link  # noqa: F401 - eyepiece-pc/ on sys.path
import goggles_link
import tg_usb
from fake_tg_bridge import FakeControlPipe
from gui.recv import api as api_mod
from gui.recv import screencast as sc
from gui.recv.session import ReceiveSession

ROOT = Path(__file__).resolve().parent.parent

# -- the stream: real AUD/SPS/PPS from x264 (see the docstring), dummy slices --------------------------------------
AUD = bytes.fromhex('0910')                                                   # primary_pic_type 0
SPS = bytes.fromhex('67640028acd940780227e5c044000003000400000300f03c60c658')  # High 4.0, 1920x1088 cropped to 1080
PPS = bytes.fromhex('68ebe3cb22c0')
LONG, SHORT = b'\x00\x00\x00\x01', b'\x00\x00\x01'
RUNS = (b'\x00\x00\x00\x00', b'\x00\x00\x01', b'\x00\x00\x02', b'\x00\x00\x03')   # each needs a 03 put in


def escape(nal):
    """Emulation prevention as an encoder does it: a 03 after two zero bytes when the next byte is 00..03."""
    out, zeros = bytearray(), 0
    for b in nal:
        if zeros >= 2 and b <= 3:
            out.append(3)
            zeros = 0
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def slice_rbsp(i):
    """Picture i's dummy slice: first byte 0x88 (first_mb_in_slice 0, what h264.pictures reads), seeded bytes, every
    tenth picture with the RUNS inside, the rbsp stop bit last."""
    body = random.Random(i).randbytes(1500 if i % 30 == 0 else 200 + i * 37 % 300)
    if i % 10 == 3:
        body = body[:50] + b''.join(r + b'\x5a' for r in RUNS) + body[50:]
    return b'\x88' + body + b'\x80'


def access_unit(i):
    if i % 30 == 0:                                                           # IDR, SPS and PPS before it
        return LONG + AUD + LONG + SPS + LONG + PPS + LONG + escape(b'\x65' + slice_rbsp(i))
    return LONG + AUD + SHORT + escape(b'\x41' + slice_rbsp(i))              # non-IDR, 3-byte start code


UNITS = [access_unit(i) for i in range(60)]
DEV = tg_usb.TgDevice('USB\\VID_2CA3&PID_0020\\TEST', 'test goggles')
LOG_BUSY = b'1734512345 the USB video interface is in use by pcdisplay (pid 812, start 4410): close it first\n'


def rec(tag, body=b''):
    return struct.pack('>I', 4 + len(body)) + tag + body


def stat(dropped=0, made=30):
    return rec(b'STAT', struct.pack('>Q11I', 1, 1000, made, 30, dropped, 0, 1000, 10, 900, 1, 2000, 300))


class FakeScreencastBridge(threading.Thread):
    """One PC: skips bytes before HELO, answers INFO, replays UNITS as FRAM, STAT every 30 frames, PONG, until QUIT.
    mode 'ok' | 'no_frames' (INFO, then STAT only) | 'silent' (nothing) | 'done' (INFO, then DONE `reason`)."""

    def __init__(self, mode='ok', reason='liveview: cannot reach the media data service', stale=True, dropped=2):
        super().__init__(daemon=True)
        self.mode, self.reason, self.stale, self.drop = mode, reason, stale, dropped
        self.srv = socket.create_server(('127.0.0.1', 0))
        self.port = self.srv.getsockname()[1]
        self.got = []                      # (tag, body) of the PC's records
        self.quit = threading.Event()
        self.sent_frames = 0
        self.start()

    def _records(self, buf):
        out = []
        while len(buf) >= 8:
            n = struct.unpack_from('>I', buf)[0]
            if len(buf) < 4 + n:
                break
            out.append((bytes(buf[4:8]), bytes(buf[8:4 + n])))
            del buf[:4 + n]
        return out

    def run(self):
        c, _ = self.srv.accept()
        c.settimeout(0.05)
        buf = bytearray()
        nonce = None
        frames = list(UNITS) if self.mode == 'ok' else []
        last_stat = time.monotonic()
        try:
            while not self.quit.is_set():
                try:
                    data = c.recv(65536)
                    if not data:
                        return
                    buf.extend(data)
                except socket.timeout:
                    pass
                for tag, body in self._records(buf):
                    self.got.append((tag, body))
                    if tag == b'HELO' and nonce is None:
                        nonce = struct.unpack_from('>II', body)[1]
                        if self.mode == 'silent':
                            continue
                        if self.stale:     # an earlier session's leftovers: half a record and an INFO for another PC
                            c.sendall(b'\x00\x00\x00\x30FRAMxx' + rec(b'INFO', struct.pack('>6I', 5, nonce ^ 1, 1, 1, 1, 1)))
                        c.sendall(rec(b'INFO', struct.pack('>6I', 5, nonce, 1920, 1080, 30, 1)))
                        if self.mode == 'done':
                            c.sendall(rec(b'DONE', self.reason.encode()))
                    elif tag == b'PING' and nonce is not None:
                        c.sendall(rec(b'PONG', body[:8] + struct.pack('>Q', 99)))
                    elif tag == b'QUIT':
                        self.quit.set()
                if nonce is None or self.mode == 'silent':
                    continue
                if frames:
                    au = frames.pop(0)
                    c.sendall(rec(b'FRAM', struct.pack('>QI', 1000 * self.sent_frames, self.sent_frames) + au))
                    self.sent_frames += 1
                    if self.sent_frames % 30 == 0:
                        c.sendall(stat(self.drop))
                elif time.monotonic() - last_stat >= 0.3:
                    last_stat = time.monotonic()
                    c.sendall(stat(0, made=0 if self.mode == 'no_frames' else 30))
        except OSError:
            pass
        finally:
            c.close()
            self.srv.close()

    def tags(self):
        return [t for t, _ in self.got]


def tcp_video(bridge):
    def open_video(_device):
        p = tg_usb.TcpPipe('127.0.0.1', bridge.port, what='fake Screen Cast bridge')
        p.open()
        opened.append(p)
        return p
    opened = []
    open_video.opened = opened
    return open_video


def control_with(pipe):
    def control(_device):
        made.append(pipe)
        return goggles_link.ControlClient(client='test', opener=lambda: pipe)
    made = []
    control.made = made
    return control


def wait_for(check, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not check():
        time.sleep(0.02)
    return check()


def session(source, tmp_path, record=False):
    rx = ReceiveSession(source, ffmpeg=None, folder=tmp_path, record=record, link_poll_s=0.05)
    rx.start()
    return rx


@pytest.fixture(autouse=True)
def no_tcp_override(monkeypatch):
    monkeypatch.delenv('TG_PIPE_TCP', raising=False)


# -- the stream built above ---------------------------------------------------------------------------------------

def test_the_built_stream_reads_as_60_pictures_with_the_real_sps_size_and_escapes_undone():
    from gui.recv import h264
    kinds = [[n[0] & 0x1f for n in h264.nal_units(u)] for u in UNITS]
    assert kinds[0] == kinds[30] == [9, 7, 8, 5] and all(kinds[i] == [9, 1] for i in range(60) if i % 30)
    assert [h264.pictures(u) for u in UNITS] == [1] * 60
    assert [i for i, u in enumerate(UNITS) if h264.has_sps(u)] == [0, 30]
    assert h264.unit_size(UNITS[0]) == (1920, 1080) and h264.sps_size(SPS) == (1920, 1080)
    with_runs = [i for i in range(60) if escape(slice_rbsp(i)) != slice_rbsp(i)]
    assert {3, 13, 23, 33, 43, 53} <= set(with_runs)
    for i in with_runs:                          # the slice comes back byte for byte once the 03s are taken out
        nal = list(h264.nal_units(UNITS[i]))[-1]
        assert h264._rbsp(nal[1:]) == slice_rbsp(i) and b'\x00\x00\x03' in nal


# -- the wire format --------------------------------------------------------------------------------------------

def test_the_pc_records_are_bridge_h_version_5():
    assert sc.hello(0xA1B2C3D4) == b'\x00\x00\x00\x18HELO' + struct.pack('>5I', 5, 0xA1B2C3D4, 1, 0, 0)
    assert sc.ping(123456789) == b'\x00\x00\x00\x0cPING' + struct.pack('>Q', 123456789)
    assert sc.quit_record() == b'\x00\x00\x00\x04QUIT'
    assert (sc.VERSION, sc.PIXFMT_H264, sc.HELO_BODY, sc.INFO_BODY, sc.STAT_BODY) == (5, 1, 20, 24, 52)
    assert sc.ENTRY == 'screencast' and sc.FIRST_FRAME_S == 4.0 and sc.RECORD_MAX == 16 * 1024 * 1024


def test_the_reader_skips_an_earlier_session_and_parses_every_record():
    r = sc.Reader(7)
    info = rec(b'INFO', struct.pack('>6I', 5, 7, 1920, 1080, 30, 1))
    stale = b'junk' + rec(b'INFO', struct.pack('>6I', 5, 8, 1, 1, 1, 1)) + rec(b'FRAM', b'\0' * 14)
    stream = (stale + info + rec(b'FRAM', struct.pack('>QI', 5, 0) + UNITS[0]) + stat(3)
              + rec(b'PONG', struct.pack('>QQ', 1, 2)) + rec(b'DONE', b'the bridge was stopped'))
    out = []
    for i in range(0, len(stream), 7):           # the INFO magic split across reads
        out += r.feed(stream[i:i + 7])
    kinds = [k for k, _ in out]
    assert kinds == ['info', 'frame', 'stat', 'pong', 'done'], kinds
    assert out[0][1] == {'version': 5, 'nonce': 7, 'w': 1920, 'h': 1080, 'fps': 30, 'pixfmt': 1}
    assert out[1][1]['data'] == UNITS[0] and out[1][1]['pts_us'] == 5
    assert out[2][1]['dropped'] == 3 and out[2][1]['interval_ms'] == 1000
    assert out[4][1]['reason'] == 'the bridge was stopped' and r.skipped == len(stale)
    with pytest.raises(sc.ScreencastRefused):
        sc.Reader(7).feed(info + struct.pack('>I', sc.RECORD_MAX + 1) + b'FRAM')


# -- a whole session ---------------------------------------------------------------------------------------------

def test_a_session_launches_screencast_reads_the_stream_records_it_unchanged_and_quits(tmp_path):
    bridge = FakeScreencastBridge()
    ctl = FakeControlPipe()
    video = tcp_video(bridge)
    src = sc.ScreencastSource(choose=lambda: DEV, open_video=video, control=control_with(ctl))
    rx = session(src, tmp_path, record=True)
    try:
        assert wait_for(lambda: rx.snapshot()['stats']['pictures'] == len(UNITS)), rx.snapshot()
        snap = rx.snapshot()
        assert snap['phase'] == 'live' and snap['message'] == 'shell.rx_msg_no_ffmpeg', snap
        assert (snap['stats']['width'], snap['stats']['height']) == (1920, 1080)
        assert snap['recording'] and src.info['w'] == 1920 and src.skipped > 0
        assert wait_for(lambda: src.stat is not None) and snap['stats']['dropped'] == 2 * (len(UNITS) // 30)
    finally:
        rx.stop(wait=10)
    # the control link: Hello, then one Launch of the screencast entry (replace), nothing else
    assert [r[0] for r in ctl.requests] == ['hello', 'launch'], ctl.requests
    assert ctl.requests[1][1:] == ('screencast', [], True, sc.LAUNCH_READY_MS)
    # the video interface: PING and HELO (liveview: H264, scale 0, fps 0), PINGs, and QUIT on stop
    assert wait_for(bridge.quit.is_set), bridge.tags()
    helo = [b for t, b in bridge.got if t == b'HELO']
    assert len(helo) == 1 and struct.unpack('>5I', helo[0])[2:] == (1, 0, 0)
    assert bridge.tags()[0] == b'PING' and bridge.tags()[-1] == b'QUIT'
    assert video.opened and video.opened[0].sock is None          # closed
    assert wait_for(lambda: rx.snapshot()['phase'] == 'idle')
    saved = list(tmp_path.glob('*.h264'))
    assert len(saved) == 1 and saved[0].read_bytes() == b''.join(UNITS)   # Record: the stream as it came


def test_tg_pipe_tcp_reads_a_bridge_on_this_pc_without_a_launch(tmp_path, monkeypatch):
    bridge = FakeScreencastBridge(stale=False)
    monkeypatch.setenv('TG_PIPE_TCP', '127.0.0.1:%d' % bridge.port)
    src = sc.ScreencastSource(choose=lambda: pytest.fail('no USB look with TG_PIPE_TCP'),
                              control=lambda _d: pytest.fail('no launch with TG_PIPE_TCP'))
    assert sc.available(choose=lambda: pytest.fail('no USB look'))
    rx = session(src, tmp_path)
    try:
        assert wait_for(lambda: rx.snapshot()['stats']['pictures'] == len(UNITS)), rx.snapshot()
    finally:
        rx.stop(wait=10)
    assert wait_for(bridge.quit.is_set)


# -- each refusal has its own message ----------------------------------------------------------------------------

def _no_goggles():
    raise tg_usb.NotInTinkerglassMode('no goggles in tinkerglass mode')


def test_no_goggles_in_tinkerglass_usb_mode_waits_with_its_message(tmp_path):
    src = sc.ScreencastSource(choose=_no_goggles, open_video=lambda d: pytest.fail('nothing is opened'))
    rx = session(src, tmp_path)
    try:
        assert wait_for(lambda: rx.snapshot()['phase'] == 'waiting_link')
        assert rx.snapshot()['message'] == 'shell.rx_msg_tg_no_goggles'
    finally:
        rx.stop(wait=5)
    assert sc.available(choose=_no_goggles) is False and sc.available(choose=lambda: DEV) is True


def _ended(rx):
    assert wait_for(lambda: rx.snapshot()['phase'] == 'error', timeout=12), rx.snapshot()
    return rx.snapshot()


def test_screencast_not_installed_is_its_message_and_nothing_is_sent_on_video(tmp_path):
    bridge = FakeScreencastBridge()
    video = tcp_video(bridge)
    ctl = FakeControlPipe(launch_code=3)       # NOT_INSTALLED: link.c's answer for an unknown entry
    snap = _ended(session(sc.ScreencastSource(choose=lambda: DEV, open_video=video, control=control_with(ctl)),
                          tmp_path))
    assert snap['message'] == 'shell.rx_msg_tg_not_installed' and 'NOT_INSTALLED' in snap['detail'], snap
    assert video.opened[0].sock is None and bridge.got == []


def test_a_busy_video_interface_is_its_message_and_launches_nothing(tmp_path):
    def busy(_device):
        raise tg_usb.UsbBusy("the goggles' video is in use by another program")
    ctl = control_with(FakeControlPipe())
    snap = _ended(session(sc.ScreencastSource(choose=lambda: DEV, open_video=busy, control=ctl), tmp_path))
    assert snap['message'] == 'shell.rx_msg_tg_busy' and ctl.made == [], snap


def test_a_launch_refused_because_pc_display_holds_the_interface_is_the_busy_message(tmp_path):
    bridge = FakeScreencastBridge()
    ctl = FakeControlPipe(launch_code=6, files={sc.BRIDGE_LOG: LOG_BUSY})   # FAILED, the bridge's log says why
    snap = _ended(session(sc.ScreencastSource(choose=lambda: DEV, open_video=tcp_video(bridge),
                                              control=control_with(ctl)), tmp_path))
    assert snap['message'] == 'shell.rx_msg_tg_busy' and 'in use by pcdisplay' in snap['detail'], snap
    assert ('read', sc.BRIDGE_LOG) in ctl.requests


def test_no_frames_within_4_s_is_its_message(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, 'FIRST_FRAME_S', 0.6)           # the real 4 s is pinned in the wire test
    bridge = FakeScreencastBridge(mode='no_frames')
    snap = _ended(session(sc.ScreencastSource(choose=lambda: DEV, open_video=tcp_video(bridge),
                                              control=control_with(FakeControlPipe())), tmp_path))
    assert snap['message'] == 'shell.rx_msg_tg_no_frames' and 'no frame within' in snap['detail'], snap
    assert 'made 0 frames' in snap['detail'] and wait_for(bridge.quit.is_set)


def test_done_from_the_goggles_ends_with_its_reason(tmp_path):
    bridge = FakeScreencastBridge(mode='done')
    snap = _ended(session(sc.ScreencastSource(choose=lambda: DEV, open_video=tcp_video(bridge),
                                              control=control_with(FakeControlPipe())), tmp_path))
    assert snap['message'] == 'shell.rx_msg_tg_ended' and snap['detail'] == bridge.reason, snap


def test_a_bridge_that_never_answers_ends_with_the_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, 'INFO_S', 0.6)
    bridge = FakeScreencastBridge(mode='silent')
    snap = _ended(session(sc.ScreencastSource(choose=lambda: DEV, open_video=tcp_video(bridge),
                                              control=control_with(FakeControlPipe())), tmp_path))
    assert snap['message'] == 'shell.rx_msg_error' and 'did not answer' in snap['detail'], snap
    assert b'QUIT' not in bridge.tags()            # no QUIT before an INFO: it would end the next PC's cast


# -- the window's api and texts ----------------------------------------------------------------------------------

class _Stub:
    name = 'stub'
    wait_key = 'tg_no_goggles'

    def ready(self):
        return False

    def close(self):
        pass


def test_the_api_offers_screencast_only_when_found_and_its_start_skips_the_network_step(tmp_path):
    steps, made = [], []
    kw = dict(net_status=lambda: 'needs_setup', net_setup=lambda: steps.append(1) or {'result': 'ok'},
              make_source=lambda: pytest.fail('not the Live View source'), ffmpeg=lambda: None,
              folder=tmp_path, settings_base=tmp_path, make_screencast=lambda: made.append(1) or _Stub())
    off = api_mod.ReceiveApi(None, None, tg_present=lambda: False, **kw)
    off._read_tg()
    assert off.state()['sources'] == ['live'] and off.state()['source'] == 'live'
    api = api_mod.ReceiveApi(None, None, tg_present=lambda: True, **kw)
    api._read_tg()
    assert api.state()['sources'] == ['live', 'screencast']
    out = api.start({'consent': True, 'source': 'screencast'})
    try:
        assert out['ok'] and made == [1] and steps == [], (out, steps)
        assert wait_for(lambda: api.state()['message'] == 'shell.rx_msg_tg_no_goggles')
        assert api.state()['source'] == 'screencast'
    finally:
        api._close(wait=5)
    assert set('shell.rx_msg_' + k for k in ('tg_no_goggles', 'tg_not_installed', 'tg_busy', 'tg_no_frames',
                                             'tg_ended')) <= set(api_mod.MESSAGES)


NEW_KEYS = ['shell.rx_src_h', 'shell.rx_src_live', 'shell.rx_src_sc', 'shell.rx_src_sc_note'] + [
    'shell.rx_msg_' + k for k in ('tg_no_goggles', 'tg_not_installed', 'tg_busy', 'tg_no_frames', 'tg_ended')]


def test_the_new_texts_are_in_all_14_languages_in_their_own_words_and_credit_the_author():
    files = sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'))
    assert len(files) == 15
    en = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    for f in files:
        t = json.loads(f.read_text(encoding='utf-8'))
        assert all(isinstance(t.get(k), str) and t[k].strip() for k in NEW_KEYS), (f.name, NEW_KEYS)
        assert 'rodrigoniebla-cyber' in t['shell.rx_src_sc_note'] and 'Screen Cast' in t['shell.rx_src_sc'], f.name
        if f.stem != 'en':
            same = [k for k in NEW_KEYS if t[k] == en[k]]
            assert not same, (f.name, same)
    assert '4 s' in en['shell.rx_msg_tg_no_frames']


def test_the_tab_offers_the_source_only_when_the_backend_lists_it():
    html = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    row = re.search(r'<fieldset class="acts rxsource" id="rx-source-row" hidden>(.*?)</fieldset>', html, re.S)
    assert row, 'the source row, hidden by default'
    assert 'id="rx-src-live" value="live" checked' in row.group(1) and 'id="rx-src-sc" value="screencast"' in row.group(1)
    assert "s.sources.indexOf('screencast') >= 0" in html and "o.source = rxSource()" in html
    assert "s.net !== 'needs_setup' || rxSource() === 'screencast'" in html   # no network step for Screen Cast
