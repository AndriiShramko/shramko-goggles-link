"""lane 181-recv: the Goggles -> PC tab's Start brings goggles in normal mode into service mode itself (Windows), so
DJI's share tile is switched on by the adb source with no hands in the goggles' menu. Fakes only: no goggles, no USB,
no adb, no network step."""
import threading
import time

import pytest

import shramko_goggles_link as sl
from gui.recv import api as api_mod
from gui.recv import session as session_mod
from gui.recv.source import Source

NORMAL = {'bus': 'WM170-1234567890', 'why': ''}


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


class Goggles:
    """In service mode only after the reach ran (find_service_goggles' answer)."""

    def __init__(self):
        self.service = False
        self.reached = []

    def find(self):
        return object() if self.service else None

    def reach(self, bus, total_s, cancel=None, silent=None):
        self.reached.append((bus, total_s))
        self.service = True


def _no_network_step():
    pytest.fail('the network step ran (administrator permission) where service mode was reached')


@pytest.fixture
def make(tmp_path):
    made = []

    def build(**kw):
        logs = kw.pop('logs', [])
        kw.setdefault('make_source', UdpStub)
        kw.setdefault('make_adb_source', AdbStub)
        kw.setdefault('net_setup', _no_network_step)
        kw.setdefault('platform', 'win32')
        api = api_mod.ReceiveApi(kw.pop('pc', PC()), None, net_status=kw.pop('net_status', lambda: 'ready'),
                                 ffmpeg=lambda: None, folder=tmp_path / 'videos', settings_base=tmp_path,
                                 tg_present=lambda: False, log=logs.append, **kw)
        made.append(api)
        return api
    yield build
    for api in made:
        t = api._reach_thread
        if t is not None:
            t.join(10)
        api._close(wait=5)
    assert not session_mod.receiving()


def _settled(api):
    api._reach_thread.join(10)
    assert not api._reach_thread.is_alive()


def test_normal_mode_start_reaches_service_mode_then_starts_the_adb_source(make):
    g = Goggles()
    api = make(service_goggles=g.find, normal_goggles=lambda: dict(NORMAL), reach_service=g.reach)
    out = api.start({'consent': True})
    assert out == {'ok': True, 'message': 'shell.rx_msg_service_mode', 'detail': ''}
    _settled(api)
    assert g.reached == [(NORMAL['bus'], api_mod.REACH_TOTAL_S)]
    assert api._rx is not None and api._rx.source.name == 'adb'
    state = api.state()
    assert state['net'] == 'ready' and state['message'] != 'shell.rx_msg_service_mode'


def test_a_failed_reach_takes_the_usb_network_path_with_one_log_line(make):
    logs = []

    def fails(bus, total_s, cancel=None, silent=None):
        raise sl.ServiceModeTimeout('Service mode was not reached within the time this step allows.')
    api = make(service_goggles=lambda: None, normal_goggles=lambda: dict(NORMAL), reach_service=fails, logs=logs)
    assert api.start({'consent': True})['message'] == 'shell.rx_msg_service_mode'
    _settled(api)
    assert api._rx is not None and api._rx.source.name == 'udp'
    assert len(logs) == 1 and 'service mode was not reached' in logs[0] and 'network path' in logs[0]


def test_a_failed_reach_keeps_the_network_step_answer_for_the_tab(make):
    steps = []

    def fails(bus, total_s, cancel=None, silent=None):
        raise SystemExit('no adb')
    api = make(service_goggles=lambda: None, normal_goggles=lambda: dict(NORMAL), reach_service=fails,
               net_status=lambda: 'needs_setup', net_setup=lambda: steps.append(1) or {'result': 'cancelled'})
    api.start({'consent': True})
    _settled(api)
    assert steps == [1] and api._rx is None
    state = api.state()
    assert state['message'] == 'shell.rx_msg_setup_cancelled' and state['can_start'] is True


@pytest.mark.parametrize('why', ['two or more DJI Goggles 3 are on USB', "the goggles are in tinkerglass' USB mode",
                                 'DJI Assistant 2 is open (this program never closes it)'])
def test_goggles_that_must_not_be_reached_take_the_network_path_at_once(make, why):
    logs = []
    api = make(service_goggles=lambda: None, normal_goggles=lambda: {'bus': '', 'why': why},
               reach_service=lambda bus, total_s, cancel=None, silent=None: pytest.fail('reached'), logs=logs)
    out = api.start({'consent': True})
    assert out['ok'] and api._reach_thread is None and api._rx.source.name == 'udp'
    assert len(logs) == 1 and why in logs[0]


def test_no_goggles_in_normal_mode_is_the_old_start(make):
    logs = []
    api = make(service_goggles=lambda: None, normal_goggles=lambda: None,
               reach_service=lambda bus, total_s, cancel=None, silent=None: pytest.fail('reached'), logs=logs)
    out = api.start({'consent': True})
    assert out['ok'] and out['message'] != 'shell.rx_msg_service_mode' and api._reach_thread is None
    assert api._rx.source.name == 'udp' and logs == []


def test_busy_pc_refuses_and_never_looks_or_reaches(make):
    api = make(pc=PC(busy=True), service_goggles=lambda: pytest.fail('adb asked'),
               normal_goggles=lambda: pytest.fail('USB looked at'), reach_service=lambda b, t, cancel=None, silent=None: pytest.fail('reached'))
    assert api.start({'consent': True})['message'] == 'shell.rx_msg_busy_pc' and api._reach_thread is None


def test_darwin_never_looks_or_reaches(make):
    api = make(platform='darwin', service_goggles=lambda: None, normal_goggles=lambda: pytest.fail('USB looked at'),
               reach_service=lambda b, t, cancel=None, silent=None: pytest.fail('reached'))
    out = api.start({'consent': True})
    assert out['ok'] and api._reach_thread is None and api._rx.source.name == 'udp'


def test_while_reaching_the_tab_waits_and_a_second_start_is_refused(make):
    go, inside = threading.Event(), threading.Event()
    g = Goggles()

    def slow(bus, total_s, cancel=None, silent=None):
        inside.set()
        assert go.wait(10)
        g.reach(bus, total_s)
    api = make(service_goggles=g.find, normal_goggles=lambda: dict(NORMAL), reach_service=slow)
    assert api.start({'consent': True})['ok']
    assert inside.wait(5)
    state = api.state()
    assert state['message'] == 'shell.rx_msg_service_mode' and state['can_start'] is False
    assert state['phase'] == 'preparing' and state['step'] == 'service_mode'    # G8 F1: the page shows an enabled Stop
    assert session_mod.receiving()          # gui/stream.py refuses a PC -> goggles start meanwhile
    again = api.start({'consent': True})
    assert again['ok'] is False and again['message'] == 'shell.rx_msg_service_mode' and len(g.reached) == 0
    go.set()
    _settled(api)
    assert api._rx.source.name == 'adb' and api.state()['can_start'] is False     # receiving now


def test_the_launcher_bounds_the_whole_reach_only_when_asked():
    assert sl.REACH_DEADLINE['until'] is None
    sl.reach_total()                                    # not set: a no-op
    seen = []
    real = sl.reach_service_mode
    try:
        sl.reach_service_mode = lambda adb, first=True, **kw: seen.append((dict(sl.REACH_DEADLINE), kw))
        sl.reach_within(object(), 1, {'close_assistant': False}, 90.0, total_s=90.0)
        sl.reach_within(object(), 1, {}, None)
    finally:
        sl.reach_service_mode = real
    (bounded, kw), (old, _) = seen
    assert kw == {'close_assistant': False} and bounded['until'] > time.monotonic() + 80
    assert old['until'] is None and sl.REACH_DEADLINE == {'at': None, 's': None, 'until': None, 'cancel': None,
                                                          'silent': None}


def test_reach_service_mode_ends_at_the_top_of_a_round_once_the_total_passed(monkeypatch):
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a: pytest.fail('a round began after the total limit'))
    monkeypatch.setitem(sl.REACH_DEADLINE, 'until', time.monotonic() - 1)
    with pytest.raises(sl.ServiceModeTimeout):
        sl.reach_service_mode(object(), close_assistant=False)


def test_the_default_reach_is_the_analog_panels_and_never_closes_dji_assistant():
    from pathlib import Path
    text = Path(api_mod.__file__).read_text(encoding='utf-8')     # conftest fakes api_mod.reach_service itself
    body = text[text.index('def reach_service('):text.index('class ReceiveApi')]
    assert "{'close_assistant': False}" in body and 'reach_within' in body and 'analog.pinned(bus)' in body
    assert 'close_dji_assistant' not in text
