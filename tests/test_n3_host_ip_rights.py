"""#441 on a Windows that does not speak English: a missing right is told apart by the error's class, not by its text.

The real scripts of orchestrator/n3_adb.py run in the real PowerShell, with functions in front of them that stand in
for the network cmdlets (a function wins over a cmdlet of the same name): no adapter is read and none is changed.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import n3_adb  # noqa: E402

_REAL_ENSURE_HOST_IP = n3_adb.ensure_host_ip       # conftest stubs it in every test

FAKE_NET = r'''
function Get-CimInstance { [pscustomobject]@{ PNPDeviceID = 'USB\VID_2CA3&PID_0020&MI_00\6&1'; ConfigManagerErrorCode = 0
    GUID = '{11111111-1111-1111-1111-111111111111}' } }
function Get-NetAdapter { param([switch]$IncludeHidden)
    [pscustomobject]@{ InterfaceGuid = '{11111111-1111-1111-1111-111111111111}'; ifIndex = 7 } }
function Get-NetIPAddress { }
function New-NetIPAddress { %s }
'''
GERMAN_DENIED = "Write-Error -Message 'Zugriff verweigert' -Category PermissionDenied -ErrorAction Stop"
POLISH_DENIED = "Write-Error -Message 'Odmowa dostepu.' -Category PermissionDenied -ErrorAction Stop"
HRESULT_DENIED = "throw (New-Object System.UnauthorizedAccessException 'Hozzaferes megtagadva')"
GERMAN_OTHER = "Write-Error -Message 'Objekt nicht gefunden' -Category ObjectNotFound -ErrorAction Stop"


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows PowerShell')
@pytest.mark.parametrize('body, result, text', [
    (GERMAN_DENIED, 'DENIED', 'Zugriff verweigert'),
    (POLISH_DENIED, 'DENIED', 'Odmowa dostepu.'),
    (HRESULT_DENIED, 'DENIED', 'Hozzaferes megtagadva'),
    ("throw 'Access is denied.'", 'DENIED', 'Access is denied.'),
    (GERMAN_OTHER, 'ERROR', 'Objekt nicht gefunden'),
    ('', 'SET', ''),
], ids=['german', 'polish', 'hresult', 'english text', 'another error', 'set'])
def test_the_set_script_knows_a_missing_right_in_any_language(body, result, text):
    assert n3_adb._run_host_ip_ps(FAKE_NET % body + n3_adb._PS_HOST_IP_SET) == (result, text)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows PowerShell')
def test_the_status_script_names_its_own_failure():
    broken = FAKE_NET % '' + "function Get-NetAdapter { throw 'Klasse nicht registriert' }\n"
    assert n3_adb._run_host_ip_ps(broken + n3_adb._PS_HOST_IP_STATUS) == ('ERROR', 'Klasse nicht registriert')


def _run(monkeypatch, answers):
    lines, slept, asked = [], [], []

    def fake(script, timeout=60):
        asked.append(script)
        return answers.pop(0)
    monkeypatch.setattr(n3_adb.sys, 'platform', 'win32')
    monkeypatch.setattr(n3_adb, '_run_host_ip_ps', fake)
    return _REAL_ENSURE_HOST_IP(log=lines.append, sleeper=slept.append, wait_s=0.0), '\n'.join(lines), slept, asked


def test_one_failed_query_is_asked_again(monkeypatch):
    result, said, slept, asked = _run(monkeypatch, [('ERROR', 'RPC server busy'), ('HASIP', '')])
    assert result == 'HASIP' and 'RPC server busy' in said and slept == [1.0]
    assert asked == [n3_adb._PS_HOST_IP_STATUS] * 2


def test_a_second_failed_query_ends_the_start_and_sets_nothing(monkeypatch):
    result, said, _slept, asked = _run(monkeypatch, [('ERROR', 'RPC server busy'), ('ERROR', 'RPC server busy')])
    assert result == 'ERROR' and asked == [n3_adb._PS_HOST_IP_STATUS] * 2
    assert 'the start ends here' in said and 'Administrator' not in said


def test_another_error_is_not_blamed_on_rights(monkeypatch):
    result, said, _slept, _asked = _run(monkeypatch, [('NEEDS_IP', ''), ('ERROR', 'Objekt nicht gefunden')])
    assert result == 'ERROR' and 'Objekt nicht gefunden' in said
    assert 'Administrator' not in said                       # the log used to blame rights for every failure
