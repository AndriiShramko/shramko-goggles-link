"""Issue #305: the Analog receiver line and download link, prepared but not live.

PR #301 (an in-app Analog receiver button) was closed without merge, so no public
mention may promise that button. Every mention stays honestly flagged (alpha, at your
own risk; owner 15.12.2026 with 1.7.3: flying with it is fine, so no "bench only" or
"not for flying", the same rule as tests/test_analog_panel.py). README leads through the program's Analog FPV panel (it installs the
recommended version) and the analog release list, never to the old v0.3.1 file or `releases/latest`.
The site itself lives outside this repo, so docs/wip/305-analog-receiver-site.md
holds the exact copy the owner publishes and must stay marked NOT LIVE.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANALOG_RELEASE = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha-oneclick'
ANALOG_LATEST = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/latest'


ANALOG_RELEASES = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases'


def test_readme_leads_through_the_program_not_to_the_old_release():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    # the built-in channel marks v0.3.1 "old": README must not send people to it
    assert ANALOG_RELEASE not in readme
    assert 'releases/download' not in readme
    assert ANALOG_LATEST not in readme
    lines = [ln for ln in readme.splitlines() if 'Analog receiver' in ln and 'alpha' in ln]
    assert lines, 'README keeps the honest Analog receiver line'
    ln = lines[0]
    assert 'at your own risk' in ln
    assert 'bench only' not in ln and 'not for flying' not in ln
    assert 'Analog FPV panel' in ln and 'recommends' in ln
    assert ANALOG_RELEASES + ')' in ln
    assert 'press **Analog receiver**' not in readme
    assert 'pull/301' not in readme


def test_the_builtin_channel_still_marks_v031_old():
    import json
    chan = json.loads((ROOT / 'gui' / 'analog_channel_builtin.json').read_text(encoding='utf-8'))
    text = json.dumps(chan)
    assert 'v0.3.1-alpha' in text
    assert '"status": "old"' in text


def test_the_prepared_site_copy_is_marked_not_live_and_pinned():
    note = (ROOT / 'docs' / 'wip' / '305-analog-receiver-site.md').read_text(encoding='utf-8')
    assert 'NOT LIVE' in note and ANALOG_RELEASE in note
    assert ANALOG_LATEST not in note
    assert 'alpha' in note and 'bench only' in note and 'not for flying' in note
    assert 'closed' in note and 'without merge' in note
    assert 'History only' in note and 'OLD version' in note
    # the ecosystem map records the site button as prepared, not live
    eco = (ROOT / 'docs' / 'ecosystem.md').read_text(encoding='utf-8')
    assert 'Analog receiver' in eco and '305-analog-receiver-site.md' in eco
    assert ANALOG_LATEST not in eco
    assert ANALOG_RELEASE not in eco and 'pinned analog release' not in eco
