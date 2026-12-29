"""Issue #103, promise 2: --restore-usb says which device instance it restored, how it found it, and clearly when it
found nothing to restore. Only the printed lines changed: the pnputil calls (which instances, in which order), the
elevated re-run and the exit codes are pinned here too, so a change of what it touches fails this file.

Everything runs on fakes: no PnP list, no pnputil, no elevation.
"""
import sys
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

HEAD = 'USB\\VID_2CA3&PID_0020\\987654321ABCDEF'
MI = {k: 'USB\\VID_2CA3&PID_0020&MI_%02X\\7&2104C440&3&%04X' % (k, k) for k in range(8)}
HOW = "found by the goggles' USB id VID_2CA3&PID_0020, its interface number and the WinUSB driver"


def node(mi, service):
    return dict(id=HEAD if mi is None else MI[mi], mi=mi, service=service, cls='', name='', bus_name='', problem=0)


def normal(**drivers):
    """Goggles 3 in their normal mode: parent + MI_00..MI_07, every interface on `default` unless named."""
    default = drivers.pop('default', 'libusb0_dji')
    return [node(None, 'usbccgp')] + [node(k, drivers.get('mi%d' % k, default)) for k in range(8)]


@pytest.fixture
def rig(monkeypatch):
    r = dict(lists=[], calls=[], rc={}, admin=True, elevated=[], elevated_rc=0)

    def list_goggles(*a, **k):
        return r['lists'].pop(0)

    def run(cmd, **kw):
        r['calls'].append(list(cmd))
        return types.SimpleNamespace(returncode=r['rc'].get(cmd[-1], 0), stdout=b'', stderr=b'')

    def run_elevated(args, *a, **k):
        r['elevated'].append(list(args))
        return r['elevated_rc']

    monkeypatch.setattr(winpnp, 'list_goggles', list_goggles)
    monkeypatch.setattr(winpnp, 'is_admin', lambda: r['admin'])
    monkeypatch.setattr(winpnp, 'run_elevated', run_elevated)
    monkeypatch.setattr(sl.subprocess, 'run', run)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    return r


def lines(capsys):
    return [x for x in capsys.readouterr().out.splitlines() if x.strip()]


def test_found_by_vid_and_interface_number_names_the_instance(rig, capsys):
    rig['lists'] = [normal(mi4='WINUSB'), normal()]
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Found to restore: %s (interface MI_04 on WinUSB; %s).' % (MI[4], HOW),
        'Removed from WinUSB: %s (interface MI_04).' % MI[4],
        'Restored: %s is no longer on WinUSB (driver now: libusb0_dji).' % MI[4],
    ]
    assert rig['calls'] == [[PNPUTIL, '/remove-device', MI[4]], [PNPUTIL, '/scan-devices']]


def test_found_by_exact_instance_path_is_matched_after_the_rescan(rig, capsys):
    """The after-rescan line is matched by the exact instance path (case aside), not by the interface number."""
    after = normal(default='libusb0_dji')
    after[5] = dict(after[5], id=MI[4].lower())     # same instance, other case: still the same path
    after[6] = dict(after[6], id=MI[5] + 'X')       # MI_05 under another path: not the instance that was removed
    rig['lists'] = [normal(mi4='WINUSB', mi5='WINUSB'), after]
    rig['rc'] = {MI[5]: 5}
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Found to restore: %s (interface MI_04 on WinUSB; %s).' % (MI[4], HOW),
        'Found to restore: %s (interface MI_05 on WinUSB; %s).' % (MI[5], HOW),
        'Removed from WinUSB: %s (interface MI_04).' % MI[4],
        'Could not remove %s (interface MI_05): pnputil exit code 5.' % MI[5],
        'Restored: %s is no longer on WinUSB (driver now: libusb0_dji).' % MI[4],
        'After the rescan %s is not listed. Reconnect the goggles and run this again to check.' % MI[5],
    ]
    assert rig['calls'] == [[PNPUTIL, '/remove-device', MI[4]], [PNPUTIL, '/remove-device', MI[5]],
                            [PNPUTIL, '/scan-devices']]


def test_still_on_winusb_after_the_rescan_is_said_and_exit_code_unchanged(rig, capsys):
    rig['lists'] = [normal(mi4='WINUSB'), normal(mi4='WINUSB')]
    assert sl.restore_usb() == 1
    out = lines(capsys)
    assert out[-1] == 'Still on WinUSB after the rescan: %s.' % MI[4]


def test_nothing_found_no_goggles(rig, capsys):
    rig['lists'] = [[]]
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Nothing to restore: no DJI goggles (USB id VID_2CA3&PID_0020) were found on USB.',
        'Switch the goggles off and on, connect them and run this again.',
    ]
    assert rig['calls'] == [] and rig['elevated'] == []


def test_nothing_found_goggles_on_another_driver_lists_the_interfaces(rig, capsys):
    rig['lists'] = [normal(mi4='libusb0_dji', mi0='RNDIS', mi2=None)]
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Nothing to restore: none of the interfaces MI_03 to MI_07 of the goggles %s is on WinUSB,' % HEAD,
        'so there is no driver change of this program to undo (interfaces: MI_00 = RNDIS, MI_01 = libusb0_dji, '
        'MI_02 = no driver, MI_03 = libusb0_dji, MI_04 = libusb0_dji, MI_05 = libusb0_dji, MI_06 = libusb0_dji, '
        'MI_07 = libusb0_dji).',
    ]
    assert rig['calls'] == [] and rig['elevated'] == []


def test_nothing_found_goggles_not_in_normal_mode(rig, capsys):
    rig['lists'] = [[node(None, 'usbccgp'), node(0, 'usbser'), node(2, 'WINUSB')]]
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Nothing to restore: the goggles %s are not in their normal mode (interfaces: MI_00 = usbser, '
        'MI_02 = WINUSB).' % HEAD,
        'Switch the goggles off and on, connect them and run this again.',
    ]
    assert rig['calls'] == [] and rig['elevated'] == []


@pytest.mark.parametrize('code, after, said, want, rc', [
    (0, normal(), 'Restored: %s is no longer on WinUSB (driver now: libusb0_dji).' % MI[4],
     'Done. DJI Assistant 2 can use the goggles again.', 0),
    (1, normal(mi4='WINUSB'), 'Still on WinUSB after the rescan: %s.' % MI[4],
     'Not changed: the step failed (exit code 1).', 1)])
def test_not_admin_names_the_instance_then_reruns_elevated_without_touching_it(rig, capsys, code, after, said, want,
                                                                                rc):
    """The elevated copy runs hidden; this window reads the drivers again (read only) and says what each has now."""
    rig['admin'] = False
    rig['elevated_rc'] = code
    rig['lists'] = [normal(mi4='WINUSB'), after]
    assert sl.restore_usb() == rc
    assert lines(capsys) == [
        'Found to restore: %s (interface MI_04 on WinUSB; %s).' % (MI[4], HOW),
        sl.ELEVATION_WAIT_LINE,
        said,
        want,
    ]
    assert rig['elevated'] == [['--restore-usb-elevated']] and rig['calls'] == [] and rig['lists'] == []


def test_not_admin_window_says_an_interface_still_on_winusb_even_when_the_elevated_step_exits_0(rig, capsys):
    """Review M1: MI_04 and MI_05 found, MI_05 stays on WinUSB; the elevated copy exits 0 (it counts only MI_04)."""
    rig['admin'] = False
    rig['lists'] = [normal(mi4='WINUSB', mi5='WINUSB'), normal(mi5='WINUSB')]
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Found to restore: %s (interface MI_04 on WinUSB; %s).' % (MI[4], HOW),
        'Found to restore: %s (interface MI_05 on WinUSB; %s).' % (MI[5], HOW),
        sl.ELEVATION_WAIT_LINE,
        'Restored: %s is no longer on WinUSB (driver now: libusb0_dji).' % MI[4],
        'Still on WinUSB after the rescan: %s.' % MI[5],
        'Done. DJI Assistant 2 can use the goggles again.',
    ]
    assert rig['elevated'] == [['--restore-usb-elevated']] and rig['calls'] == []


def test_not_admin_declined_reads_nothing_more(rig, capsys):
    """No elevated step ran: no second read, no after-lines."""
    rig['admin'] = False
    rig['elevated_rc'] = winpnp.ELEVATION_DECLINED
    unused = normal()
    rig['lists'] = [normal(mi4='WINUSB'), unused]
    assert sl.restore_usb() == 1
    assert lines(capsys) == [
        'Found to restore: %s (interface MI_04 on WinUSB; %s).' % (MI[4], HOW),
        sl.ELEVATION_WAIT_LINE,
        'The Windows confirmation was declined (No), so nothing was changed.',
    ]
    assert rig['lists'] == [unused] and rig['elevated'] == [['--restore-usb-elevated']] and rig['calls'] == []


def test_not_admin_failed_read_after_the_elevated_step_keeps_its_result(rig, capsys):
    """If the second read fails, the window still gets the elevated step's result and the exit code is unchanged."""
    rig['admin'] = False
    rig['lists'] = [normal(mi4='WINUSB')]      # the second list_goggles() raises (empty list)
    assert sl.restore_usb() == 0
    assert lines(capsys) == [
        'Found to restore: %s (interface MI_04 on WinUSB; %s).' % (MI[4], HOW),
        sl.ELEVATION_WAIT_LINE,
        'Done. DJI Assistant 2 can use the goggles again.',
    ]
    assert rig['elevated'] == [['--restore-usb-elevated']] and rig['calls'] == []
