"""N3 activation lane: DUML packet bytes and the command-channel helpers."""
import base64
import time

import device_profiles
import duml
import n3_adb


SHELL_HEX = ('5570040c2a5d00904019310102005e666f6f273b287768696c6520747275653b'
             '20646f202f73797374656d2f7862696e2f62757379626f78206e63202d6c202d'
             '702034343434202d65202f73797374656d2f62696e2f73683b20646f6e652032'
             '3e2f6465762f6e756c6c2026290068b6')
STOP_HEX = ('5536043d2a5d009040193101020024666f6f3b706b696c6c202d662027627573'
            '79626f78206e63202d6c202d702034343434270062ea')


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

    path = '%s/usb_adb.sh' % n3_adb.TMP
    assert n3_adb.run_detached(path, log=_log, one_shot=shot) is True
    assert cmds[0].startswith('setsid sh %s' % path)


def test_verify_adb_confirms_running_daemon():
    out = 'running\n%s\nep2' % n3_adb.USB_ADB
    assert n3_adb.verify_adb(one_shot=lambda cmd: out, log=_log,
                             sleeper=_noop) is True


def test_verify_adb_times_out():
    out = 'stopped\n%s' % n3_adb.USB_NO_ADB
    when = time.monotonic() + 0.05
    assert n3_adb.verify_adb(one_shot=lambda cmd: out, log=_log,
                             sleeper=_noop, deadline=when) is False


def test_scripts_are_plain_readable_shell():
    assert n3_adb.USB_ADB_SH.startswith('#!/system/bin/sh')
    assert 'setprop sys.usb.config' in n3_adb.USB_ADB_SH
    assert '"$USBADB"' in n3_adb.USB_ADB_SH
    assert 'setprop sys.usb.config %s' % n3_adb.USB_NO_ADB in n3_adb.STOCK_USB_SH
    assert ',adb' not in n3_adb.STOCK_USB_SH
    assert 'netstat' in n3_adb.STOP_ROOT_SH and 'kill -9' in n3_adb.STOP_ROOT_SH
    assert '%s/stop_root.sh' % n3_adb.TMP in n3_adb.STOP_ROOT_SH


def test_revert_and_stop_run_their_scripts():
    for func, script in ((n3_adb.revert, 'stock_usb.sh'),
                         (n3_adb.stop_listener, 'stop_root.sh')):
        cmds = []

        def shot(cmd):
            cmds.append(cmd)
            return 'started'

        assert func(log=_log, one_shot=shot) == 0
        path = '%s/%s' % (n3_adb.TMP, script)
        assert any(path in c for c in cmds)
        assert any(c.startswith('setsid sh %s' % path) for c in cmds)


def test_zv300_profile_stays_refused_until_measured_on_hardware():
    t = tuple(device_profiles.PROFILES['zv300'])
    assert t[0] == 'zv300'
    assert 'DJI Goggles N3' in t
    assert 'refused' in t
    assert t[3] is False and t[4] is False
