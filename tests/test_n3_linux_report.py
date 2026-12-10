"""orchestrator/n3_linux_report.py: the Linux runner of the N3 readiness report. Fake lsusb text and a fake adb only;
nothing here reaches USB, adb or goggles."""
import n3_linux_report as nl
import n3_report as nr

LSUSB_N3 = 'Bus 003 Device 016: ID 2ca3:0020 DJI Technology Co., Ltd. Goggles_N3 -FAKE01'
LSUSB_G3 = 'Bus 003 Device 017: ID 2ca3:0020 DJI Technology Co., Ltd. Goggles3-FAKE02'


class StubAdb:
    def __init__(self, model='e3t_zv300', rows=(('FAKE01', 'device', 'transport_id:1'),)):
        self.model, self.rows, self.calls, self.serial, self.transport = model, list(rows), [], None, None

    def devices(self):
        return self.rows

    def shell(self, cmd, timeout=20):
        self.calls.append(cmd)
        return self.model + '\n' if cmd == 'getprop ro.product.device' else '(stub)\n'


def run(usb, adb, answer='y'):
    said, folder = [], None
    import tempfile
    folder = tempfile.mkdtemp()
    rc, path = nr.run(usb, lambda: adb, lambda _: answer, said.append, 'test', folder=folder,
                      server_check=lambda a: None)
    return rc, path, said


def test_lsusb_parsing():
    assert nl.usb_devices(LSUSB_N3) == [('Goggles_N3 -FAKE01', 'zv300')]
    assert nl.usb_devices(LSUSB_G3) == [('Goggles3-FAKE02', 'zv902')]
    assert nl.usb_devices('Bus 001 Device 002: ID 1d6b:0002 Linux Foundation 2.0 root hub') == []


def test_flag_is_required(capsys):
    assert nl.main([]) == 2
    assert nr.FLAG in capsys.readouterr().out


def test_refused_before_adb_when_not_exactly_one_n3():
    for text in ('', LSUSB_G3, LSUSB_N3 + '\n' + LSUSB_N3):
        adb = StubAdb()
        rc, path, _ = run(nl.usb_devices(text), adb)
        assert (rc, path, adb.calls) == (1, None, [])


def test_consent_no_means_no_adb_command():
    adb = StubAdb()
    rc, path, said = run(nl.usb_devices(LSUSB_N3), adb, answer='')
    assert (rc, path, adb.calls) == (0, None, [])
    assert nr.CONSENT in said


def test_model_gate_stops_at_first_read():
    adb = StubAdb(model='e3t_zv902')
    rc, path, said = run(nl.usb_devices(LSUSB_N3), adb)
    assert (rc, path) == (1, None)
    assert adb.calls == ['getprop ro.product.device']


def test_report_saved_for_n3():
    adb = StubAdb()
    rc, path, _ = run(nl.usb_devices(LSUSB_N3), adb)
    assert rc == 0 and path.name.startswith('n3-readiness-') and path.read_text(encoding='utf-8')
    assert all(not nr.command_problems(c) for c in adb.calls)
