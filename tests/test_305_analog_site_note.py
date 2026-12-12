"""Issue #305: the Analog receiver line and download link, prepared but not live.

PR #301 (the in-app Analog receiver button) is not in a release yet, so every
public mention must stay honestly flagged: alpha, bench only, and not in 1.6.9
yet. The site itself lives outside this repo, so docs/wip/305-analog-receiver-site.md
holds the exact copy the owner publishes with the release carrying #301 and must
stay marked NOT LIVE until then. At activation, update the no-longer-true flag
here together with README.md.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANALOG_RELEASE = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/latest'
PR301 = 'https://github.com/AndriiShramko/shramko-goggles-link/pull/301'


def test_readme_points_at_the_analog_release_and_flags_it_not_yet_shipped():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert ANALOG_RELEASE in readme
    assert PR301 in readme
    # the top-of-page line (next to the download line) carries the honest labels
    lines = [ln for ln in readme.splitlines() if ANALOG_RELEASE in ln]
    assert any('Analog receiver' in ln and 'alpha' in ln and 'bench only' in ln
               and 'not for flying' in ln and 'not in 1.6.9 yet' in ln for ln in lines), lines
    assert any('press **Analog receiver**' in ln for ln in lines), lines


def test_the_prepared_site_copy_is_marked_not_live_until_301_ships():
    note = (ROOT / 'docs' / 'wip' / '305-analog-receiver-site.md').read_text(encoding='utf-8')
    assert 'NOT LIVE' in note and PR301 in note and ANALOG_RELEASE in note
    assert 'alpha' in note and 'bench only' in note and 'not for flying' in note
    assert 'v0.3.1-alpha-oneclick' in note
    # the ecosystem map records the site button as prepared, not live
    eco = (ROOT / 'docs' / 'ecosystem.md').read_text(encoding='utf-8')
    assert 'Analog receiver' in eco and '305-analog-receiver-site.md' in eco
