"""B-075 (1.8.4): goggles on USB without the interface this program talks to (no MI_04) never wait for ever.

Seen live: winpnp.describe said "parent driver=(none) problem=1" and listed no MI_xx; step 2 looped every 3 s with
"Pull the USB-C cable out ..." until the person gave up. The lead's decision (review of 595c72f0): a first driver setup
can take longer than 90 s, so at NO_DRIVER_ADVICE_S (90 s) the advice comes (another USB port on the PC itself, the
goggles off and on, then a restart of the PC) and the wait goes on; when the interface appears the step goes on by
itself; only NO_DRIVER_LIMIT_S (300 s) ends it with the text. The window's step follows those lines ('no_driver').
No goggles, no USB: everything is faked.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import goggles_usb  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import tinkerglass_guard  # noqa: E402
import winpnp  # noqa: E402

PARENT_ONLY = [{'id': 'USB\\VID_2CA3&PID_0020\\SYNTHSERIAL01', 'vid': 0x2CA3, 'pid': 0x20, 'mi': None, 'service': '',
                'cls': '', 'name': 'Goggles3-SYNTHSERIAL01', 'bus_name': 'Goggles3-SYNTHSERIAL01', 'problem': 1,
                'parent': None, 'location': '', 'hwids': []}]
HALF_BUILT = [dict(PARENT_ONLY[0], service='usbccgp', problem=0),
              dict(PARENT_ONLY[0], id='USB\\VID_2CA3&PID_0020&MI_00\\7&1&0&0000', mi=0, service='usbstor', problem=0,
                   parent=PARENT_ONLY[0]['id'])]
ADVICE = ('another USB port on the PC itself', 'off and on', 'restart the PC')


class Adb:
    def __init__(self):
        self.up = False

    def find_goggles(self):
        return self.up

    def kill_server(self):
        pass


class Linked:
    adb_mode = True          # the interface came: the goggles open (already in adb mode for this fake)


@pytest.fixture
def run(monkeypatch):
    def go(nodes, appears_at=None):
        said, clock, adb = [], [0.0], Adb()

        def sleep(s):
            clock[0] += s
            if clock[0] > 1000:
                raise AssertionError('still waiting after 1000 s')

        def open_(*a, **k):
            if appears_at is not None and clock[0] >= appears_at:
                adb.up = True                   # the next round finds the goggles in service mode
                return Linked()
            raise goggles_usb.NoDriver(None, 'no MI_04 interface', 'unknown')
        for name in ('park_if_deadman_stopping', 'reach_total', 'assistant_gate', 'reach_clock', 'reach_silent'):
            monkeypatch.setattr(sl, name, lambda *a, **k: None)
        monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append((clock[0], str(text))))
        monkeypatch.setattr(sl, 'log_only', lambda text: None)
        monkeypatch.setattr(tinkerglass_guard, 'present', lambda *a, **k: False)
        monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: list(nodes))
        monkeypatch.setattr(winpnp, 'mode', lambda n: 'stock')
        monkeypatch.setattr(winpnp, 'describe', lambda n: 'parent driver=(none) problem=1')
        monkeypatch.setattr(goggles_usb.Goggles, 'open', staticmethod(open_))
        monkeypatch.setattr(sl, 'setup_winusb', lambda *a: pytest.fail('never a driver setup in this state'))
        fatal = None
        with monkeypatch.context() as m:
            m.setattr(sl.time, 'sleep', sleep)
            m.setattr(sl.time, 'monotonic', lambda: clock[0])
            try:
                sl.reach_service_mode(adb)
            except sl.Fatal as e:
                fatal = str(e)
        return fatal, said, clock[0]
    return go


def when(said, text):
    return [t for t, s in said if s == text]


def test_parent_without_driver_advice_at_90_s_then_the_text_at_300_s(run):
    fatal, said, t = run(PARENT_ONLY)
    assert sl.NO_DRIVER_ADVICE_S == 90 and sl.NO_DRIVER_LIMIT_S == 300
    assert sl.NO_DRIVER_LIMIT_S < t <= sl.NO_DRIVER_LIMIT_S + 5
    assert fatal == sl.NO_DRIVER_FATAL_TEXT % '5 min'
    first, advice = when(said, sl.NO_DRIVER_WAIT_TEXT), when(said, sl.NO_DRIVER_TEXT)
    assert len(first) == 1 and first[0] < sl.NO_DRIVER_ADVICE_S              # waiting, no advice yet
    assert len(advice) == 1 and sl.NO_DRIVER_ADVICE_S <= advice[0] < sl.NO_DRIVER_ADVICE_S + 5
    assert sl.NO_INTERFACE_TEXT not in [s for _, s in said]
    for words in ADVICE:
        assert words in sl.NO_DRIVER_TEXT and words in fatal and words not in sl.NO_DRIVER_WAIT_TEXT
    still = [t for t, s in said if s.startswith('Still waiting for Windows to set up')]
    assert 2 <= len(still) <= 4 and all(x > advice[0] for x in still), said   # the line stays current, no flood


def test_the_interface_appears_after_the_advice_and_the_step_goes_on_by_itself(run):
    fatal, said, t = run(PARENT_ONLY, appears_at=200)
    assert fatal is None and 200 <= t < 210
    assert when(said, sl.NO_DRIVER_TEXT)                         # the advice came at 90 s, the wait went on


def test_other_missing_interface_keeps_its_first_text_and_gets_the_advice(run):
    fatal, said, t = run(HALF_BUILT)
    texts = [s for _, s in said]
    assert sl.NO_INTERFACE_TEXT in texts and sl.NO_DRIVER_WAIT_TEXT not in texts and sl.NO_DRIVER_TEXT in texts
    assert t <= sl.NO_DRIVER_LIMIT_S + 5 and 'restart the PC' in fatal


def test_parent_without_driver_reads_only_that_state():
    assert sl.parent_without_driver(PARENT_ONLY)
    assert not sl.parent_without_driver(HALF_BUILT)
    assert not sl.parent_without_driver([dict(PARENT_ONLY[0], service='usbccgp', problem=0)])
    assert not sl.parent_without_driver([])


def test_window_step_follows_the_lines():
    import gui.stream as st
    for text in (sl.NO_DRIVER_WAIT_TEXT, sl.NO_DRIVER_TEXT, sl.NO_INTERFACE_TEXT, sl.NO_DRIVER_STILL_TEXT % '1 min'):
        assert [sid for pre, sid in st.LINE_STEPS if text.strip().startswith(pre)] == ['no_driver'], text
    assert st.STEPS['no_driver'][1] == st.STEPS['service'][1]          # still step 2 of the start
    assert st.STEP_HINT['no_driver'] == st.NO_DRIVER_HINT
    # the step begins after the ~30 s of settling (20 rounds of 1.5 s); its advice shows at the launcher's 90 s
    assert 20 * 1.5 + st.STEP_USUAL_S['no_driver'] == sl.NO_DRIVER_ADVICE_S
    for words in ADVICE:
        assert words in st.NO_DRIVER_HINT
