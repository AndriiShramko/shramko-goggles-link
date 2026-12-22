"""Lead 39, the adversary of 1.8.0 (data, network, CI): the report's e-mail and arguments.

F8: the copy of a report for a public GitHub issue carries `<email>` for the person's address even when the general
e-mail mask would catch only its end (`o'brien@...`, `a!b@...`, `user%x@...` pass the form check).
F12: on Linux and macOS report-contact.json is made with rights 0600 (Windows: %APPDATA% is the user's own).
F13: the phone's pairing code never reaches the report's argv."""
import json
import os
import stat

import pytest

import feedback as fb

CTX = fb.Ctx(salt=b'a' * 16)


# ---- F8 --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('addr,head', [
    ("o'brien.pilot@example.com", "o'brien"),
    ('jan.kowalski!fpv@example.com', 'jan.kowalski'),
    ('pilot.one%fpv@example.com', 'pilot.one'),
    ('first&last@example.com', 'first'),
])
def test_the_copy_for_an_issue_masks_the_whole_address_even_where_the_general_mask_sees_only_its_end(addr, head):
    assert fb.contact_ok(addr) and fb._EMAIL.sub('<email>', addr) != '<email>'    # the general mask leaves the head
    body = {'about': 'x', 'groups': [1, 5], 'note': '', 'contact': addr, 'message': 'it froze', 'diagnostics': {}}
    out = fb.issue_bytes(fb.render_body(body)).decode('utf-8')
    assert addr not in out and head not in out, out
    assert json.loads(out)['contact'] == '<email>'


# ---- F12 -------------------------------------------------------------------------------------------------------------

@pytest.mark.skipif(os.name == 'nt', reason='file rights 0600 exist on Linux and macOS only')
def test_the_kept_address_file_is_readable_by_its_owner_only(tmp_path):
    old = os.umask(0)                 # the rights come from the program, not from a strict umask of this shell
    try:
        settings_file = tmp_path / 'settings.json'
        assert fb.save_contact('pilot@example.com', settings_file)
        path = fb.contact_path(settings_file)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        path.chmod(0o644)             # an older file made by 1.8.0 before this change
        assert fb.save_contact('other@example.com', settings_file)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        os.umask(old)


def test_the_kept_address_file_is_written_with_its_rights(tmp_path, monkeypatch):
    """Every OS: save_contact asks for 0600 (what the file gets where the OS keeps such rights)."""
    seen = []
    real = fb._atomic_write
    monkeypatch.setattr(fb, '_atomic_write', lambda path, data, mode=None: (seen.append(mode), real(path, data, mode)))
    assert fb.save_contact('pilot@example.com', tmp_path / 'settings.json')
    assert seen == [0o600] and fb.load_contact(tmp_path / 'settings.json') == 'pilot@example.com'


# ---- F13 -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('argv', [
    ['--source', 'phone', '--phone-pairing', '482913'],
    ['--source', 'phone', '--phone-pairing=482913'],
    ['--source', 'phone', '--phone-pa', '482913'],
    ['--phone-pairing', '-482913', '--fps', '60'],
])
def test_the_phone_pairing_code_never_reaches_the_report(argv):
    out = fb.sanitise_argv(argv, CTX)
    assert not any('482913' in a for a in out), out
    assert any(a.endswith(fb.SECRET_MASK) for a in out), out
    assert out[:2] == argv[:2] or out[0].startswith('--phone-pa')


def test_other_phone_options_stay_as_they_were():
    out = fb.sanitise_argv(['--source', 'phone', '--phone-fps', '60', '--fps', '60'], CTX)
    assert out == ['--source', 'phone', '--phone-fps', '60', '--fps', '60']
