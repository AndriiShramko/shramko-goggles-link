"""Review 7861a8b7 (lane 181-recv, SHIP), its findings for 1.8.2 as lead 39 ordered them on 19.12.

1. Start clears the goggles-off flag of the Start before (gui/recv/api.py). A mutant that kept it survived every test:
   a second Start that failed before the launcher's loop ran then said "switched off" again and took no OTG path.
2. (mac-app/backend/tests/test_gl_receive.py) Stop after the Mac goggles-off hint is the old Stop, not goggles-off.
3. The 13-character floor of the lone hex serial rule (orchestrator/feedback.py _SERIAL_HEX): a 12-character hex word
   without a hash label is kept. The old sample was kept by its 'head' label, so the floor had no test.
5. The step's time limit said "silent for N s: most likely switched off" whenever the goggles had gone silent at all,
   also for less than SILENT_HINT_S. The goggles-off flag is set only from SILENT_HINT_S, so the tab took the OTG path
   with a reason that said "switched off". Now the text needs the same SILENT_HINT_S as the flag.
Every fix has a NEG next to it. Fakes only: no goggles, no USB, no adb, no prompt, no network step."""
import threading

import pytest

import shramko_goggles_link as sl
from gui.recv import api as api_mod
from test_recv_g8_59c2805_fixes import _alone
import test_recv_service_reach as _service_reach
from test_recv_service_reach import NORMAL, _settled

make = _service_reach.make      # the tab built on fakes, as test_recv_service_reach builds it (a fixture)


# ---- 1. Start clears the old goggles-off flag ---------------------------------------------------------------------

def _two_starts(make, second):
    """Start 1: the launcher is sure the goggles are off (sets the flag) and the step ends. Start 2 runs `second`."""
    seen, went = [], []

    def reach(bus, total_s, cancel=None, silent=None):
        seen.append(silent.is_set())             # the flag as the step finds it when it begins
        if len(seen) == 1:
            silent.set()                         # the launcher's reach_silent(True)
            raise sl.ServiceModeTimeout(sl.REACH_SILENT_TEXT % 90)
        second(silent)
    api = make(service_goggles=lambda: None, normal_goggles=lambda: dict(NORMAL), reach_service=reach, logs=[],
               make_source=lambda *a, **k: pytest.fail('the OTG session began'))
    api._network_first = lambda: went.append('network step') or api_mod._answer(False, 'shell.rx_msg_setup_cancelled')
    assert api.start({'consent': True})['ok']
    _settled(api)
    assert api.state()['message'] == 'shell.rx_msg_goggles_off' and went == []
    return api, seen, went


def test_a_second_start_that_fails_before_the_launchers_loop_takes_the_otg_path(make):
    def no_adb(silent):
        raise SystemExit('no adb answers')        # before the reach loop: the flag is never touched in Start 2
    api, seen, went = _two_starts(make, no_adb)
    assert api.start({'consent': True})['ok']
    _settled(api)
    assert seen == [False, False]                 # Start 2's step began with the flag clear
    assert went == ['network step'], went         # the OTG path, its network step included, as for any failure
    assert api.state()['message'] != 'shell.rx_msg_goggles_off', api.state()


def test_a_second_start_shows_the_service_mode_step_not_goggles_off(make):
    began, release = threading.Event(), threading.Event()

    def waits(silent):
        began.set()
        release.wait(10)
        raise sl.ServiceModeTimeout('Service mode was not reached within the time this step allows.')
    api, seen, went = _two_starts(make, waits)
    assert api.start({'consent': True})['ok']
    assert began.wait(10)
    assert api.state()['message'] == 'shell.rx_msg_service_mode', api.state()
    release.set()
    _settled(api)
    assert seen == [False, False] and went == ['network step']


def test_neg_the_same_start_keeps_the_flag_the_launcher_sets_in_it(make):
    def sure_again(silent):                       # Start 2's launcher is sure again: goggles-off, as in Start 1
        silent.set()
        raise sl.ServiceModeTimeout(sl.REACH_SILENT_TEXT % 90)
    api, seen, went = _two_starts(make, sure_again)
    assert api.start({'consent': True})['ok']
    _settled(api)
    assert seen == [False, False]
    assert api.state()['message'] == 'shell.rx_msg_goggles_off' and went == []


# ---- 3. the 13-character floor of a lone hex serial ---------------------------------------------------------------

@pytest.fixture
def ids():
    import feedback
    ctx = feedback.Ctx(users=(), hosts=(), homes=())
    return lambda text: feedback._ids(text, ctx)


@pytest.mark.parametrize('text', [
    'at 3ef20ed04d6d',                            # 12 characters, no hash label: an abbreviated commit, kept
    'built 3ef20ed04d6d ok',
])
def test_a_12_character_hex_word_without_a_label_is_not_a_serial(ids, text):
    assert ids(text) == text


@pytest.mark.parametrize('text, secret', [
    ('at 3ef20ed04d6d1', '3ef20ed04d6d1'),         # 13: a serial as the rule reads it
    ('found 0123456789abcdef on usb', '0123456789abcdef'),
])
def test_neg_13_characters_and_more_without_a_label_are_masked(ids, text, secret):
    out = ids(text)
    assert secret not in out and 'h:' in out, out


# ---- 5. the time limit's reason says "switched off" only from SILENT_HINT_S ------------------------------------------

def _answer_then_silent(monkeypatch, silent_from):
    """Goggles that answer on USB and take the service-mode command, but adb never finds them; from `silent_from`
    seconds after the start they are silent (the reach loop's silent branch) until the step's 90 s end."""
    usb = _alone(monkeypatch)
    t0 = sl.time.monotonic()
    usb.state = lambda: 'home' if sl.time.monotonic() - t0 < silent_from else 'silent'
    usb.find_goggles = lambda: None
    return usb


def _reach(usb, flag):
    with pytest.raises(sl.ServiceModeTimeout) as end:
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=90.0, cancel=threading.Event(), silent=flag)
    return api_mod._first_line(end.value)


def test_a_silence_shorter_than_the_hint_does_not_say_switched_off(monkeypatch):
    usb = _answer_then_silent(monkeypatch, 70)    # silent for about 20 s at the end: below SILENT_HINT_S (25)
    flag = threading.Event()
    why = _reach(usb, flag)
    assert not flag.is_set()                      # the tab takes the OTG path for this step
    assert 'switched off' not in why and 'charging' not in why and 'silent for' not in why, why
    assert usb.sends                              # they answered: the service-mode command was sent


def test_neg_a_silence_of_the_hint_or_longer_still_says_switched_off(monkeypatch):
    usb = _answer_then_silent(monkeypatch, 60)    # silent for about 30 s at the end
    flag = threading.Event()
    why = _reach(usb, flag)
    assert flag.is_set(), why
    assert 'switched off, only charging' in why and 'silent for' in why, why


def test_the_tabs_otg_reason_after_a_short_silence_does_not_say_switched_off(monkeypatch, make):
    usb = _answer_then_silent(monkeypatch, 70)
    went, logs = [], []

    def reach(bus, total_s, cancel=None, silent=None):
        sl.reach_within(usb, 1, {'close_assistant': False}, 90.0, total_s=total_s, cancel=cancel, silent=silent)
    api = make(service_goggles=lambda: None, normal_goggles=lambda: dict(NORMAL), reach_service=reach, logs=logs,
               make_source=lambda *a, **k: pytest.fail('the OTG session began'))
    api._network_first = lambda: went.append('network step') or api_mod._answer(False, 'shell.rx_msg_setup_cancelled')
    assert api.start({'consent': True})['ok']
    _settled(api)
    assert went == ['network step']
    line = [x for x in logs if 'the USB network path is used' in x]
    assert line and 'switched off' not in line[0] and 'charging' not in line[0], logs
