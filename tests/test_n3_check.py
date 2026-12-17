"""Tests for the experimental N3 readiness checker (`--experimental-n3-check`).

The N3 is not supported and nobody on the team owns one, so this lane has to be proven on a fake goggles on a PC
that has no goggles at all. Two halves:
- the readiness half: what the checker says when the one-time preparation step is not active on the PC, and that it
  reads nothing and writes nothing in that case;
- the read half: that a goggles whose session is already open gets the same read-only whitelist, the same consent
  and the same masking as lane n3-a (test_n3_report.py), and that the report lands in the logs folder.
Nothing here needs a device, adb or a network.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'orchestrator'))

import device_profiles                                                             # noqa: F401,E402
import n3_check as nc                                                              # noqa: E402
import n3_report as nr                                                             # noqa: E402
import shramko_goggles_link as sl                                                  # noqa: E402
from fake_adb import FakeAdb                                                       # noqa: E402
from test_launcher_131 import rig                                                  # noqa: E402,F401 - rig is a fixture

# The USB view of an N3: the name the PC shows and the model code in its descriptor (DJI Goggles 3 shares 2CA3:0020).
N3_USB = [('GogglesN3-FAKE01', 'zv300')]
SERIAL = '9Z3QK7M2X81F0A'
ROW = (SERIAL, 'device', 'product:wm_n3 transport_id:4')

# The replies of a goggles that is in the state the read needs. No reply here mentions root, exploit or hack, so a
# broken mask cannot leak one of those words into the report without the test noticing.
G3_LIKE = {
    'getprop ro.product.device': 'fake_zv300\n',
    'getprop ro.build.version.release': '10\n',
    'getprop ro.build.version.sdk': '29\n',
    'getprop ro.product.cpu.abi': 'arm64-v8a\n',
    'uname -m': 'aarch64\n',
    'id': 'uid=0 gid=0 groups=0\n',
    'getenforce': 'Enforcing\n',
    'mount': 'overlay on /vendor type overlay (ro)\n',
    'df -k /vendor': 'Filesystem 1K-blocks Used Available Use% Mounted on\noverlay 32768 20480 12288 63% /vendor\n',
    'df -k /data/local/tmp':
        'Filesystem 1K-blocks Used Available Use% Mounted on\noverlay 65536 40960 24576 63% /data/local/tmp\n',
    'ls -l /vendor/app': 'total 0\n',
    'ls -l /data/local/tmp': 'total 0\n',
    'pgrep -f floor.py': '',
    'pgrep -f vysure': '',
    'ls -l /system/app/DJIVR_Arm64/lib/arm64': 'total 0\n',
}


class N3Adb(FakeAdb):
    """adb whose shell answers come from a dict; an unlisted command answers with nothing, as an empty shell would."""

    def __init__(self, rows, answers=None):
        super().__init__(handlers=[(r'^(.*)$', lambda m: (answers or {}).get(m.group(1), ''))])
        self.rows = list(rows)
        self.listed = 0
        self.serial = None
        self.transport = None

    def devices(self):
        self.listed += 1
        return list(self.rows)


def _run(usb=N3_USB, rows=(ROW,), answers=None, ask='y', tmp_path=None, rndis=True, host='192.168.60.1', made=None):
    """Run the mode against a fake goggles. `rndis` and `host` are the PC's view of the preparation step, as the
    launcher collects them: what the Windows USB list shows and the first address answering on the port."""
    said, asked = [], []
    adb = N3Adb(rows, answers if answers is not None else G3_LIKE)

    def make_adb():
        if made is not None:
            made.append('adb')
        return adb

    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {'01.00.1400': 1}}
    rc, path = nc.run(usb, make_adb, lambda prompt: (asked.append(prompt), ask)[1], said.append, '1.5.1',
                      rndis=rndis, host=host, ctx=ctx, folder=tmp_path, now=0, server_check=lambda a: None)
    return SimpleNamespace(rc=rc, path=path, said='\n'.join(said), asked=''.join(asked), adb=adb)


# -- the readiness half: the goggles are not in the state yet ---------------------------------------------------

def test_no_preparation_adapter_says_so_and_reads_nothing(tmp_path):
    # The PC sees the goggles on USB but no network adapter for them, so the one-time preparation step is not active.
    r = _run(rndis=False, host=None, rows=[], tmp_path=tmp_path)
    assert r.rc == 0                                   # a not-ready goggles is an answer, not an error
    assert 'preparation step is not active' in r.said
    assert 'network adapter' in r.said
    assert 'power cycle returns them to their normal state' in r.said
    assert 'getprop ro.product.device' in r.said       # the manual path is offered
    assert r.asked == ''                               # nothing was asked: nothing was read
    assert r.adb.listed == 1                           # only the local adb listing was touched
    assert r.adb.calls == []                           # no command ever reached the goggles
    assert r.path is None
    assert list(tmp_path.iterdir()) == []              # nothing was written


def test_adapter_without_a_session_says_so(tmp_path):
    r = _run(rndis=True, host=None, rows=[], tmp_path=tmp_path)
    assert r.rc == 0
    assert 'not answering on port 4444' in r.said
    assert 'nothing is changed in their boot files' in r.said
    assert r.asked == '' and r.adb.calls == [] and r.path is None


def test_session_open_without_adb_says_so(tmp_path):
    r = _run(rndis=True, host='192.168.60.1', rows=[], tmp_path=tmp_path)
    assert r.rc == 0
    assert 'answer on port 4444' in r.said
    assert 'read and nothing was sent' in ' '.join(r.said.split())
    assert r.asked == '' and r.adb.calls == [] and r.path is None


def test_a_pc_that_cannot_tell_says_so(tmp_path):
    # A PC where neither the USB view nor the port attempt says anything (off Windows, or an unreadable USB view).
    r = _run(rndis=None, host=None, rows=[], tmp_path=tmp_path)
    assert r.rc == 0
    assert 'cannot tell whether it is in the state it needs' in r.said
    assert 'by hand' in r.said
    assert r.asked == '' and r.adb.calls == [] and r.path is None


def test_the_readiness_answer_never_uses_a_loaded_word(tmp_path):
    # The maintainer's rule for what an owner reads: no alarming words in what the checker itself says.
    r = _run(rndis=False, host=None, rows=[], tmp_path=tmp_path)
    for word in ('root', 'exploit', 'hack', 'jailbreak', 'bypass', 'crack'):
        assert word not in r.said.lower()


def test_the_manual_path_lists_the_same_facts_the_read_collects():
    # The point of the manual path is that an owner can collect what the read collects; a check renamed there drifts.
    wanted = {'getprop ro.product.device', 'getenforce', 'mount', 'df -k /vendor', 'df -k /data/local/tmp'}
    assert all(cmd in nc.MANUAL for cmd in wanted)
    assert wanted <= {c.cmd for c in nr.CHECKS if c.cmd in wanted}


# -- the read half: a session that is already open gets the same read-only report --------------------------------

def test_ready_goggles_are_read_after_one_yes(tmp_path):
    r = _run(tmp_path=tmp_path)
    assert r.rc == 0
    assert 'diagnostic session is open' in r.said
    assert 'Type Y and press Enter to read' in r.asked
    assert r.path is not None and r.path.name.startswith('n3-check-')
    text = r.path.read_text(encoding='utf-8')
    assert 'N3 readiness report' in text                       # the one renderer, shared with lane n3-a
    assert 'nothing was written to the goggles' in text
    assert 'adb device: h:' in text                             # the serial is hashed, the same mask as lane n3-a
    assert SERIAL not in text
    assert 'fake_zv300' in text
    assert r.adb.serial == SERIAL and r.adb.transport == '4'


def test_the_port_is_only_reached_for_a_goggles_we_would_read():
    # The port attempt costs a few seconds per address. For a goggles the checker refuses it must not be made at all,
    # so the launcher must ask the refuse question before probing.
    src = (sl.HERE / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    body = src[src.index('def n3_check_mode():'):]
    body = body[:body.index('\n\n\n')]
    assert body.index('refuse_before_adb') < body.index('n3_check.probe()')


def test_a_decline_says_stopped_and_writes_nothing(tmp_path):
    r = _run(ask='n', tmp_path=tmp_path)
    assert r.rc == 0 and r.path is None and 'Stopped' in r.said
    assert r.adb.calls == [] and list(tmp_path.iterdir()) == []


def test_a_console_closed_mid_question_stops_cleanly(tmp_path):
    def closed(_prompt):
        raise EOFError

    said = []
    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {'01.00.1400': 1}}
    rc, path = nc.run(N3_USB, lambda: N3Adb((ROW,), G3_LIKE), closed, said.append, '1.5.1', rndis=True,
                      host='192.168.60.1', ctx=ctx, folder=tmp_path, now=0, server_check=lambda a: None)
    assert rc == 0 and path is None and 'Stopped' in '\n'.join(said)


def test_two_goggles_on_adb_are_refused(tmp_path):
    r = _run(rows=(ROW, ('8Y1B6D4F9H2L0N', 'device', 'transport_id:7')), tmp_path=tmp_path)
    assert r.rc == 1 and r.path is None and 'more than one' in r.said.lower()


def test_a_goggles3_on_adb_is_refused_and_not_read(tmp_path):
    # A Goggles 3 answers adb the way the real one does (test_n3_report.py uses the same descriptor).
    r = _run(rows=(('9K2M8P5Q1R7T0W', 'device',
                    'product:e3t_zv902 model:Android_NATIVE_on_E3T_zv902 device:e3t_zv902 transport_id:6'),),
             tmp_path=tmp_path)
    assert r.rc == 1 and r.path is None and 'not as a DJI Goggles N3' in r.said
    assert r.adb.calls == []


def test_a_device_that_never_answers_is_an_error_not_a_read(tmp_path):
    # It was listed, so the readiness answer was already "ready"; a dead device now is a failure, not a guide.
    r = _run(answers={})
    assert r.rc == 1 and 'no answer' in r.said.lower()


def test_another_programs_adb_server_is_left_alone(tmp_path):
    said = []

    def busy(_adb):
        return 'another program uses adb'

    rc, path = nc.run(N3_USB, lambda: N3Adb((ROW,), G3_LIKE), lambda p: 'y', said.append, '1.5.1', rndis=True,
                      host='192.168.60.1', folder=tmp_path, now=0, server_check=busy)
    assert rc == 1 and path is None and 'another program uses adb' in '\n'.join(said)


def test_the_read_reports_progress_like_the_other_lane(tmp_path):
    # An owner waiting on a slow goggles needs to see it working: the same progress line as lane n3-a. The read is
    # throttled by wall time, so a fake device answered in no time would never show it; this one runs on a clock
    # that advances a little per command, the same trick lane n3-a uses (test_n3_report_adversary_r22.py).
    class ClockN3Adb(N3Adb):
        def __init__(self, rows, answers, step):
            super().__init__(rows, answers)
            self.t, self.step = 0.0, step

        def clock(self):
            return self.t

        def shell(self, cmd, check=False, timeout=60):
            self.t += self.step
            return super().shell(cmd, timeout=timeout)

    said = []
    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {'01.00.1400': 1}}
    adb = ClockN3Adb((ROW,), G3_LIKE, step=9)
    rc, path = nc.run(N3_USB, lambda: adb, lambda p: 'y', said.append, '1.5.1', rndis=True,
                      host='192.168.60.1', ctx=ctx, folder=tmp_path, now=0, server_check=lambda a: None,
                      clock=adb.clock)
    assert rc == 0
    progress = [s for s in said if s.startswith('Reading:')]
    assert progress and len(progress) <= nr.DEADLINE_S // nr.PROGRESS_S
    assert 'Saved on this PC:' in '\n'.join(said)


def test_the_saved_report_is_masked_the_same_way(tmp_path, monkeypatch):
    monkeypatch.setattr(nc.nr, 'mask', lambda text, fctx=None, secrets=(): text.replace('a4:c1:38:0f:22:7e', '<wifi>'))
    answers = dict(G3_LIKE)
    answers['cat /proc/net/tcp'] = '   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 a4:c1:38:0f:22:7e\n'
    r = _run(answers=answers, tmp_path=tmp_path)
    assert r.rc == 0
    text = r.path.read_text(encoding='utf-8')
    assert 'a4:c1:38:0f:22:7e' not in text and '<wifi>' in text
    assert SERIAL in text                                      # ours: never masked away (r19 A1)


# -- what the PC can see of the preparation step ----------------------------------------------------------------

def test_the_network_adapter_is_read_from_the_usb_view_only(monkeypatch):
    class Mod:
        @staticmethod
        def dji_devices():
            return [{'layout': {2: 'rndis'}}, {'layout': {2: 'adb'}}]

    monkeypatch.setitem(sys.modules, 'winpnp', Mod)
    monkeypatch.setattr(nc.os, 'name', 'nt')
    assert nc.rndis_present() is True

    class ModNone:
        @staticmethod
        def dji_devices():
            return [{'layout': {2: 'acm'}}]

    monkeypatch.setitem(sys.modules, 'winpnp', ModNone)
    assert nc.rndis_present() is False


def test_an_unreadable_usb_view_is_unknown_never_a_crash(monkeypatch):
    class Boom:
        @staticmethod
        def dji_devices():
            raise OSError('PnP store locked')

    monkeypatch.setitem(sys.modules, 'winpnp', Boom)
    monkeypatch.setattr(nc.os, 'name', 'nt')
    assert nc.rndis_present() is None


def test_off_windows_the_adapter_answer_is_unknown(monkeypatch):
    monkeypatch.setattr(nc.os, 'name', 'posix')
    assert nc.rndis_present() is None


def test_the_port_attempt_connects_and_writes_nothing(monkeypatch):
    opened = []

    class Sock:
        def close(self):
            opened.append('closed')

    def fake_create(address, timeout=None):
        opened.append((address, timeout))
        if address[0] == '192.168.42.1':
            raise OSError('refused')
        return Sock()

    monkeypatch.setattr('socket.create_connection', fake_create)
    assert nc.open_host('192.168.60.1') is True
    assert nc.open_host('192.168.42.1') is False
    assert opened[0] == (('192.168.60.1', 4444), 1.5)          # a short attempt, nothing sent
    assert 'closed' in opened                                  # and the socket is shut at once


def test_the_first_answering_address_wins(monkeypatch):
    monkeypatch.setattr(nc, 'open_host', lambda host, port, timeout: host == '192.168.137.1')
    assert nc.find_host() == '192.168.137.1'
    monkeypatch.setattr(nc, 'open_host', lambda host, port, timeout: False)
    assert nc.find_host() is None


def test_the_owner_can_point_the_attempt_at_one_address(monkeypatch):
    seen = []
    monkeypatch.setattr(nc, 'rndis_present', lambda: True)
    monkeypatch.setattr(nc, 'open_host', lambda host, port, timeout: (seen.append(host), True)[1])
    assert nc.probe({'N3_HOST': ' 10.0.0.5 '}) == (True, '10.0.0.5')
    assert seen == ['10.0.0.5']                                # only the address the owner named


def test_probe_reads_both_answers_from_the_pc(monkeypatch):
    monkeypatch.setattr(nc, 'rndis_present', lambda: False)
    monkeypatch.setattr(nc, 'find_host', lambda: None)
    assert nc.probe({}) == (False, None)


# -- the gate and the way out ----------------------------------------------------------------------------------

def test_the_flag_is_a_mode_never_a_plain_run():
    assert sl.check_argv(['--experimental-n3-check']) is None
    assert '--experimental-n3-check' in sl.usage()
    line = next(ln for ln in sl.usage().splitlines() if '--experimental-n3-check' in ln)
    assert 'not supported' in line


def test_the_read_whitelist_is_not_forked():
    # One whitelist and one report format for both lanes: a check added to lane n3-a is read here too, and the
    # checker keeps the shared read-only title rather than forking its own wording.
    assert nc.nr.CHECKS is nr.CHECKS
    assert 'N3 readiness report' in nc.nr.TITLE and 'read-only' in nc.nr.TITLE


def test_the_mode_never_sends_a_duml_packet():
    src = (Path(__file__).resolve().parent.parent / 'orchestrator' / 'n3_check.py').read_text(encoding='utf-8')
    for forbidden in ('duml.', 'send_', 'reboot', 'remount', 'push', 'shell rm', 'mkdir'):
        assert forbidden not in src


def test_launcher_refuses_a_goggles3_with_the_flag_before_adb(rig, monkeypatch):  # noqa: F811
    monkeypatch.setattr(nr, 'usb_devices', lambda: [('Goggles3-753XN9N702FSPF', 'zv902')])
    from test_launcher_131 import FakeGuard
    rig.answers.append(FakeGuard())
    assert rig.main('--experimental-n3-check') == 1
    # adb is never even looked for, and the port is not tried: no waiting on a goggles this is not for
    assert not [c for c in rig.calls if c in ('Adb', 'find_adb', 'reach_service_mode')
                or (c.startswith('winpnp.') and c != 'winpnp.dji_assistant_processes')]   # a process list, no USB
    assert any('only for a DJI Goggles N3' in o for o in rig.out)


def test_a_plain_run_never_enters_the_checker():
    assert sl.check_argv(['--experimental-n3-report']) is None
    assert sl.check_argv([]) is None
