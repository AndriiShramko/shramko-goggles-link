"""The launcher's tinkerglass mode (orchestrator/tinkerglass_mode.py, shramko_goggles_link.tinkerglass_rounds).

- the choice: only an explicit --tinkerglass, never the goggles' USB mode; the Eyepiece path's tools never switch;
  (the guard of the Eyepiece path is tinkerglass_guard's, tested in tests/test_tinkerglass_guard.py);
- the heat/battery probe reads the control link and keeps deploy_goggles3.parse_health's limits;
- tinkerglass_rounds: Back on the goggles ends the run, a missing mod is one Fatal, a lost link waits and retries.
No device: the control link is tests/fake_tg_bridge.FakeControlPipe.
"""
from types import SimpleNamespace

import pytest

import goggles_link as gl
import tinkerglass_guard
import tinkerglass_mode as tm
from fake_tg_bridge import FakeControlPipe

import shramko_goggles_link as sl  # noqa: E402


def test_the_mode_is_never_chosen_automatically(monkeypatch):
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda **k: True)    # goggles in tinkerglass' USB mode
    assert tm.wanted([]) is False
    assert tm.wanted(['--fps=100']) is False
    assert tm.wanted(['--tinkerglass']) is True
    for tool in ('--uninstall', '--scan-report', '--selfcheck', '--restore-usb'):
        assert tm.wanted(['--tinkerglass', tool]) is False     # the Eyepiece path's own tools stay on it


def test_the_flags_are_known_to_the_launcher():
    assert sl.check_argv(['--tinkerglass', '--fps=100']) is None
    assert sl.check_argv(['--no-tinkerglass']) == '--no-tinkerglass'     # removed: the guard has no way around
    assert '--tinkerglass' in sl.usage() and '01.00.1600' in sl.usage()
    import eyepiece_pc
    assert eyepiece_pc.parse_args(['--transport', 'tinkerglass']).transport == 'tinkerglass'
    with pytest.raises(SystemExit):
        eyepiece_pc.parse_args(['--transport', 'auto'])           # no automatic choice in the sender either


def test_presence_is_the_guards_detection_or_a_tcp_bridge(monkeypatch):
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda **k: False)
    assert tm.present() is False
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda **k: True)
    assert tm.present() is True
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda **k: False)
    monkeypatch.setenv('TG_PIPE_TCP', '127.0.0.1:5555')
    assert tm.present() is True


def _health(files, tgd='{"battery":null}'):
    pipe = FakeControlPipe(files=files, tgd=tgd)
    notes = []
    return tm.Health(gl.ControlClient(opener=lambda: pipe), log=notes.append), pipe, notes


def _log(report_at='03:31:19.958', soc=51, charging=1, temp=230, noise_kib=40, last_at='03:31:20.729'):
    """system.log as on the goggles while streaming: one pack report, then `noise_kib` of other lines."""
    rep = ('12-05 %s  1204  1204 I DUSS7F  : 1,10,real_soc:%d,bat_on_charge:%d,full_capacity:2,batery_circle_time:0,'
           'current:0,temperature:%d,bat_in_pos:0,authen_state:1,len:43\n' % (report_at, soc, charging, temp))
    noise = ''.join('12-05 03:31:20.%03d   983  1928 I DUSS70  : [Graph19] streamBufferFullProcess:487 n=%06d\n'
                    % (i % 1000, i) for i in range(noise_kib * 1024 // 90))
    return (('12-05 03:30:00.000  1 1 I DUSS7F  : real_soc:99,old\n' + rep + noise
             + '12-05 %s   983  1928 I DUSS85  : [MediaRecorderServer] File list: 2.mov\n' % last_at).encode())


def test_goggles_without_thermal_zones_pause_on_low_battery_only():
    """What the live Goggles 3 (fw 01.00.1600) has: no /sys/class/thermal, the battery in a busy system.log."""
    h, pipe, notes = _health({tm.BATTERY_LOG: _log(soc=51)})
    r = h()
    assert r['state'] == 'ok' and r['battery_pct'] == 51 and r['temp_c'] is None and r['pack_temp_c'] == 23.0, r
    assert 'charging' in r['why'] and 'no heat pause' in r['why']
    assert len(notes) == 1 and 'Low-battery pause: on' in notes[0] and 'No heat pause' in notes[0]
    h()
    assert len(notes) == 1                                      # said once
    assert [q[1] for q in pipe.requests if q[0] == 'read'].count('/sys/class/thermal/thermal_zone0/temp') == 1
    pipe.files[tm.BATTERY_LOG] = _log(soc=12)
    assert h()['state'] == 'warn'
    pipe.files[tm.BATTERY_LOG] = _log(soc=6)
    assert h()['state'] == 'stop'


def test_the_newest_report_is_found_backwards_across_chunks():
    h, pipe, _ = _health({tm.BATTERY_LOG: _log(soc=44, noise_kib=150)})     # 12 chunks back
    assert h()['battery_pct'] == 44                              # never the older 99 above it
    reads = [q for q in pipe.requests if q[0] == 'read' and q[1] == tm.BATTERY_LOG]
    assert 10 <= len(reads) <= tm.BATTERY_SCAN_CHUNKS


def test_a_stale_or_missing_report_never_counts():
    h, _, notes = _health({tm.BATTERY_LOG: _log(report_at='03:29:00.000', last_at='03:31:20.000')})
    r = h()
    assert r['state'] == 'unknown' and r['battery_pct'] is None and notes == []
    h, _, _ = _health({})
    r = h()
    assert r['state'] == 'unknown' and 'no battery report' in r['why']


def _fresh_log(last_at='03:31:20.729'):
    """system.log just after dji_sys rotated it: a few lines, no pack report yet."""
    return ('12-05 03:31:20.100   983  1928 I DUSS70  : [Graph19] start\n'
            '12-05 %s   983  1928 I DUSS85  : [MediaRecorderServer] File list: 2.mov\n' % last_at).encode()


def test_a_rotated_log_is_read_too():
    h, _, _ = _health({tm.BATTERY_LOG: _fresh_log(), tm.BATTERY_LOG_ROTATED: _log(soc=37, noise_kib=20)})
    r = h()
    assert r['state'] == 'ok' and r['battery_pct'] == 37, r
    # the rotated file's report is judged against the new file's newest line: 70 s older is stale
    h, _, _ = _health({tm.BATTERY_LOG: _fresh_log(last_at='03:32:30.000'),
                       tm.BATTERY_LOG_ROTATED: _log(soc=37, noise_kib=20)})
    assert h()['state'] == 'unknown'


def test_one_missed_read_keeps_the_last_battery_for_a_minute():
    t = [100.0]
    pipe = FakeControlPipe(files={tm.BATTERY_LOG: _log(soc=42)})
    h = tm.Health(gl.ControlClient(opener=lambda: pipe), clock=lambda: t[0])
    assert h()['battery_pct'] == 42
    pipe.files[tm.BATTERY_LOG] = _fresh_log()                    # the report is not found now
    t[0] += 55
    r = h()
    assert r['state'] == 'ok' and r['battery_pct'] == 42, r      # kept: no 'unknown' for one miss
    t[0] += 10                                                    # 65 s since the last report found
    assert h()['state'] == 'unknown'
    pipe.files[tm.BATTERY_LOG] = _log(soc=41)
    assert h()['battery_pct'] == 41


def test_with_thermal_zones_the_eyepiece_limits_apply():
    z = '/sys/class/thermal/thermal_zone%d'
    files = {z % 0 + '/temp': b'45000\n', z % 0 + '/type': b'soc-thermal\n',
             z % 0 + '/trip_point_0_temp': b'95000\n',
             z % 1 + '/temp': b'52000\n', z % 1 + '/type': b'gpu\n', tm.BATTERY_LOG: _log(soc=64)}
    h, pipe, _ = _health(files)
    r = h()
    assert r['state'] == 'ok' and r['temp_c'] == 52.0 and r['battery_pct'] == 64, r
    pipe.files[z % 1 + '/temp'] = b'71000\n'                  # over 50 + 20: stop
    assert h()['state'] == 'stop'


def test_one_probe_in_flight_while_a_read_hangs(monkeypatch):
    """A hung ReadFile holds the control link's lock: later calls wait on that same read, never a thread each."""
    import threading
    monkeypatch.setattr(tm, 'HEALTH_TIMEOUT_S', 0.02)
    gate, started = threading.Event(), []
    h = tm.Health(client=object())

    def probe():
        started.append(1)
        gate.wait(5)
        return {'state': 'ok', 'battery_pct': 50}
    h.probe = probe
    try:
        first = h()
        assert first['state'] == 'unknown' and 'timed out' in first['why']
        for _ in range(4):
            r = h()
            assert r['state'] == 'unknown' and 'the earlier read is still running' in r['why']
        assert len(started) == 1
        assert sum(t.name == 'tg-health' for t in threading.enumerate()) == 1
    finally:
        gate.set()
    h._worker.join(2)
    assert h()['state'] == 'ok' and len(started) == 2           # the hung read ended: the next call probes again


def test_battery_report_parser():
    b = tm.battery_report('x\n12-05 03:31:19.958  1204  1204 I DUSS7F  : 1,10,real_soc:51,bat_on_charge:1,'
                          'temperature:230,len:43\ny')
    assert b['soc'] == 51 and b['charging'] and b['temp_c'] == 23.0 and abs(b['at'] - 12679.958) < 1e-6
    assert tm.battery_report('real_soc:180') is None and tm.battery_report('nothing') is None


# ---- tinkerglass_rounds --------------------------------------------------------------------------

class _Lost(Exception):
    pass


def _rounds(monkeypatch, outcomes, argv=()):
    """tinkerglass_rounds with eyepiece_pc.run raising the given outcomes in turn; returns (said, runs)."""
    import eyepiece_pc
    said, runs = [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'set_phase', lambda phase: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    monkeypatch.setattr(tm, 'present', lambda log=None: True)
    monkeypatch.setattr(tm, 'choose', lambda: None)
    it = iter(outcomes)

    def run(args, log=print):
        runs.append(args.transport)
        o = next(it)
        if o is not None:
            raise o
    pc = SimpleNamespace(run=run, GogglesLost=eyepiece_pc.GogglesLost, StreamError=eyepiece_pc.StreamError,
                         PictureStopped=eyepiece_pc.PictureStopped, ReceiverRefused=eyepiece_pc.ReceiverRefused)
    args = SimpleNamespace()
    sl.tinkerglass_rounds(list(argv), args, pc)
    return said, runs, args


def test_rounds_end_after_back_on_the_goggles(monkeypatch):
    import eyepiece_pc
    monkeypatch.setitem(gl._STATE, 'back', True)
    said, runs, args = _rounds(monkeypatch, [eyepiece_pc.GogglesLost('gone')])
    assert runs == ['tinkerglass'] and tm.BACK_TEXT in said
    assert isinstance(args.health_probe, tm.Health)


def test_rounds_retry_after_a_lost_link_then_end_normally(monkeypatch):
    import eyepiece_pc
    monkeypatch.setitem(gl._STATE, 'back', False)
    said, runs, _ = _rounds(monkeypatch, [eyepiece_pc.GogglesLost('the tinkerglass mods are not running'), None])
    assert runs == ['tinkerglass', 'tinkerglass']
    assert any('Open the tinkerglass web app' in s for s in said)


def test_a_missing_mod_is_one_fatal_line(monkeypatch):
    import eyepiece_pc
    with pytest.raises(sl.Fatal) as e:
        _rounds(monkeypatch, [eyepiece_pc.ReceiverRefused('the PC Display mod is not installed on the goggles')])
    assert 'not installed' in str(e.value) and 'Nothing was changed on the goggles' in str(e.value)
