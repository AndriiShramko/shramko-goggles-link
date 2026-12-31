"""1.10.4: the one file with the versions our goggles parts match (gui/ui/goggles_versions.json) cannot go stale silently.

It is compared with every pin in the repository: scripts/fetch_upstreams.ps1, THIRD_PARTY.md, the build files and the
places that name a version to people. Up to 1.10.3 the script still fetched OpenN3Display v0.4.2 while the program shipped
v0.6.3. No network, no USB.
"""
import json
import re
import sys
from pathlib import Path

import pytest

from gui import goggles_versions, home

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'orchestrator'), str(ROOT / 'eyepiece-pc')]
import bridge_goggles2  # noqa: E402
import tg_usb  # noqa: E402

MODELS = {m['project']: m for m in goggles_versions.models()}
NDK_ZIP_SHA1 = '17453c61a59e848cffb8634f2c7b322417f1732e'          # the compiler's own check value, not a commit
N3, BRIDGE, TG = MODELS['OpenN3Display'], MODELS['goggles-bridge'], MODELS['tinkerglass']


def _text(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def _third_party(project):
    row = next(ln for ln in _text('THIRD_PARTY.md').splitlines() if ln.startswith('| [%s](' % project))
    return row.rstrip(' |').split('|')[-1].strip()                 # the pin column


def _fetched(project):
    return re.search(r"name = '%s';.*?commit = '([0-9a-f]{40})'" % re.escape(project),
                     _text('scripts/fetch_upstreams.ps1')).group(1)


def test_one_line_per_model_and_only_two_marks():
    assert [m['goggles'] for m in goggles_versions.models()] == [
        'DJI Goggles 3', 'DJI Goggles N3', 'DJI Goggles Integra', 'DJI Goggles 2']
    for m in goggles_versions.models():
        assert m['checked'] in ('goggles', 'code') and bool(m['tested']) == (m['checked'] == 'goggles'), m
        assert re.fullmatch(r'[0-9a-f]{40}', m['commit']) and re.fullmatch(r'\d+\.\d+\.\d+', m['version'])
        assert m['url'].startswith('https://github.com/') and m['url'].endswith('/' + m['project'])


@pytest.mark.parametrize('m', [N3, BRIDGE], ids=lambda m: m['project'])
def test_the_fetch_script_and_third_party_name_the_same_commit(m):
    assert _fetched(m['project']) == m['pinned']
    pin = _third_party(m['project'])
    short, version = re.fullmatch(r'`([0-9a-f]{7,40})` \(v?([\d.]+)\)', pin).groups()
    assert m['pinned'].startswith(short) and version == m['pinned_version']


@pytest.mark.parametrize('rel', ['goggles-mods/dist-n3-video0/build.sh', 'goggles-mods/dist-n3-video0/README.md',
                                 'windows-native/openn3display/README.md'])
def test_what_we_build_for_the_n3_is_that_commit(rel):
    text = _text(rel)
    assert N3['pinned'] in text and 'v' + N3['pinned_version'] in text
    assert not set(re.findall(r'\b[0-9a-f]{40}\b', text)) - {N3['pinned'], NDK_ZIP_SHA1}, 'another commit is named in %s' % rel


def test_what_the_bridge_path_loads_is_that_commit():
    both = [m for m in goggles_versions.models() if m['project'] == 'goggles-bridge']
    assert len({(m['version'], m['commit'], m['pinned'], m['pinned_version']) for m in both}) == 1      # one engine
    # the mark of the Integra: the live checks in docs/releases (we have one); of the Goggles 2: we have none
    assert {m['goggles']: m['checked'] for m in both} == {'DJI Goggles Integra': 'goggles', 'DJI Goggles 2': 'code'}
    assert bridge_goggles2.PINNED_COMMIT == BRIDGE['pinned'] == BRIDGE['commit']
    assert '%s (%s)' % (BRIDGE['pinned'], BRIDGE['pinned_version']) in _text('orchestrator/goggles_bridge.sha256').splitlines()[0]
    assert BRIDGE['pinned'] in _text('.github/workflows/ci.yml')


def test_the_tinkerglass_mode_names_the_same_versions_to_people():
    assert TG['pinned'].startswith(_third_party('tinkerglass').strip('`'))
    contract = _text('contract/tinkerglass/README.md')
    assert TG['pinned'] in contract and '`v%s`' % TG['tested'] in contract
    assert '`v%s`' % TG['version'] in contract and TG['commit'][:8] in contract
    assert 'up to %s)' % TG['version'] in tg_usb.NEWER_TEXT and 'up to %s' % TG['version'] in _text('docs/TINKERGLASS.md')


def test_the_page_is_made_from_the_file():
    assert _text('docs/goggles-versions.md') == goggles_versions.page(), 'run: python -m gui.goggles_versions'


def test_the_about_screen_shows_the_file(monkeypatch, tmp_path):
    parts = home.HomeApi(None, None, version='x').about()['parts']
    assert parts == ['DJI Goggles 3: as in tinkerglass 0.4.0, checked on goggles with 0.1.1',
                     'DJI Goggles N3: as in OpenN3Display 0.7.1, compared by code',
                     'DJI Goggles Integra: as in goggles-bridge 0.3.2, checked on goggles with 0.3.2',
                     'DJI Goggles 2: as in goggles-bridge 0.3.2, compared by code']
    other = json.loads(goggles_versions.DATA.read_text(encoding='utf-8'))
    other['models'] = [dict(N3, version='9.9.9')]
    path = tmp_path / 'v.json'
    path.write_text(json.dumps(other), encoding='utf-8')
    monkeypatch.setattr(goggles_versions, 'DATA', path)                # only the file decides
    assert home.HomeApi(None, None).about()['parts'] == ['DJI Goggles N3: as in OpenN3Display 9.9.9, compared by code']
    monkeypatch.setattr(goggles_versions, 'DATA', tmp_path / 'none.json')
    answer = home.HomeApi(None, None).about()
    assert answer['ok'] and answer['parts'] == []                     # a line less, never a broken screen
    page = _text('gui/ui/screens/about.html')
    assert 'r.parts' in page and 'about.parts_title' in page


def test_the_file_and_the_reader_ride_with_the_installer():
    assert goggles_versions.DATA.parent == ROOT / 'gui' / 'ui'
    assert "(os.path.join(ROOT, 'gui', 'ui'), 'gui/ui')" in _text('packaging/ShramkoGogglesLink-Setup.spec')
