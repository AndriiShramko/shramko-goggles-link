"""Review of lane 1 (train 1.7.0), finding M1: RUN_SEEN is per process, not per run. The window runs main() again
in the same process for every Start (gui/stream.py: sl.main in the session thread), and main() opens a new run log
each time (start_log). A firmware and a stamp clock left by the run before must not reach this run: no 'it has the
firmware version' when this run's log has no firmware, and the stamps count from this run's start.
Must FAIL on wip/170-l1 at 2427a6c; passes once stream_rounds starts each run with RUN_SEEN cleared.
Fakes only: no goggles, no adb."""
import re
import types

import pytest

import deploy_goggles3 as dg
import shramko_goggles_link as sl


@pytest.fixture
def earlier_run(monkeypatch):
    """The state run 1 of the window left: a firmware it logged and its stamp clock, 1000 s ago."""
    monkeypatch.setitem(sl.RUN_SEEN, 'firmware', '01.00.1400')
    monkeypatch.setitem(sl.RUN_SEEN, 't0', sl.time.monotonic() - 1000.0)
    said, logged = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    # run 2: the goggles are still in service mode, so no USB answer and no firmware in this run's log
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: None)
    monkeypatch.setattr(sl, 'setup_lost_evidence', lambda adb: None)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)

    def go():
        def deploy_call(adb, log=None, warn=None, **k):
            log('[1/6] SELinux permissive...')
            raise SystemExit(dg.NOT_SUPPORTED)       # the goggles stay: no 'Starting over'
        deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=dg.SelinuxWriteMismatch,
                                       SelinuxNoAnswer=dg.SelinuxNoAnswer, TmpRefused=dg.TmpRefused,
                                       GOGGLES_SILENT_TEXT=dg.GOGGLES_SILENT_TEXT)
        adb = types.SimpleNamespace(find_goggles=lambda: True)
        with pytest.raises(sl.Fatal) as e:
            sl.stream_rounds([], adb, object(), deploy, types.SimpleNamespace(run=lambda *a, **k: None))
        return str(e.value), logged
    return go


def test_a_firmware_of_the_run_before_is_not_promised_in_this_runs_report(earlier_run):
    text, _logged = earlier_run()
    assert sl.REPORT_FW_LINE not in text and text.endswith(sl.REPORT_LINE)


def test_the_stamps_count_from_this_runs_start(earlier_run):
    _text, logged = earlier_run()
    first = next(ln for ln in logged if ln.startswith('[t+'))
    assert float(re.match(r'\[t\+([0-9.]+) s\]', first).group(1)) < 60.0, first
