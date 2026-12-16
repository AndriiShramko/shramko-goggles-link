"""--experimental-3d (local): leaving 3D. The receiver puts the display back itself on SIGTERM; a killed one leaves
both outputs at DJI's 3D timing (res 1901), so the stop reads the goggles' timing table and uses the receiver's `-2`
when an output is still there, and a guard on the goggles does the same when no receiver runs any more.
The tables are the ones read from the goggles on 2026-12-15. Nothing here starts the program or touches adb."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_goggles3 as dg  # noqa: E402

HEAD = '\t       CLK         FPS  HAC  HFP  HBP  HSW  VAC  VFP  VBP  VSW  RES TYPE\n'
T2D = (HEAD
       + 'VOP 0:\t 237600000  100.079187 1920  120   51   44 1080   16   14    2 2011 active[native]\n'
       + '\t 237600000  100.079187 1920  120   51   44 1080   16   14    2 2011 seeya_049_re[native]\n'
       + 'VOP 1:\t  62526000   59.912382 1280   64   12   10  720   28   14    2    0 active\n'
       + '\t  62530000   59.916215 1280   64   12   10  720   28   14    2    4 probe-0[native]\n')
T3D = (HEAD
       + 'VOP 0:\t  62526000   59.912382 1280   64   12   10  720   28   14    2 1901 active\n'
       + '\t 237600000  100.079187 1920  120   51   44 1080   16   14    2 2011 seeya_049_re[native]\n'
       + 'VOP 1:\t  62526000   59.912382 1280   64   12   10  720   28   14    2 1901 active\n'
       + '\t  62530000   59.916215 1280   64   12   10  720   28   14    2    4 probe-0[native]\n')
ONE_LEFT = T2D.replace('    2    0 active', '    2 1901 active')       # only VOP 1 still at the 3D timing


def test_the_timing_table_is_read_right():
    assert dg.stereo_in_3d(T2D) is False
    assert dg.stereo_in_3d(T3D) is True
    assert dg.stereo_in_3d(ONE_LEFT) is True
    assert dg.stereo_in_3d(T2D.replace('\n', '\r\n')) is False
    for unread in ('', None, 'cat: /proc/display/timing: Permission denied'):
        assert dg.stereo_in_3d(unread) is None


class Adb:
    """Answers by what the command reads; `pids` and `timing` are lists consumed one answer per read."""
    def __init__(self, pids, timing, rescue='back to 2D: vop 0 was at res 1901, set to its own timing: 0\n'):
        self.pids, self.timing, self.rescue, self.sent = list(pids), list(timing), rescue, []

    def _next(self, seq):
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def shell(self, cmd, timeout=60):
        self.sent.append(cmd)
        if cmd == dg.STEREO_RX_PIDS:
            return self._next(self.pids)
        if cmd == dg.STEREO_TIMING_CMD:
            return self._next(self.timing)
        if cmd.endswith(' -2 2>&1'):
            return self.rescue
        return ''


def quiet_clock(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(dg.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(dg.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s))


def test_clean_end_sends_sigterm_and_nothing_harder(monkeypatch):
    quiet_clock(monkeypatch)
    said = []
    adb = Adb(pids=['rx=1234\nrx_end\n', 'rx_end\n'], timing=[T2D])
    assert dg.stereo_term(adb, log=said.append) is True
    assert adb.sent[1] == 'kill -TERM 1234 2>/dev/null'
    assert not any('kill -9' in c or ' -2 ' in c for c in adb.sent)
    assert said == ['      3D: the receiver ended and the display is back in 2D']


def test_a_receiver_that_ignores_sigterm_is_ended_and_the_guard_gets_its_time(monkeypatch):
    quiet_clock(monkeypatch)
    said = []
    adb = Adb(pids=['rx=1234\nrx_end\n'], timing=[T3D, T3D, T2D])       # the guard on the goggles put it back
    assert dg.stereo_term(adb, log=said.append) is True
    assert 'kill -9 1234 2>/dev/null' in adb.sent
    assert not any(c.endswith(' -2 2>&1') for c in adb.sent)
    assert said[0].endswith('ending it the hard way') and said[-1].endswith('back in 2D')


def test_still_in_3d_after_the_wait_the_pc_runs_the_receivers_own_back_to_2d(monkeypatch):
    quiet_clock(monkeypatch)
    said = []
    adb = Adb(pids=['rx_end\n'], timing=[T3D] * 7 + [T2D])
    assert dg.stereo_term(adb, log=said.append, settle_s=3.0) is True
    assert adb.sent.count(dg.BRIDGE_REMOTE + ' -2 2>&1') == 1
    assert '      3D: back to 2D: vop 0 was at res 1901, set to its own timing: 0' in said
    assert said[-1].endswith('back in 2D')


def test_when_nothing_helps_it_says_so_and_never_raises(monkeypatch):
    quiet_clock(monkeypatch)
    said = []
    assert dg.stereo_term(Adb(pids=['rx_end\n'], timing=[T3D]), log=said.append) is False
    assert said[-1] == '      3D: the display is still at the 3D timing; switch the goggles off and on'
    said = []
    assert dg.stereo_term(Adb(pids=['rx_end\n'], timing=['']), log=said.append) is False
    assert 'could not be read' in said[-1]

    class Lost:
        def shell(self, cmd, timeout=60):
            raise RuntimeError('adb lost')
    assert dg.stereo_term(Lost(), log=said.append) is False


def test_the_guard_waits_for_the_receiver_then_runs_only_the_back_to_2d_call():
    g = dg.STEREO_GUARD
    assert g.startswith("setsid sh -c 'while [ -n \"$(pidof eyepiece_bridge)\" ]; do sleep 1; done; ")
    assert (dg.BRIDGE_REMOTE + " -2'") in g and g.rstrip().endswith('&')
    for word in ('rm ', 'kill', 'setenforce', 'mount', 'reboot'):
        assert word not in g


def test_the_guards_helper_is_not_taken_for_a_receiver(monkeypatch):
    """Run 8: only the guard's `eyepiece_bridge -2` ran when the stop looked; it must be left alone."""
    quiet_clock(monkeypatch)
    said = []
    adb = Adb(pids=['rx_end\n'], timing=[T2D])
    assert dg.stereo_term(adb, log=said.append) is True
    assert not any(c.startswith('kill') or 'pkill' in c for c in adb.sent)
    assert said == ['      3D: the receiver ended and the display is back in 2D']
    assert dg.stereo_rx_pids('rx=25921\nrx_end\n') == ['25921']
    assert dg.stereo_rx_pids('rx_end\n') == []
    assert dg.stereo_rx_pids('rx=25921\n') is None and dg.stereo_rx_pids('') is None      # cut answer: no verdict
    assert '*eyepiece_bridge-2) ;;' in dg.STEREO_RX_PIDS and ' tr ' not in dg.STEREO_RX_PIDS
