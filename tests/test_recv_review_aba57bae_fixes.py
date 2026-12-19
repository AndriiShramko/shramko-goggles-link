"""The adversary's FIX list on aba57bae (lane 181-recv), as lead 39 ordered it on 19.12.

1. Goggles switched off, only charging (they show their USB interfaces and answer nothing): the launcher's silent
   detection (shramko_goggles_link.py, on USB, no answer to detect() for SILENT_HINT_S) reached only the run log. The
   tab showed "Switching to service mode..." for the whole step, then took the OTG path with its network step (an
   administrator prompt that cannot help) and ended on a generic "no answer". Now the launcher sets the step's
   `silent` flag (reach_silent) at the moment its console says "most likely switched off and only charging"; the tab
   shows rx_msg_goggles_off from then on, and a step that ends with the flag set takes no OTG path and no prompt.
2. winpnp._cancellable's entry check (no prompt at all when Stop came before it) had no test that fails without it.
3. The serial scrubber hashed the HH:MM:SS at the start of the tab's run-log lines.
4. An adb serial in a Python argv list, or alone in free text, was not masked.
5. The Mac receive tab (mac-app) showed "Starting…" for both the goggles-off state and the OTG "no answer"; it now has
   its own texts for both (English and German), from the same detection (orchestrator/service_mode.reach on_silent).
Every fix has a NEG next to it. Fakes only: no goggles, no USB, no adb, no prompt, no network step."""
import json
import re
import threading
from pathlib import Path

import pytest

import shramko_goggles_link as sl
import winpnp
from gui.recv import api as api_mod
from test_recv_g8_59c2805_fixes import _alone
import test_recv_service_reach as _service_reach
from test_recv_service_reach import NORMAL, _settled

make = _service_reach.make      # the tab built on fakes, as test_recv_service_reach builds it (a fixture)

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / 'gui' / 'ui' / 'i18n'
EN = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
REAL_REACH = api_mod.reach_service      # conftest replaces it in every test; one test below drives the real one


# ---- 1. the goggles-off state: the launcher's own detection, shown in the tab, no OTG path, no prompt -------------

def _silent_reach(monkeypatch, answer_at=None):
    """The real reach_service_mode on fake USB and a fake clock (+1000 s at the start): the goggles are on USB and
    silent; with `answer_at` (seconds after the start) they answer from then on and take the service-mode command."""
    usb = _alone(monkeypatch)
    t0 = sl.time.monotonic()
    answering = usb.state                        # _alone's own: stock mode, service mode after the command
    usb.state = lambda: ('silent' if answer_at is None or sl.time.monotonic() - t0 < answer_at else answering())
    return usb


def _said_with_flag(monkeypatch, flag):
    seen = []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: seen.append((text, flag.is_set())))
    return seen


def test_the_launcher_sets_the_tabs_flag_when_its_silent_detection_is_sure(monkeypatch):
    usb = _silent_reach(monkeypatch)
    flag = threading.Event()
    seen = _said_with_flag(monkeypatch, flag)
    with pytest.raises(sl.ServiceModeTimeout):
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=threading.Event(), silent=flag)
    hint = next(i for i, (text, _) in enumerate(seen) if 'have been silent for' in text)
    assert not any(on for _, on in seen[:hint - 1]), seen[:hint]     # unset while "not answering yet (starting up)"
    assert all(on for _, on in seen[hint:]), seen[hint:]           # set from the "most likely switched off" line on
    assert flag.is_set() and usb.sends == []                       # it stays set for the tab; nothing was sent
    assert sl.REACH_DEADLINE['silent'] is None                     # never outlives the call


def test_neg_goggles_that_answer_never_set_it(monkeypatch):
    usb = _alone(monkeypatch)
    usb.state = lambda: 'home'
    usb.find_goggles = lambda: None                                # they answer, adb never finds them: the time limit
    flag = threading.Event()
    with pytest.raises(sl.ServiceModeTimeout):
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=threading.Event(), silent=flag)
    assert not flag.is_set() and usb.sends


def test_goggles_that_are_switched_on_clear_it_and_the_reach_goes_on(monkeypatch):
    usb = _silent_reach(monkeypatch, answer_at=60)
    flag = threading.Event()
    seen = _said_with_flag(monkeypatch, flag)
    sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=threading.Event(), silent=flag)
    assert any(on for _, on in seen) and not flag.is_set() and len(usb.sends) == 1


def test_goggles_that_leave_usb_clear_it(monkeypatch):
    usb = _alone(monkeypatch)
    t0 = sl.time.monotonic()
    usb.state = lambda: 'silent' if sl.time.monotonic() - t0 < 40 else 'absent'    # then the cable comes out
    flag = threading.Event()
    seen = _said_with_flag(monkeypatch, flag)
    with pytest.raises(sl.ServiceModeTimeout) as end:
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=threading.Event(), silent=flag)
    assert any(on for _, on in seen) and not flag.is_set()
    assert 'charging' not in str(end.value)                    # gone from USB is not "switched off, only charging"


class _Null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_the_real_step_hands_the_tabs_flag_to_the_launcher(monkeypatch):
    import deploy_goggles3
    from gui import analog
    seen = []
    monkeypatch.setattr(deploy_goggles3, 'find_adb', lambda log=None: 'adb')
    monkeypatch.setattr(deploy_goggles3, 'Adb', lambda path: 'adb-object')
    monkeypatch.setattr(analog, 'pinned', lambda bus: _Null())
    monkeypatch.setattr(sl, 'reach_within', lambda adb, *a, **k: seen.append(k.get('silent')))
    flag = threading.Event()
    REAL_REACH('bus', 90.0, cancel=threading.Event(), silent=flag)
    assert seen == [flag]


def _api(make, reach, logs):
    return make(service_goggles=lambda: None, normal_goggles=lambda: dict(NORMAL), reach_service=reach,
                net_setup=lambda: pytest.fail('the network step ran (an administrator prompt) for silent goggles'),
                make_source=lambda *a, **k: pytest.fail('the OTG path started for silent goggles'), logs=logs)


def test_the_tab_shows_goggles_off_once_the_launcher_is_sure_and_takes_no_otg_path(make):
    sure, shown, release = threading.Event(), threading.Event(), threading.Event()

    def reach(bus, total_s, cancel=None, silent=None):
        sure.wait(10)
        silent.set()                                               # the launcher's reach_silent(True)
        shown.wait(10)
        release.wait(10)
        raise sl.ServiceModeTimeout(sl.REACH_SILENT_TEXT % 90)
    logs = []
    api = _api(make, reach, logs)
    assert api.start({'consent': True})['ok']
    assert api.state()['message'] == 'shell.rx_msg_service_mode'   # silent, but not sure yet: the step's own text
    sure.set()
    for _ in range(200):
        st = api.state()
        if st['message'] == 'shell.rx_msg_goggles_off':
            break
        threading.Event().wait(0.02)
    assert st['message'] == 'shell.rx_msg_goggles_off' and st['phase'] == 'preparing', st
    shown.set()
    release.set()
    _settled(api)
    st = api.state()
    assert st['phase'] == 'idle' and st['message'] == 'shell.rx_msg_goggles_off', st
    assert 'switched off, only charging' in st['detail'] and st['can_start'], st
    assert [line for line in logs if 'no USB network path and no prompt' in line], logs


def test_neg_a_step_that_fails_with_goggles_that_answered_takes_the_otg_path_as_before(make):
    went = []

    def reach(bus, total_s, cancel=None, silent=None):
        raise sl.ServiceModeTimeout('Service mode was not reached within the time this step allows.')
    api = _api(make, reach, [])
    api._network_first = lambda: went.append('network step') or api_mod._answer(False, 'shell.rx_msg_setup_cancelled')
    assert api.start({'consent': True})['ok']
    _settled(api)
    assert went == ['network step'] and api.state()['message'] != 'shell.rx_msg_goggles_off'


def test_the_real_launcher_and_the_tab_together(monkeypatch, make):
    usb = _silent_reach(monkeypatch)

    def reach(bus, total_s, cancel=None, silent=None):
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=total_s, cancel=cancel, silent=silent)
    api = _api(make, reach, [])
    assert api.start({'consent': True})['ok']
    _settled(api)
    st = api.state()
    assert st['message'] == 'shell.rx_msg_goggles_off' and 'switch them on' in st['detail'] and usb.sends == [], st


def test_goggles_off_is_a_backend_message_in_all_14_languages():
    assert 'shell.rx_msg_goggles_off' in api_mod.MESSAGES
    assert 'switched off and only charging' in EN['shell.rx_msg_goggles_off']
    assert 'hold it for 2 seconds' in EN['shell.rx_msg_goggles_off']           # the launcher's POWER_ON, in words
    words = {'cs': 'nabíjejí', 'de': 'laden', 'fr': 'charger', 'hu': 'töltődik', 'id': 'mengisi daya', 'it': 'caricando',
             'nl': 'laden', 'pl': 'ładują', 'pt-BR': 'carregando', 'ru': 'заряжаются', 'tr': 'şarj', 'uk': 'заряджаються',
             'zh-Hans': '充电'}
    for lang, word in words.items():
        data = json.loads((I18N / ('%s.json' % lang)).read_text(encoding='utf-8'))
        assert word in data['shell.rx_msg_goggles_off'], lang
        assert data['shell.rx_msg_goggles_off'] != data['shell.rx_msg_goggles_silent'], lang
    page = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    assert 'shell.rx_msg_goggles_off' in page                                   # scripts/sync_shell_i18n.py ran


# ---- 2. Stop before the prompt: no prompt at all ------------------------------------------------------------------

def test_a_stop_that_came_before_the_prompt_never_starts_it():
    invoked = threading.Event()
    done = threading.Event()
    done.set()
    assert winpnp._cancellable(lambda: invoked.set() or 0, done) == winpnp.ELEVATION_CANCELLED
    assert not invoked.wait(0.5)                    # without the entry check the prompt's thread would run it now


def test_neg_without_a_stop_the_prompt_runs():
    invoked = threading.Event()
    assert winpnp._cancellable(lambda: invoked.set() or 0, threading.Event()) == 0 and invoked.is_set()


# ---- 3. and 4. the scrubber: times of day stay, serials in argv lists and alone go ---------------------------------

@pytest.fixture
def ids():
    import feedback
    ctx = feedback.Ctx(users=(), hosts=(), homes=())
    return lambda text: feedback._ids(text, ctx)


@pytest.mark.parametrize('text', [
    '10:11:12 connected to the goggles',              # the tab's run-log lines: HH:MM:SS text (gui/recv/runlog.py)
    '12:00:01 unknown answer from test_binder',
    '9:05:00 device ready',
    '10:11:12.345 offline',
])
def test_a_time_of_day_before_an_adb_state_word_is_kept(ids, text):
    assert ids(text) == text


@pytest.mark.parametrize('text, secret', [
    ('localhost:5555          device', 'localhost:5555'),     # an adb network serial (host:port) is still a serial
    ('emulator-5554          offline', 'emulator-5554'),
])
def test_neg_adb_rows_padded_with_spaces_are_still_masked(ids, text, secret):
    out = ids(text)
    assert secret not in out and 'h:' in out, out


@pytest.mark.parametrize('text, secret', [
    ("['C:\\\\tools\\\\adb.exe', '-s', '0123456789abcdef', 'shell', 'getprop']", '0123456789abcdef'),
    ('["adb", "-s", "0123456789abcdef", "shell"]', '0123456789abcdef'),
    ("['adb.exe', '-s', 'R58M1234ABC', 'shell', 'getprop']", 'R58M1234ABC'),   # 11 characters: only the argv rule
    ("['adb', '-s', 'localhost:5555', 'shell']", 'localhost:5555'),             # an adb network serial
    ('found 0123456789abcdef on usb', '0123456789abcdef'),
    ('serial ce0217125ef3fb2a04 seen', 'ce0217125ef3fb2a04'),
])
def test_a_serial_in_an_argv_list_or_alone_is_masked(ids, text, secret):
    out = ids(text)
    assert secret not in out and re.search(r'h:[0-9a-f]{8}', out), out


@pytest.mark.parametrize('text', [
    'lane head 3ef20ed04d6d',                                                 # a commit hash abbreviated to 12
    'commit 607a64953f4d2c1b0e9a8f7d6c5b4a3928170605 pushed',                 # a full one
    'relay 2a3f7c1bbb192fd6bef8479ae4d759b70fc3106d9049eaaf9a4694e2e35dfa7e',  # a SHA-256
    'session c81a160a-773d-43da-82a3-c22ab209564e',                           # a bare UUID
    "['ffmpeg', '-s', '1920x1080', '-i', 'x']",                               # -s of another program
    'model e3t_zv902 product wm170',
    'user mark 01:06:16, sha256 43813989730d8341e33, 0x17B6648',            # a hash prefix after its label
    'head 3ef20ed04d6d1a2b3c pushed',
])
def test_neg_the_new_rules_leave_hashes_and_other_programs_alone(ids, text):
    assert ids(text) == text


# ---- 5. the Mac receive tab -----------------------------------------------------------------------------------------

def _swift_texts():
    swift = (ROOT / 'mac-app/app/Sources/GogglesLink/ReceiveTab.swift').read_text(encoding='utf-8')
    joined = re.sub(r'\\\r?\n[ \t]*', '', swift)                  # Swift multi-line literals joined at the "\"
    german = dict(re.findall(r'^"(.*)" = "(.*)";\s*$', (ROOT / 'mac-app/app/Resources/de.lproj/'
                                                         'Localizable.strings').read_text(encoding='utf-8'), re.M))
    return swift, joined, german


MAC_OFF = ('The goggles are on USB but do not answer: most likely they are switched off and only charging, which still '
           'looks connected. Switch them on: press the power button once, then press it again and hold it for 2 '
           'seconds. If they are on, switch them off and on again.')
MAC_SILENT = ('No answer from the goggles over USB. Goggles that are switched off and only charging still look '
              'connected: switch them on and wait for their normal view. Then check that “OTG Wired Connection to '
              'Computer” is on. The app keeps asking every second.')


def test_the_mac_tab_has_its_own_texts_for_goggles_off_and_no_answer_in_english_and_german():
    swift, joined, german = _swift_texts()
    for text in (MAC_OFF, MAC_SILENT):
        assert text in joined and german.get(text) and german[text] != text, text
    # the code path: goggles_off while the helper prepares and when it ends with that reason; goggles_silent while
    # the RNDIS path waits for the picture (the session's phase then, gui/recv/session.py)
    assert 'case .preparing:\n            return status.message == "goggles_off" ? gogglesOffText' in swift
    assert 'if status.message == "goggles_off" {\n                return gogglesOffText' in swift
    waiting = swift[swift.index('case .waitingPicture:'):swift.index('case .live:')]
    assert 'status.message == "goggles_silent"' in waiting


def test_neg_the_old_starting_text_stays_for_every_other_preparing_line():
    swift, joined, german = _swift_texts()
    assert ': Text("Starting…")' in swift and german.get('Starting…')


class _SilentGoggles:
    """goggles_usb.Goggles that are on USB and never answer the handshake (switched off, only charging); with
    `answer_from` (a clock value) they answer from then on and take the service-mode command."""
    adb_mode = False
    driver = 'fake'

    def __init__(self, clock, answer_from=None):
        self.clock, self.answer_from = clock, answer_from

    def detect(self):
        if self.answer_from is not None and self.clock() >= self.answer_from:
            return {'handshake_ok': True, 'model': 'DJI Goggles 3', 'firmware': 'x'}
        return {'handshake_ok': False}

    def enable(self, log=None):
        return True


def _mac_reach(answer_from=None):
    import service_mode
    now, said, sure, states = [0.0], [], [], []
    clock = lambda: now[0]                                                   # noqa: E731
    goggles = _SilentGoggles(clock, answer_from)
    adb = type('Adb', (), {'online': lambda self: goggles.answer_from is not None and now[0] >= goggles.answer_from + 4,
                           'devices': lambda self: []})()
    guard = type('Guard', (), {'present': staticmethod(lambda g, log=None: False), 'GUARD_TEXT': ''})
    usb = type('Usb', (), {'UsbBusy': type('UsbBusy', (Exception,), {})})

    def run():
        return service_mode.reach(adb, lambda: goggles, said.append, on_state=states.append, on_device=lambda i: None,
                                  sleep=lambda s: now.__setitem__(0, now[0] + s), clock=clock, usb=usb, guard=guard,
                                  on_silent=sure.append)
    return service_mode, run, now, said, sure, states


def test_the_shared_reach_tells_the_mac_tab_when_its_silent_detection_is_sure():
    service_mode, run, now, said, sure, states = _mac_reach()
    with pytest.raises(service_mode.Refused):
        run()
    assert len(sure) == 1 and service_mode.SILENT_HINT_S <= sure[0] < service_mode.SILENT_HINT_S + service_mode.POLL_S
    hint = [line for line in said if 'have been silent for %d seconds' % sure[0] in line]
    assert hint and states == ['goggles_silent'], (said, states)            # at the same moment as the console line


def test_neg_goggles_that_answer_before_the_hint_never_tell_it():
    service_mode, run, now, said, sure, states = _mac_reach(answer_from=10.0)
    run()
    assert sure == [] and 'enabling_service' in states
