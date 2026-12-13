"""I5 (train 1.7.0): goggles that went away from the PC during setup are told so, not 'firmware not supported'.

The round that ends the setup (the 5th) lost the goggles itself: the run ends with SETUP_LINK_LOST_TEXT (the USB
steps and the power cycle) and the count, not with that round's error, which only says what the missing goggles did
not answer. Any other last error keeps its words and gets one line with the count. The last line names the firmware
only when this run logged it. adb's state is logged once, at the first loss. Fakes only: no goggles, no adb."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import deploy_goggles3 as dg  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

LOST_LINE = 'The goggles went away from this PC during this setup (times: %d).'


@pytest.fixture
def rig(monkeypatch):
    """rig(rounds): one (error, here) per setup round: deploy raises `error`, then find_goggles answers `here`."""
    said, logged, calls, looked = [], [], [], []
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'reach_service_mode', lambda adb, first=False: calls.append('reach_service_mode'))
    # raising=False: on 1.6.9 (the negative control) these names do not exist and the tests fail on their asserts
    monkeypatch.setattr(sl, 'setup_lost_evidence', lambda adb: looked.append(adb), raising=False)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    monkeypatch.setattr(sl, 'RUN_SEEN', {'firmware': None}, raising=False)

    def go(rounds):
        left = list(rounds)
        answers = []

        def deploy_call(adb, log=None, warn=None, **k):
            calls.append('deploy')
            error, here = left.pop(0)
            answers.append(here)
            raise error

        def find_goggles():
            calls.append('find_goggles')
            return answers[-1]

        deploy = types.SimpleNamespace(deploy=deploy_call, SelinuxWriteMismatch=dg.SelinuxWriteMismatch,
                                       SelinuxNoAnswer=dg.SelinuxNoAnswer, TmpRefused=dg.TmpRefused,
                                       GOGGLES_SILENT_TEXT=dg.GOGGLES_SILENT_TEXT)
        adb = types.SimpleNamespace(find_goggles=find_goggles)
        ep = types.SimpleNamespace(run=lambda *a, **k: calls.append('run'))
        with pytest.raises(sl.Fatal) as e:
            sl.stream_rounds([], adb, object(), deploy, ep)
        return types.SimpleNamespace(text=str(e.value), calls=calls, said=said, log='\n'.join(logged),
                                     looked=looked)
    return go


def not_supported():
    return SystemExit(dg.NOT_SUPPORTED)


def test_five_rounds_that_each_lost_the_goggles_end_with_the_usb_steps_not_firmware_not_supported(rig):
    """A-20261207-0011 (1.6.6): the 5th round's refusal said 'this goggles firmware is not supported yet'."""
    r = rig([(not_supported(), None)] * 5)
    assert dg.NOT_SUPPORTED not in r.text and 'not supported' not in r.text
    assert r.text.startswith('The goggles went away from this PC during setup, so the receiver was not installed.')
    assert 'USB port on the PC itself' in r.text and 'off and on' in r.text and r.text.endswith(LOST_LINE % 5)
    assert r.calls.count('deploy') == 5 and sum('went away during setup' in t for t in r.said) == 4
    assert 'the last setup round ended with: ' + dg.NOT_SUPPORTED in r.log      # its words stay in the run log
    assert len(r.looked) == 1                                                    # adb's state logged once


def test_adbs_lost_number_in_the_last_round_counts_as_gone_too(rig):
    """The goggles came back under a new adb number at once (find_goggles answers): adb's words say they left."""
    lost = RuntimeError("push x -> y failed: adb: error: failed to get feature set: no device with transport id '9'")
    r = rig([(lost, 'S')] * 5)
    assert r.text.startswith(sl.SETUP_LINK_LOST_TEXT) and r.text.endswith(LOST_LINE % 5)


def test_goggles_that_stayed_keep_not_supported_with_the_count_of_earlier_losses(rig):
    """Control: one early loss, then a real refusal on goggles that are still there: its words, plus one line."""
    r = rig([(not_supported(), None), (not_supported(), 'S')])
    assert r.text.startswith('Setting up the receiver in the goggles failed: ' + dg.NOT_SUPPORTED + '\n')
    assert LOST_LINE % 1 in r.text and '1 times' not in r.text and sl.SETUP_LINK_LOST_TEXT not in r.text
    assert r.calls.count('deploy') == 2


def test_a_vendor_refusal_after_a_loss_keeps_the_vendor_cause(rig):
    """Control: one early loss, then VendorRefused (the model gate) on goggles that are still there."""
    r = rig([(not_supported(), None), (dg.VendorRefused('these goggles report ro.product.device=x'), 'S')])
    assert 'ro.product.device=x' in r.text and LOST_LINE % 1 in r.text and 'went away from this PC during setup,' not in r.text


def test_a_silent_write_after_a_loss_keeps_its_words_and_no_reflash_list(rig):
    r = rig([(not_supported(), None), (dg.SelinuxNoAnswer(dg.GOGGLES_SILENT_TEXT), 'S')])
    assert r.text == ('Setting up the receiver stopped for safety: ' + dg.GOGGLES_SILENT_TEXT + '\n  ' + LOST_LINE % 1)
    assert r.calls.count('deploy') == 2                     # never retried after the write


def test_no_loss_adds_no_line(rig):
    r = rig([(not_supported(), 'S')])
    assert 'went away' not in r.text and r.calls == ['reach_service_mode', 'deploy', 'find_goggles']
    assert r.looked == []


def test_the_firmware_is_promised_only_when_this_run_logged_it(rig, monkeypatch):
    """Raw reports with 'firmware unknown' were told 'it has the firmware version'."""
    r = rig([(not_supported(), 'S')])
    assert r.text.endswith('\n  If it repeats, send us the report file named below.')
    assert 'firmware version' not in r.text

    def reach_with_usb_answer(adb, first=False):       # as the real one does when the goggles name their firmware
        sl.RUN_SEEN['firmware'] = '01.00.1400'
    monkeypatch.setattr(sl, 'reach_service_mode', reach_with_usb_answer)
    r = rig([(not_supported(), 'S')])
    assert r.text.endswith('send us the report file named below - it has the firmware version.')
