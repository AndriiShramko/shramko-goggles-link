"""1.10.4, B-096: an N3 on a Mac hears that it works from Windows today and where to follow the Mac way.

Three people chose an N3 on a Mac and got a Python traceback ("the goggles did not answer on USB") or "No DJI device
found". The Mac app's own words are in Guidance.swift (tests/test_mac_app_contract.py keeps its codes complete); here the
shared way to service mode, the Mac's Terminal launcher and the N3 modes of the program started on a Mac. No USB.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'mac'), str(ROOT / 'orchestrator')]
import device_profiles  # noqa: E402
import goggles_link_mac as launcher  # noqa: E402
import goggles_usb  # noqa: E402
import service_mode  # noqa: E402

import shramko_goggles_link as sl  # noqa: E402

APP = ROOT / 'mac-app'


def _friendly(text):
    low = text.lower()
    assert 'from windows today' in low and 'goggles n3' in low
    assert 'issues/7' in text and 'mac' in low and 'nothing was changed on the goggles' in low
    assert 'not supported' not in low and '—' not in text and 'soon' not in low


def test_the_words():
    _friendly(device_profiles.N3_MAC_TEXT)


def test_the_terminal_launcher_says_it_and_shows_no_traceback(monkeypatch):
    def opened():
        raise goggles_usb.NotGoggles3('GogglesN3-FAKE01', 'zv300')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', opened)
    with pytest.raises(SystemExit) as e:
        launcher.wait_for_goggles()
    _friendly(str(e.value))


def test_another_dji_device_is_named_and_not_called_an_n3(monkeypatch):
    def opened():
        raise goggles_usb.NotGoggles3('DJI Avata-1', None)
    monkeypatch.setattr(goggles_usb.Goggles, 'open', opened)
    with pytest.raises(SystemExit) as e:
        launcher.wait_for_goggles()
    assert 'DJI Avata-1' in str(e.value) and 'N3' not in str(e.value) and 'Nothing was sent to it' in str(e.value)


def test_an_n3_that_names_itself_only_in_the_handshake_hears_it_too():
    class G:
        driver, adb_mode = 'libusb-1.0', False

        def detect(self):
            return dict(goggles_usb.Goggles._refused(None, 'zv300'))

        def enable(self, log=print):
            pytest.fail('nothing goes to an N3 from a Mac')

    class Adb:
        def online(self):
            return False

    class Guard:
        @staticmethod
        def present(g, log=None):
            return False
    with pytest.raises(service_mode.Refused) as e:
        service_mode.reach(Adb(), G, lambda t: None, guard=Guard)
    assert e.value.code == device_profiles.N3_MAC_CODE == 'n3_on_mac'
    _friendly(str(e.value))


@pytest.mark.parametrize('flag', [sl.N3_STREAM_FLAG, sl.N3_ADB_FLAG, sl.N3_ANALOG_FLAG, sl.N3_SWEEP_FLAG])
def test_the_n3_modes_of_the_program_say_it_on_a_mac(monkeypatch, flag):
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(sl, 'start_log', lambda: None)
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a: None)
    monkeypatch.setattr(sl, 'sim_cap_leftover', lambda: None)
    for name in ('n3_stream_mode', 'n3_adb_mode', 'n3_analog_mode', 'n3_sweep_mode'):
        monkeypatch.setattr(sl, name, lambda argv: pytest.fail('it goes to Windows\' USB list'))

    class Hooks:
        def instance_guard(self, argv):
            return object()
    with pytest.raises(sl.Fatal) as e:
        sl.main([flag, '--n3-firmware=01.00.0900'], Hooks())
    _friendly(str(e.value))


def test_the_window_of_the_mac_app_has_the_same_answer_in_both_languages():
    swift = (APP / 'app/Sources/GogglesLinkCore/Guidance.swift').read_text(encoding='utf-8')
    part = swift[swift.index('case "n3_on_mac":'):swift.index('case "two_goggles":')]
    _friendly(' '.join(part.replace('\\\n', '').split()))
    german = (APP / 'app/Resources/de.lproj/Localizable.strings').read_text(encoding='utf-8')
    row = next(ln for ln in german.splitlines() if ln.startswith('"The way from a Mac is still being worked on.'))
    english = ' '.join(''.join(part[part.index('"""') + 3:part.rindex('"""')].replace('\\\n', '').splitlines()).split())
    assert row.startswith('"%s" = "' % english) and 'issues/7' in row.split('" = "')[1]
