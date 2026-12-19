"""Lane 181-mac-analog: the Mac app runs the Windows window's own Analog FPV panel (gui/analog.py) from its bundle.

1. gui/analog_runner.process_start_time works on macOS (no /proc): without it a run of the Mac panel never counts as
   live (journal, lock L, the kill-server rule).
2. The files mac-app/scripts/build_app.sh copies (ANALOG_CORE) are enough to import the panel and to run the hidden
   `--analog-run` entry, with nothing else of this repository on the path.
"""
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from gui import analog_runner as ar

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'mac-app' / 'scripts' / 'build_app.sh'
STAMP = 'Fri Dec 18 10:00:00 2026'


def test_process_start_time_on_macos_reads_ps(monkeypatch):
    seen = []

    def ps(argv, **kw):
        seen.append((argv, kw.get('env')))
        return SimpleNamespace(returncode=0, stdout='%s\n' % STAMP.replace(' 18 ', ' 18  '))
    monkeypatch.setattr(ar.sys, 'platform', 'darwin')
    monkeypatch.setattr(ar.subprocess, 'run', ps)
    assert ar.process_start_time(4242) == int(time.mktime(time.strptime(STAMP, '%a %b %d %H:%M:%S %Y')))
    assert seen[0][0] == ['/bin/ps', '-o', 'lstart=', '-p', '4242'] and seen[0][1]['LC_ALL'] == 'C'


def test_process_start_time_on_macos_no_such_process(monkeypatch):
    monkeypatch.setattr(ar.sys, 'platform', 'darwin')
    monkeypatch.setattr(ar.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=1, stdout=''))
    assert ar.process_start_time(4242) is None
    monkeypatch.setattr(ar.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=0, stdout='garbage\n'))
    assert ar.process_start_time(4242) is None


def test_process_names_reads_ps_for_the_mac_panel():
    seen = []

    def ps(argv, **kw):
        seen.append(argv)
        return SimpleNamespace(returncode=0, stdout='/sbin/launchd\n\n  /Applications/DJI Assistant 2.app/x  \n')
    assert ar.process_names(run=ps) == ['/sbin/launchd', '/Applications/DJI Assistant 2.app/x']
    assert seen == [['/bin/ps', '-axo', 'comm=']]

    def broken(*_a, **_k):
        raise OSError('no ps')
    assert ar.process_names(run=broken) == []


def analog_core():
    m = re.search(r'^ANALOG_CORE="([^"]+)"$', BUILD.read_text(encoding='utf-8'), re.MULTILINE)
    assert m, 'ANALOG_CORE missing in build_app.sh'
    return m.group(1).split()


def test_build_copies_the_panel_and_its_texts():
    text = BUILD.read_text(encoding='utf-8')
    assert 'rsync -a "$CORE/gui/ui/i18n" "$RES/upstream/gui/ui/"' in text
    core = analog_core()
    for part in ('gui/analog.py', 'gui/analog_channel.py', 'gui/analog_runner.py', 'shramko_goggles_link.py',
                 'gui/analog_channel_builtin.json', 'gui/analog_channel_builtin.json.sig'):
        assert part in core


def test_the_bundled_list_imports_the_panel_and_runs_the_hidden_entry(tmp_path):
    up = tmp_path / 'upstream'
    for part in analog_core():
        (up / part).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / part, up / part)
    shutil.copytree(ROOT / 'orchestrator', up / 'orchestrator')
    code = ('import sys; sys.path[:0] = [%r, %r]; from gui import analog, analog_channel, analog_runner; '
            'assert analog.AnalogApi and analog_channel.ChannelStore; print("ok")') % (str(up / 'orchestrator'), str(up))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert r.returncode == 0 and r.stdout.strip() == 'ok', r.stderr[-800:]
    # as analog_runner.program_command() starts it from a checkout or the Mac bundle (the script's folder on the path)
    r = subprocess.run([sys.executable, '-X', 'utf8', '-s', str(up / 'shramko_goggles_link.py'), '--analog-run'],
                       capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert r.returncode == 64, r.stderr[-800:]       # hidden_main: usage, nothing ran
