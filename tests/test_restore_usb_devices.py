"""Goggles-safety adversary for issue #103 (review of lane usb103).

`--restore-usb` must unbind exactly the same device instances, in the same order, with the same elevated re-run,
sleeps, rescan and exit code as train-169 (before its log lines changed). `oracle()` is the train-169 rule written
out by hand; any change of the device set, the order or the steps fails here. A read-only `list_goggles()` is not a
device change, so extra reads are allowed, but every read must keep the same device choice (no bus name or port).

Fakes only: no PnP list, no pnputil, no elevation, no goggles.
"""
import os
import random
import re
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT))

import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

PNPUTIL = winpnp.system_tool('pnputil.exe')

SERVICES = ('WINUSB', 'WinUsb', 'winusb', 'WINUSB ', 'libusb0_dji', 'libusb0_device', 'usbccgp', 'RNDIS', None, '')
MIS = (None, 0, 1, 2, 3, 4, 5, 6, 7, 8)
KEEP = {'list_goggles', 'is_admin', 'run_elevated'}
# Anything in winpnp / the launcher that could bind, unbind or install a driver: restore_usb must call none of them.
WINPNP_TOUCHY = re.compile(r'bind|install|remove|disable|enable|restart|elevat|setup|driver', re.I)
SL_TOUCHY = re.compile(r'bind|winusb|install|deploy|pnputil', re.I)


def node(i, mi, service):
    tail = '' if mi is None else '&MI_%02X' % mi
    return dict(id='USB\\VID_2CA3&PID_0020%s\\7&2104C440&3&%04X' % (tail, i), mi=mi, service=service,
                cls='', name='', bus_name='', problem=0)


def goggles(*pairs):
    """Nodes in this list order: pairs of (interface number or None for the parent, service)."""
    return [node(i, mi, s) for i, (mi, s) in enumerate(pairs)]


def oracle(before, after, admin, elevated_rc):
    """train-169 restore_usb(): the device-side events it caused (reads left out) and its exit code."""
    nodes = [n for n in before if n['mi'] in (3, 4, 5, 6, 7) and (n['service'] or '').upper() == 'WINUSB']
    if not nodes:
        return [], 0
    if not admin:
        return [('elevated', ['--restore-usb-elevated'])], 0 if elevated_rc == 0 else 1
    ev = [('run', [PNPUTIL, '/remove-device', n['id']]) for n in nodes]
    ev += [('sleep', 1.5), ('run', [PNPUTIL, '/scan-devices']), ('sleep', 4)]
    left = [n for n in after if n['mi'] == 4 and (n['service'] or '').upper() == 'WINUSB']
    return ev, 1 if left else 0


@pytest.fixture
def rig(monkeypatch):
    r = dict(before=[], after=[], admin=True, elevated_rc=0, rc=0, events=[], list_args=[])

    def list_goggles(*a, **k):
        r['list_args'].append((a, k))
        r['events'].append(('list',))
        return [dict(n) for n in (r['before'] if len(r['list_args']) == 1 else r['after'])]

    def run(cmd, **kw):
        r['events'].append(('run', list(cmd)))
        return types.SimpleNamespace(returncode=r['rc'], stdout=b'', stderr=b'')

    def run_elevated(args, *a, **k):
        r['events'].append(('elevated', list(args)))
        return r['elevated_rc']

    def touch(name):
        def f(*a, **k):
            r['events'].append(('touch', name))
            raise AssertionError('restore_usb called %s' % name)
        return f

    monkeypatch.setattr(winpnp, 'list_goggles', list_goggles)
    monkeypatch.setattr(winpnp, 'is_admin', lambda: r['admin'])
    monkeypatch.setattr(winpnp, 'run_elevated', run_elevated)
    monkeypatch.setattr(sl.subprocess, 'run', run)
    monkeypatch.setattr(sl.subprocess, 'Popen', touch('subprocess.Popen'))
    monkeypatch.setattr(os, 'system', touch('os.system'))
    # patch only the module under test: time.sleep stays real for other threads of the process
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(
        sleep=lambda s: r['events'].append(('sleep', s)),
        monotonic=time.monotonic, time=time.time))
    for mod, rx in ((winpnp, WINPNP_TOUCHY), (sl, SL_TOUCHY)):
        for name, obj in list(vars(mod).items()):
            if (isinstance(obj, types.FunctionType) and rx.search(name) and name not in KEEP
                    and not name.startswith('restore')):
                monkeypatch.setattr(mod, name, touch('%s.%s' % (mod.__name__, name)))
    return r


def check(rig, before, after, admin, elevated_rc=0, rc=0):
    rig.update(before=before, after=after, admin=admin, elevated_rc=elevated_rc, rc=rc)
    got = sl.restore_usb()
    want_events, want_code = oracle(before, after, admin, elevated_rc)
    assert [e for e in rig['events'] if e[0] != 'list'] == want_events
    assert got == want_code
    assert rig['list_args'] and all(a == ((), {}) for a in rig['list_args'])   # same device choice every read
    assert rig['events'][0] == ('list',)                                       # it reads before it acts
    if admin and want_events:
        assert rig['events'][-1] == ('list',)                                  # the exit code reads after the rescan


NORMAL = [(None, 'usbccgp')] + [(k, 'libusb0_dji') for k in range(8)]


def normal(**drivers):
    return goggles(*[(mi, drivers.get('mi%d' % mi, s) if mi is not None else s) for mi, s in NORMAL])


NAMED = {
    'mi4 on WinUSB': (normal(mi4='WINUSB'), normal()),
    'MI_03 to MI_07 on WinUSB, all stay': (normal(mi3='WINUSB', mi4='WINUSB', mi5='WINUSB', mi6='WINUSB',
                                                  mi7='WINUSB'),) * 2,
    'service case, trailing space not matched': (normal(mi3='WinUsb', mi6='winusb', mi7='WINUSB '), normal()),
    'parent, MI_00..02 and MI_08 on WinUSB never touched': (
        goggles((None, 'WINUSB'), (0, 'WINUSB'), (1, 'WINUSB'), (2, 'WINUSB'), (5, 'WINUSB'), (8, 'WINUSB')), []),
    'list order kept, not sorted by interface': (
        goggles((7, 'WINUSB'), (3, 'WINUSB'), (5, 'WINUSB'), (None, 'usbccgp'), (4, 'WINUSB')), []),
    'nothing on WinUSB': (normal(), normal()),
    'no goggles': ([], []),
    'after the rescan nothing listed': (normal(mi4='WINUSB'), []),
    'after the rescan MI_04 on WinUSB under another path still counts': (
        normal(mi4='WINUSB'), [node(40, 4, 'WINUSB')]),
    'after the rescan MI_05 still on WinUSB does not count': (normal(mi5='WINUSB'), normal(mi5='WINUSB')),
}


@pytest.mark.parametrize('name', sorted(NAMED))
@pytest.mark.parametrize('admin, elevated_rc', [(True, 0), (False, 0), (False, 1), (False, winpnp.ELEVATION_DECLINED)])
@pytest.mark.parametrize('rc', [0, 5])
def test_same_devices_same_order_named(rig, name, admin, elevated_rc, rc):
    before, after = NAMED[name]
    check(rig, before, after, admin, elevated_rc, rc)


def _random_list(rnd):
    return [node(i, rnd.choice(MIS), rnd.choice(SERVICES)) for i in range(rnd.randint(0, 10))]


@pytest.mark.parametrize('seed', range(300))
def test_same_devices_same_order_random(rig, seed):
    rnd = random.Random(103_000 + seed)
    before, after = _random_list(rnd), _random_list(rnd)
    admin = rnd.random() < 0.6
    elevated_rc = rnd.choice((0, 1, 5, winpnp.ELEVATION_DECLINED, winpnp.ELEVATION_NO_ANSWER))
    check(rig, before, after, admin, elevated_rc, rnd.choice((0, 5, 3010)))
