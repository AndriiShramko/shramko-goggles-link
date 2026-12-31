"""Lane 181-recv: the Goggles -> PC tab in this program's service mode (adb), measured on 18.12.2026.

DJI Goggles 3, firmware 01.00.16.00: UDP 9003 is owned by dji_sw_uav and bound to 0.0.0.0 in stock and in service
mode; the stream request sent from the goggles themselves to 127.0.0.1:9003 gets the same answers as over the USB
network. So the relay tools/goggles-recv/lvrelay (our own C) runs on the goggles and writes the datagrams to
`adb exec-out`; gui/recv/source.py AdbLiveSource splits the pipe and reassembles the video. Tile "Share Liveview to
Mobile Device via Wi-Fi" off: confirmed + about 10 status datagrams/s, no video (message rx_msg_tile_off after 4 s);
it is off after every goggles power-on. A session that joins a running encoder gets no IDR: the preview needs
'-flags2 +showall' (0 pictures from 654 units without it, 487 with it).

Every stream here is built from hex in the test (no binary file in the repo, gate G6); adb is a fake.
"""
import hashlib
import json
import queue
import re
import struct
from pathlib import Path

import pytest
from settings_guard import real_settings_untouched, real_settings_watch  # noqa: F401

from gui.recv import api as api_mod
from gui.recv import preview as pv
from gui.recv import source as src
from gui.recv.live_protocol import LiveProtocol
from gui.recv.session import ReceiveSession
from gui.recv.source import Source

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / 'gui' / 'ui' / 'i18n'
LANGS = sorted(p.stem for p in I18N.glob('*.json'))
EN = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
WIFI = '"Share Liveview to Mobile Device via Wi-Fi"'
RELAY_C = ROOT / 'tools' / 'goggles-recv' / 'lvrelay' / 'lvrelay.c'
BUILD_SH = ROOT / 'tools' / 'goggles-recv' / 'lvrelay' / 'build.sh'
SESSION = 0x1234


# -- datagrams from hex ---------------------------------------------------------------------------------------------
def datagram(ptype, body_hex='', session=SESSION, seq=0):
    """One LiveView datagram: 8-byte header (length | 0x8000, session, sequence, type, XOR of the first seven)."""
    body = bytes.fromhex(body_hex)
    head = bytearray(struct.pack('<HHHBB', (8 + len(body)) | 0x8000, session, seq, ptype, 0))
    head[7] = LiveProtocol.header_xor(head)
    return bytes(head) + body


def video(payload_hex, part, count, base, session=SESSION):
    """A video part: bytes 8..16 unused here, 17..19 the part index and the unit's part count, payload from 20."""
    where = '%02x%02x%02x' % ((count & 0x7f) | (part & 1) << 7, (part >> 1) & 0xff, (part >> 9) & 0xff)
    return datagram(2, '00' * 9 + where + payload_hex, session, (base + part * 8) & 0xffff)


AUD_SPS = '00000001 0910 00000001 6742c01e95a0'.replace(' ', '')
SLICE_A = '00000001 419a2b3c'.replace(' ', '')
SLICE_B = '00000001 419a4d5e6f'.replace(' ', '')
UNIT_A = bytes.fromhex(AUD_SPS + SLICE_A)
UNIT_B = bytes.fromhex(SLICE_B)
CONFIRM = datagram(0, '0001')
STATUS = datagram(1, '0102030405')
STREAM = b''.join([
    CONFIRM, STATUS,
    video(AUD_SPS, 0, 2, 0x0100), STATUS,
    video(SLICE_B, 0, 1, 0x0300, session=0x4321),        # another session's datagram: ignored by the PC
    video(SLICE_A, 1, 2, 0x0100),
    video(SLICE_B, 0, 1, 0x0200),
])


def test_the_pipe_splits_into_the_same_datagrams_whatever_the_chunks():
    whole, used = src.split_datagrams(STREAM)
    assert used == len(STREAM) and b''.join(whole) == STREAM and len(whole) == 7
    assert [d[6] for d in whole] == [0, 1, 2, 1, 2, 2, 2]
    for size in (1, 2, 7, 33, 4096):
        buf, got = bytearray(), []
        for i in range(0, len(STREAM), size):
            buf += STREAM[i:i + size]
            out, used = src.split_datagrams(buf)
            del buf[:used]
            got += out
        assert got == whole and not buf, size
    out, used = src.split_datagrams(STREAM[:len(CONFIRM) + 3])          # a datagram cut short waits for its rest
    assert out == [CONFIRM] and used == len(CONFIRM)


def test_a_length_below_the_header_means_the_framing_is_lost():
    with pytest.raises(ValueError):
        src.split_datagrams(bytes.fromhex('0580 3412'))


# -- a fake adb -----------------------------------------------------------------------------------------------------
class Pipe:
    def __init__(self):
        self.q = queue.Queue()

    def feed(self, data):
        self.q.put(bytes(data))

    def end(self):
        self.q.put(b'')

    def read(self, _n):
        return self.q.get(timeout=5)

    def close(self):
        pass


class Proc:
    def __init__(self, pipe):
        self.stdout, self.terminated = pipe, False

    def terminate(self):
        self.terminated = True
        self.stdout.end()

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminate()


class FakeAdb:
    def __init__(self, remote_sha=None, stream=b'', end=True, damage=False):
        self.files = {} if remote_sha is None else {src.RELAY_REMOTE: remote_sha}
        self.calls, self.procs = [], []
        self.stream, self.end, self.damage = stream, end, damage

    def shell(self, cmd):
        self.calls.append(('shell', cmd))
        verb, *args = cmd.split()
        if verb == 'sha256sum':
            sha = self.files.get(args[0])
            return '%s  %s\n' % (sha, args[0]) if sha else ''
        if verb == 'mv':
            self.files[args[2]] = self.files.pop(args[1])
        if verb == 'rm':
            for path in args[1:]:
                self.files.pop(path, None)
        return ''

    def push(self, local, remote):
        self.calls.append(('push', remote))
        data = Path(local).read_bytes() + (b'!' if self.damage else b'')
        self.files[remote] = hashlib.sha256(data).hexdigest()

    def exec_out(self, cmd):
        self.calls.append(('exec-out', cmd))
        pipe = Pipe()
        if self.stream:
            pipe.feed(self.stream)
        if self.end:
            pipe.end()
        proc = Proc(pipe)
        self.procs.append(proc)
        return proc


@pytest.fixture
def relay(tmp_path):
    """A stand-in relay file made by the test, and its SHA-256 (the pin the source checks)."""
    path = tmp_path / 'ggl_lvrelay'
    path.write_bytes(b'relay built by build.sh')
    return str(path), hashlib.sha256(path.read_bytes()).hexdigest()


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make_source(adb, relay, clock=None):
    path, sha = relay
    return src.AdbLiveSource(find=lambda: adb, helper=path, helper_sha256=sha, clock=clock or Clock())


def drain(source, turns=100):
    units = []
    for _ in range(turns):
        try:
            unit = source.read()
        except OSError:
            return units, True
        if unit is not None:
            units.append(unit)
    return units, False


def _only_tmp_writes(calls):
    for kind, what in calls:
        if kind == 'push':
            assert what == src.RELAY_REMOTE + '.tmp', what
        elif kind == 'shell':
            verb, *paths = what.replace('2>/dev/null', '').split()
            assert verb in ('sha256sum', 'chmod', 'mv', 'rm'), what
            assert all(p.startswith('/data/local/tmp/') for p in paths if p.startswith('/')), what
            assert 'setprop' not in what and '/system' not in what and 'kill' not in what, what
        else:
            assert (kind, what) == ('exec-out', '/data/local/tmp/ggl_lvrelay - 0 2>/dev/null'), what


def test_the_source_gives_the_units_of_the_relays_session(relay):
    adb = FakeAdb(remote_sha=relay[1], stream=STREAM)
    s = make_source(adb, relay)
    try:
        assert s.ready() and s.name == 'adb'
        s.open()
        units, ended = drain(s)
    finally:
        s.close()
    assert units == [UNIT_A, UNIT_B] and ended and s.confirmed and s.dropped == 0
    assert ('push', src.RELAY_REMOTE + '.tmp') not in adb.calls          # the goggles had these bytes already
    assert adb.calls == [('shell', 'sha256sum /data/local/tmp/ggl_lvrelay 2>/dev/null'),
                         ('shell', 'chmod 755 /data/local/tmp/ggl_lvrelay'),
                         ('exec-out', '/data/local/tmp/ggl_lvrelay - 0 2>/dev/null'),
                         ('shell', 'rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp')]
    _only_tmp_writes(adb.calls)


def test_the_relay_is_copied_only_when_the_goggles_have_other_bytes(relay):
    adb = FakeAdb(remote_sha='0' * 64)
    s = make_source(adb, relay)
    try:
        assert s.ready()
        s.open()
    finally:
        s.close()
    assert s.copied and adb.files == {}                             # close() removed it again
    assert [c for c in adb.calls if c[0] != 'exec-out'] == [
        ('shell', 'sha256sum /data/local/tmp/ggl_lvrelay 2>/dev/null'),
        ('push', '/data/local/tmp/ggl_lvrelay.tmp'),
        ('shell', 'sha256sum /data/local/tmp/ggl_lvrelay.tmp 2>/dev/null'),
        ('shell', 'mv -f /data/local/tmp/ggl_lvrelay.tmp /data/local/tmp/ggl_lvrelay'),
        ('shell', 'chmod 755 /data/local/tmp/ggl_lvrelay'),
        ('shell', 'rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp')]
    _only_tmp_writes(adb.calls)
    assert all(p.terminated for p in adb.procs)                    # close() ended the local adb process


def test_a_damaged_copy_is_removed_and_nothing_starts(relay):
    adb = FakeAdb(damage=True)
    s = make_source(adb, relay)
    assert s.ready()
    with pytest.raises(OSError, match='damaged'):
        s.open()
    s.close()
    assert ('shell', 'rm -f /data/local/tmp/ggl_lvrelay.tmp') in adb.calls
    assert not [c for c in adb.calls if c[0] == 'exec-out' or c[1].startswith('mv ')]
    _only_tmp_writes(adb.calls)


# -- the relay leaves the goggles again (review 18.12: it stayed in /data/local/tmp, a .tmp after a failed push) ----

REMOVE = ('shell', 'rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp')
REMOVE_TMP = ('shell', 'rm -f /data/local/tmp/ggl_lvrelay.tmp')


class WatchingAdb(FakeAdb):
    """Notes, at the rm, whether the relay's local adb process had already ended."""

    def shell(self, cmd):
        if cmd.startswith('rm '):
            self.ended_at_rm = [p.terminated for p in self.procs]
        return super().shell(cmd)


def test_close_removes_the_relay_and_its_tmp_after_the_relay_ended(relay):
    adb = WatchingAdb(remote_sha=relay[1], end=False)
    s = make_source(adb, relay)
    assert s.ready()
    s.open()
    adb.files[src.RELAY_REMOTE + '.tmp'] = 'left by an earlier run'
    s.close()
    assert adb.calls[-1] == REMOVE and adb.ended_at_rm == [True]
    assert adb.files == {}
    s.close()                                                       # a second close sends nothing more
    assert adb.calls.count(REMOVE) == 1
    _only_tmp_writes(adb.calls)


def test_the_next_start_copies_the_relay_again(relay):
    adb = FakeAdb()
    s = make_source(adb, relay)
    for _ in range(2):
        assert s.ready()
        s.open()
        s.close()
    assert [c for c in adb.calls if c[0] == 'push'] == [('push', '/data/local/tmp/ggl_lvrelay.tmp')] * 2
    assert adb.calls.count(REMOVE) == 2 and adb.files == {}


class BrokenPush(FakeAdb):
    def push(self, local, remote):
        self.calls.append(('push', remote))
        self.files[remote] = 'part of the file'
        raise RuntimeError('push %s failed: device offline' % remote)


def test_a_failed_push_removes_the_tmp(relay):
    adb = BrokenPush()
    s = make_source(adb, relay)
    assert s.ready()
    with pytest.raises(OSError, match='device offline'):
        s.open()
    # the .tmp first, then open() closes as at Stop (181 re-review (a), tests/test_recv_failed_start_cleanup.py)
    assert adb.calls[-2:] == [REMOVE_TMP, REMOVE] and adb.files == {}
    _only_tmp_writes(adb.calls)


def test_a_failed_relay_start_removes_the_relay(relay):
    class NoExecOut(FakeAdb):
        def exec_out(self, cmd):
            raise OSError('adb exec-out did not start')

    adb = NoExecOut(remote_sha=relay[1])
    s = make_source(adb, relay)
    assert s.ready()
    with pytest.raises(OSError, match='exec-out'):
        s.open()
    assert adb.calls[-1] == REMOVE and adb.files == {}


@pytest.mark.parametrize('answer', [RuntimeError('adb: device offline'), 'rm: /data/local/tmp/ggl_lvrelay: Read-only'])
def test_an_rm_that_fails_is_one_log_line_never_an_exception(relay, monkeypatch, answer):
    from gui.recv import share_switch
    lines = []
    monkeypatch.setattr(share_switch, 'run_log', lines.append)

    class RmFails(FakeAdb):
        def shell(self, cmd):
            if cmd.startswith('rm '):
                self.calls.append(('shell', cmd))
                if isinstance(answer, Exception):
                    raise answer
                return answer
            return super().shell(cmd)

    adb = RmFails(remote_sha=relay[1])
    s = make_source(adb, relay)
    assert s.ready()
    s.open()
    s.close()
    assert adb.calls[-1] == REMOVE and len(lines) == 1
    assert 'rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp' in lines[0]
    assert ('RuntimeError' if isinstance(answer, Exception) else 'Read-only') in lines[0]


def test_a_relay_file_that_is_not_the_pinned_build_is_never_copied(relay, tmp_path):
    adb = FakeAdb()
    s = src.AdbLiveSource(find=lambda: adb, helper=relay[0], helper_sha256='f' * 64)
    assert s.ready()
    with pytest.raises(OSError, match='pinned'):
        s.open()
    missing = src.AdbLiveSource(find=lambda: adb, helper=str(tmp_path / 'none'), helper_sha256=relay[1])
    assert missing.ready()
    with pytest.raises(OSError, match='build.sh'):
        missing.open()
    assert adb.calls == []


def test_not_in_service_mode_is_not_ready_and_waits_with_the_no_link_message(relay):
    s = make_source(None, relay)
    assert not s.ready() and s.wait_key == 'no_adapter'
    with pytest.raises(OSError):
        s.open()


def test_confirmed_without_video_for_4_s_asks_for_the_tile(relay):
    clock = Clock()
    adb = FakeAdb(remote_sha=relay[1], stream=CONFIRM + STATUS, end=False)
    s = make_source(adb, relay, clock)
    try:
        assert s.ready()
        s.open()
        assert s.read() is None and s.confirmed
        clock.t += 3.9
        assert s.waiting_key() == ''
        clock.t += 0.1
        assert s.waiting_key() == 'tile_off'
        adb.procs[-1].stdout.feed(video(SLICE_B, 0, 1, 0x0200))     # the person turned the tile on
        assert s.read() == UNIT_B and s.waiting_key() == ''
    finally:
        s.close()


class TileOff(Source):
    name = 'adb'

    def __init__(self, key):
        self.key = key

    def waiting_key(self):
        return self.key


@pytest.mark.parametrize('key, message', [('tile_off', 'shell.rx_msg_tile_off'),
                                          ('', 'shell.rx_msg_waiting_picture')])
def test_the_window_shows_the_sources_reason_while_waiting_for_the_picture(key, message):
    rx = ReceiveSession(TileOff(key))
    rx.phase = 'waiting_picture'
    assert rx.snapshot()['message'] == message
    assert message in api_mod.MESSAGES


# -- Start picks the path ---------------------------------------------------------------------------------------
class AdbStub(Source):
    name = 'adb'
    wait_key = 'no_adapter'

    def ready(self):
        return False

    def close(self):
        pass


class UdpStub(AdbStub):
    name = 'udp'
    wait_key = ''


class PC:
    def __init__(self, busy=False):
        self.is_busy = busy

    def busy(self):
        return self.is_busy


def _api(tmp_path, **kw):
    kw.setdefault('make_source', UdpStub)
    kw.setdefault('make_adb_source', AdbStub)
    return api_mod.ReceiveApi(kw.pop('pc', PC()), None, net_status=lambda: 'needs_setup', ffmpeg=lambda: None,
                              folder=tmp_path / 'videos', settings_base=tmp_path, tg_present=lambda: False,
                              platform='win32', **kw)


def test_service_mode_starts_the_adb_relay_without_the_network_step(tmp_path):
    asked = []

    def no_network_step():
        pytest.fail('service mode needs no network step (no administrator permission)')

    api = _api(tmp_path, service_goggles=lambda: asked.append(1) or object(), net_setup=no_network_step)
    try:
        out = api.start({'consent': True})
        assert out['ok'] and asked == [1] and api._rx.source.name == 'adb'
        state = api.state()
        assert state['net'] == 'ready' and state['message'] != 'shell.rx_msg_needs_setup'
    finally:
        api._close(wait=5)


def test_without_service_mode_start_keeps_the_otg_network_path(tmp_path):
    steps = []
    api = _api(tmp_path, service_goggles=lambda: None,
               net_setup=lambda: steps.append(1) or {'result': 'cancelled', 'detail': ''})
    try:
        out = api.start({'consent': True})
        assert out == {'ok': False, 'message': 'shell.rx_msg_setup_cancelled', 'detail': ''} and steps == [1]
        assert api._rx is None
    finally:
        api._close(wait=5)


def test_adb_is_not_asked_while_the_pc_to_goggles_stream_runs(tmp_path):
    api = _api(tmp_path, pc=PC(busy=True), service_goggles=lambda: pytest.fail('adb asked while busy'))
    assert api.start({'consent': True})['message'] == 'shell.rx_msg_busy_pc'


def test_the_default_lookup_is_the_device_picking_helper_of_the_launcher():
    text = (ROOT / 'gui' / 'recv' / 'source.py').read_text(encoding='utf-8')
    body = text[text.index('def find_service_goggles'):text.index('def _remote_sha')]
    assert 'adb.find_goggles()' in body and 'devices()' not in body and '[0]' not in body.replace('_ADB_PATH[0]', '')


# -- the preview decodes a stream that joined a running encoder -----------------------------------------------------
def test_the_preview_shows_pictures_without_an_idr():
    cmd = pv.preview_command('ffmpeg')
    at = cmd.index('-flags2')
    assert cmd[at + 1] == '+showall' and at < cmd.index('-i')
    doc = pv.preview_command.__doc__
    assert '654' in doc and '487' in doc and 'IDR' in doc


# -- the relay's source and build -----------------------------------------------------------------------------------
def _c_bytes(name, size):
    text = RELAY_C.read_text(encoding='utf-8')
    found = re.search(r'uint8_t %s\[%d\] = \{(.*?)\};' % (name, size), text, re.S)
    return bytearray(int(x, 16) for x in re.findall(r'0x[0-9a-f]{2}', found.group(1)))


def test_the_relay_sends_the_same_request_and_acknowledgement_as_live_protocol():
    hs = bytearray(LiveProtocol(session=0).create_handshake())
    ack = bytearray(LiveProtocol(session=0)._create_ack(0))
    hs[7] = ack[7] = 0                                  # the checksum is computed at run time in both
    assert _c_bytes('hs', 48) == hs and _c_bytes('ack', 30) == ack


def test_the_relay_source_writes_nothing_on_the_goggles_and_ends_with_stdout():
    text = RELAY_C.read_text(encoding='utf-8')
    code = re.sub(r'//[^\n]*', '', text)
    assert text.startswith('// SPDX-License-Identifier: AGPL-3.0-or-later')
    assert 'knpuma' in text and 'MIT' in text and 'goggle-3-liveview-LICENSE.txt' in text
    for banned in ('setprop', '/system', 'kill(', 'fopen', 'system(', 'exec'):
        assert banned not in code, banned
    assert 'strcmp(argv[1], "-")' in code and 'seconds == 0' in code
    assert 'stdout_gone()' in code and 'stdout_put(buf' in code and 'SIGPIPE, SIG_DFL' in code
    assert 'INADDR_LOOPBACK' in code and '9003' in code


def test_the_relay_acks_a_unit_before_it_writes_it_and_writes_stdout_out_per_unit():
    # Live 18.12, Goggles 3, service mode, 10 s of the home screen: a relay that wrote every datagram unbuffered and
    # acked after that write lost 29 frames in 260 slices (frame_num gaps); ack first + buffered output lost 0 of 289.
    code = re.sub(r'//[^\n]*', '', RELAY_C.read_text(encoding='utf-8'))
    loop = code[code.index('ssize_t len = recv('):code.index('close(s);')]
    ack = loop.index('send(s, ack, sizeof ack, 0)')
    first_write = re.search(r'(write_all|stdout_put|write|fwrite)\(\s*buf\b', loop)
    assert first_write and ack < first_write.start(), 'the ack must not wait for the adb pipe'
    assert not re.search(r'\bwrite\(|write_all\(', loop), 'no unbuffered write in the receive loop'
    put = first_write.start()
    after = loop[put:]
    assert re.search(r'if \(\(last \|\| !video\) && stdout_flush\(\) < 0\) break;', after), 'a complete unit goes out'
    timeout = re.search(r'if \(len <= 0\) \{(.*?)continue;', loop, re.S)
    assert timeout and 'stdout_flush() < 0) break;' in timeout.group(1), 'a 250 ms silence writes the buffer out'
    assert re.search(r'\}\s*stdout_flush\(\);\s*close\(s\);', code), 'the buffer goes out before the end'
    assert 'static uint8_t out_buf[256 << 10];' in code
    assert re.search(r'out_len \+ len > sizeof out_buf && stdout_flush\(\) < 0\) return -1;', code)


def test_the_build_is_dynamic_android24_and_checks_the_pin():
    text = BUILD_SH.read_text(encoding='utf-8')
    assert 'android-ndk-r26d' in text and 'aarch64-linux-android24-clang' in text
    assert re.search(r'"\$CLANG" -O2 -s ', text) and not re.search(r'\s-static\b', text.replace('-static builds', ''))
    assert 'RELAY_SHA256' in text and 'gui/recv/source.py' in text
    assert re.fullmatch(r'[0-9a-f]{64}', src.RELAY_SHA256)
    assert src.RELAY_COMMAND == '/data/local/tmp/ggl_lvrelay - 0 2>/dev/null'
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert 'ggl_lvrelay' in spec and 'RELAY_SHA256' in spec
    third = (ROOT / 'THIRD_PARTY.md').read_text(encoding='utf-8')
    assert 'tools/goggles-recv/lvrelay/lvrelay.c' in third


# -- the texts ------------------------------------------------------------------------------------------------------
AFTER_EACH_POWER_ON = {
    'en': 'after each power-on', 'es': 'después de cada encendido', 'cs': 'po každém zapnutí', 'de': 'nach jedem Einschalten',
    'fr': 'après chaque mise sous tension', 'hu': 'minden bekapcsolás után', 'id': 'setiap kali goggles dinyalakan',
    'it': 'dopo ogni accensione', 'nl': 'na elke keer aanzetten', 'pl': 'po każdym włączeniu',
    'pt-BR': 'cada vez que ligar', 'ru': 'после каждого включения', 'tr': 'her açılıştan sonra',
    'uk': 'після кожного ввімкнення', 'zh-Hans': '每次开机后',
    'hi': 'हर बार गॉगल्स चालू करने के बाद',
}


@pytest.mark.parametrize('lang', LANGS)
def test_every_language_has_the_tile_message_the_album_line_and_the_power_on_step(lang):
    assert sorted(AFTER_EACH_POWER_ON) == LANGS and len(LANGS) == 16
    table = json.loads((I18N / (lang + '.json')).read_text(encoding='utf-8'))
    tile, album = table['shell.rx_msg_tile_off'], table['shell.rx_help_album']
    step = table['shell.rx_help_steps'].split('\n')[2]
    assert WIFI in tile and '5D' in tile and 'DJI' in tile, (lang, tile)
    assert re.search(r'(?i)alb|álbum|альбом|相册', album), (lang, album)
    assert 'DJI' in album, (lang, album)
    assert AFTER_EACH_POWER_ON[lang] in step and WIFI in step, (lang, step)
    if lang != 'en':
        assert tile != EN['shell.rx_msg_tile_off'] and album != EN['shell.rx_help_album'], lang


def test_the_album_line_is_in_the_tab_help():
    html = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    found = re.search(r'<li data-i18n="shell.rx_help_album">([^<]+)</li>', html)
    assert found and found.group(1) == EN['shell.rx_help_album']
    assert EN['shell.rx_help_album'].startswith("Full-screen playback in the goggles' Album is not shared by DJI")
