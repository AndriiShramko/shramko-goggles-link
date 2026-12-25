"""review-39 F1 (lead's decision) on 1.8.0 B-001's reach limit (deploy_goggles3.REACH_AGAIN_S, 90 s):
1. the clock runs only while the goggles answer on USB but stay out of service mode (B-001's hang). Gone from USB, or
   switched off and only charging (silent): no limit, no count, no service_mode_timeout; back: the clock starts again.
2. the stop round after LINK_DROP_LAST (the program promised to stop the receiver on the goggles) has no limit.
3. the stop after such rounds says what happened (on USB, not in service mode within 90 s) and the power cycle, not
   "kept ending soon after the start" and not the cable, in the console, the window's end text and its dialog, in all
   14 languages.
4. the report's service_mode_timeout only for 1.
The real reach_service_mode runs on fakes of the USB, adb and the clock: no goggles, no adb, no launcher run."""
import json
import sys
import types
from pathlib import Path

import pytest

import deploy_goggles3
import shramko_goggles_link as sl
from test_link_drops import counted  # noqa: F401 - the fixture
from test_reconnect_limit_180 import console, window  # noqa: F401 - console is the fixture
from test_reconnect_reach_180 import rounds  # noqa: F401 - the fixture
from test_screen_held import Enough, rig  # noqa: F401 - rig is the fixture

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / 'gui' / 'ui' / 'i18n'
REAL_REACH = sl.reach_service_mode
LIMIT = deploy_goggles3.REACH_AGAIN_S
TIMEOUT_LINE = sl.SERVICE_MODE_TIMEOUT_LINE % LIMIT


class Stuck(AssertionError):
    """The fake clock passed what any test needs: the program never ended that wait."""


class Usb:
    """The goggles as reach_service_mode reads them. state(): 'absent' (gone from USB), 'silent' (on USB, switched off
    and only charging: no answer), 'home' (they answer in their stock USB mode, home screen), 'service' (adb finds
    them). `sends`: the clock at each service-mode command (0x64). It is also the adb of the run."""

    def __init__(self, state):
        self.state, self.sends = state, []

    def find_goggles(self):
        return 'S' if self.state() == 'service' else None


def install(monkeypatch, usb):
    """The modules reach_service_mode imports, as fakes that read `usb`; nothing else of the PC is touched."""
    def error(name):
        return type(name, (Exception,), {})

    class Goggles:
        adb_mode, driver, iface_summary, asked = False, 'WinUSB', [], False

        @classmethod
        def open(cls):
            return cls()

        def detect(self):
            return {'handshake_ok': usb.state() == 'home', 'model': 'DJI Goggles 3', 'firmware': '01.00.1600'}

        def enable(self, log=None):
            usb.sends.append(sl.time.monotonic())
            return True

    fakes = {
        'goggles_usb': types.SimpleNamespace(Goggles=Goggles, NotConnected=error('NotConnected'),
                                             NotGoggles3=error('NotGoggles3'), NoDriver=error('NoDriver'),
                                             UsbBusy=error('UsbBusy')),
        'winpnp': types.SimpleNamespace(list_goggles=lambda *a, **k: [],
                                        mode=lambda nodes: 'absent' if usb.state() == 'absent' else 'stock',
                                        goggles_name=lambda nodes: 'DJI Goggles 3', describe=lambda nodes: ''),
        'tinkerglass_guard': types.SimpleNamespace(present=lambda log=None: False, GUARD_TEXT='guard'),
        'hand_over': types.SimpleNamespace(active=lambda: False, VERDICT='hand_over'),
        'device_profiles': types.SimpleNamespace(TwoGoggles=error('TwoGoggles'),
                                                 lookup=lambda code: types.SimpleNamespace(name='DJI Goggles 3')),
    }
    for name, fake in fakes.items():
        monkeypatch.setitem(sys.modules, name, fake)
    monkeypatch.setattr(sl, 'AbsentWait', lambda *a, **k: types.SimpleNamespace(tick=lambda: None))
    monkeypatch.setattr(sl, 'assistant_gate', lambda: None)
    monkeypatch.setattr(sl, 'park_if_deadman_stopping', lambda: None)
    monkeypatch.setattr(sl, 'refuse_service_mode', lambda info, bridge_run=False: None)


@pytest.fixture
def alone(monkeypatch):
    """reach_service_mode by itself on a fake clock. alone(script, limit): script(t) = the goggles' state t s after
    the start; limit = reach_within's (None = every caller but stream_rounds' reconnect). Returns (usb, end, t)."""
    clock, said = [1000.0], []
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(monotonic=lambda: clock[0],
                                                           sleep=lambda s: clock.__setitem__(0, clock[0] + s)))
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)

    def go(script, limit):
        def state():
            t = clock[0] - 1000.0
            if t > 5000:
                raise Stuck('still waiting after %d s' % t)
            return script(t)
        usb = Usb(state)
        install(monkeypatch, usb)
        try:
            if limit is None:
                REAL_REACH(usb, first=False)
            else:
                sl.reach_within(usb, 2, {}, limit)
            end = None
        except sl.ServiceModeTimeout as e:
            end = e
        usb.sends = [s - 1000.0 for s in usb.sends]
        usb.said = said
        return usb, end, clock[0] - 1000.0
    return go


def test_goggles_gone_for_ten_minutes_never_time_out_and_the_clock_starts_when_they_answer(alone):
    usb, end, t = alone(lambda t: 'absent' if t < 600 else 'home', LIMIT)
    assert isinstance(end, sl.ServiceModeTimeout) and str(end) == TIMEOUT_LINE
    assert usb.sends[0] >= 600                                  # nothing sent while they were gone
    assert usb.sends[0] + LIMIT <= t < usb.sends[0] + LIMIT + 5   # 90 s from their return, not from the reach's start
    assert all(s < usb.sends[0] + LIMIT for s in usb.sends)      # no service-mode command past the limit


def test_gone_and_back_in_service_mode_ends_the_reach_as_in_173(alone):
    usb, end, t = alone(lambda t: 'absent' if t < 600 else 'service', LIMIT)
    assert end is None and t >= 600 and usb.sends == []


def test_switched_off_and_charging_is_no_timeout_either(alone):
    usb, end, t = alone(lambda t: 'silent' if t < 600 else 'service', LIMIT)
    assert end is None and t >= 600 and usb.sends == []


@pytest.mark.parametrize('gone', ['absent', 'silent'])
def test_after_a_short_absence_the_clock_starts_from_zero(alone, gone):
    usb, end, t = alone(lambda t: 'home' if t < 60 or t >= 90 else gone, LIMIT)
    back = min(s for s in usb.sends if s >= 90)
    assert isinstance(end, sl.ServiceModeTimeout) and back + LIMIT <= t < back + LIMIT + 5
    assert t >= 90 + LIMIT                                      # the 60 s before the absence do not count


def test_without_a_limit_the_home_screen_is_waited_out_as_before(alone):
    usb, end, t = alone(lambda t: 'home' if t < 600 else 'service', None)
    assert end is None and t >= 600 and len(usb.sends) > 100


def planned(monkeypatch, plan):
    """rounds(reach=...): the k-th reach (0 = the first start) meets goggles in state plan(k, t), t = s since it began;
    the real reach_service_mode runs on them."""
    made = []

    def reach(first, clock):
        k, t0 = len(made), clock[0]

        def state():
            t = clock[0] - t0
            if t > 5000:
                raise Stuck('reach %d still waiting after %d s' % (k, t))
            return plan(k, t)
        usb = Usb(state)
        made.append(usb)
        install(monkeypatch, usb)
        REAL_REACH(usb, first=first)
    reach.made = made
    return reach


@pytest.mark.parametrize('gone', ['absent', 'silent'])
@pytest.mark.parametrize('seconds', [15, 600])
def test_goggles_switched_off_after_a_stream_and_back_ten_minutes_later_are_no_short_connection(
        rounds, monkeypatch, gone, seconds):  # noqa: F811
    reach = planned(monkeypatch, lambda k, t: 'service' if k == 0 or t >= 600 else gone)
    r = rounds(seconds, reach=reach)
    assert isinstance(r.end, Enough) and r.deploys == 2         # no stop: the picture came back by itself
    assert r.reaches[1][1] >= 600 and len(reach.made) == 2
    assert TIMEOUT_LINE not in r.said and sl.LINK_DROP_HINT not in r.said
    assert sl.RECONNECT['in_row'] == (1 if seconds < sl.LINK_DROP_S else 0)     # only the stream itself
    assert sl.reconnect_facts().get('reconnectLastCode') != sl.SERVICE_MODE_TIMEOUT_CODE


def test_goggles_gone_for_fifty_minutes_after_a_short_stream_never_stop_the_program(rounds, monkeypatch):  # noqa: F811
    reach = planned(monkeypatch, lambda k, t: 'service' if k == 0 or t >= 3000 else 'absent')
    r = rounds(15, reach=reach)
    assert isinstance(r.end, Enough) and r.deploys == 2 and r.reaches[1][1] >= 3000   # 1.8.0 r2 stopped at ~513 s
    assert not any(sl.LINK_DROP_STOP_PART in t or sl.SERVICE_MODE_STOP_PART in t for t in r.said)


def test_the_stop_round_after_five_short_streams_waits_for_the_goggles_without_a_limit(rounds, monkeypatch):  # noqa: F811
    reach = planned(monkeypatch, lambda k, t: 'service' if k < 5 or t >= 600 else 'home')
    r = rounds(*[15] * 5, reach=reach)
    assert isinstance(r.end, sl.Fatal) and str(r.end) == sl.LINK_DROP_TEXT % 5 and r.deploys == 5
    assert sl.LINK_DROP_LAST in r.said and TIMEOUT_LINE not in r.said
    assert r.reaches[5][1] >= 600 and r.reaches[5][2] is None   # it waited, no clock ran
    assert reach.made[5].find_goggles()                         # ADB is up: main()'s stop_once reaches the goggles


def test_goggles_on_usb_that_never_go_into_service_mode_stop_with_their_own_reason(rounds, monkeypatch):  # noqa: F811
    from gui import stream as gs
    reach = planned(monkeypatch, lambda k, t: 'service' if k == 0 else 'home')
    r = rounds(15, reach=reach)
    assert isinstance(r.end, sl.Fatal) and str(r.end) == sl.SERVICE_MODE_STOP_TEXT % LIMIT
    assert 'kept ending soon' not in str(r.end) and 'cable' not in str(r.end) and 'off and on' in str(r.end)
    assert r.said.count(TIMEOUT_LINE) == 4 and sl.LINK_DROP_HINT not in r.said
    for usb in reach.made[1:]:                                  # each one 90 s from the first command, none after
        assert usb.sends and all(s < usb.sends[0] + LIMIT for s in usb.sends)
    assert sl.reconnect_facts()['reconnectLastCode'] == sl.SERVICE_MODE_TIMEOUT_CODE
    assert gs.end_extra(types.SimpleNamespace(end_code=None), str(r.end)) == {'code': gs.SERVICE_MODE_LIMIT_CODE}
    assert gs.end_extra(types.SimpleNamespace(end_code=None), sl.LINK_DROP_TEXT % 5) == {'code': 'reconnect_limit'}
    assert gs.SERVICE_MODE_LIMIT_PART == sl.SERVICE_MODE_STOP_PART


@pytest.mark.parametrize('path', sorted(I18N.glob('*.json')), ids=lambda p: p.stem)
def test_every_language_says_service_mode_and_the_power_cycle_not_the_cable(path):
    d = json.loads(path.read_text(encoding='utf-8'))
    stop, title, body = d['py.texts.service_mode_stop'], d['shell.service_mode_title'], d['shell.service_mode_body']
    assert stop.count('{n}') == 1 and title.strip() and '{' not in body + title
    for text in (stop, body):
        assert 'USB-C' not in text and text != d['py.texts.link_drop_stop']
    assert str(LIMIT) in body and d['shell.reconnect_retry'] in body and d['shell.report_a_problem'] in body
    assert len(list(I18N.glob('*.json'))) == 15


def test_the_window_end_text_is_in_the_persons_language(monkeypatch):
    from gui import i18n, texts
    assert texts.SERVICE_MODE_STOP_TEXT.replace('{n}', '%d') == sl.SERVICE_MODE_STOP_TEXT
    en = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
    assert en['py.texts.service_mode_stop'] == texts.SERVICE_MODE_STOP_TEXT
    ru = json.loads((I18N / 'ru.json').read_text(encoding='utf-8'))['py.texts.service_mode_stop']
    monkeypatch.setattr(i18n, 'current', lambda: 'ru')
    assert texts.localize(sl.SERVICE_MODE_STOP_TEXT % LIMIT) == ru.replace('{n}', str(LIMIT))


def test_in_the_window_this_stop_asks_try_again_with_its_own_words(tmp_path, monkeypatch):
    out = window(tmp_path, monkeypatch, code='service_mode_limit')
    en = json.loads((I18N / 'en.json').read_text(encoding='utf-8'))
    assert out['asked'] is True and out['title'] == en['shell.service_mode_title']
    assert out['body'] == en['shell.service_mode_body'] and 'cable' not in out['body']
    assert out['yes'] == 'Try again' and out['yesIcon'] == 'icons.svg#play'
    assert 'home.start' in out['after'] and out['closed'] is True


def test_the_console_offers_r_after_this_stop(console, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sl, 'HELD_GUARD', {'guard': None, 'again': False}, raising=False)
    code, calls, asked = console([sl.Fatal(sl.SERVICE_MODE_STOP_TEXT % LIMIT), None], ['r'])
    assert calls == ['main', 'main'] and code == 0 and asked == ['\n' + sl.RETRY_PROMPT]
