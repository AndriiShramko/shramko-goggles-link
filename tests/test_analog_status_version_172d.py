"""172-d F5: the installed version shown with no install record on this PC (G8 live status, 14.12.2026, K2).

The live `status` reply (fixtures/analog/status_live_ours_172d.json): top-level `version` v0.5.4-alpha is the package that
ran the status, `pinned_bundle` 0.3.0-dev-f5042f0 is tinkerglass' bundle, `ours` is true.
"""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

from analog.panel import AnalogApi

FIX = Path(__file__).resolve().parent / 'fixtures' / 'analog' / 'status_live_ours_172d.json'


def _read(fin):
    me = SimpleNamespace(_view=None, _packages=SimpleNamespace(installed=lambda: {}))
    return AnalogApi._status_read(me, {'key': 'k', 'device': 'd', 'incremental': 'i'}, fin)


def test_ours_package_shows_its_own_version_not_the_tinkerglass_bundle():
    fin = json.loads(FIX.read_text(encoding='utf-8'))
    assert fin['ours'] is True and fin['pinned_bundle'] == '0.3.0-dev-f5042f0'
    r = _read(fin)
    assert r['ours_pkg'] is True and r['installed_version'] == 'v0.5.4-alpha'


def test_not_said_or_not_ours_keeps_the_old_fallback():
    fin = json.loads(FIX.read_text(encoding='utf-8'))
    for ours in (None, False):
        f = copy.deepcopy(fin)
        if ours is None:
            f.pop('ours')
            f['result'].pop('ours', None)
        else:
            f['ours'] = ours
        assert _read(f)['installed_version'] == '0.3.0-dev-f5042f0'
