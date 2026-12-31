# SPDX-License-Identifier: AGPL-3.0-or-later
"""1.10.4: TG_STATE itself, run by a real shell on made-up goggles (tests/goggles_shell.py), then the parser and the decision.

Until now every test gave parse_tg_state a made answer, so nobody saw that the new `t5e` part had no `;` at its end: the
goggles' shell read `echo "t5e=..." echo "sel=..."` as one echo, SELinux was never read and every start and every removal beside
an installed Analog FPV ended with B3. No adb, no goggles."""
import hashlib
import re

import pytest

import deploy_goggles3 as dg
import tg_coexist as tc
from goggles_shell import NO_SH, SH, Tree, flock

pytestmark = pytest.mark.skipif(SH is None, reason=NO_SH)

BOOT = '11111111-2222-3333-4444-555555555555'
STATUS = '{"ok":true,"installed":true,"ram":false,"armed":true,"disabled":false,"attempts":0}'
WD = 'echo watchdog\n'
WD_SHA = hashlib.sha256(WD.encode()).hexdigest()


def goggles(root, selinux, tgd=True):
    """Goggles 3 on for 900 s, their own screen running, tinkerglass' folder on them (`tgd`: also its program)."""
    t = Tree(root)
    t.selinux(selinux)
    t.dir(tc.TG_ROOT)
    if tgd:
        t.put(tc.TGD, f"#!/bin/sh\necho '{STATUS}'\n", 0o755)
        t.put(tc.TG_DATA + '/state/armed')
        t.put(tc.TG_DATA + '/state/attempts', '0\n')
        t.put(tc.TG_DATA + '/state/last_boot', 'ok\n')
        t.put(tc.TG_DATA + '/state/last_crash', 'none\n')
        t.put(tc.TG_DATA + '/run/session.lock')
        t.put(tc.TG_DATA + '/data/analog/service.lock')
        t.put(tc.TG_DATA + '/data/analog/radio', 'an-older-power-on\n')
        t.put(tc.TG_DATA + '/data/analog/analog.status', 'state=idle\n')
        t.put(tc.TG_DATA + '/data/analog/analog.conf', 'mode=0\nlocked=0\nfreq=\n')
    t.put('/proc/uptime', '900.00 1700.00\n')
    if selinux == 'denied':
        t.deny('/proc/uptime')          # B-051: closed to this shell while the protection is on
    t.put('/proc/self/stat', '4242 (cut) S ' + ' '.join(map(str, range(4, 22))) + ' 90000 0\n')
    t.put('/proc/sys/kernel/random/boot_id', BOOT + '\n')
    t.put('/proc/locks', flock(1))
    t.put(tc.BOOTMODE_PATH, '0\n')
    t.props = {'init.svc.dji_glasses': 'running', 'init.svc.dji_sdrs_agent': 'running'}
    return t


def answer(t, **other):
    """Every line TG_STATE must print on `t`, in its order; `other`: the keys whose value is not the plain one."""
    t.shell('true')
    kv = {'t1': '1', 't1dir': '1', 'state_rc': '0', 'armed': '1', 'disabled': '0', 't4.attempts': '0', 't4.last_boot': 'ok',
          't4.last_crash': 'none', 'session': '', 'tgd': None, 'ui': None, 'uptime': '900.00', 'self_start': '90000',
          'boot_id': BOOT, 'locks_rc': '0', 'lock': flock(1).strip(),
          'slock_ino': t.ino(tc.TG_DATA + '/run/session.lock'), 'vendor_ino': t.ino('/vendor'),
          'svlock_ino': t.ino(tc.TG_DATA + '/data/analog/service.lock'), 'analog_view': '',
          't5b': 'state=idle', 't5b_age': 'N', 't5d': ['mode=0', 'locked=0', 'freq='], 't5d_rc': '0',
          't5e': 'an-older-power-on', 'sel': 'Permissive', 'enf': '0', 'p_boot': '', 'p_tg': '', 'p_ui': 'running',
          'p_sdrs': 'running', 'marker': '', 'wd': None, 'wd_check': 'done', 'wd_sha': '', 'bootmode': '0', 'tg_check': 'done'}
    assert set(other) <= set(kv)
    kv.update(other)
    return [f'{k}.{x}' if k == 't5d' else f'{k}={x}' for k, v in kv.items() if v is not None
            for x in (v if isinstance(v, list) else [v])]


def kept(t):
    """1-3: Analog FPV (Keep) is installed and does not run."""
    t.program('dji_glasses', 600, maps=['/system/lib64/libc.so'], start=1500)
    return {'ui': '600 tg=0 ours=0 start=1500'}


def kept_denied(t):
    return dict(kept(t), uptime='', sel='getenforce: Permission denied', enf='cat: /sys/fs/selinux/enforce: Permission denied')


def kept_enforcing(t):
    return dict(kept(t), sel='Enforcing', enf='1')


def kept_permissive(t):
    """The second start of a power-on: our own watchdog of the first one still waits, and our marker is of another power-on."""
    t.put(tc.WD_SCRIPT, WD)
    t.program('sh', 700, cmd=('sh', tc.WD_SCRIPT))
    t.put(tc.MARKER, 'an-older-power-on tgd=1\n')
    return dict(kept(t), wd='700', wd_sha=WD_SHA, marker='an-older-power-on tgd=1')


def left_by_try(t):
    """4: the folder without its program, which a Try leaves after the power-off."""
    out = dict(kept(t), t1='0', armed='0', t5b=None, t5b_age=None, t5d=None, t5d_rc='absent')
    return dict(out, **{k: '' for k in ('t4.attempts', 't4.last_boot', 't4.last_crash', 'slock_ino', 'svlock_ino', 't5e')},
                state_rc='N')


def permanent(t):
    """5: Analog FPV (Permanent) runs and is healthy: the question P1, then the pause."""
    session = 'mode=boot tgd=500 ui=600 started=123 healthy=1 dir=v1'
    t.program('tgd', 500, cmd=(tc.TGD, 'boot'))
    t.program('dji_glasses', 600, maps=[tc.TG_ROOT + '/v1/lib/ui.so'], start=1500)
    t.put(tc.TG_DATA + '/run/session', session + '\n')
    t.put(tc.TG_DATA + '/run/analog/status', 'pid=600 start=1500 tone=grey value=Off\n')
    lock = flock(t.ino(tc.TG_DATA + '/run/session.lock'))
    t.put('/proc/locks', lock)
    t.props.update({'init.svc.dji_glasses': 'stopped', 'init.svc.tinkerglass_boot': 'running'})
    return {'session': session, 'tgd': '500 boot', 'ui': '600 tg=1 ours=0 start=1500', 'p_ui': 'stopped', 'p_boot': 'running',
            'lock': lock.strip()}       # its `t5a.` line is checked beside the parser below


# the reviewer's five states of the goggles: (SELinux, what is on them, the decision, what --uninstall does)
STATES = {
    'keep, just switched on': ('denied', kept_denied, 'today_e', 'today_e'),
    'keep, enforcing and readable': ('Enforcing', kept_enforcing, 'today_e', 'today_e'),
    'keep, permissive: the second start': ('Permissive', kept_permissive, 'today_p', 'today_p'),
    'folder left by a Try, permissive': ('Permissive', left_by_try, 'today_p', 'today_p'),
    'permanent, running and healthy': ('Permissive', permanent, 'C', 'owner_tg'),
}


def same(line):
    """Two numbers that are not ours to say: the age of a file made a moment ago, and `ls`' own number for "not there"."""
    return re.sub(r'^t5b_age=-?\d+$', 't5b_age=N', re.sub(r'^state_rc=[1-9]\d*$', 'state_rc=N', line))


@pytest.mark.parametrize('name', STATES)
def test_every_field_comes_out_and_the_decision_is_right(name, tmp_path, monkeypatch):
    selinux, build, decision, removal = STATES[name]
    t = goggles(tmp_path, selinux, tgd=build is not left_by_try)
    want = answer(t, **build(t))
    out = t.shell(tc.TG_STATE)
    got = [same(ln) for ln in out.splitlines() if ln.strip() and not ln.startswith('t5a.')]
    assert got == want                                                       # every field, on a line of its own, in order
    st = tc.parse_tg_state(out)
    assert st['doubt'] == [] and st['complete'] and st['boot_id'] == BOOT and st['uptime'] == 900.0
    assert st['sel'] == ('permissive' if selinux == 'Permissive' else 'enforcing')
    assert st['bootmode'] == '0' and st['wd_check'] and st['locks_readable'] and [u['pid'] for u in st['uis']] == ['600']
    assert st['leftover'] is (build is left_by_try) and st['live'] is st['session_ok'] is (build is permanent)
    if build is permanent:
        assert 't5a.pid=600 start=1500 tone=grey value=Off' in out.splitlines() and st['t5a']['value'] == 'Off'
    tc.new_run()
    assert tc.decide(st, WD_SHA, ram=lambda: tc.tg_status_ram(t, st)) == decision
    # the product's own gate, for a start and for the removal
    monkeypatch.setattr(tc.LOCK, 'held', True)
    for kind, wanted in (('deploy', decision), ('uninstall', removal)):
        monkeypatch.setattr(dg, 'SESSION', dict(dg.SESSION, tg_paused=False, tg_refused=False))
        tc.new_run()
        if (kind, wanted) == ('deploy', 'C'):
            with pytest.raises(dg.TgRefused) as e:                           # no question can be asked here: B5, never B3
                dg.coexist_gate(t, log=lambda s: None, wd_sha=WD_SHA, kind=kind)
            assert e.value.code == 'B5'
        else:
            assert dg.coexist_gate(t, log=lambda s: None, wd_sha=WD_SHA, kind=kind) == wanted
    tc.new_run()


def test_goggles_without_analog_fpv_answer_every_field_too(tmp_path):
    t = Tree(tmp_path)
    t.props = {'init.svc.dji_glasses': 'running'}
    st = tc.parse_tg_state(t.shell(tc.TG_STATE))
    assert st['installed'] is False and st['complete'] and st['sel'] == 'enforcing' and tc.decide(st, WD_SHA) == 'today'
