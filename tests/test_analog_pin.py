"""analog/pin.py: the pinned release holds a version, a zip file name, its SHA-256, and a file check."""
from analog import pin


def test_pin_names_the_published_release():
    assert pin.RELEASE == 'v0.3.1-alpha'
    assert pin.ZIP == 'analog-v0.3.1-alpha.zip'
    assert pin.SHA256 == 'b3f54fe6d99ab7f2293df9c8b3fdf67b12b113417a621d14653c206d7bf0644e'
    assert pin.ok() is True


def test_pin_ok_false_with_placeholder_hash(monkeypatch):
    monkeypatch.setattr(pin, 'SHA256', '0' * 64)
    assert pin.ok() is False


def test_pin_ok_true_with_real_hash(monkeypatch):
    monkeypatch.setattr(pin, 'SHA256', 'a' * 64)
    assert pin.ok() is True


def test_pin_ok_false_with_empty_release(monkeypatch):
    monkeypatch.setattr(pin, 'RELEASE', '')
    assert pin.ok() is False


def test_pin_ok_false_with_empty_zip(monkeypatch):
    monkeypatch.setattr(pin, 'ZIP', '')
    assert pin.ok() is False


def test_verify_accepts_the_pinned_file(tmp_path, monkeypatch):
    p = tmp_path / pin.ZIP
    p.write_bytes(b'the release zip')
    monkeypatch.setattr(pin, 'SHA256', pin.sha256_file(p))
    assert pin.verify(str(p)) is True


def test_verify_refuses_a_changed_byte(tmp_path, monkeypatch):
    p = tmp_path / pin.ZIP
    p.write_bytes(b'the release zip')
    monkeypatch.setattr(pin, 'SHA256', pin.sha256_file(p))
    data = bytearray(p.read_bytes())
    data[0] ^= 1
    p.write_bytes(bytes(data))
    assert pin.verify(str(p)) is False


def test_verify_refuses_a_missing_file(tmp_path):
    assert pin.verify(str(tmp_path / 'missing.zip')) is False


def test_verify_refuses_with_placeholder_hash(tmp_path, monkeypatch):
    p = tmp_path / pin.ZIP
    p.write_bytes(b'the release zip')
    monkeypatch.setattr(pin, 'SHA256', '0' * 64)
    assert pin.verify(str(p)) is False
