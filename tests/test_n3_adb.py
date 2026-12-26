"""N3 activation lane: DUML packet bytes and the command-channel helpers."""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # the repo root, for shramko_goggles_link

import device_profiles                                                       # noqa: E402
import duml                                                                   # noqa: E402
import n3_adb                                                                 # noqa: E402
# The conftest _no_host_ip_powershell fixture stubs n3_adb.ensure_host_ip for every test (it must not
# touch the real network stack); the issue #441 tests at the bottom of this file exercise the real one,
# so it is captured here, at import time, before any fixture stubs it.
_REAL_ENSURE_HOST_IP = n3_adb.ensure_host_ip
import shramko_goggles_link as sl                                             # noqa: E402


# Default N3_SHELL_CMD: the listener binds to the USB-link address (nc -l -p 4444 -s 192.168.60.2).
SHELL_HEX = ('55db04c10a5d0090401931010200c9666f6f3b287768696c6520747275653b'
             '20646f20666f72206220696e202f73797374656d2f7862696e2f6275737962'
             '6f78202f73797374656d2f62696e2f62757379626f78202f73797374656d2f'
             '62696e2f746f79626f783b20646f205b202d78202462205d20262620246220'
             '6e63202d6c202d702034343434202d73203139322e3136382e36302e32202d'
             '65202f73797374656d2f62696e2f736820323e2f6465762f6e756c6c202626'
             '20627265616b3b20646f6e653b20736c65657020313b20646f6e6520262900'
             '1bb2')
STOP_HEX = ('552604d10a5d009040193101020014666f6f3b706b696c6c202d6620'
            '276e63202d6c27000c82')


class FakeLink:
    """DUML link: records writes, answers each write with one ack frame."""

    def __init__(self, ack=None):
        self.written = []
        self.ack = ack
        self._pending = []

    def read(self, size, timeout_ms=None):
        return self._pending.pop(0) if self._pending else b''

    def write(self, pkt, timeout_ms=None):
        self.written.append(bytes(pkt))
        if self.ack is not None:
            self._pending.append(self.ack)

    def close(self):
        pass


class FakeConn:
    """Socket over the command listener: canned output, then silence."""

    def __init__(self, output):
        self.sent = []
        self.queue = [output.encode('utf-8')] if output else []
        self.closed = False

    def sendall(self, data):
        self.sent.append(data.decode('utf-8', 'replace'))

    def recv(self, size):
        return self.queue.pop(0) if self.queue else b''

    def settimeout(self, seconds):
        pass

    def shutdown(self, how):
        pass

    def close(self):
        self.closed = True


def _log(text):
    pass


def _noop(seconds):
    pass


def test_shell_packet_bytes():
    assert bytes(duml.n3_cmd_pkt(duml.N3_SHELL_CMD)).hex() == SHELL_HEX


def test_stop_packet_bytes():
    assert bytes(duml.n3_cmd_pkt(duml.N3_STOP_CMD)).hex() == STOP_HEX


def test_no_unbound_listener_command_exists_at_all():
    # B-118 negative control: the unbound ("-s"-less) listener command is gone from duml, and the
    # fall-back that would have sent it is gone from n3_adb, so no code path can emit it.
    assert not hasattr(duml, 'N3_SHELL_CMD_ANY')
    assert not hasattr(n3_adb, 'fall_back_to_unbound')


def test_the_listener_always_binds_to_the_usb_link():
    # The only listener command binds nc to the USB-link address; there is no unbound variant.
    assert '-s %s' % duml.N3_SHELL_HOST in duml.N3_SHELL_CMD


def test_stop_pattern_matches_the_listener_command():
    # --stop pkills on 'nc -l', which the listener command keeps verbatim, so one stop closes the
    # listener (and its respawn wrapper).
    assert "pkill -f 'nc -l'" in duml.N3_STOP_CMD
    assert 'nc -l' in duml.N3_SHELL_CMD


def test_a_failing_nc_does_not_spin_the_loop():
    # A short sleep in the loop keeps an nc that exits at once from pinning the goggles CPU.
    assert 'sleep 1' in duml.N3_SHELL_CMD


def test_the_listener_command_fits_the_one_byte_length():
    for cmd in (duml.N3_SHELL_CMD, duml.N3_STOP_CMD):
        assert len(cmd.encode()) <= 0xFF


def test_reassemble_recovers_the_command_payload():
    pkt = bytes(duml.n3_cmd_pkt(duml.N3_SHELL_CMD))
    assert duml.reassemble(pkt) == pkt[4:-2]


def test_waking_spawned_listener():
    ack = bytes(duml.n3_cmd_pkt(duml.N3_SHELL_CMD))
    link = FakeLink(ack=ack)
    assert n3_adb.spawn_shell(link, log=_log, wait_ms=50, sleeper=_noop) is True
    assert len(link.written) == 2
    assert link.written[0] == bytes(duml.n3_cmd_pkt(duml.N3_STOP_CMD))
    assert link.written[1] == bytes(duml.n3_cmd_pkt(duml.N3_SHELL_CMD))


def test_waking_reports_silent_listener():
    link = FakeLink()
    assert n3_adb.spawn_shell(link, log=_log, wait_ms=50, sleeper=_noop) is False
    assert len(link.written) == 2


def test_spawn_sends_the_bound_command_first():
    # The default command spawn_shell sends after the stop is the bound one (it binds to the USB link).
    ack = bytes(duml.n3_cmd_pkt(duml.N3_SHELL_CMD))
    link = FakeLink(ack=ack)
    n3_adb.spawn_shell(link, log=_log, wait_ms=50, sleeper=_noop)
    assert link.written[1] == bytes(duml.n3_cmd_pkt(duml.N3_SHELL_CMD))
    assert '-s %s' % duml.N3_SHELL_HOST in duml.N3_SHELL_CMD


def _activate_with(monkeypatch, answers):
    """Run the real activate with spawn_shell/host checked out of the way and wait_for_shell scripted
    by `answers`. Returns (exit code, FakeLink writes, logged lines)."""
    monkeypatch.setattr(n3_adb, 'spawn_shell', lambda *a, **k: True)
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', lambda log=None: 'OK')
    it = iter(answers)
    monkeypatch.setattr(n3_adb, 'wait_for_shell', lambda **k: next(it))
    said, link = [], FakeLink()
    code = n3_adb.activate(link, log=said.append, one_shot=lambda c: 'uid=0(root)', sleeper=_noop)
    return code, link.written, said


def test_the_bound_listener_answers_opens_the_channel(monkeypatch):
    # The bound command answered: the channel comes up (code 0) and nothing about other networks is said.
    code, written, said = _activate_with(monkeypatch, [True])
    assert code == 0
    assert not any('every network' in m for m in said)


def test_no_answer_stops_cleanly_and_never_opens_an_unbound_listener(monkeypatch):
    # B-118: the bound listener never answered. The start is cancelled with a non-zero code; the one DUML
    # stop (close_spawned_listener, activate's finally) closes the listener this start opened over the
    # still-open log-export port; an honest line is logged; and NO unbound listener is ever started.
    code, written, said = _activate_with(monkeypatch, [False])
    assert code == 1
    # the listener this start opened is closed again with one stop over the log-export port
    assert bytes(duml.n3_cmd_pkt(duml.N3_STOP_CMD)) in written
    # never a word that the port is now open on every network, and the honest cancel line is said
    assert not any('every network' in m for m in said)
    assert any('did not answer' in m and 'cancelled' in m for m in said)
    # NEGATIVE CONTROL: no frame that actually starts a listener (an "nc -l -p ...") was written without
    # the "-s" USB-link bind. The stop frame carries "pkill -f 'nc -l'", which is not a listener start.
    for pkt in written:
        raw = bytes(pkt)
        if b'nc -l -p' in raw:
            assert b'-s ' in raw, 'an unbound nc -l listener (no -s bind) was written on the no-answer path'


def test_one_shot_returns_output_before_marker():
    conn = FakeConn('uid=0(root) shell')
    opened = []

    def connector(addr, timeout=None):
        opened.append(addr)
        return conn

    out = n3_adb.one_shot('id', connector=connector, timeout=0.2)
    assert out == 'uid=0(root) shell'
    assert opened == [(n3_adb.SHELL_HOST, n3_adb.SHELL_PORT)]
    assert conn.sent and conn.sent[0].startswith('id\necho ')
    assert conn.closed is True


def test_one_shot_reports_refused_listener():
    def connector(addr, timeout=None):
        raise OSError(10061, 'refused')

    try:
        n3_adb.one_shot('id', connector=connector, timeout=0.2)
    except OSError:
        pass
    else:
        raise AssertionError('a refused listener must raise OSError')


def test_push_script_writes_and_checks_size():
    cmds = []

    def shot(cmd):
        cmds.append(cmd)
        return '4' if 'wc -c <' in cmd else ''

    dst = n3_adb.push_script('demo.sh', 'abcd', log=_log, one_shot=shot)
    assert dst == '%s/demo.sh' % n3_adb.TMP
    joined = '\n'.join(cmds)
    # /data/local/tmp may not exist on stock N3 firmware, so it is created first
    assert 'mkdir -p %s' % n3_adb.TMP in cmds[0]
    assert 'base64 -d %s/demo.sh.b64 > %s/demo.sh' % (n3_adb.TMP, n3_adb.TMP) in joined
    assert "printf '%%s' '%s' >> %s/demo.sh.b64" % (
        base64.b64encode(b'abcd').decode('ascii'), n3_adb.TMP) in joined


def test_push_script_reports_size_mismatch():
    assert n3_adb.push_script('demo.sh', 'abcd', log=_log,
                              one_shot=lambda cmd: '3') is None


def test_wait_for_shell_retries_until_answer(monkeypatch):
    monkeypatch.setattr(n3_adb.time, 'sleep', _noop)
    state = {'n': 0}

    def connector(addr, timeout=None):
        state['n'] += 1
        if state['n'] < 3:
            raise OSError(10061, 'not listening yet')
        return FakeConn('')

    assert n3_adb.wait_for_shell(connector=connector, log=_log, timeout=3.0) is True
    assert state['n'] == 3


def test_run_detached_starts_script():
    cmds = []

    def shot(cmd):
        cmds.append(cmd)
        return 'started'

    path = '%s/stop_root.sh' % n3_adb.TMP
    assert n3_adb.run_detached(path, log=_log, one_shot=shot) is True
    assert cmds[0].startswith('setsid sh %s' % path)


def test_the_module_never_changes_the_usb_composition():
    # bug B-063, decision 3: the `setprop sys.usb.config none` -> rebuild of the gadget under the one
    # DJI VID/PID was the Windows RNDIS surprise-removal bluescreen. It is gone from the whole module.
    with open(n3_adb.__file__, encoding='utf-8') as f:
        src = f.read()
    # the surprise-removal teardown `setprop sys.usb.config none` (and the rebuild after it) is gone;
    # only the doc comments still name the property, never as an executed command.
    assert 'sys.usb.config none' not in src
    assert not hasattr(n3_adb, 'USB_ADB_SH')
    assert not hasattr(n3_adb, 'STOCK_USB_SH')
    assert not hasattr(n3_adb, 'verify_adb')
    assert not hasattr(n3_adb, 'revert')
    # the one stock composition is kept for documentation, never written to the gadget
    assert n3_adb.USB_NO_ADB == 'rndis,mass_storage,bulk,acm'


def test_scripts_are_plain_readable_shell():
    # larynai's test-2 report: netstat -tlnp shows no PID for the listener (dji_services
    # namespace), so the stop scripts kill it by command line like the DUML stop command does.
    assert "pkill -9 -f 'nc -l'" in n3_adb.STOP_ROOT_SH and 'netstat' not in n3_adb.STOP_ROOT_SH
    assert '%s/stop_root.sh' % n3_adb.TMP in n3_adb.STOP_ROOT_SH
    # rows 1/2/5: STOP_ROOT_SH (the close-listener script) removes itself and every file its push
    # created (.b64, .out), so nothing of ours is left behind.
    assert '%s/stop_root.sh.b64' % n3_adb.TMP in n3_adb.STOP_ROOT_SH
    assert '%s/stop_root.sh.out' % n3_adb.TMP in n3_adb.STOP_ROOT_SH
    # --stop stage 1 (STOP_REVERT_SH) reverts the screen but does NOT kill the listener: the PC must
    # still read the verdict (SCREEN_OK / SCREEN_FAIL) over the channel; stage 2 closes it. It does NOT
    # touch sys.usb.config (B-063).
    assert n3_adb.STOP_REVERT_SH.startswith('#!/system/bin/sh')
    assert "pkill -9 -f 'nc -l'" not in n3_adb.STOP_REVERT_SH
    assert 'netstat' not in n3_adb.STOP_REVERT_SH
    assert 'setprop sys.usb.config' not in n3_adb.STOP_REVERT_SH  # decision 3: no composition rebuild
    assert 'echo SCREEN_OK' in n3_adb.STOP_REVERT_SH and 'echo SCREEN_FAIL' in n3_adb.STOP_REVERT_SH
    # review of #235: --stop must also restore the DJI screen the video path took over. The video path
    # is now our OpenN3Display-style receiver (n3_video0_rx), restored its way (setprop dji.glasses_service 1).
    # Lead decision 4 (review 39): the receiver is killed BY ITS FULL PATH, never a bare name and never a PID,
    # and only our own folder is removed, so a separately installed OpenN3Display is never touched.
    assert 'pkill -9 -f $D/shramko-n3/n3_video0_rx' in n3_adb.STOP_REVERT_SH
    assert 'pkill -9 -x n3_video0_rx' not in n3_adb.STOP_REVERT_SH
    assert 'odji' not in n3_adb.STOP_REVERT_SH
    assert 'setprop dji.glasses_service 1' in n3_adb.STOP_REVERT_SH
    assert 'rm -rf $D/shramko-n3' in n3_adb.STOP_REVERT_SH


def test_stop_listener_runs_its_script():
    cmds = []

    def shot(cmd):
        cmds.append(cmd)
        return 'started'

    assert n3_adb.stop_listener(log=_log, one_shot=shot) == 0
    path = '%s/stop_root.sh' % n3_adb.TMP
    assert any(path in c for c in cmds)
    assert any(c.startswith('setsid sh %s' % path) for c in cmds)


def _stop_shot(size, verdict='SCREEN_OK', leftover='', cmds=None):
    """A scripted one_shot for stop_and_revert: the real size for push_script's wc -c, the screen
    verdict for the `cat` read, `leftover` for the `ls` that confirms cleanup, 'started' for the
    detached run, and 'uid=0(root)' for id."""
    def shot(cmd):
        if cmds is not None:
            cmds.append(cmd)
        if 'wc -c <' in cmd:
            return size
        if 'cat ' in cmd:
            return verdict
        if 'ls ' in cmd:
            return leftover
        if cmd == 'id':
            return 'uid=0(root)'
        if 'setsid sh ' in cmd:
            return 'started'
        return ''
    return shot


def test_stop_and_revert_confirms_screen_cleanup_and_close():
    # The full happy path: id answers, the revert runs, the screen comes back (SCREEN_OK), the helper
    # files are gone, and after the close the port stops answering -> 0.
    cmds = []
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))

    def connector(addr, timeout=None):
        raise OSError(10061, 'refused')          # after the close the port no longer answers

    assert n3_adb.stop_and_revert(log=_log, one_shot=_stop_shot(size, cmds=cmds),
                                  connector=connector) == 0
    joined = '\n'.join(cmds)
    assert cmds[0] == 'id'                       # it checked the command channel first
    assert 'setsid sh %s/stop_revert.sh' % n3_adb.TMP in joined
    assert any('cat %s/stop_revert.sh.out' % n3_adb.TMP in c for c in cmds)
    assert any('rm -f' in c and 'stop_revert.sh' in c for c in cmds)
    assert any(c.startswith('ls ') for c in cmds)
    assert any('pkill -9 -f "nc -l"' in c for c in cmds)   # the detached close command


def test_stop_and_revert_reports_an_unreachable_listener():
    said = []

    def shot(cmd):
        raise OSError(10061, 'refused')

    assert n3_adb.stop_and_revert(log=said.append, one_shot=shot) == 1
    assert any('did not answer' in m and 'off and on' in m for m in said)


def test_stop_and_revert_reports_a_failed_screen(monkeypatch):
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))
    monkeypatch.setattr(n3_adb.time, 'sleep', _noop)
    assert n3_adb.stop_and_revert(log=_log, one_shot=_stop_shot(size, verdict='SCREEN_FAIL')) == 1


def test_stop_and_revert_returns_1_when_no_screen_verdict(monkeypatch):
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))
    monkeypatch.setattr(n3_adb.time, 'sleep', _noop)
    assert n3_adb.stop_and_revert(log=_log, one_shot=_stop_shot(size, verdict='')) == 1


def test_stop_and_revert_returns_1_when_push_script_fails():
    def shot(cmd):
        return 'wrong-size' if 'wc -c <' in cmd else ('uid=0(root)' if cmd == 'id' else '')

    assert n3_adb.stop_and_revert(log=_log, one_shot=shot) == 1


def test_stop_and_revert_returns_1_when_revert_does_not_start():
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))

    def shot(cmd):
        if 'wc -c <' in cmd:
            return size
        if cmd == 'id':
            return 'uid=0(root)'
        return ''                                # run_detached never sees 'started'

    assert n3_adb.stop_and_revert(log=_log, one_shot=shot) == 1


def test_stop_and_revert_returns_1_when_cleanup_is_not_confirmed(monkeypatch):
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))
    monkeypatch.setattr(n3_adb.time, 'sleep', _noop)
    assert n3_adb.stop_and_revert(log=_log, one_shot=_stop_shot(size, leftover='stop_revert.sh')) == 1


def test_stop_and_revert_returns_1_when_the_port_stays_open(monkeypatch):
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))
    monkeypatch.setattr(n3_adb.time, 'sleep', _noop)

    def connector(addr, timeout=None):
        return FakeConn('')                      # still answers: the channel never closed

    assert n3_adb.stop_and_revert(log=_log, one_shot=_stop_shot(size), connector=connector) == 1


def test_stop_and_revert_returns_1_on_an_always_started_shot(monkeypatch):
    # The old "convenient" shot that answers 'started' to everything must no longer give 0: it never
    # produces a SCREEN_OK verdict.
    size = str(len(n3_adb.STOP_REVERT_SH.encode('utf-8')))
    monkeypatch.setattr(n3_adb.time, 'sleep', _noop)

    def shot(cmd):
        return size if 'wc -c <' in cmd else 'started'

    assert n3_adb.stop_and_revert(log=_log, one_shot=shot) == 1


def test_clean_helpers_removes_every_helper_file():
    # rows 1/2/5: the cleanup command names every helper file STOP_HELPER_FILES lists, and confirms
    # with `ls` that none is left.
    cmds = []

    def shot(cmd):
        cmds.append(cmd)
        return ''

    assert n3_adb._clean_helpers(shot) is True
    assert len(cmds) == 2
    for name in n3_adb.STOP_HELPER_FILES:
        assert ('%s/%s' % (n3_adb.TMP, name)) in cmds[0]
        assert ('%s/%s' % (n3_adb.TMP, name)) in cmds[1]


def test_clean_helpers_reports_a_leftover():
    def shot(cmd):
        return 'stop_revert.sh' if cmd.startswith('ls ') else ''

    assert n3_adb._clean_helpers(shot) is False


def test_activation_clears_stale_helper_files(monkeypatch):
    # rows 1/2/5: once the channel is up, a successful activation clears helper files a previous,
    # cut-short run left behind (best effort: it must not fail the activation).
    monkeypatch.setattr(n3_adb, 'spawn_shell', lambda *a, **k: True)
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', lambda log=None: 'OK')
    monkeypatch.setattr(n3_adb, 'wait_for_shell', lambda **k: True)
    cmds = []

    def shot(cmd):
        cmds.append(cmd)
        return 'uid=0(root)'

    assert n3_adb.activate(FakeLink(), log=_log, one_shot=shot, sleeper=_noop) == 0
    assert any('rm -f' in c and 'stop_root.sh' in c for c in cmds)
    assert any(c.startswith('ls ') for c in cmds)


def test_stop_device_script_stops_the_openn3display_receiver():
    # The N3 picture path is now our OpenN3Display-style receiver: --stop must stop it (n3_video0_rx) and
    # bring the DJI screen back OpenN3Display's way (setprop dji.glasses_service 1), not the old eyepiece_bridge.
    # Lead decision 4 (review 39): killed by full path, our own folder removed, OpenN3Display's `odji` untouched.
    script = n3_adb.STOP_REVERT_SH
    assert 'pkill -9 -f $D/shramko-n3/n3_video0_rx' in script
    assert 'pkill -9 -x n3_video0_rx' not in script   # never by bare process name
    assert 'setprop dji.glasses_service 1' in script
    assert 'rm -rf $D/shramko-n3' in script           # only our own folder is removed, nothing left behind
    assert 'odji' not in script                        # a separately installed OpenN3Display is never touched
    assert 'eyepiece_bridge' not in script             # the old adb-reverse bridge is gone from the N3 path
    assert 'start dji_glasses' not in script


def test_n3_stream_mode_follows_the_openn3display_path():
    # 187-n3-whole: the N3 picture command drives the whole OpenN3Display v0.6.3 chain
    # (orchestrator/n3_screen.py over orchestrator/n3_transport.py), never the old adb-reverse
    # eyepiece_bridge and never the old n3_video0.run picture path from the button.
    import inspect
    src = inspect.getsource(sl.n3_stream_mode)
    assert 'n3_transport' in src and 'n3_screen' in src
    assert 'n3_video0.run' not in src           # the old picture path is not reached from the button
    assert 'eyepiece_bridge' not in src
    assert 'adb reverse' not in src
    assert 'in_adb_composition' not in src      # the picture no longer needs the adb composition


def test_zv300_profile_stays_refused_until_measured_on_hardware():
    t = tuple(device_profiles.PROFILES['zv300'])
    assert t[0] == 'zv300'
    assert 'DJI Goggles N3' in t
    assert 'refused' in t
    assert t[3] is False and t[4] is False


def test_stop_flag_is_accepted_with_the_n3_lanes():
    # koderkolyok's v1.6.6-n3-test-2 report: --stop was missing from FLAGS, so check_argv refused
    # the whole command line ("unknown option '--stop'") before n3_adb_mode / n3_stream_mode saw it.
    assert sl.check_argv(['--experimental-n3-adb', '--stop']) is None
    assert sl.check_argv(['--experimental-n3-stream', '--stop']) is None
    assert sl.check_argv(['--experimental-n3-adb']) is None


def test_n3_adb_source_is_ascii_for_any_console():
    # koderkolyok's v1.6.6-n3-test-4 report: a Unicode arrow in an ActivationError crashed the
    # console print with a 'charmap' encode error on a cp852 codepage. n3_adb prints straight to
    # the console, so its whole source stays ASCII: nothing it can print crashes a non-UTF-8 window.
    with open(n3_adb.__file__, encoding='utf-8') as f:
        assert f.read().isascii()


# ---- review of #235: the activation goes to a DJI Goggles N3 and to nothing else ------------------------------------
class _Opened(Exception):
    pass


def _run_with(monkeypatch, usb, firmware='01.00.0900'):
    """n3_adb.run over this USB list: (exit code, what it said, whether the port was opened).
    firmware defaults to an allowed one so these device-selection tests reach open_link."""
    opened, said = [], []
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or FakeLink())
    monkeypatch.setattr(n3_adb, 'activate', lambda link, log=None: 0)
    return n3_adb.run(log=said.append, usb=usb, firmware=firmware), '\n'.join(said), bool(opened)


# ---- the firmware gate (bug B-063): nothing on USB until the firmware is a confirmed-safe one ------
def test_blocked_firmware_refused_before_any_usb(monkeypatch):
    # 01.00.1100 is the firmware that blue-screened Windows for the user (B-063); the gate must refuse
    # it before open_link is ever called. On train-181 run() took no firmware and opened the port.
    opened = []
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or FakeLink())
    said = []
    assert n3_adb.run(log=said.append, usb=[('Goggles_N3 -XXXX', 'zv300')], firmware='01.00.1100') == 1
    assert not opened
    joined = '\n'.join(said)
    assert 'B-063' in joined and '01.00.1100' in joined


def test_no_firmware_number_is_refused_before_any_usb(monkeypatch):
    opened = []
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or FakeLink())
    said = []
    assert n3_adb.run(log=said.append, usb=[('Goggles_N3 -XXXX', 'zv300')], firmware=None) == 1
    assert not opened
    assert '--n3-firmware' in '\n'.join(said)


def test_allowed_firmware_reaches_the_port(monkeypatch):
    code, _said, opened = _run_with(monkeypatch, [('Goggles_N3 -XXXX', 'zv300')], firmware='01.00.0400')
    assert code == 0 and opened


def test_sweep_is_gated_too(monkeypatch):
    opened = []
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or FakeLink())
    assert n3_adb.run_sweep(log=_log, usb=[('Goggles_N3 -XXXX', 'zv300')], firmware='01.00.1300') == 1
    assert not opened


# ---- decision 2: stop on an absent / disabled / Code-28 (INACTIVE) RNDIS adapter --------------------
def test_activate_stops_on_an_inactive_code28_adapter(monkeypatch):
    # The B-063 tester had Device Manager Code 28 on the RNDIS adapter (ensure_host_ip -> 'INACTIVE').
    # train-181 stopped only on NOTFOUND/ERROR and kept probing (wait_for_shell) a Code-28 adapter.
    reached = {'wait': False}
    monkeypatch.setattr(n3_adb, 'spawn_shell', lambda *a, **k: True)
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', lambda log=None: 'INACTIVE')
    monkeypatch.setattr(n3_adb, 'wait_for_shell',
                        lambda **k: reached.__setitem__('wait', True) or True)
    assert n3_adb.activate(FakeLink(), log=_log, one_shot=lambda c: 'uid=0', sleeper=_noop) == 1
    assert reached['wait'] is False          # it never probed the Code-28 adapter


def test_the_port_is_opened_for_one_n3(monkeypatch):
    code, _said, opened = _run_with(monkeypatch, [('Goggles_N3 -XXXX', 'zv300')])
    assert code == 0 and opened


def test_no_packet_for_goggles_3_integra_or_an_unknown_device(monkeypatch):
    for usb in ([('Goggles3', 'zv902')], [('Goggles Integra', 'zv901')], [('something', None)], []):
        code, said, opened = _run_with(monkeypatch, usb)
        assert code == 1 and not opened, usb
        assert 'Nothing was sent' in said


def test_no_packet_when_another_dji_device_is_connected_too(monkeypatch):
    code, said, opened = _run_with(monkeypatch, [('Goggles_N3 -XXXX', 'zv300'), ('Goggles3', 'zv902')])
    assert code == 1 and not opened and 'disconnect' in said


def test_an_unreadable_usb_list_is_a_refusal(monkeypatch):
    import winpnp

    def broken(*a, **k):
        raise OSError('no SetupAPI')
    monkeypatch.setattr(winpnp, 'dji_devices', broken)
    assert 'could not be read' in n3_adb.refuse_usb()


def test_stop_is_not_held_back_by_the_usb_list(monkeypatch):
    monkeypatch.setattr(n3_adb, 'stop_and_revert', lambda log=None: 7)
    assert n3_adb.run(log=_log, stop=True, usb=[]) == 7     # undoing must work whatever the list says


# ---- the fw 11/13 d6 wall probe: the payload sweep -------------------------------------------------------------
def _reply_frame(body_code, seq=0xa001):
    """A blackbox reply frame whose payload starts with body_code, the way the device answers."""
    return duml.make_pkt(duml.N3_DST, duml.N3_CMD_SET, duml.N3_CMD_ID,
                         bytes([body_code]), duml.N3_ACK, seq, sender=duml.N3_SENDER)


def test_sweep_payloads_reports_the_d6_wall():
    # A link that answers every probe with d6: the whole sweep is the wall, nothing gets through.
    link = FakeLink(ack=_reply_frame(0xd6))
    rejected, accepted = n3_adb.sweep_payloads(link, log=_log, sleeper=_noop,
                                               wait_s=0.01, gap_s=0)
    assert rejected == [label for label, _ in n3_adb.SWEEP_CASES]
    assert accepted == []
    assert len(link.written) == len(n3_adb.SWEEP_CASES)


def test_sweep_payloads_reports_accepted_probes():
    # A link that answers every probe with e8 (the handler ran it literally): nothing is rejected.
    link = FakeLink(ack=_reply_frame(0xe8))
    rejected, accepted = n3_adb.sweep_payloads(link, log=_log, sleeper=_noop,
                                               wait_s=0.01, gap_s=0)
    assert rejected == []
    assert accepted == [label for label, _ in n3_adb.SWEEP_CASES]


def test_run_sweep_goes_to_an_n3_and_to_nothing_else(monkeypatch):
    opened = []
    monkeypatch.setattr(n3_adb, 'open_link', lambda log: opened.append(1) or FakeLink())
    monkeypatch.setattr(n3_adb, 'sweep_payloads', lambda link, log=None: ([], []))
    assert n3_adb.run_sweep(log=_log, usb=[('Goggles_N3 -XXXX', 'zv300')], firmware='01.00.0900') == 0
    assert len(opened) == 1
    assert n3_adb.run_sweep(log=_log, usb=[('Goggles3', 'zv902')], firmware='01.00.0900') == 1
    assert len(opened) == 1          # the Goggles 3 was refused before the port was opened


# ---- issue #441: the host-address step waits for the goggles' DHCP address and asks Windows once for rights -------
def _fake_host_ip_ps(monkeypatch, results):
    """Script ensure_host_ip's PowerShell seam and undo conftest's stub, so the real ensure_host_ip
    runs against the fake: every _run_host_ip_ps call returns the next (RESULT=, DETAIL=) pair."""
    calls = []

    def fake(script, timeout=60):
        calls.append(script)
        return results.pop(0) if results else ('', '')
    # ensure_host_ip opens with a sys.platform != 'win32' gate (the host-address step is Windows-only:
    # PowerShell + winpnp). Force the platform so the real logic runs under test on the ubuntu CI too,
    # exactly as test_n3_host_ip_cp852.py does; without it those tests get 'SKIP' on Linux.
    monkeypatch.setattr(n3_adb.sys, 'platform', 'win32')
    monkeypatch.setattr(n3_adb, 'ensure_host_ip', _REAL_ENSURE_HOST_IP)
    monkeypatch.setattr(n3_adb, '_run_host_ip_ps', fake)
    return calls


def test_host_ip_waits_for_the_goggles_dhcp_address(monkeypatch):
    # issue #441 hypothesis B: fw 09 hands the PC a 192.168.60.x address by itself, but it can arrive
    # after the first check; the start must wait for it rather than fight it with a static one.
    calls = _fake_host_ip_ps(monkeypatch, [('NEEDS_IP', ''), ('HASIP', '')])
    assert n3_adb.ensure_host_ip(log=_log, sleeper=_noop, wait_s=5.0) == 'HASIP'
    assert len(calls) == 2          # checked once before the address arrived, once after waiting


def test_host_ip_access_denied_then_elevated_ok(monkeypatch):
    # issue #441 hypothesis A: no DHCP address (fw 06), setting 192.168.60.1 needs Administrator, and
    # the one Windows prompt is granted; the address is set and the start carries on.
    import winpnp
    calls = _fake_host_ip_ps(monkeypatch, [('NEEDS_IP', ''), ('DENIED', 'Access is denied')])
    monkeypatch.setattr(winpnp, 'run_elevated_exe', lambda exe, params, wait_s=120: 0)
    assert n3_adb.ensure_host_ip(log=_log, sleeper=_noop, wait_s=0.0) == 'SET'
    assert len(calls) == 2          # one status check, then the set was attempted once


def test_host_ip_access_denied_then_declined_stops_cleanly(monkeypatch):
    # A declined prompt keeps today's message and the clean stop: the run ends, it does not hang.
    import winpnp
    calls = _fake_host_ip_ps(monkeypatch, [('NEEDS_IP', ''), ('DENIED', 'Access is denied')])
    monkeypatch.setattr(winpnp, 'run_elevated_exe',
                        lambda exe, params, wait_s=120: winpnp.ELEVATION_DECLINED)
    assert n3_adb.ensure_host_ip(log=_log, sleeper=_noop, wait_s=0.0) == 'ERROR'
    assert len(calls) == 2


def test_host_ip_keeps_the_real_error_text(monkeypatch):
    # issue #441: every failure used to become ERROR with the real text dropped; the log must name it.
    lines = []
    _fake_host_ip_ps(monkeypatch, [('NEEDS_IP', ''), ('ERROR', 'The system failed to set the IP address')])
    assert n3_adb.ensure_host_ip(log=lines.append, sleeper=_noop, wait_s=0.0) == 'ERROR'
    assert any('The system failed to set the IP address' in t for t in lines)


def test_host_ip_address_already_there_does_nothing(monkeypatch):
    # fw 09 already DHCPed the address (or an earlier tool set it): nothing is set, no prompt.
    calls = _fake_host_ip_ps(monkeypatch, [('HASIP', '')])
    assert n3_adb.ensure_host_ip(log=_log, sleeper=_noop, wait_s=5.0) == 'HASIP'
    assert len(calls) == 1          # one check found the address; no set, no prompt
