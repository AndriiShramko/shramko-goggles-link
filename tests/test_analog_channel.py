"""The analog channel (1.7.1 spec A0, A7 "Channel" and "Withdrawn"): signature, strict JSON, fields, serial, sticky
withdrawn, 24 h for Install, built-in copy texts only. No network: a fake urlopen; test keys from
tests/fixtures/analog/channel_kit.py, bound to the production key names."""
import importlib.util
import subprocess
import urllib.error
from pathlib import Path

import pytest

_KIT = Path(__file__).parent / 'fixtures' / 'analog' / 'channel_kit.py'
_spec = importlib.util.spec_from_file_location('analog_channel_kit', _KIT)
kit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kit)

T0 = 1_800_000_000.0
DAY = 24 * 3600
G3 = 'e3t_zv902'


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def _store(tmp_path, net, clock=None, builtin=None):
    from analog import channel as ch
    return ch.ChannelStore(tmp_path / 'channel', keys=kit.keys(), urlopen=net, clock=clock or Clock(),
                           builtin_path=builtin, ggl_version='1.7.1', adb_version=kit.ADB)


def _online(tmp_path, doc=None, label='mainpc', clock=None):
    """A store that accepted `doc` (default: serial 5) online; returns (store, net)."""
    net = kit.FakeNet()
    net.serve(kit.RAW, *kit.signed(doc if doc is not None else kit.channel(serial=5), label))
    st = _store(tmp_path, net, clock)
    view = st.refresh()
    assert view.source == 'online', st.errors
    return st, net


def _serve_both(net, data, sig):
    net.routes.clear()
    net.serve(kit.RAW, data, sig)
    net.serve(kit.JSD, data, sig)


def test_production_keys_are_the_contract_keys():
    from analog import channel as ch
    assert {k: v.hex() for k, v in ch.TRUSTED_KEYS.items()} == {
        'mainpc-2026-12': 'e0ccf3d058580853d959675e989da6e4b1081f663fe6afdb6ba32a33be1a3071',
        'laptop-2026-12': 'a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400'}
    assert ch.PERMANENT_SIGNERS == {'mainpc-2026-12'}
    assert all(v not in ch.TRUSTED_KEYS.values() for v in kit.keys().values())


def test_38460_both_cards_try_first(tmp_path):
    doc = kit.channel(serial=5)
    doc['firmwares'][0]['versions'][0]['modes'] = ['permanent', 'temporary']
    st, _ = _online(tmp_path, doc)
    g = st.cached().for_goggles(G3, '38460')
    assert g['known'] and g['fw_name'] == '01.00.1600'
    assert g['main']['version'] == 'v0.5.1-alpha'
    assert g['main']['cards'] == ['temporary', 'permanent']
    assert g['main']['startable'] is True and g['main']['can_download'] is True
    assert [(o['version'], o['cards']) for o in g['others']] == [('v0.5.2-alpha', ['temporary'])]


def test_32055_oneclick_listed_without_start_and_no_popen(tmp_path, monkeypatch):
    spawned = []

    def no_spawn(*a, **k):
        spawned.append(a)
        raise AssertionError('the channel must never spawn')

    monkeypatch.setattr(subprocess, 'Popen', no_spawn)
    st, _ = _online(tmp_path)
    g = st.cached().for_goggles(G3, '32055')
    assert g['known'] and g['fw_name'] == '01.00.1400'
    assert g['main']['version'] == 'v0.4.2-alpha' and g['main']['entry']['protocol'] == 'oneclick/1'
    assert g['main']['headline'] and g['main']['startable'] is False
    assert [o['version'] for o in g['others']] == ['v0.3.1-alpha']
    assert not any(o['startable'] for o in g['others'])
    assert spawned == []


def test_unknown_firmware_asks_to_tell_us(tmp_path):
    st, _ = _online(tmp_path)
    g = st.cached().for_goggles(G3, '99999')
    assert g == {'known': False, 'key': G3 + '/99999', 'fw_list': ['01.00.1600', '01.00.1400']}


def _bad_sig(case):
    data, sig = kit.signed(kit.channel(serial=6))
    if case == 'no_prefix':
        return kit.signed(kit.channel(serial=6), prefix=b'')
    if case == 'unknown_key':
        return kit.signed(kit.channel(serial=6), label='stranger')
    if case == 'edited_bytes':
        return data.replace(b'"serial": 6', b'"serial": 7'), sig
    if case == 'short_sig':
        return data, sig[:63]
    raise AssertionError(case)


@pytest.mark.parametrize('case', ['no_prefix', 'unknown_key', 'edited_bytes', 'short_sig'])
def test_bad_signature_keeps_the_cache(tmp_path, case):
    st, net = _online(tmp_path)
    _serve_both(net, *_bad_sig(case))
    view = st.refresh()
    assert (view.source, view.problem, view.serial) == ('cache', 'check_failed', 5)
    assert st.stored_serial() == 5
    assert [why for _h, why in st.errors] == ['signature', 'signature']


def _temporary_only(serial):
    doc = kit.channel(serial=serial)
    doc['firmwares'][0]['versions'][0]['modes'] = ['temporary']
    doc['firmwares'][0]['versions'].append(kit.version('v0.5.0-alpha', status='withdrawn'))   # permanent, withdrawn
    return doc


def test_good_signature_by_either_key_is_used(tmp_path):
    st, net = _online(tmp_path)
    _serve_both(net, *kit.signed(_temporary_only(6), label='laptop'))
    assert st.refresh().source == 'online' and st.stored_serial() == 6


def test_laptop_signed_channel_with_a_permanent_version_is_refused(tmp_path):
    net = kit.FakeNet()
    _serve_both(net, *kit.signed(kit.channel(serial=5), label='laptop'))
    st = _store(tmp_path, net)
    view = st.refresh()
    assert (view.source, view.problem) == (None, 'check_failed') and st.stored_serial() == 0
    assert [why for _h, why in st.errors] == ['signature', 'signature']
    _serve_both(net, *kit.signed(_temporary_only(5), label='laptop'))
    main = st.refresh().for_goggles(G3, '38460')['main']
    assert main['cards'] == ['temporary'] and st.stored_serial() == 5


def _strict(case):
    data = kit.dump(kit.channel(serial=6, **({'weight': float('nan')} if case == 'nan' else {})))
    if case == 'two_status_keys':
        data = data.replace(b'"status": "recommended"', b'"status": "old", "status": "recommended"', 1)
    elif case == 'bom':
        data = b'\xef\xbb\xbf' + data
    assert case != 'nan' or b'NaN' in data
    return kit.signed(data)


@pytest.mark.parametrize('case', ['two_status_keys', 'bom', 'nan'])
def test_lenient_json_is_refused_and_the_cache_used(tmp_path, case):
    st, net = _online(tmp_path)
    _serve_both(net, *_strict(case))
    view = st.refresh()
    assert (view.source, view.problem, view.serial) == ('cache', 'check_failed', 5)
    assert [why for _h, why in st.errors] == ['json', 'json'] and st.stored_serial() == 5


@pytest.mark.parametrize('case', ['lower', 'equal_other_bytes', 'eleven_digits'])
def test_serial_rollback_is_refused(tmp_path, case):
    st, net = _online(tmp_path)
    doc = {'lower': kit.channel(serial=4),
           'equal_other_bytes': kit.channel(serial=5, published='2026-12-14T00:00:00Z'),
           'eleven_digits': kit.channel(serial=12345678901)}[case]
    _serve_both(net, *kit.signed(doc))
    view = st.refresh()
    assert (view.source, view.problem, view.serial) == ('cache', 'check_failed', 5)
    assert [why for _h, why in st.errors] == ['serial', 'serial'] and st.stored_serial() == 5


def test_equal_serial_same_bytes_revalidates(tmp_path):
    clock = Clock()
    st, net = _online(tmp_path, clock=clock)
    clock.t = T0 + 2 * DAY
    assert st.cached().install_allowed is False
    view = st.refresh()
    assert view.source == 'online' and view.install_allowed is True and st.stored_serial() == 5


def test_contract_2_leaves_the_stored_serial(tmp_path):
    st, net = _online(tmp_path)
    _serve_both(net, *kit.signed(kit.channel(serial=99, contract=2)))
    view = st.refresh()
    assert (view.source, view.problem, view.serial) == ('cache', 'contract_newer', 5)
    assert st.stored_serial() == 5


def _bad_field(case):
    doc = kit.channel(serial=9)
    v = doc['firmwares'][0]['versions'][0]
    if case == 'zip_url':
        v['zip_url'] = 'https://example.com/releases/download/v1/x.zip'
    elif case == 'zip_url_dotdot':
        v['zip_url'] = kit.REL + '../x.zip'
    elif case == 'headline_121':
        v['headline'] = 'x' * 121
    elif case == 'limits_7':
        v['limits'] = ['line'] * 7
    elif case == 'notes_url':
        v['notes_url'] = 'https://github.com/AndriiShramko/other-repo/releases'
    elif case == 'size_text':
        v['zip_size'] = '123456'
    elif case == 'type':
        doc['type'] = 'something-else'
    return doc


@pytest.mark.parametrize('case', ['zip_url', 'zip_url_dotdot', 'headline_121', 'limits_7', 'notes_url',
                                  'size_text', 'type'])
def test_serial_is_stored_only_after_all_checks(tmp_path, case):
    st, net = _online(tmp_path)
    _serve_both(net, *kit.signed(_bad_field(case)))
    view = st.refresh()
    assert (view.source, view.problem, view.serial) == ('cache', 'check_failed', 5)
    assert [why for _h, why in st.errors] == ['field', 'field'] and st.stored_serial() == 5


def test_raw_fails_jsdelivr_is_used(tmp_path):
    net = kit.FakeNet({kit.RAW: urllib.error.URLError('blocked by a filter')})
    net.serve(kit.JSD, *kit.signed(kit.channel(serial=5)))
    st = _store(tmp_path, net)
    view = st.refresh()
    assert view.source == 'online' and view.serial == 5
    assert net.calls == [kit.RAW, kit.JSD, kit.JSD + '.sig']


def _offered_after_http_404(tmp_path, monkeypatch, net):
    """What the program would download when every fetch answers HTTP 404, and what it asked for."""
    try:
        from analog import channel as ch
    except ImportError:  # negative control only: PR #301's analog/panel.py (manifest with a pinned fallback)
        from analog import panel as analog
        monkeypatch.setattr(analog.urllib.request, 'urlopen', net)
        m = analog.AnalogApi(None, None)._manifest()
        return [m.get('url')], str(m)
    st = ch.ChannelStore(tmp_path / 'channel', keys=kit.keys(), urlopen=net, clock=Clock(), builtin_path=None,
                         ggl_version='1.7.1')
    view = st.refresh()
    offered = []
    for inc in ('38460', '32055'):
        g = view.for_goggles(G3, inc)
        for e in ([g.get('main')] + g.get('others', [])) if g['known'] else []:
            if e and e['can_download']:
                offered.append(e['zip_url'])
    return offered, '%s %s %s' % (view.source, view.problem, view.channel)


def test_http_404_never_falls_back_to_a_pinned_version(tmp_path, monkeypatch):
    net = kit.FakeNet()                     # every URL: HTTP 404
    offered, said = _offered_after_http_404(tmp_path, monkeypatch, net)
    assert offered == [], 'pinned fallback offered after HTTP 404: %s' % offered
    assert '0.3.1' not in said, 'pinned fallback offered after HTTP 404: %s' % said
    assert all('releases/latest' not in u for u in net.calls)
    assert said == 'None offline None'      # -> "this PC needs the internet once"


def test_withdrawn_is_sticky_across_a_later_channel(tmp_path):
    st, net = _online(tmp_path)
    x = kit.sha('v0.5.1-alpha')
    gone = kit.channel(serial=6)
    gone['firmwares'][0]['versions'][0]['status'] = 'withdrawn'
    gone['firmwares'][0]['versions'].insert(0, kit.version('v0.5.3-alpha'))
    _serve_both(net, *kit.signed(gone))
    assert st.refresh().for_goggles(G3, '38460')['main']['version'] == 'v0.5.3-alpha'
    assert x in st.withdrawn()
    _serve_both(net, *kit.signed(kit.channel(serial=7)))      # X re-listed as recommended by a later serial
    view = st.refresh()
    assert view.source == 'online' and view.serial == 7
    g = view.for_goggles(G3, '38460')
    shas = [e['zip_sha256'] for e in [g['main']] + g['others'] if e]
    assert x not in shas and g['main'] is None


def test_builtin_copy_gives_texts_only(tmp_path):
    builtin = tmp_path / 'builtin.json'
    doc = kit.channel(serial=3)
    doc['firmwares'][0]['versions'] = [kit.version('v0.6.0-alpha')]
    builtin.write_bytes(kit.dump(doc))
    net = kit.FakeNet()                     # both hosts fail, nothing cached
    st = _store(tmp_path, net, builtin=builtin)
    view = st.refresh()
    assert (view.source, view.problem) == ('builtin', 'offline')
    main = view.for_goggles(G3, '38460')['main']
    assert main['version'] == 'v0.6.0-alpha' and main['headline']
    assert main['can_download'] is False and main['cards'] == [] and main['startable'] is False
    assert view.install_allowed is False and view.downloads_allowed is False
    assert net.calls == [kit.RAW, kit.JSD]


def test_builtin_serial_is_the_floor(tmp_path):
    builtin = tmp_path / 'builtin.json'
    floor = kit.channel(serial=7)
    builtin.write_bytes(kit.dump(floor))
    net = kit.FakeNet()
    _serve_both(net, *kit.signed(kit.channel(serial=5)))      # an older signed channel replayed to a new user
    st = _store(tmp_path, net, builtin=builtin)
    assert st.refresh().source == 'builtin' and st.stored_serial() == 7
    _serve_both(net, *kit.signed(floor))                       # the very channel the release was built with
    assert st.refresh().source == 'online'


def test_cache_three_days_old_install_off_try_on(tmp_path):
    clock = Clock()
    st, net = _online(tmp_path, clock=clock)
    net.routes.clear()
    clock.t = T0 + 23 * 3600
    assert st.refresh().install_allowed is True
    clock.t = T0 + 3 * DAY
    view = st.refresh()
    assert (view.source, view.problem) == ('cache', 'offline')
    assert view.install_allowed is False and view.downloads_allowed is True
    main = view.for_goggles(G3, '38460')['main']
    assert main['cards'] == ['temporary'] and main['startable'] is True


def test_installed_withdrawn_is_removed_by_the_recommended_entry(tmp_path):
    # update 13.12 ~16:00: `remove_with` is gone; maintenance verbs run through the recommended menu-cli/1 entry,
    # else the cached package that installed (None here).
    x = kit.sha('v0.5.1-alpha')
    doc = kit.channel(serial=5)
    vs = doc['firmwares'][0]['versions']
    vs[0].update(status='withdrawn', reason='The picture freezes after two minutes.')
    vs.insert(0, kit.version('v0.5.3-alpha'))
    st, net = _online(tmp_path, doc)
    view = st.cached()
    iw = view.installed_withdrawn(G3, '38460', x)
    assert iw['reason'].startswith('The picture freezes') and iw['next_version'] == 'v0.5.3-alpha'
    assert iw['remover']['version'] == 'v0.5.3-alpha'
    assert view.installed_withdrawn(G3, '38460', kit.sha('v0.5.3-alpha')) is None
    for v in vs:
        v['status'] = 'withdrawn'
    _serve_both(net, *kit.signed(dict(doc, serial=6)))
    iw = st.refresh().installed_withdrawn(G3, '38460', x)
    assert iw['remover'] is None and iw['next_version'] is None
    assert st.cached().maintenance_entry(G3, '32055') is None          # oneclick/1 runs no maintenance verb
