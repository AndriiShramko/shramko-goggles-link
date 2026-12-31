"""Lane 172-n3: the N3 firmware map (orchestrator/n3_firmware.py), pure data, no device.

Neg control: this module does not exist on origin/main, so the import alone fails the file there.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'orchestrator'))

import n3_firmware as fw


def test_verdicts_are_from_the_small_set():
    for key, (v, note, src) in fw.FIRMWARE.items():
        assert v in fw.VERDICTS, (key, v)
        assert note and note[0].isupper(), key          # a readable sentence
        assert src.startswith('https://github.com/AndriiShramko/shramko-goggles-link/issues/'), key


def test_0400_and_0900_are_the_picture_firmwares():
    # the two firmware where a tester got the picture (brief evidence: #293 fw 0400, #7 fw 0900)
    assert fw.picture_firmwares() == ['01.00.0400', '01.00.0900']
    assert fw.verdict('01.00.0400') == 'picture'
    assert fw.verdict('01.00.0900') == 'picture'


def test_1300_is_a_wall_with_its_evidence():
    assert fw.verdict('01.00.1300') == 'wall'
    assert 'd6' in fw.note('01.00.1300')                 # the ack=c0 body=d6 wall from #309
    assert fw.source('01.00.1300').endswith('/309')


def test_dji_writes_0400_two_ways():
    # DJI's own report wrote it both as 01.00.0400 and 01.00.04.00 (#293 title): both must resolve
    assert fw.canonical('01.00.04.00') == '01.00.0400'
    assert fw.canonical('01.00.0400') == '01.00.0400'
    assert fw.verdict('01.00.04.00') == 'picture'


def test_unknown_firmware_is_unknown_not_a_guess():
    assert fw.verdict('01.00.1000') == 'unknown'         # no report yet
    assert fw.verdict('') == 'unknown'
    assert fw.verdict(None) == 'unknown'
    assert fw.note('01.00.1000') == ''
    assert fw.source('01.00.9999') == ''
    assert fw.canonical('nonsense') is None


def test_0500_has_developer_access_but_no_picture_and_stays_shut():
    """#7, 10.12.2026: an owner switched developer access on at 01.00.0500; the record said that nothing starts there."""
    assert fw.verdict('01.00.0500') == 'partial' and 'Nobody has tried the picture' in fw.note('01.00.0500')
    assert not fw.is_allowed('01.00.0500')
    said = fw.gate_refusal('01.00.05.00')
    assert 'crashed' in said or 'blue-screened' in said                 # the warning stays in full
    assert said.endswith(fw.ACCESS_ONLY_TEXT) and fw.ACCESS_ONLY_TEXT not in fw.gate_refusal('01.00.0600')
    from gui import goggles
    assert goggles.N3_FW_0500_TEXT == fw.ACCESS_ONLY_TEXT               # one sentence, two places
    page = (Path(__file__).resolve().parent.parent / 'docs' / 'n3-firmware.md').read_text(encoding='utf-8')
    assert '`01.00.0500` and older' not in page and '`01.00.0500` | Partly tested' in page


def test_gate_allows_only_the_two_picture_firmwares():
    # bug B-063, decision 1: the experimental path may touch USB only on the firmware where a user
    # got the picture. gate_refusal does not exist on origin/train-181, so this file fails to import there.
    assert fw.allowed_firmwares() == ['01.00.0400', '01.00.0900']
    assert fw.is_allowed('01.00.0900') and fw.is_allowed('01.00.0400')
    assert fw.is_allowed('01.00.04.00')                  # the alternate spelling resolves too
    assert fw.gate_refusal('01.00.0900') is None
    assert fw.gate_refusal('01.00.0400') is None


def test_gate_refuses_the_crash_firmware_and_names_the_bug():
    reason = fw.gate_refusal('01.00.1100')
    assert reason and not fw.is_allowed('01.00.1100')
    assert 'B-063' in reason and '01.00.1100' in reason
    assert fw.GATE_DOC in reason                          # links the rollback guide
    assert reason.isascii()                               # printed to any console


def test_gate_refuses_unknown_firmware_and_an_empty_number():
    assert fw.gate_refusal('01.00.1000') is not None      # not confirmed -> refused
    assert fw.gate_refusal('') is not None                # no number -> refused, asks for it
    assert '--n3-firmware' in fw.gate_refusal(None)
    assert fw.GATE_DOC in fw.gate_refusal('')


def test_summary_is_sorted_and_whole():
    rows = fw.summary()
    assert [r[0] for r in rows] == sorted(fw.FIRMWARE)
    assert len(rows) == len(fw.FIRMWARE)
    assert all(len(r) == 4 for r in rows)
