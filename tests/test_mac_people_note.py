"""The macOS package says who built it: at the end of a session and when no goggles came, at most four lines, never
near an error message (mac/goggles_link_mac.py). No goggles, no adb."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'mac'))
import deadman  # noqa: E402
import goggles_link_mac as launcher  # noqa: E402

PEOPLE = sum(1 for p in json.loads((ROOT / launcher.COMMUNITY_LIST).read_text(encoding='utf-8'))['people']
             if sum(p['kinds'].values()))


def start(monkeypatch, stream=lambda: None, stopped='finished', deployed=True):
    monkeypatch.setattr(sys, 'argv', ['shramko-goggles-link'])
    monkeypatch.setattr(launcher.deploy, 'find_adb', lambda path=None: 'adb')
    monkeypatch.setattr(launcher.deploy, 'Adb', lambda path: SimpleNamespace(forward=lambda port: None))
    # never the real guard of this PC: a copy of the program may run there
    monkeypatch.setattr(launcher.instance_guard, 'acquire',
                        lambda name=None, log=None: SimpleNamespace(release=lambda: None))
    monkeypatch.setattr(launcher, 'already_deployed', lambda adb: deployed)
    monkeypatch.setattr(launcher, 'reach_service_mode', lambda adb: launcher.wait_for_goggles(timeout_s=0))
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: None)
    monkeypatch.setattr(deadman, 'run_stream', lambda module, argv: stream())
    monkeypatch.setattr(launcher.deploy, 'stop_receiver',
                        lambda adb, log=None, warn=None: log('bridge stopped') or stopped)
    return launcher.main()


def raising(e):
    def stream():
        raise e
    return stream


def note(out):
    """The lines after the last one of the stop."""
    return out.split('bridge stopped\n')[-1].splitlines()


@pytest.mark.parametrize('end', ['stop', 'cable'])
def test_after_a_session_the_note_comes_last(monkeypatch, capsys, end):
    import eyepiece_pc
    start(monkeypatch, raising(KeyboardInterrupt() if end == 'stop' else eyepiece_pc.GogglesLost('cable')))
    lines = note(capsys.readouterr().out)
    assert len(lines) <= 4 and lines[0] == ''
    assert lines[1].startswith(f'{PEOPLE} people built this') and PEOPLE >= 30
    assert lines[1].endswith('/blob/main/CONTRIBUTORS.md') and lines[-1].endswith('/issues/58')
    assert 'recorder' in lines[2] and 'analog' in lines[2]


def test_when_no_goggles_came_the_message_is_first(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        start(monkeypatch, deployed=False)
    said = capsys.readouterr()
    assert e.value.code == 1 and said.err.startswith('Goggles not found on USB.')
    assert 'people built this' in said.out and 'bridge stopped' not in said.out


@pytest.mark.parametrize('problem', [SystemExit('The goggles refused'), ValueError('boom')])
def test_never_near_an_error_message(monkeypatch, capsys, problem):
    with pytest.raises(type(problem)):
        start(monkeypatch, raising(problem))
    assert 'people built' not in capsys.readouterr().out


def test_not_when_the_goggles_were_not_given_back(monkeypatch, capsys):
    """stop_receiver has just said what the person must do."""
    start(monkeypatch, stopped='ended')
    assert 'people built' not in capsys.readouterr().out


def test_a_damaged_list_costs_only_the_number(monkeypatch, capsys, tmp_path):
    broken = tmp_path / 'snapshot.json'
    broken.write_text('{', encoding='utf-8')
    monkeypatch.setattr(launcher, 'resource_path', lambda rel: str(broken))
    launcher.people_note()
    assert capsys.readouterr().out.startswith('\nMany people built this')


def test_the_package_ships_the_list():
    spec = (ROOT / 'packaging' / 'macos' / 'ShramkoGogglesLink-mac.spec').read_text(encoding='utf-8')
    assert "'gui', 'ui', 'community', 'snapshot.json'), 'gui/ui/community')" in spec
    assert launcher.COMMUNITY_LIST == 'gui/ui/community/snapshot.json'
