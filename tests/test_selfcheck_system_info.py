"""#57: --selfcheck prints three INFO lines for the tester's report — the program version, the
Windows version/build and the graphics adapter names. Read-only and PC side only, nothing is sent
to the goggles. The OS/GPU queries are faked here (the way fake_pnp.py fakes the PnP lists), so the
tests pass without goggles and without touching the real system."""
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tests'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import deploy_goggles3 as dg  # noqa: E402
import eyepiece_pc  # noqa: E402
import goggles_usb  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import winpnp  # noqa: E402

FAKE_GPU = ['NVIDIA GeForce RTX 3050 Laptop GPU', 'Intel(R) UHD Graphics']


def test_selfcheck_system_info_returns_the_three_lines(monkeypatch):
    monkeypatch.setattr(sl.platform, 'platform', lambda: 'Windows-11-10.0.22631-SP0')
    monkeypatch.setattr(winpnp, 'display_adapters', lambda with_ids=False: list(FAKE_GPU))
    lines = sl.selfcheck_system_info()
    assert lines[0] == 'INFO  program version: %s' % sl.__version__
    assert 'INFO  Windows: Windows-11-10.0.22631-SP0' in lines
    gpu = [ln for ln in lines if ln.startswith('INFO  graphics adapters:')]
    assert len(gpu) == 1
    assert 'NVIDIA GeForce RTX 3050 Laptop GPU' in gpu[0] and 'Intel(R) UHD Graphics' in gpu[0]


def test_a_failed_query_is_an_info_line_never_a_fail(monkeypatch):
    # #57 rules: a failure to read any of these is an INFO line, never a FAIL, and never stops the check
    def boom(*a, **k):
        raise RuntimeError('query unavailable')
    monkeypatch.setattr(sl.platform, 'platform', boom)
    monkeypatch.setattr(winpnp, 'display_adapters', boom)
    lines = sl.selfcheck_system_info()
    assert len(lines) == 3 and all(ln.startswith('INFO') for ln in lines)
    assert not any('FAIL' in ln for ln in lines)


@pytest.mark.skipif(os.name != 'nt',
                    reason='the full --selfcheck run is exercised on Windows, as its other tests are')
def test_selfcheck_prints_the_three_lines_in_its_output(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setitem(winpnp.SELECT, 'port', None)
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: [])
    monkeypatch.setattr(winpnp, 'display_adapters', lambda with_ids=False: list(FAKE_GPU))
    monkeypatch.setattr(sl.platform, 'platform', lambda: 'Windows-11-10.0.22631-SP0')
    monkeypatch.setattr(eyepiece_pc, 'find_ffmpeg', lambda: 'ffmpeg-simulated')
    monkeypatch.setattr(sl.subprocess, 'run',
                        lambda *a, **k: types.SimpleNamespace(stdout='libx264\nadb 1.0.41\n'))
    monkeypatch.setattr(dg, 'find_adb', lambda: 'adb-simulated')
    monkeypatch.setattr(dg, 'MODS', [])
    for m in ('natartos_loader.so', 'eyepiece_bridge', 'inject.sh'):
        (tmp_path / m).write_text('x')
    monkeypatch.setattr(dg, 'DIST', tmp_path)
    monkeypatch.setattr(sl, 'play360_gl_ready', lambda timeout=None: 'ok (simulated)')
    monkeypatch.setattr(goggles_usb, 'libusb0_dlls', lambda: [])
    assert sl.selfcheck() == 0
    lines = capsys.readouterr().out.splitlines()
    assert 'INFO  program version: %s' % sl.__version__ in lines
    assert 'INFO  Windows: Windows-11-10.0.22631-SP0' in lines
    assert any('graphics adapters' in ln and 'NVIDIA GeForce RTX 3050' in ln for ln in lines)