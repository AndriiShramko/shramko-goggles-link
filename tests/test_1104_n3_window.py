"""1.10.4, B-130: the window follows an N3 session by the session's own lines.

Two owners sent three reports (1.8.6, 1.10.0, 1.10.3): the picture ran on their DJI Goggles N3 and the window said "Looking
for the goggles, step 1 of 5" for the whole session. The N3 chain never calls the hooks the Goggles 3 path calls, and none
of its "[n3] ..." lines moved a step. Here the real launcher, the real chain (n3_screen over the scripted goggles of
test_n3_screen_twin) and the real window session run together; only the goggles and the PC's encoder are fakes. No USB, no
adb, no FFmpeg.
"""
import io
import json
import socket
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

import gui.jsapi as js
import shramko_goggles_link as sl
from gui import host, stream, texts

import n3_encode  # noqa: E402,I001 - on sys.path once the launcher is imported
import n3_screen  # noqa: E402
import n3_transport  # noqa: E402
import test_n3_screen_twin as twin  # noqa: E402
from test_gui_launcher_hook import real_launcher  # noqa: F401 - the launcher around the N3 mode, without a PC to read

ROOT = Path(__file__).resolve().parent.parent
OPTIONS = [sl.N3_STREAM_FLAG, '%s=01.00.0900' % sl.N3_FW_FLAG]
RUNS = """
    say('LINK state=connected')
    n = 0
    while True:
        n += 60
        say('STATS frames=%d idr=1 fps=60.0 mbps=11.9 send_ms=0.4' % n)
        time.sleep(0.05)
    """

FFMPEG = """import sys, time
out, i = sys.stdout.buffer, 0
start = b'\\0\\0\\0\\1'
head = start + b'\\x67' + b'\\x42' * 12 + start + b'\\x68' + b'\\x42' * 5
while True:
    out.write(start + b'\\x09\\x10' + (head + start + b'\\x65' if i % 30 == 0 else start + b'\\x41') + b'\\x88' * 3000)
    out.flush(); i += 1; time.sleep(1 / 60)
"""


class Seen:
    def __init__(self):
        self.events = []

    def __call__(self, name, payload):
        self.events.append((name, payload))

    def of(self, name):
        return [p for n, p in self.events if n == name]

    def steps(self):
        return [p.get('step_id') for p in self.of('status')]


class N3(twin.FakeN3):
    """The twin's healthy goggles; the PC's sender is a small Python script and the clock is the real one."""
    script, modes, adb_up, refuses, sock = None, ('dxgi-nvenc',), False, None, None

    def __init__(self, firmware=None, log=None):
        super().__init__()
        self._adb_on = self.adb_up

    def enable_developer_access(self):
        if self.refuses:
            return False, self.refuses
        return super().enable_developer_access()

    def find_sender(self):
        return self.script

    def find_ffmpeg(self):
        return 'ffmpeg'

    def detect_encoder(self, only='', first=True, skip=()):
        return [m for m in self.modes if m not in skip][:1]

    def encoder_fps(self, encoder, wanted):
        return wanted

    def encoder_reasons(self):
        return {}

    def connect_stream(self, host_, port):
        return self.sock()

    def now(self):
        return time.monotonic()

    def sleep(self, seconds):
        time.sleep(min(seconds, 0.01))

    def on_stop(self):
        pass

    def emergency_restore(self, timeout=None):
        return True


@pytest.fixture
def window(real_launcher, tmp_path, monkeypatch):  # noqa: F811
    """A window whose N3 card starts the real launcher; .start(script=..., ...) sets the goggles and the sender."""
    def start_log():                                  # the real start_log's effect, into memory
        log = io.StringIO()
        sl.LOG.update(fh=log, console=sys.stdout)
        sys.stdout, sys.stderr = sl.Tee(sys.stdout, log), sl.Tee(sys.stderr, log)

    monkeypatch.setattr(sl, 'LOG', {'path': None, 'fh': None, 'console': None})
    monkeypatch.setattr(sl, 'start_log', start_log)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: print(text, flush=True))
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'sim_cap_leftover', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'n3_analog_kept', lambda shell: [])
    real = n3_encode.sender_cmd
    monkeypatch.setattr(n3_encode, 'sender_cmd', lambda exe, cfg: [sys.executable, '-I', exe] + real(exe, cfg)[1:])

    class Window:
        def __init__(self):
            self.bus, self.seen = host.Bus(), Seen()
            self.bus.sinks.append(self.seen)
            self.session = stream.Session(stream.LauncherCore(guard='held-by-window'), emit=self.bus.emit, join_s=15)

        def start(self, script=None, **goggles):
            if script is not None:
                path = tmp_path / 'sender.py'
                path.write_text('import sys, time\ndef say(t, f=sys.stdout):\n    print(t, file=f, flush=True)\n'
                                + textwrap.dedent(script), encoding='utf-8')
                goggles['script'] = str(path)
            monkeypatch.setattr(n3_transport, 'RealN3Device', type('Goggles', (N3,), goggles))
            self.seen.events.clear()
            assert self.session.run_session('n3_stream', list(OPTIONS)) == js.ok(kind='n3_stream')
            return self

        def wait(self, what, seconds=20):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if what(self.seen):
                    return self.seen
                time.sleep(0.02)
            pytest.fail('the window stayed at %s' % self.seen.steps())

        def ended(self):
            return self.wait(lambda s: s.of('status') and s.of('status')[-1]['state'] in ('ended', 'error', 'idle')
                             and not self.session.busy()).of('status')[-1]

    w = Window()
    yield w
    if w.session.busy():
        w.session.clean_stop('button')


def _runs(seen):
    return 'confirmed' in seen.steps()


def _assert_running(status):
    assert status['state'] == 'picture' and (status['step_n'], status['steps_total']) == (5, 5)
    assert status['step'] == 'The picture is running'
    assert status['text'] == 'The picture is running: this PC sends its screen to the goggles.'


def test_the_window_ends_on_the_running_picture_and_a_second_start_does_too(window):
    window.start(RUNS)
    seen = window.wait(_runs)
    first = [s for s in seen.steps() if s != 'starting']
    assert first == ['looking', 'access', 'install', 'picture', 'confirmed'], first
    _assert_running(seen.of('status')[-1])
    assert [p['step_n'] for p in seen.of('status')] == sorted(p['step_n'] for p in seen.of('status'))
    pic = seen.of('picture')
    assert len(pic) == 1 and pic[0]['encoder'] == 'dxgi-nvenc' and pic[0]['fps'] == 60
    time.sleep(0.4)
    _assert_running(seen.of('status')[-1])                              # it stays there while frames go out
    assert window.session.clean_stop('button')['clean'] is True
    last = window.ended()
    assert last['state'] == 'ended' and 'problem' not in last['text'].lower(), last
    assert seen.steps()[-2] in ('selinux', 'receiver', 'request')
    # the second start: developer access is still on, so that line does not come and nothing waits for it
    window.start(RUNS, adb_up=True)
    seen = window.wait(_runs)
    assert 'access' not in seen.steps() and seen.steps()[-1] == 'confirmed'
    _assert_running(seen.of('status')[-1])
    assert window.session.clean_stop('button')['clean'] is True


def test_a_lost_connection_that_comes_back_says_so_and_ends_on_the_picture_again(window):
    window.start("""
        say('LINK state=connected')
        for i in range(8):
            say('STATS frames=%d idr=1 fps=60.0 mbps=11.9 send_ms=0.4' % (60 * i + 60)); time.sleep(0.05)
        say('LINK state=lost', sys.stderr); time.sleep(0.5)
        say('LINK state=connected')
        n = 600
        while True:
            n += 60
            say('STATS frames=%d idr=1 fps=60.0 mbps=11.9 send_ms=0.4' % n); time.sleep(0.05)
        """)
    seen = window.wait(lambda s: s.steps().count('confirmed') == 2)
    assert seen.steps()[-3:] == ['confirmed', 'again', 'confirmed']
    again = seen.of('status')[-2]
    assert again['state'] == 'waiting' and again['step_n'] == 4 and 'connecting again' in again['step']
    _assert_running(seen.of('status')[-1])


def test_a_failure_names_the_reason_and_the_step_it_stopped_at(window):
    window.start(RUNS, refuses="The goggles aren't plugged in, or aren't switched on yet.")
    last = window.ended()
    assert last['state'] == 'error', last
    assert "The goggles aren't plugged in, or aren't switched on yet." in last['text']
    assert 'It stopped at step 2 of 5.' in last['text']
    assert 'confirmed' not in window.seen.steps() and window.seen.steps()[-1] is None


def test_the_next_encoder_never_moves_the_window_back(window, monkeypatch, tmp_path):
    """The sender cannot use the card, FFmpeg takes over: its route says nothing between the plan line and the end, so the
    launcher tells of the first picture when it was handed to the goggles."""
    ours, theirs = socket.socketpair()
    got = []

    def goggles():
        while True:
            try:
                data = theirs.recv(65536)
            except OSError:
                return
            if not data:
                return
            got.append(len(data))
    threading.Thread(target=goggles, daemon=True).start()
    monkeypatch.setattr(N3, 'sock', staticmethod(lambda: ours))
    ffmpeg = tmp_path / 'ffmpeg.py'
    ffmpeg.write_text(FFMPEG, encoding='utf-8')
    monkeypatch.setattr(n3_screen, 'build_ffmpeg_cmd', lambda *a, **k: [sys.executable, '-I', str(ffmpeg)])
    window.start("""
        say('CreateBitstreamBuffer failed: 8', sys.stderr)
        sys.exit(4)
        """, modes=('dxgi-nvenc', 'nvenc-cpu'))
    seen = window.wait(_runs)
    assert sum(got) > 0
    numbers = [p['step_n'] for p in seen.of('status')]
    assert numbers == sorted(numbers), seen.steps()
    _assert_running(seen.of('status')[-1])
    assert seen.of('picture')[0]['encoder'] == 'nvenc-cpu'


def test_a_sender_that_dies_after_the_picture_is_not_a_normal_end(window):
    window.start("""
        say('LINK state=connected')
        for i in range(6):
            say('STATS frames=%d idr=1 fps=60.0 mbps=11.9 send_ms=0.4' % (60 * i + 60)); time.sleep(0.05)
        sys.exit(3)
        """)
    last = window.ended()
    assert _runs(window.seen)
    assert last['state'] == 'error', last                       # the launcher's exit code is 0 there: "The session ended."


@pytest.mark.parametrize('line', ['the stream stopped: [WinError 10053] connection aborted',
                                  'the receiver on the goggles keeps closing the connection: the stream is ended'])
def test_a_cut_link_names_the_cable(line):
    ev = stream.Events(stream.Session(core=None, emit=Seen()), 'n3_stream')
    for s in ('PC screen -> 127.0.0.1:5572  1920x1080@60fps  12M  nvenc-cpu (OpenN3Display v0.6.3 path)',
              'the first picture is on its way to the goggles', line, 'restoring the DJI screen...'):
        ev.line('[n3] ' + s)
    code, text = stream.own_end(ev, 'n3_stream', 0, stream.ENDED_TEXT)
    assert code == 1 and text.startswith(texts.N3_LOST_TEXT)
    assert stream.own_end(ev, 'n3_stream', 0, stream.STOPPED_TEXT) == (0, stream.STOPPED_TEXT)


def test_a_menu_open_on_the_goggles_is_said_in_the_chains_own_words(window, monkeypatch):
    init = N3.__init__

    def menu(self, *a, **k):
        init(self, *a, **k)
        self.menu_up = True
    monkeypatch.setattr(N3, '__init__', menu)
    window.start(RUNS)
    last = window.ended()
    assert last['state'] == 'error' and 'menu' in last['text'].lower() and 'It stopped at step ' in last['text'], last


def test_other_sessions_do_not_read_n3_lines():
    seen = Seen()
    ev = stream.Events(stream.Session(core=None, emit=seen), 'picture')
    ev.line('[n3] the first picture is on its way to the goggles')
    assert seen.of('status') == []


def test_every_new_step_has_its_words_in_every_language():
    for path in sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json')):
        table = json.loads(path.read_text(encoding='utf-8'))
        for sid, row in list(stream.N3_STEPS.items()) + list(stream.N3_ANALOG_STEPS.items()):
            assert table[stream._KNOWN[row[3]]].strip(), (path.stem, sid)
        assert '{n}' in table['py.texts.n3_step'], path.stem
