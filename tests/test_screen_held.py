"""F7 (lead 37, report A-20261209-0007): the receiver ends at its start because it cannot take the goggles' screen. The
program says what to try and after three such ends in a row stops the normal way; it used to install the receiver
again and again. Fakes only: no goggles, no adb."""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deploy_goggles3 as real_deploy  # noqa: E402
import eyepiece_pc as real_ep  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

LINE = 'dispout: acquire VIDEO0 on vop 0: -1001 (in use by live view?)'
HINT, PROBLEM = 'holds the screen. Switch the drone', 'holds the screen, so the picture could not start'


class Enough(Exception):
    """The fake stops the test: the program was still going round."""


class Adb:
    here = True          # what find_goggles answers

    def __init__(self):
        self.asked = 0

    def find_goggles(self):
        self.asked += 1
        return 'S' if self.here else None


@pytest.fixture
def rig(monkeypatch):
    """rig(*ends): one callable per round; each gets (args, clock) and then the connection is lost. After them: Enough."""
    said, logged, calls = [], [], []
    clock = [1000.0]
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: None)
    monkeypatch.setattr(sl, 'setup_lost_evidence', lambda adb: logged.append('setup_lost_evidence'),  # I2: no USB read
                        raising=False)
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(sleep=lambda s: None, monotonic=lambda: clock[0]))

    def go(*ends, argv=(), adb=None, install=lambda n: None):
        left = list(ends)

        def deploy_call(adb_, log=None, warn=None, **k):
            calls.append('deploy')
            install(calls.count('deploy'))

        def run(args, log=None):
            calls.append('run')
            if not left:
                raise Enough
            left.pop(0)(args, clock)
            raise real_ep.GogglesLost('the goggles stopped answering (connection closed)')

        deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=real_deploy.SelinuxWriteMismatch,
                                       TmpRefused=real_deploy.TmpRefused)
        ep = types.SimpleNamespace(run=run, GogglesLost=real_ep.GogglesLost, PictureStopped=real_ep.PictureStopped,
                                   StreamError=real_ep.StreamError)
        args = types.SimpleNamespace(on_goggles_log=lambda ln: logged.append('[goggles] ' + ln),
                                     on_picture=lambda *a: logged.append('picture %d' % len(a)))
        adb = adb or Adb()
        try:
            sl.stream_rounds(list(argv), adb, args, deploy, ep)
            end = None
        except (Enough, sl.Fatal) as e:
            end = e
        return types.SimpleNamespace(end=end, said=said, logged=logged, deploys=calls.count('deploy'), adb=adb)
    return go


def taken(args, clock, after=5.0):
    clock[0] += after
    args.on_goggles_log(LINE)


def quiet(args, clock):
    clock[0] += 5.0


def test_three_ends_in_a_row_stop_the_run_with_what_to_try(rig):
    r = rig(taken, taken, taken)
    assert isinstance(r.end, sl.Fatal) and str(r.end) == sl.SCREEN_HELD_TEXT and PROBLEM in str(r.end)
    assert r.deploys == 3
    assert sum(HINT in t for t in r.said) == 1                              # at the first end, once
    assert r.said.index(sl.SCREEN_HELD_HINT) < len(r.said) - 1
    assert r.logged.count('[goggles] ' + LINE) == 3                         # the callback it had still gets every line


def test_the_words_are_not_a_diagnosis():
    for t in (sl.SCREEN_HELD_HINT, sl.SCREEN_HELD_TEXT):
        assert t.startswith("It looks like the goggles' own video holds the screen")


def test_two_ends_then_another_one_start_the_count_again(rig):
    r = rig(taken, taken, quiet, taken, taken)
    assert isinstance(r.end, Enough) and r.deploys == 6


def test_a_late_end_is_not_counted(rig):
    def late(args, clock):
        taken(args, clock, after=sl.SCREEN_HELD_S + 1)
    r = rig(late, late, late)
    assert isinstance(r.end, Enough) and not any(HINT in t for t in r.said)


def test_a_picture_that_ran_is_not_counted(rig):
    def ran(args, clock):
        args.on_picture('ddagrab', 'hevc', 100, {})
        taken(args, clock)
    r = rig(ran, ran, ran)
    assert isinstance(r.end, Enough) and 'picture 4' in r.logged and not any(HINT in t for t in r.said)


def test_goggles_gone_from_usb_are_not_counted(rig):
    adb = Adb()
    adb.here = False
    r = rig(taken, taken, taken, adb=adb)
    assert isinstance(r.end, Enough) and r.adb.asked == 3


def test_an_adb_that_fails_is_not_counted_and_an_ordinary_end_asks_adb_nothing(rig):
    class Broken(Adb):
        def find_goggles(self):
            raise RuntimeError('two goggles')
    assert isinstance(rig(taken, taken, taken, adb=Broken()).end, Enough)
    assert rig(quiet, quiet).adb.asked == 0


def test_once_returns_as_before(rig):
    r = rig(taken, argv=['--once'])
    assert r.end is None and r.deploys == 1 and r.adb.asked == 0


def test_a_stop_by_the_person_passes_through(rig):
    def ctrl_c(args, clock):
        taken(args, clock)
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        rig(taken, taken, ctrl_c)


def lost_number(times):
    def install(n):
        if n <= times:
            raise RuntimeError("push x -> y failed: adb: error: failed to get feature set: no device with transport id '9'")
    return install


def test_a_transport_id_lost_in_setup_is_goggles_that_went_away(rig):
    r = rig(install=lost_number(2))                       # adb lists them again already: find_goggles answers
    assert isinstance(r.end, Enough) and r.deploys == 3
    assert sum('went away during setup' in t for t in r.said) == 2


def test_a_stop_in_the_wait_after_a_lost_number_reaches_the_goggles(rig, monkeypatch):
    """Review of lane fix-b: the goggles came back as adb number 10 after the SELinux write; Ctrl+C in the wait before
    the new round. The stop must not talk to number 9 (adb: "no device with transport id '9'", nothing set back)."""
    class Back(real_deploy.Adb):
        def devices(self):
            return [('S', 'device', 'product:x transport_id:10')]

        def product_of(self, serial, transport=None):
            return 'e3t_zv902'

    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    adb = Back('adb', 'S')
    adb.transport = '9'

    def ctrl_c(s):
        raise KeyboardInterrupt
    monkeypatch.setattr(sl.time, 'sleep', ctrl_c)          # rig's stand-in for the module
    with pytest.raises(KeyboardInterrupt):
        rig(install=lost_number(1), adb=adb)
    assert adb._target() == ['-t', '10']


def test_it_is_tried_again_four_times_only(rig):
    r = rig(install=lost_number(99))
    # I5 (1.7.0): the 5th round lost them too, so the end says the goggles went away, with the count
    assert isinstance(r.end, sl.Fatal) and r.deploys == 5 and str(r.end).startswith(sl.SETUP_LINK_LOST_TEXT)
    assert str(r.end).endswith('(times: 5).') and r.logged.count('setup_lost_evidence') == 1


def test_another_setup_failure_is_not_retried(rig):
    def install(n):
        raise RuntimeError('something else')
    r = rig(install=install)
    assert isinstance(r.end, sl.Fatal) and r.deploys == 1


def test_the_window_has_the_sentence_in_its_languages(monkeypatch):
    from gui import i18n, texts
    assert texts.SCREEN_HELD_TEXT == sl.SCREEN_HELD_TEXT
    monkeypatch.setattr(i18n, 'current', lambda: 'pl')
    assert texts.localize(sl.SCREEN_HELD_TEXT).startswith('Wygląda na to')
