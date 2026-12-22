"""Review 39, adversary of PR #397 (--tinkerglass), m1-m5. Fakes only: no USB, no goggles, nothing sent anywhere.

Each test below fails on intake/pr-155 16f3a9ef:
- m1: Back was known only from the bridge's log line; a lost line meant Launch again with replace=True ~3 s later, and
  PC Display came back over the goggles' own screen. Now tinkerglass' status (control 1) decides; with no answer,
  a limit (tinkerglass_mode.LEFT_MAX).
- m2: Launches that brought no picture repeated without end. Now tinkerglass_mode.START_MAX in a row, then one Fatal.
- m3: --goggles on Linux / macOS matched a part of the product string and took the first of two. Now the whole name
  (or <bus>-<address>), and two that answer to it are refused with their list.
- m4: tg_wire.ProtoError ended reader_loop with lost and stop unset: the sender went on blind.
- m5: an error after the handshake (a TypeError on an Info field) left the video interface open.
"""
import socket
import threading
from types import SimpleNamespace

import pytest

import goggles_link as gl
import tg_usb
import tg_wire as tg
import tinkerglass_mode as tm
from fake_tg_bridge import FakeControlPipe

import shramko_goggles_link as sl  # noqa: E402

UP_INFO = dict(version=4, fb_w=1920, fb_h=1080, decoder=2, headtrack=0, flags=64)


# ---- m1, m2: the launcher's rounds ----------------------------------------------------------------

def _lost_up(text='the goggles stopped answering (connection closed)'):
    """A session that was up (the handshake gave an Info) and then ended."""
    def go():
        gl._STATE['launched'], gl._STATE['info'] = True, dict(UP_INFO)
        raise _eyepiece().GogglesLost(text)
    return go


def _lost_no_picture(text='cannot start PC Display on the goggles (PC Display did not start on the goggles (FAILED))'):
    """A Launch went out, no picture came."""
    def go():
        gl._STATE['launched'] = True
        raise _eyepiece().GogglesLost(text)
    return go


def _lost_no_launch(text='cannot start PC Display on the goggles (the tinkerglass mods are not running)'):
    """The hello on control 1 was not answered: no Launch went out (waiting for the person to start the mods)."""
    def go():
        raise _eyepiece().GogglesLost(text)
    return go


def _eyepiece():
    import eyepiece_pc
    return eyepiece_pc


def _rounds(monkeypatch, outcomes, control=None, present=None):
    """tinkerglass_rounds with eyepiece_pc.run doing the given outcomes in turn (a callable, or None: a normal end).
    `control`: the control-1 client bridge_state() asks; `present`: tinkerglass_mode.present answers in turn.
    Returns (said, runs)."""
    ep_pc = _eyepiece()
    said, runs = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'set_phase', lambda phase: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    answers = iter(present) if present is not None else None
    monkeypatch.setattr(tm, 'present', lambda log=None: True if answers is None else next(answers))
    monkeypatch.setattr(tm, 'choose', lambda: None)
    monkeypatch.setitem(gl._STATE, 'back', False)
    monkeypatch.setattr(gl, 'control', lambda: control if control is not None else _no_control())
    it = iter(outcomes)

    def run(args, log=print):
        runs.append(args.transport)
        o = next(it)
        if o is not None:
            o()
    pc = SimpleNamespace(run=run, GogglesLost=ep_pc.GogglesLost, StreamError=ep_pc.StreamError,
                         PictureStopped=ep_pc.PictureStopped, ReceiverRefused=ep_pc.ReceiverRefused)
    try:
        sl.tinkerglass_rounds([], SimpleNamespace(), pc)
    finally:
        gl._STATE['info'], gl._STATE['launched'] = None, False
    return said, runs


def _client(apps):
    return gl.ControlClient(opener=lambda: FakeControlPipe(apps=apps))


def _no_control():
    def gone():
        raise tg_usb.UsbGone('the goggles left USB')
    return gl.ControlClient(opener=gone)


def test_m1_status_without_pc_display_ends_the_run_with_no_new_launch(monkeypatch):
    said, runs = _rounds(monkeypatch, [_lost_up(), None], control=_client([('pcdisplay', 0)]))
    assert runs == ['tinkerglass']
    assert tm.LEFT_TEXT in said


def test_m1_pc_display_still_running_is_a_lost_link_and_comes_back(monkeypatch):
    said, runs = _rounds(monkeypatch, [_lost_up(), None], control=_client([('pcdisplay', 4242)]))
    assert runs == ['tinkerglass', 'tinkerglass']
    assert tm.LEFT_TEXT not in said


def test_m1_no_answer_from_status_stops_at_the_limit(monkeypatch):
    said, runs = _rounds(monkeypatch, [_lost_up()] * 5 + [None], control=_no_control())
    assert any('times in a row' in s for s in said), said
    assert len(runs) == tm.LEFT_MAX
    assert tm.LEFT_MAX_TEXT % tm.LEFT_MAX in said


def test_m1_no_answer_after_a_pulled_cable_is_not_counted(monkeypatch):
    # each end: the loop's present() (True), then present() after no answer (False: the goggles left)
    outcomes = [_lost_up()] * (tm.LEFT_MAX + 1) + [None]
    said, runs = _rounds(monkeypatch, outcomes, control=_no_control(), present=[True, False] * 10)
    assert len(runs) == tm.LEFT_MAX + 2
    assert not any('times in a row' in s for s in said)


def test_m1_bridge_state_reads_the_status_apps():
    assert gl.bridge_state(_client([('pcdisplay', 0), ('osd', 77)])) == 'gone'
    assert gl.bridge_state(_client([('pcdisplay', 4242)])) == 'running'
    assert gl.bridge_state(_client([('osd', 77)])) is None
    assert gl.bridge_state(_no_control()) is None


def test_m2_launches_without_a_picture_stop_at_the_limit(monkeypatch):
    starts = []

    def no_picture():
        starts.append(1)
        _lost_no_picture()()
    with pytest.raises(sl.Fatal) as e:
        _rounds(monkeypatch, [no_picture] * 6 + [None])
    assert len(starts) == tm.START_MAX                    # no 4th Launch
    assert ('did not start on the goggles %d times in a row' % tm.START_MAX) in str(e.value)
    assert 'FAILED' in str(e.value)


def test_m2_the_count_is_launches_in_a_row(monkeypatch):
    # a picture in between starts the count again; waiting for the mods (no Launch went out) does not count
    outcomes = ([_lost_no_picture()] * (tm.START_MAX - 1) + [_lost_up()]
                + [_lost_no_picture()] * (tm.START_MAX - 1) + [_lost_no_launch()] * 5 + [None])
    said, runs = _rounds(monkeypatch, outcomes, control=_client([('pcdisplay', 4242)]))
    assert len(runs) == len(outcomes)


def test_m2_the_goggles_leaving_usb_start_the_count_again(monkeypatch):
    # present() per loop: True, True, False (wait), True, True, ... : two starts, the goggles leave, two more
    outcomes = [_lost_no_picture()] * (2 * (tm.START_MAX - 1)) + [None]
    present = [True] * (tm.START_MAX - 1) + [False] + [True] * 20
    said, runs = _rounds(monkeypatch, outcomes, present=present)
    assert len(runs) == len(outcomes)


def test_m2_launch_sent_only_after_the_hello_was_answered():
    gl.new_round()
    c = gl.ControlClient(opener=lambda: FakeControlPipe())
    c.launch('pcdisplay', ['-1'])
    assert gl.launch_sent()
    gl.new_round()
    with pytest.raises(OSError):
        _no_control().launch('pcdisplay', ['-1'])
    assert not gl.launch_sent()


# ---- m3: --goggles on Linux / macOS -------------------------------------------------------------

def _dev(bus, address):
    return SimpleNamespace(bcdDevice=tg_usb.MODE_BCD, bus=bus, address=address, iProduct=0,
                           get_active_configuration=lambda: [], set_configuration=lambda *a: None)


def _named(monkeypatch, names, want):
    devs = [_dev(*key) for key in names]
    by_id = {id(d): n for d, n in zip(devs, names.values())}
    monkeypatch.setattr(tg_usb, '_product', lambda dev: by_id[id(dev)])
    monkeypatch.setenv('SHRAMKO_GOGGLES', want)
    return devs


def test_m3_a_part_of_the_name_names_nothing(monkeypatch):
    devs = _named(monkeypatch, {(1, 4): 'DJI Goggles 3-AAA', (2, 9): 'DJI Goggles 3-BBB'}, 'Goggles 3-BBB')
    with pytest.raises(tg_usb.NotInTinkerglassMode):
        tg_usb.choose('linux', devices=devs)


def test_m3_two_with_the_same_name_are_refused_with_their_list(monkeypatch):
    devs = _named(monkeypatch, {(1, 4): 'DJI Goggles 3', (2, 9): 'DJI Goggles 3'}, 'DJI Goggles 3')
    with pytest.raises(tg_usb.TwoTinkerglass) as e:
        tg_usb.choose('darwin', devices=devs)
    assert e.value.names == ['DJI Goggles 3 at 1-4', 'DJI Goggles 3 at 2-9']


def test_m3_the_whole_name_or_the_bus_place_names_one(monkeypatch):
    names = {(1, 4): 'DJI Goggles 3', (2, 9): 'DJI Goggles 3'}
    devs = _named(monkeypatch, names, '2-9')
    assert tg_usb.choose('linux', devices=devs).key == ('usb', 2, 9)
    devs = _named(monkeypatch, {(1, 4): 'DJI Goggles 3-AAA', (2, 9): 'DJI Goggles 3-BBB'}, 'dji goggles 3-bbb')
    assert tg_usb.choose('linux', devices=devs).key == ('usb', 2, 9)


# ---- m4: reader_loop ----------------------------------------------------------------------------

class _Sock:
    def __init__(self, data):
        self.data = list(data)

    def settimeout(self, t):
        pass

    def reader(self):
        return gl.TgReader()

    def recv(self, n=65536):
        if self.data:
            return self.data.pop(0)
        raise socket.timeout()


@pytest.mark.parametrize('data', [
    b'\x00\x00\x00\x00',                       # a record length of 0: not a protocol v4 bridge
    b'\x00\x00\x00\x03' + b'\x0a\x05x',        # a record whose field says 5 bytes and holds 1
], ids=['bad-length', 'truncated-field'])
def test_m4_a_record_that_cannot_be_read_ends_the_session_as_lost(data):
    ep_pc = _eyepiece()
    stats, stop, lines = {}, threading.Event(), []
    t = threading.Thread(target=ep_pc.reader_loop, args=(_Sock([data]), stats, None, stop, lines.append),
                         daemon=True)
    errors = []
    old_hook = threading.excepthook
    threading.excepthook = lambda a: errors.append(a.exc_type)
    try:
        t.start()
        t.join(5.0)
    finally:
        threading.excepthook = old_hook
    assert not t.is_alive() and not errors
    assert stats.get('lost') is True and stop.is_set()
    assert any('could not read what the receiver sent' in s for s in lines)


def test_m4_a_stop_by_the_sender_is_not_lost():
    ep_pc = _eyepiece()
    stats, stop = {}, threading.Event()
    stop.set()
    ep_pc.reader_loop(_Sock([]), stats, None, stop, None)
    assert 'lost' not in stats


# ---- m5: the video interface after the handshake --------------------------------------------------

class _VideoPipe:
    def __init__(self, info_flags=b'\x01'):
        self.closed = False
        self.out = []
        self.info_flags = info_flags

    def send(self, data, timeout_ms=3000):
        for env in tg.RecordReader().feed(data):
            f = tg.fields(env)
            if tg.T_PING in f and not self.out:
                info = tg.Msg().uint(1, 4).uint(2, 1920).uint(3, 1080).uint(4, 2).bytes_(6, self.info_flags)
                self.out.append(tg.record(tg.Msg().raw(tg.T_INFO, info.finish()).finish()))
            elif tg.T_CONFIGURE in f:
                ack = tg.Msg().uint(2, 0)
                self.out.append(tg.record(tg.Msg().string(tg.T_ID, '1').raw(tg.T_CONFIGURE_ACK, ack.finish())
                                          .finish()))

    def recv(self, timeout_ms=500):
        return self.out.pop(0) if self.out else b''

    def close(self):
        self.closed = True


def _video(monkeypatch, pipe):
    monkeypatch.setattr(tg_usb, 'tcp_override', lambda: None)
    monkeypatch.setattr(tg_usb, 'open_interface', lambda protocol, device=None: pipe)
    monkeypatch.setattr(gl, 'control', lambda: SimpleNamespace(launch=lambda *a, **k: {'pid': 7, 'ready': True}))


def test_m5_an_info_field_of_the_wrong_type_is_refused_and_closes_the_video_interface(monkeypatch):
    pipe = _VideoPipe()
    _video(monkeypatch, pipe)
    with pytest.raises(gl.TinkerglassError) as e:
        gl.open_tinkerglass(log=lambda s: None)
    assert e.value.permanent and 'cannot read' in str(e.value)
    assert pipe.closed


def test_m5_any_error_after_the_handshake_closes_the_video_interface(monkeypatch):
    pipe = _VideoPipe()
    _video(monkeypatch, pipe)
    monkeypatch.setattr(gl, '_handshake', lambda p, codec, log: (dict(UP_INFO, flags=b'\x01'), b''))
    with pytest.raises(TypeError):
        gl.open_tinkerglass(log=lambda s: None)
    assert pipe.closed
    assert gl.bridge_info() is None
