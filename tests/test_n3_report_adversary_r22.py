"""Review 22 (device-safety adversary) of lane n3-a: holes found in 4aa3e94, one test each.

Fake adb and a local fake socket only; nothing here reaches USB, a real adb server or goggles.
"""
import re
import socket
import threading

import n3_report as nr
from test_n3_report import G3_LIKE, N3_USB, SERIAL, N3Adb, _run


# F1: a phone with USB debugging (or any non-N3 adb device) listed alone while an N3 sits on USB without adb.
def test_a_device_whose_model_does_not_name_an_n3_gets_only_the_model_read(tmp_path):
    answers = dict(G3_LIKE, **{'getprop ro.product.device': 'sunfish\n'})
    r = _run(rows=[('PHONE0001', 'device', 'product:sunfish model:Pixel_4a device:sunfish transport_id:3')],
             answers=answers, tmp_path=tmp_path)
    assert r.adb.calls == ['getprop ro.product.device']
    assert r.rc == 1 and r.path is None
    assert any('sunfish' in s and 'Nothing more was read' in s for s in r.said)


# F2: an adb server of another program (another version) must not be killed and restarted by our `adb devices`.
def _run_with_server(monkeypatch, tmp_path, running, mine):
    monkeypatch.setattr(nr, 'adb_server_version', lambda *a, **k: running)
    monkeypatch.setattr(nr, 'client_version', lambda *a, **k: mine)
    adb = N3Adb([(SERIAL, 'device', 'transport_id:4')])
    said = []
    ctx = {'arch': 'aarch64', 'sums': {}, 'need_kb': 5000, 'tmp_kb': 1024, 'known_builds': {}}
    rc, path = nr.run(N3_USB, lambda: adb, lambda q: 'y', said.append, '1.5.0-test', ctx=ctx, folder=tmp_path, now=0)
    return rc, path, adb, said


def test_a_running_adb_server_of_another_version_is_left_alone(monkeypatch, tmp_path):
    rc, path, adb, said = _run_with_server(monkeypatch, tmp_path, running=39, mine=41)
    assert adb.listed == 0 and adb.calls == []
    assert rc == 1 and path is None
    assert any('leaves it alone' in s for s in said)


def test_the_same_version_or_no_server_goes_on(monkeypatch, tmp_path):
    for running in (41, None):
        rc, path, adb, said = _run_with_server(monkeypatch, tmp_path, running=running, mine=41)
        assert adb.listed == 1 and rc == 0 and path is not None


def test_server_version_is_read_with_host_version_only():
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    got = []

    def serve():
        c, _ = srv.accept()
        got.append(c.recv(64))
        c.sendall(b'OKAY00040029')
        c.close()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    assert nr.adb_server_version(port) == 41
    t.join(5)
    srv.close()
    assert got == [b'000chost:version']
    assert nr.adb_server_version(port) is None      # nothing listens any more


# F3: terminal escape sequences in device output must not reach the console or the file raw.
def test_terminal_escapes_from_the_device_never_reach_the_screen_or_the_file(tmp_path):
    evil = '\x1b]0;owned\x07\x1b[2J\x9b31m'
    answers = dict(G3_LIKE, **{'getenforce': 'Enforcing%s\n' % evil, 'uname -a': 'Linux %s aarch64\n' % evil})
    r = _run(answers=answers, tmp_path=tmp_path)
    assert r.rc == 0
    text = r.path.read_text(encoding='utf-8')
    for ch in '\x1b\x07\x9b':
        assert ch not in text
        assert not any(ch in s for s in r.said)


# -- minors of review 22, closed by lead 22's brief (brief22-n3-minors) ---------------------------------------------

def _verdicts(text):
    return {m.group(1): m.group(2) for m in re.finditer(r'^\s*\d+\. (\S+)\s+(.+)$', text, re.M)}


# m2: a read that failed (adb timeout, adb error, empty answer) is "unknown" with the reason, never "differs".
def test_a_failed_read_is_unknown_with_the_reason_never_differs(tmp_path):
    answers = dict(G3_LIKE, **{'mount': 'error: device offline\n',
                               'getprop init.svc.dji_glasses': 'adb timed out after 20 s',
                               'ls -la /system/bin/dji_glasses': ''})
    r = _run(answers=answers, tmp_path=tmp_path)
    text = r.path.read_text(encoding='utf-8')
    v = _verdicts(text)
    for key in ('vendor_dm', 'vendor_ro', 'acct', 'glasses_svc', 'glasses_bin'):
        assert v[key] == 'unknown', (key, v[key])
    assert 'read failed: error: device offline' in text and 'read failed: adb timed out after 20 s' in text
    assert 'read failed: empty answer' in text


def test_a_failed_model_read_stops_with_the_reason(tmp_path):
    answers = dict(G3_LIKE, **{'getprop ro.product.device': 'adb timed out after 20 s'})
    r = _run(answers=answers, tmp_path=tmp_path)
    assert r.adb.calls == ['getprop ro.product.device'] and r.rc == 1 and r.path is None
    assert any('gave no answer of the device' in s and 'timed out' in s for s in r.said)
