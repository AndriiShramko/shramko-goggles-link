"""analog/pin.py: the pinned release holds a version, a zip file name and its SHA-256."""
from analog import pin


def test_pin_has_release_zip_and_hash():
    assert pin.RELEASE == 'v0.3.1'
    assert pin.ZIP == 'analog-fpv-link-v0.3.1.zip'
    assert len(pin.SHA256) == 64
    assert all(c in '0123456789abcdef' for c in pin.SHA256)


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
