"""Review 18.12 of the Goggles -> PC tab (lane 181-recv), items 1 and 2.

Item 1: Stop and the window close during Start's service-mode step win: the step's thread begins nothing after it
(no source made, so no relay copy and no share tile; no network step) and state() shows idle. Item 2: start() begins
only with opts['consent'] is True (the page's confirm dialog); else it answers shell.rx_msg_consent_needed and changes
nothing. Fakes only: no goggles, no USB, no adb, no network step."""
import json
import threading
from pathlib import Path

import pytest

from gui.recv import api as api_mod
from gui.recv import session as session_mod
from gui.recv.source import Source

NORMAL = {'bus': 'WM170-1234567890', 'why': ''}
EN = json.loads((Path(__file__).resolve().parent.parent / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
#: keys worker B of the review adds to gui/ui/i18n (14 languages); empty this set once that is merged
PENDING_TEXTS = set()  # shell.rx_msg_consent_needed came with the consent card (181-fixB)


class Stub(Source):
    name = 'adb'
    wait_key = 'no_adapter'

    def ready(self):
        return False

    def close(self):
        pass


class PC:
    def busy(self):
        return False


class Rig:
    """Records every step a start may take; the reach waits until the test lets it end."""

    def __init__(self, reach_ok=True):
        self.calls = []
        self.reach_ok = reach_ok
        self.in_reach = threading.Event()
        self.end_reach = threading.Event()
        self.service = False

    def normal(self):
        self.calls.append('normal_goggles')
        return dict(NORMAL)

    def find(self):
        self.calls.append('find_service')
        return object() if self.service else None

    def reach(self, bus, total_s, cancel=None, silent=None):
        self.calls.append('reach')
        self.cancel = cancel
        self.in_reach.set()
        assert self.end_reach.wait(10)
        if not self.reach_ok:
            raise SystemExit('no adb')
        self.service = True

    def adb_source(self, *a, **k):
        self.calls.append('adb_source')     # the relay copy and the share tile happen in this source's start
        return Stub()

    def udp_source(self, *a, **k):
        self.calls.append('udp_source')
        s = Stub()
        s.name = 'udp'
        return s

    def screencast(self, *a, **k):
        self.calls.append('screencast')
        return Stub()

    def net_setup(self):
        self.calls.append('net_setup')
        return {'result': 'ok'}

    def net_status(self):
        self.calls.append('net_status')
        return 'needs_setup'


@pytest.fixture
def make(tmp_path):
    made = []

    def build(rig, **kw):
        kw.setdefault('net_status', rig.net_status)
        kw.setdefault('net_setup', rig.net_setup)
        kw.setdefault('service_goggles', rig.find)
        api = api_mod.ReceiveApi(PC(), None, ffmpeg=lambda: None, folder=tmp_path / 'videos', settings_base=tmp_path,
                                 tg_present=lambda: False, platform='win32', normal_goggles=rig.normal,
                                 reach_service=rig.reach, make_source=rig.udp_source, make_adb_source=rig.adb_source,
                                 make_screencast=rig.screencast, log=kw.pop('logs', []).append, **kw)
        api._net_at = api._clock()      # state() reads no network in a thread of its own during the test
        made.append(api)
        return api
    yield build
    for api in made:
        if api._reach_thread is not None:
            api._reach_thread.join(10)
        api._close(wait=5)
    assert not session_mod.receiving()


def _spy_begin(api):
    begun = []
    real = api._begin

    def spy(*a, **k):
        begun.append(a)
        return real(*a, **k)
    api._begin = spy
    return begun


BEGIN_STEPS = {'adb_source', 'udp_source', 'net_setup', 'screencast'}


# ---- item 1: Stop / the window close during the service-mode step ----------------------------------------------------

@pytest.mark.parametrize('how', ['stop', '_close'])
@pytest.mark.parametrize('reach_ok', [True, False], ids=['service_mode_reached', 'reach_failed'])
def test_stop_during_the_service_mode_step_begins_nothing(make, how, reach_ok):
    rig, logs = Rig(reach_ok=reach_ok), []
    api = make(rig, logs=logs)
    begun = _spy_begin(api)
    assert api.start({'consent': True}) == {'ok': True, 'message': 'shell.rx_msg_service_mode', 'detail': ''}
    assert rig.in_reach.wait(5)
    out = getattr(api, how)()
    if how == 'stop':
        assert out == {'ok': True, 'message': 'shell.rx_msg_idle', 'detail': ''}
    state = api.state()         # the step still runs until its next check: stopping shown, no second Start yet (G8 F1)
    assert state['phase'] == 'stopping' and state['message'] == 'shell.rx_msg_service_stopping', state
    assert state['can_start'] is False and state['step'] == 'service_mode' and state['fallback'] == ''
    assert rig.cancel is api._cancel and rig.cancel.is_set()      # the reach itself was told (launcher's reach_total)
    assert api.start({'consent': True})['ok'] is False and api._cancel.is_set()    # refused, the cancel stays
    rig.end_reach.set()
    api._reach_thread.join(10)
    assert not api._reach_thread.is_alive()
    assert begun == [] and not BEGIN_STEPS & set(rig.calls), rig.calls
    assert api._rx is None and not session_mod.receiving()
    state = api.state()
    assert state['phase'] == 'idle' and state['message'] == 'shell.rx_msg_idle' and state['can_start'] is True
    assert any('Stop came during the service-mode step' in line for line in logs), logs


@pytest.mark.parametrize('how', ['stop', '_close'])
def test_stop_during_the_network_step_after_a_failed_reach_begins_nothing(make, how):
    rig = Rig(reach_ok=False)
    in_step, end_step = threading.Event(), threading.Event()

    def slow_setup():
        rig.calls.append('net_setup')
        in_step.set()
        assert end_step.wait(10)
        return {'result': 'cancelled'}
    api = make(rig, net_setup=slow_setup)
    rig.end_reach.set()
    api.start({'consent': True})
    assert in_step.wait(5)
    getattr(api, how)()
    end_step.set()
    api._reach_thread.join(10)
    assert 'udp_source' not in rig.calls and api._rx is None
    state = api.state()         # the network step's own answer (cancelled) is not kept for a stopped Start either
    assert state['message'] == 'shell.rx_msg_idle' and state['can_start'] is True, state


def test_stop_right_before_the_session_starts_wins(make):
    """The race of the review: Stop lands after the step's last check and before its session start. The check under
    the lock in _begin decides: nothing is made (else stop() would see no session, answer idle, and the source open)."""
    rig = Rig()
    rig.end_reach.set()
    holder = {}

    def find():                 # Start's own look: normal mode; the step's look after the reach: Stop lands here
        rig.calls.append('find_service')
        if rig.service:
            holder['stop'] = holder['api'].stop()
            return object()
        return None
    api = make(rig, service_goggles=find)
    holder['api'] = api
    api.start({'consent': True})
    api._reach_thread.join(10)
    assert holder['stop'] == {'ok': True, 'message': 'shell.rx_msg_idle', 'detail': ''}
    assert 'adb_source' not in rig.calls and api._rx is None, rig.calls
    assert api.state()['message'] == 'shell.rx_msg_idle'


def test_a_new_start_after_a_stopped_step_reaches_and_begins_again(make):
    rig = Rig()
    api = make(rig)
    api.start({'consent': True})
    assert rig.in_reach.wait(5)
    api.stop()
    rig.end_reach.set()
    api._reach_thread.join(10)
    rig.service = False                                 # the goggles were switched off and on: normal mode again
    assert api.start({'consent': True})['message'] == 'shell.rx_msg_service_mode' and not api._cancel.is_set()
    api._reach_thread.join(10)
    assert rig.calls.count('reach') == 2 and rig.calls.count('adb_source') == 1
    assert api._rx is not None and api._rx.source.name == 'adb'


def test_stop_with_no_step_running_sets_no_cancel(make):
    api = make(Rig())
    assert api.stop() == {'ok': True, 'message': 'shell.rx_msg_idle', 'detail': ''}
    api._close(wait=1)
    assert not api._cancel.is_set()


# ---- item 2: consent ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('opts', [{}, {'consent': False}, {'consent': 'yes'}, {'consent': 1}, {'consent': 'true'},
                                  {'consent': None}, {'source': 'screencast'}, {'record': True}, None, 'x'])
def test_start_without_consent_changes_nothing(make, opts):
    rig = Rig()
    api = make(rig)
    late = {'ok': False, 'message': 'shell.rx_msg_setup_failed', 'detail': 'before'}
    api._late = late
    out = api.start(opts)
    assert out['ok'] is False and out['message'] == 'shell.rx_msg_consent_needed', out
    assert set(out) == {'ok', 'message', 'detail'} and out['message'] in api_mod.MESSAGES
    assert rig.calls == [], rig.calls                   # no USB list, no adb, no reach, no network step, no source
    assert api._reach_thread is None and not api._reaching and api._rx is None and api._late is late
    assert not session_mod.receiving()


def test_start_with_consent_true_proceeds(make):
    rig = Rig()
    rig.end_reach.set()
    api = make(rig)
    assert api.start({'consent': True}) == {'ok': True, 'message': 'shell.rx_msg_service_mode', 'detail': ''}
    api._reach_thread.join(10)
    assert rig.calls[:3] == ['find_service', 'normal_goggles', 'reach'] and 'adb_source' in rig.calls, rig.calls


def test_every_message_the_backend_answers_has_an_english_text():
    missing = [k for k in api_mod.MESSAGES if k not in EN and k not in PENDING_TEXTS]
    assert missing == []
    assert PENDING_TEXTS <= set(api_mod.MESSAGES)
