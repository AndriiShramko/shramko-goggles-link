# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stage C1 of the coexist design (docs/wip/train-plan/171-analog-coexist.md, section 7): detection of
tinkerglass' Analog FPV on Goggles 3, the T1 decision order, rule R, lock L and rule V. No adb, no goggles."""
import os
import re
import shutil
import subprocess

import pytest

import tg_coexist as tc

UP = 400.0
UI_START = int((UP - 300) * 100)        # T3's UI 300 s old
SL, SV, VI = 777, 888, 2               # inodes: session.lock, service.lock, /vendor
# `tgd status` as tgd prints it: one JSON object (issue 172; trimmed from the 13.12.2026 answer of a Permanent)
REAL_STATUS = '{"ok":true,"installed":true,"ram":false,"armed":true,"disabled":false,"attempts":0}\n'


def flock(ino, pid=500):
    return f'1: FLOCK  ADVISORY  WRITE {pid} fd:05:{ino} 0 EOF'


def base(**over):
    """A healthy, analog-off, Permanent boot session under Permissive: decision C."""
    st = {'t1': '1', 't1dir': '1', 'state_rc': '0', 'armed': '1', 'disabled': '0',
          't4.attempts': '0', 't4.last_boot': 'ok', 't4.last_crash': '',
          'session': 'mode=boot tgd=500 ui=600 started=123 healthy=1 dir=v1',
          'uptime': f'{UP:.2f}', 'boot_id': 'b00t-1', 'locks_rc': '0',
          'slock_ino': str(SL), 'vendor_ino': str(VI), 'svlock_ino': str(SV), 'analog_view': '',
          'sel': 'Permissive', 'enf': '0', 'p_boot': 'stopped', 'p_tg': '', 'p_ui': 'stopped',
          'p_sdrs': 'running', 'marker': '', 'wd_check': 'done', 'wd_sha': '', 'tg_check': 'done',
          'tgd': ['500 boot'], 'ui': [f'600 tg=1 ours=0 start={UI_START}'],
          'lock': [flock(SL)], 'wd': [], 't5a': [f'pid=600 start={UI_START} tone=grey value=Off'],
          't5d': ['mode=0', 'locked=0', 'freq='], 't5d_rc': '0'}
    st.update(over)
    out = []
    for k, v in st.items():
        if v is None:
            continue
        if k in ('t5a', 't5d'):
            out += [f'{k}.{x}' for x in v]
        elif isinstance(v, list):
            out += [f'{k}={x}' for x in v]
        else:
            out.append(f'{k}={v}')
    return '\n'.join(out) + '\n'


class Shell:
    """Records every command; answers `tgd status`."""

    def __init__(self, status=REAL_STATUS):
        self.calls, self.status = [], status

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        return self.status if 'tgd status' in cmd else ''


@pytest.fixture(autouse=True)
def _fresh_rule_r():
    tc.RULE_R.update(asked=False, ram=None)
    yield
    tc.RULE_R.update(asked=False, ram=None)


def run(text, wd_sha='a' * 64, status=REAL_STATUS):
    st = tc.parse_tg_state(text)
    sh = Shell(status)
    return tc.decide(st, wd_sha, ram=lambda: tc.tg_status_ram(sh, st)), sh, st


WRITES = re.compile(r'remount|tgd stop|tgd start|\bsafe\b|setprop|devmem|push|setsid|mkdir|\brm\b|>(?!/dev/null|&)')


def zero_writes(sh):
    return not any(WRITES.search(c) for c in sh.calls)


# (1) parse every T row; a missing item is doubt -> B3
def test_parse_rows():
    st = tc.parse_tg_state(base(t5b='state=viewing ch=3', t5b_age='2', analog_view='901'))
    assert st['installed'] and st['armed'] and not st['disabled'] and st['complete']
    assert st['session']['mode'] == 'boot' and st['session_ok'] and st['live'] and not st['stale']
    assert st['uptime'] == UP and st['boot_id'] == 'b00t-1' and st['sel'] == 'permissive'
    assert st['locks'] == {SL} and st['vendor_ino'] == VI and st['t5c'] and st['t5b_state'] == 'viewing'
    assert st['t5a']['tone'] == 'grey' and st['t5d']['mode'] == '0' and st['t4']['last_boot'] == 'ok'
    assert abs(st['ui_age'] - 300) < 0.01 and st['props']['p_sdrs'] == 'running' and st['doubt'] == []


@pytest.mark.parametrize('over', [{'tg_check': None}, {'uptime': None}, {'boot_id': ''}, {'sel': 'Weird', 'enf': ''},
                                  {'sel': 'Enforcing', 'enf': '0'}, {'locks_rc': '1'}, {'state_rc': '1'},
                                  {'wd_check': None}, {'t1': None}, {'t1': '0', 't1dir': '1'}])
def test_missing_item_is_doubt_b3(over):
    d, sh, _ = run(base(**over))
    assert d == 'B3' and zero_writes(sh)


def test_no_tinkerglass_is_today():
    assert run('t1=0\nt1dir=0\n')[0] == 'today'
    assert run(base(t1='0', t1dir='0', sel='Enforcing', enf='1', uptime='5'))[0] == 'today'


def test_c_state():
    d, sh, _ = run(base())
    assert d == 'C' and sh.calls == [tc.TGD_STATUS] and zero_writes(sh)


# (2) each B state with zero writes
def young(age):
    return {'ui': [f'600 tg=1 ours=0 start={int((UP - age) * 100)}']}


@pytest.mark.parametrize('over,code', [
    ({'t5b': 'state=viewing', 't5b_age': '2', 'lock': [flock(SL), flock(SV, 901)]}, 'B1'),
    ({'t5b': 'state=searching', 't5b_age': '1', 'analog_view': '901'}, 'B1_on'),
    ({'t5d': ['mode=1', 'locked=0', 'freq='], **young(5)}, 'B1_o4'),
    ({'t5d': ['mode=1', 'locked=1', 'freq_mhz=5800'], **young(40)}, 'B1_o4'),
    ({'t5d': ['mode=1', 'locked=1', 'freq_mhz=5800'], **young(5)}, 'B2'),
    ({'t5e': 'b00t-1'}, 'B1_on'),                          # the O4 radio is in the analog state, no service runs
    ({'lock': [flock(SL), flock(VI)]}, 'B10'),             # an install holds /vendor beside the live session
    ({'t5d': ['mode=1', 'locked=1', 'freq=5800'], **young(40)}, 'B1_o4'),
    ({'session': 'mode=boot tgd=500 ui=600 started=1 healthy=0 dir=v1'}, 'B2'),
    ({'t5d': ['mode=1', 'locked=1', 'freq=5800'], 'session': 'mode=boot tgd=500 ui=600 started=1 healthy=0 dir=v1',
      **young(5)}, 'B2'),
    ({'sel': 'Enforcing', 'enf': '1', 'p_boot': 'running', 'session': '', 'tgd': ['500 boot'], 'lock': []}, 'B2b'),
    ({'sel': 'Enforcing', 'enf': '1', 'p_boot': 'running'}, 'B3'),   # tgd boot supervises a live session: rule 4
    ({'session': '', 'tgd': [], 'lock': [], 'uptime': '60.00'}, 'B2b'),
    ({'uptime': '179.00'}, 'B2b'),
    ({'session': 'garbage'}, 'B3'),
    ({'session': '', 'tgd': [], 'lock': []}, 'B3'),
    ({'session': 'mode=start tgd=500 ui=600 started=1 healthy=1 dir=v1',
      'tgd': ['500 start']}, 'B7b'),
    ({'wd': ['4242'], 'wd_sha': 'b' * 64}, 'B8'),
    ({'wd': ['4242'], 'wd_sha': ''}, 'B8'),
    ({'sel': 'Enforcing', 'enf': '1'}, 'B3'),
    ({'disabled': '1'}, 'B3'),
    ({'armed': '0'}, 'B3'),
])
def test_b_states(over, code):
    d, sh, _ = run(base(**over))
    assert d == code and zero_writes(sh)
    assert code in tc.TEXTS and 'Nothing was changed' in tc.TEXTS[code] or code in ('B8',)


def test_a_radio_marker_of_an_earlier_power_on_counts_as_off():
    assert run(base(t5e='b00t-0'))[0] == 'C' and run(base())[0] == 'C'


def test_b7_ram():
    d, sh, _ = run(base(), status='ram=true pid=500')
    assert d == 'B7' and zero_writes(sh)


def test_rule_r_unreadable_is_b3():
    assert run(base(), status='nothing useful')[0] == 'B3'


STALE = {'session': 'mode=boot tgd=500 ui=600 started=1 healthy=1 dir=v1', 'tgd': [], 'lock': [], 'p_ui': 'running',
         'ui': ['700 tg=0 ours=0 start=100']}


def test_stale_file():
    d, sh, st = run(base(**STALE, sel='Enforcing', enf='1'))
    assert st['stale'] and d == 'today_e' and sh.calls == []
    d, sh, _ = run(base(**STALE))
    assert d == 'today_p' and sh.calls == []        # B-051: B3 until 1.9.1, so every second Start was refused


def test_watchdog_with_our_hash_is_not_b8():
    assert run(base(wd=['4242'], wd_sha='a' * 64))[0] == 'C'


def test_marker_rules():
    m = {'marker': 'b00t-1 mode=boot tgd=500'}
    assert run(base(**m))[0] == 'B4'
    assert run(base(**m, session='mode=start tgd=500 ui=600 started=1 healthy=1 dir=v1',
                    tgd=['500 start']))[0] == 'B7b'
    assert run(base(**m, **STALE))[0] == 'owner_tg'
    assert run(base(**m, **STALE, sel='Enforcing', enf='1'))[0] == 'B3'
    assert run(base(marker='other-boot mode=boot', **STALE))[0] == 'today_p'     # another power-on: no owner


# (3) stale analog readings
def test_t5_stale():
    st = tc.parse_tg_state(base(t5a=[f'pid=601 start={UI_START} tone=green']))
    assert st['t5a'] is None
    st = tc.parse_tg_state(base(t5a=['pid=600 start=1 tone=green']))
    assert st['t5a'] is None
    held = {'lock': [flock(SL), flock(SV, 901)]}
    assert run(base(t5b='state=viewing', t5b_age='7', **held))[0] == 'B1_on'      # 7 s old: not live
    tc.RULE_R.update(asked=False)
    assert run(base(t5b='state=failed', t5b_age='1'))[0] == 'C'                    # lock free: not on


# (4) rule R
def test_rule_r_only_live_once_never_b2b():
    d, sh, _ = run(base(**STALE, sel='Enforcing', enf='1'))
    assert not any('tgd status' in c for c in sh.calls)
    d, sh, _ = run(base(uptime='60.00'))
    assert d == 'B2b' and sh.calls == []
    st = tc.parse_tg_state(base())
    sh = Shell()
    for _ in range(3):
        tc.decide(st, 'a' * 64, ram=lambda: tc.tg_status_ram(sh, st))
    assert sh.calls == [tc.TGD_STATUS]
    assert tc.tg_status_ram(Shell(), tc.parse_tg_state(base(**STALE))) is None


# (5) lock L
def their_takeover(owner, alive):
    """The package's rule as the design quotes it (analog_cli.py:245-260): 'busy' or 'free'."""
    m = re.match(r'analog \S+ \S+, pid (\d+), ', owner[:90])
    if not m:
        return 'busy'
    return 'busy' if alive(int(m.group(1))) else 'free'


def test_owner_line_their_regex(tmp_path):
    lk = tc.AnalogLock(tmp_path / 'l', pid=4321)
    line = lk.owner_line('1.7.1')
    assert re.match(r'analog \S+ \S+, pid (\d+), ', line[:90]).group(1) == '4321' and len(line) < 90
    assert line.split()[1] == 'goggles-link-1.7.1' and line.split()[2] == 'pc-screen,'
    assert their_takeover(line, lambda p: True) == 'busy' and their_takeover(line, lambda p: False) == 'free'


def test_take_free_reentrant(tmp_path):
    p = tmp_path / 'l'
    lk = tc.AnalogLock(p, pid=10, alive=lambda pid: pid == 10)
    assert lk.take('1.7.1') and lk.held and (p / 'owner').read_text().startswith('analog goggles-link-1.7.1 ')
    assert lk.take('1.7.1')                                   # this run's later round: re-entrant
    assert not lk.other_live()
    other = tc.AnalogLock(p, pid=11, alive=lambda pid: pid == 10)
    with pytest.raises(tc.TgRefused) as e:
        other.take('1.7.1')
    assert e.value.code == 'B6g' and other.other_live()
    lk.free()
    assert not p.exists() and not lk.held


@pytest.mark.parametrize('owner,code', [
    ('analog v0.5.1-alpha menu, pid 77, 2026-12-13 10:00:00', 'B6a'),
    ('analog goggles-link-1.7.0 pc-screen, pid 77, 2026-12-13 10:00:00', 'B6g'),
])      # until 1.9.0 also a marker without a readable line -> B6 for good: that was bug B-124, tests/test_b124_stale_lock.py
def test_refusal_by_token(tmp_path, owner, code):
    p = tmp_path / 'l'
    p.mkdir()
    (p / 'owner').write_text(owner)
    lk = tc.AnalogLock(p, pid=10, alive=lambda pid: pid == 77, started=lambda pid: None)
    with pytest.raises(tc.TgRefused) as e:
        lk.take('1.7.1')
    assert e.value.code == code and p.exists() and not lk.held
    assert lk.other_live()


def test_their_dead_line_taken_once(tmp_path):
    p = tmp_path / 'l'
    p.mkdir()
    (p / 'owner').write_text('analog v0.5.1-alpha menu, pid 77, 2026-12-13 10:00:00')
    lk = tc.AnalogLock(p, pid=10, alive=lambda pid: pid == 10)
    assert not lk.other_live()
    assert lk.take('1.7.1') and 'pid 10,' in (p / 'owner').read_text()


def test_free_leaves_a_foreign_lock(tmp_path):
    p = tmp_path / 'l'
    lk = tc.AnalogLock(p, pid=10, alive=lambda pid: True)
    lk.take('1.7.1')
    (p / 'owner').write_text('analog v0.5.1-alpha menu, pid 77, 2026-12-13 10:00:00')
    lk.free()
    assert p.exists()


def test_lock_path_order(monkeypatch, tmp_path):
    monkeypatch.setenv('ANALOG_LOCK', str(tmp_path / 'x'))
    monkeypatch.setenv('TMP', str(tmp_path / 't'))
    monkeypatch.setenv('TEMP', str(tmp_path / 'e'))
    assert tc.lock_path() == tmp_path / 'x'
    monkeypatch.delenv('ANALOG_LOCK')
    assert tc.lock_path() == tmp_path / 't' / tc.LOCK_NAME
    monkeypatch.delenv('TMP')
    assert tc.lock_path() == tmp_path / 'e' / tc.LOCK_NAME


def test_pid_alive_rule():
    assert tc.pid_alive(0) and tc.pid_alive(-1) and tc.pid_alive(os.getpid())


def test_refused_is_runtime_error():
    e = tc.TgRefused('B7b')
    assert isinstance(e, RuntimeError) and e.code == 'B7b' and str(e) == tc.TEXTS['B7b']


def posix_sh():
    """A working POSIX shell (Git's sh on Windows; WSL's bash answers with an error text, so it is skipped)."""
    for c in (shutil.which('sh'), shutil.which('bash')):
        try:
            if c and subprocess.run([c, '-c', 'echo ok'], capture_output=True, text=True,
                                    timeout=20).stdout == 'ok\n':
                return c
        except (OSError, subprocess.SubprocessError):
            pass
    return None


SH = posix_sh()


# (13) rule V: the shell text itself, run by a POSIX shell on a stand-in /vendor and /proc/locks
@pytest.mark.skipif(SH is None, reason='no POSIX shell here')
@pytest.mark.parametrize('same_inode,refused', [(True, True), (False, False)])
def test_vendor_rw_rule_v(tmp_path, same_inode, refused):
    vendor = tmp_path / 'vendor'
    vendor.mkdir()
    ino = int(subprocess.run([SH, '-c', f'stat -c %i "{vendor.as_posix()}"'], capture_output=True,
                             text=True).stdout.strip())
    locks = tmp_path / 'locks'
    locks.write_text(flock(ino if same_inode else ino + 1) + '\n' + '2: POSIX  ADVISORY  WRITE 9 fd:05:1 0 EOF\n')
    cmd = (tc.VENDOR_RW.replace('mount -o remount,rw /vendor', 'echo REMOUNT')
           .replace('/vendor', vendor.as_posix()).replace('/proc/locks', locks.as_posix()))
    out = subprocess.run([SH, '-c', cmd], capture_output=True, text=True).stdout
    assert tc.vendor_rw_refused(out) is refused and ('REMOUNT' in out) is (not refused)
    assert out.count('REFUSED_B10') <= 1


def test_vendor_rw_unreadable_refuses():
    assert tc.vendor_rw_refused('REFUSED_B10\n') and not tc.vendor_rw_refused('VENDOR_RW_RC=0\n')
    assert '[ -z "$I" ] || [ ! -r /proc/locks ]' in tc.VENDOR_RW


def test_tg_state_is_read_only():
    assert not WRITES.search(tc.TG_STATE.replace('2>/dev/null', '').replace('>/dev/null', ''))
    assert tc.TG_STATE.endswith('echo tg_check=done') and 'tgd status' not in tc.TG_STATE


# C1b: deploy's coexist_gate and the launcher's terminal catch
import types  # noqa: E402

import deploy_goggles3 as dg  # noqa: E402
from fake_adb import FakeAdb  # noqa: E402

WD = 'a' * 64


def fake(text, status=REAL_STATUS):
    return FakeAdb(handlers=[(r'^D=/data/tinkerglass;', lambda m: text), (r'tgd status', lambda m: status)])


@pytest.fixture
def held(monkeypatch):
    monkeypatch.setattr(tc.LOCK, 'held', True)


@pytest.mark.parametrize('over,code', [({}, 'B5'), ({'uptime': '60.00'}, 'B2b'), ({'wd': ['9'], 'wd_sha': 'b' * 64},
                                                                                   'B8'),
                                       ({'session': '', 'tgd': [], 'lock': []}, 'B3')])   # today_e, today_p: see
def test_gate_refuses_with_zero_writes(held, over, code):                       # test_tg_coexist_own_state.py
    adb = fake(base(**over))
    with pytest.raises(dg.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda s: None, wd_sha=WD)
    assert e.value.code == code and dg.SESSION['tg_installed']
    assert set(adb.calls) <= {tc.TG_STATE, tc.TGD_STATUS} and adb.calls[0] == tc.TG_STATE


def test_gate_lock_not_held_b6n_before_any_status(monkeypatch):
    monkeypatch.setattr(tc.LOCK, 'held', False)
    adb = fake(base())
    with pytest.raises(dg.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda s: None, wd_sha=WD)
    assert e.value.code == 'B6n' and adb.calls == [tc.TG_STATE]      # its own text: no other program is blamed


def test_gate_no_tinkerglass_and_no_answer(monkeypatch):
    monkeypatch.setattr(tc.LOCK, 'held', False)
    adb = FakeAdb()
    assert dg.coexist_gate(adb, log=lambda s: None, wd_sha=WD) == 'today' and dg.SESSION['tg_installed'] is False
    with pytest.raises(RuntimeError) as e:
        dg.coexist_gate(fake(''), log=lambda s: None, wd_sha=WD)
    assert not isinstance(e.value, dg.TgRefused)


def test_deploy_gate_runs_before_any_write(held, monkeypatch):
    monkeypatch.setattr(dg, 'verify_dist', lambda *a, **k: {'natartos_watchdog.sh': WD})
    monkeypatch.setattr(dg, 'model_gate', lambda adb: None)
    monkeypatch.setattr(dg, 'vendor_gate', lambda adb, need, log=None: None)

    def no(*a, **k):
        raise AssertionError('a write step was reached')
    monkeypatch.setattr(dg, 'take_guard', no)
    adb = fake(base())
    with pytest.raises(dg.TgRefused) as e:
        dg.deploy(adb, log=lambda s: None)
    assert e.value.code == 'B5' and not any(WRITES.search(c) for c in adb.calls if c != tc.TG_STATE)   # C2b: no ask


# (14) terminal: a B code in round 1 with the goggles gone -> Fatal, one round, one service-mode step
def test_refusal_is_terminal_in_stream_rounds(monkeypatch):
    import shramko_goggles_link as sl
    sends = []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: None)
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: None)
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False, **k: sends.append(first))
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    calls = []

    def deploy_call(adb, log=None, warn=None, **k):
        calls.append('deploy')
        raise dg.TgRefused('B1')
    deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=dg.SelinuxWriteMismatch,
                                   TmpRefused=dg.TmpRefused, TgRefused=dg.TgRefused)
    adb = types.SimpleNamespace(find_goggles=lambda: False)          # the goggles look gone
    ep = types.SimpleNamespace(run=lambda *a, **k: None, GogglesLost=OSError, PictureStopped=KeyError,
                               StreamError=LookupError)
    with pytest.raises(sl.Fatal) as e:
        sl.stream_rounds([], adb, types.SimpleNamespace(), deploy, ep)
    assert calls == ['deploy'] and sends == [True] and tc.TEXTS['B1'] in str(e.value)
