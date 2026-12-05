"""The Turkish front end is opt-in and uses the same local host and event API."""
from urllib.parse import urlsplit

from gui import home

from test_gui_host import req, srv  # noqa: F401 - reuse the existing test server fixture


def test_turkish_window_is_opt_in(monkeypatch, srv):
    monkeypatch.delenv('SHRAMKO_LANG', raising=False)
    assert urlsplit(srv.url).query == ''
    about = home.HomeApi(None, None, version='1.6.0')
    assert 'Warranty' in about.about()['text'].title()

    monkeypatch.setenv('SHRAMKO_LANG', 'tr')
    assert urlsplit(srv.url).query == 'lang=tr'
    status, shell = req(srv, 'GET', srv.base + '?lang=tr')
    assert status == 200 and b'src="turkish.js"' in shell
    status, catalog = req(srv, 'GET', srv.base + 'turkish.js')
    assert status == 200 and 'Gözlük aranıyor' in catalog.decode('utf-8')
    assert 'hiçbir garanti' in about.about()['text']
    _, payload = req(srv, 'POST', srv.base + 'api/home/status', {'args': []})
    assert b'Ready.' in payload
