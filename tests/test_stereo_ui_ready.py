"""--experimental-3d (local): the 3D picture starts only after DJI's UI program has set up the display chip.
The kernel lines are the ones read from the goggles on 2026-12-15 (third 3D run: dji_glasses pid 7635; the receiver
had switched to the 3D timing at 508.32 s, the chip set-up came at 511.56 to 512.20 s and one eye went black).
Nothing here starts the program or touches adb."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_goggles3 as dg  # noqa: E402

OLD = ('<3>[  404.345123][ T6990] 002: (Binder:6949_2) IRIS_LOG I iris_configure(), spend 66505 us for type 0x002f(47) value 0xc(12)\n')
FW = '[  511.563417] (dji_glasses) IRIS_LOG I iris_configure(), spend 1319065 us for type 0x0049(73) value 0x0(0)\n'
SEQ = ('[  512.028104] (Binder:7635_1) IRIS_LOG I iris_configure(), spend 11 us for type 0x002f(47) value 0x0(0)\n'
       '[  512.043528] (Binder:7635_1) IRIS_LOG I iris_configure(), spend 15017 us for type 0x0028(40) value 0x2(2)\n'
       '[  512.106930] (Binder:7635_1) IRIS_LOG I iris_configure(), spend 62974 us for type 0x00a2(162) value 0x0(0)\n')
HDR = '[  512.196274] (Binder:7635_1) IRIS_LOG I iris_configure(), spend 90229 us for type 0x002f(47) value 0xc(12)\n'


def out(now, body, start='50200'):
    return 'start %s\nnow <36>[  %s][  T334] 002: (logd.au\n%s' % (start, now, body)


def test_lines_of_an_earlier_dji_glasses_do_not_count():
    ready, words = dg.stereo_ui_ready(out('508.30', OLD))
    assert not ready and 'no display chip command since' in words


def test_firmware_load_alone_is_not_the_end():
    ready, words = dg.stereo_ui_ready(out('511.90', OLD + FW))
    assert not ready and 'still going on' in words


def test_hdr_off_inside_the_sequence_is_not_the_end():
    ready, _ = dg.stereo_ui_ready(out('512.15', OLD + FW + SEQ))
    assert not ready


def test_hdr_switched_on_ends_the_set_up():
    ready, words = dg.stereo_ui_ready(out('512.40', OLD + FW + SEQ + HDR))
    assert ready and 'HDR switched on 10.2 s after it started' in words


def test_quiet_after_a_set_up_without_hdr_also_counts():
    assert not dg.stereo_ui_ready(out('514.00', FW + SEQ))[0]
    ready, words = dg.stereo_ui_ready(out('514.70', FW + SEQ))
    assert ready and 'last chip command 2.6 s ago' in words


def test_unreadable_output_is_never_ready():
    for text in ('', None, 'start \nnow [  512.4]\n' + HDR, 'now [  512.4]\n' + HDR, 'adb timed out'):
        assert dg.stereo_ui_ready(text)[0] is False


def test_without_a_clock_line_hdr_still_counts_and_quiet_does_not():
    assert dg.stereo_ui_ready('start 50200\n' + FW + SEQ + HDR)[0] is True
    assert dg.stereo_ui_ready('start 50200\n' + FW + SEQ)[0] is False


class Adb:
    def __init__(self, outs):
        self.outs, self.asked = list(outs), []

    def shell(self, cmd, timeout=60):
        self.asked.append(cmd)
        return self.outs.pop(0) if len(self.outs) > 1 else self.outs[0]


def test_wait_returns_once_ready_and_says_one_line(monkeypatch):
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)
    said = []
    adb = Adb([out('508.30', OLD), out('511.90', OLD + FW), out('512.40', OLD + FW + SEQ + HDR)])
    assert dg.stereo_wait_ui(adb, log=said.append) is True
    assert len(adb.asked) == 3 and all(c == dg.STEREO_UI_CMD for c in adb.asked)
    assert len(said) == 1 and 'has set up the display chip' in said[0]


def test_wait_gives_up_after_the_limit_and_never_raises(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(dg.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(dg.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s))
    said = []
    assert dg.stereo_wait_ui(Adb([out('508.30', OLD)]), log=said.append, limit_s=3) is False
    assert len(said) == 1 and 'starting the picture anyway' in said[0]

    class Lost:
        def shell(self, cmd, timeout=60):
            raise RuntimeError('adb lost')
    said = []
    assert dg.stereo_wait_ui(Lost(), log=said.append, limit_s=3) is False
    assert 'RuntimeError: adb lost' in said[0]


def test_the_command_only_reads():
    for word in (' rm ', '>', 'kill', 'echo full', 'setprop', 'mount'):
        assert word not in dg.STEREO_UI_CMD.replace('2>/dev/null', '')
