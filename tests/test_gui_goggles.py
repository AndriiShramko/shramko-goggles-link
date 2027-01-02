"""Train GUI lane B, stage B1: the Goggles table (gui/goggles.py devices / select).

Two DJI devices with the same USB id 2CA3:0020 on synthetic PnP nodes: our Goggles 3 in stock mode and our Integra as
it really shows (bus name e3t-<serial>, RNDIS + mass storage + bulk), plus a named N3. Rows are told apart by the bus
name; the path column is the launcher's own `device_profiles.dispatch` with the flag; the N3 is refused. Read only:
the table and the selection never open a device, bind a driver, run adb or start a session.
"""
import pytest

import device_profiles
import winpnp
from fake_pnp import PREFIX, node, stock_mode
from gui import jsapi as js

G3_BUS = 'Goggles3-753XN9N702FSPF'
INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'          # what our Integra reports on USB (live 2026-12-04, lane-b.md B0)
N3_BUS = 'GogglesN3-FAKE01'


def integra_nodes(inst_tail='6&2B1C3D4&0&3', bus=INTEGRA_BUS, tag='b2'):
    """The Goggles 2 / Integra layout: MI_00 RNDIS, MI_02 mass storage, bulk MI_03..07. Windows handed the serial id
    to the device that enumerated first, so this one has a '&' id: only the bus name tells it apart (D9)."""
    parent = f'{PREFIX}\\{inst_tail}'
    return [node(parent, 'USB Composite Device', bus),
            node(f'{PREFIX}&MI_00\\7&{tag}&0&0000', 'Remote NDIS based Internet Sharing Device', service='rndis',
                 parent=parent, cls='Net'),
            node(f'{PREFIX}&MI_02\\7&{tag}&0&0002', 'USB Mass Storage Device', service='USBSTOR', parent=parent,
                 cls='DiskDrive')] + [
        node(f'{PREFIX}&MI_{mi:02d}\\7&{tag}&0&{mi:04d}', 'BULK Interface', service='libusb0_device', parent=parent)
        for mi in (3, 4, 5, 6, 7)]


def two_devices():
    return stock_mode('753XN9N702FSPF', G3_BUS, 'a1') + integra_nodes()


class FakeSession:
    """Records every run_session; the real one is lane A's gui/stream.Session."""

    def __init__(self, result=None, busy=False):
        self.calls, self.result, self._busy = [], result, busy

    def run_session(self, kind, options):
        self.calls.append((kind, list(options)))
        return self.result if self.result is not None else js.ok(kind=kind)

    def clean_stop(self, reason):
        self.calls.append(('clean_stop', reason))
        return js.ok(clean=True, text='')

    def busy(self):
        return self._busy


class Bus:
    def __init__(self):
        self.last, self.events = {}, []

    def emit(self, name, payload):
        self.last[name] = payload
        self.events.append((name, payload))


def make_api(nodes=None, session=None, **kw):
    from gui.goggles import GogglesApi
    session = session or FakeSession()
    pnp = (lambda: winpnp.dji_devices(nodes)) if nodes is not None else None
    kw.setdefault('opener', lambda url: True)     # u161-ux: tests never open a real browser
    kw.setdefault('flat_wait_s', 0.3)
    return GogglesApi(session, Bus().emit, pnp=pnp, **kw), session


@pytest.fixture
def read_only(monkeypatch):
    """Every step that could open, bind or talk to a device raises; usb_nodes gives the synthetic list."""
    import deploy_goggles3
    import goggles_usb

    def boom(*a, **k):
        raise AssertionError('the table touched a device')
    for mod, name in ((winpnp, 'bind_winusb'), (winpnp, 'run_elevated'), (winpnp, 'close_dji_assistant'),
                      (goggles_usb, 'detect'), (goggles_usb, 'enable')):
        if hasattr(mod, name):
            monkeypatch.setattr(mod, name, boom)
    monkeypatch.setattr(goggles_usb.Goggles, 'open', boom)
    monkeypatch.setattr(deploy_goggles3.Adb, '__init__', boom)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    nodes = two_devices() + stock_mode('N3SERIAL01', N3_BUS, 'c3')
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: list(nodes))
    return nodes


def test_two_same_id_devices_are_two_rows_by_bus_name(read_only):
    from gui.goggles import BRIDGE_MODEL, GogglesApi
    session = FakeSession()
    api = GogglesApi(session, Bus().emit)                 # the default path: winpnp.dji_devices() over usb_nodes()
    res = api.devices()
    assert res['ok'] is True
    rows = {r['bus_name']: r for r in res['devices']}
    assert list(rows) == [G3_BUS, INTEGRA_BUS, N3_BUS]
    g3, integra, n3 = rows[G3_BUS], rows[INTEGRA_BUS], rows[N3_BUS]
    assert (g3['model'], g3['path'], g3['supported'], g3['experimental']) == ('DJI Goggles 3', 'receiver', True, False)
    # u161-ux S1 item 3: the Integra (e3t-<serial>, the bridge layout) is supported, no experimental label
    assert (integra['model'], integra['path'], integra['supported'], integra['experimental']) == \
        (BRIDGE_MODEL, 'bridge', True, False)
    assert integra['code'] is None and g3['code'] == 'zv902'
    assert (n3['model'], n3['path'], n3['supported']) == ('DJI Goggles N3', 'refused', False)
    assert all(r['state'] == 'connected' and r['selected'] is False for r in rows.values())
    assert session.calls == []


def test_path_column_is_the_launchers_dispatch(read_only):
    api, _ = make_api()
    for row, dev in zip(api.devices()['devices'], winpnp.dji_devices()):
        assert row['path'] == device_profiles.dispatch(dev['code'], dev['verdict'], experimental=True)


def test_named_integra_and_goggles2_rows():
    nodes = integra_nodes('6&AA&0&1', 'DJI Goggles Integra-1A2B', 'd4') + integra_nodes('6&BB&0&2', 'Goggles2-9F8E', 'e5')
    api, _ = make_api(nodes)
    rows = api.devices()['devices']
    assert [(r['model'], r['code'], r['path']) for r in rows] == [
        ('DJI Goggles Integra', 'zv901', 'bridge'), ('DJI Goggles 2', 'zv900', 'bridge')]


def test_select_by_bus_name_and_the_launcher_picks_that_one(read_only):
    api, session = make_api()
    assert api.select('Goggles3')['error']['code'] == 'unknown'            # a prefix is not a row
    assert api.select('USB\\VID_2CA3&PID_0020')['error']['code'] == 'unknown'
    assert api.select(INTEGRA_BUS) == js.ok(bus_name=INTEGRA_BUS)
    rows = {r['bus_name']: r for r in api.devices()['devices']}
    assert rows[INTEGRA_BUS]['selected'] and not rows[G3_BUS]['selected']
    assert api.devices()['selected'] == INTEGRA_BUS
    nodes = read_only
    # the launcher's own choice by that name (winpnp.pick_device, used by --goggles) is that device, not the other
    assert winpnp.pick_device(nodes, bus_name=INTEGRA_BUS)['bus_name'] == INTEGRA_BUS
    assert winpnp.pick_device(nodes, bus_name=G3_BUS)['bus_name'] == G3_BUS
    assert api.select('') == js.ok(bus_name=None) and api.devices()['selected'] is None
    assert session.calls == []


def test_a_drone_is_a_refused_row_and_never_chosen_for_the_bridge():
    nodes = stock_mode('DRONE1', 'Avata2-ABC', 'f6') + integra_nodes()
    api, session = make_api(nodes)
    rows = {r['bus_name']: r for r in api.devices()['devices']}
    assert rows['Avata2-ABC']['path'] == 'refused' and rows['Avata2-ABC']['kind'] == 'other'
    assert api.start_bridge(True)['ok'] is True
    assert session.calls == [('bridge', ['--experimental-bridge'])]   # one goggles: the launcher chooses as on the console


def test_driver_problem_and_service_mode_states():
    from fake_pnp import adb_mode
    nodes = adb_mode('753XN9N702FSPF', G3_BUS, 'a1') + integra_nodes()
    nodes[-1]['problem'] = 28
    api, _ = make_api(nodes)
    states = {r['bus_name']: r['state'] for r in api.devices()['devices']}
    assert states == {G3_BUS: 'service mode', INTEGRA_BUS: 'driver problem (code 28)'}


def test_a_usb_list_failure_is_a_calm_error():
    from gui.goggles import GogglesApi

    def broken():
        raise OSError('SetupDi failed')
    api = GogglesApi(FakeSession(), Bus().emit, pnp=broken)
    assert api.devices()['error']['code'] == 'failed'
    assert api.select(G3_BUS)['error']['code'] == 'failed'


def test_the_host_builds_this_class_as_session_emit():
    from gui import host
    from gui.goggles import GogglesApi
    bus = host.Bus()
    api = host.lane_handler('goggles', 'GogglesApi', FakeSession(), bus)
    assert type(api) is GogglesApi and api._bus is bus
    assert js.public_methods(GogglesApi) == js.public_methods(js.GogglesApi)   # no method JS could call beyond the contract


def test_devices_carry_the_notices_byte_for_byte():
    import bridge_goggles2
    import n3_report
    res = make_api([])[0].devices()
    assert res['devices'] == []
    assert res['bridge_notice'] == bridge_goggles2.EXPERIMENTAL_NOTICE
    assert res['virtual_flight'] == bridge_goggles2.VIRTUAL_FLIGHT_HINT
    assert res['n3_consent'] == n3_report.CONSENT


# -- the spec block and the two screens ---------------------------------------------------------------------

def test_spec_lists_gui_goggles_in_lane_bs_marked_block(tmp_path):
    from pathlib import Path

    from test_spec_hiddenimports import _spec_hiddenimports
    assert 'gui.goggles' in set(_spec_hiddenimports(tmp_path))
    spec = (Path(__file__).resolve().parents[1] / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    block = spec.split('# --- lane B: gui modules ---\n', 1)[1].split('# --- end lane B ---', 1)[0]
    assert block == "hiddenimports += ['gui.goggles']\n"


@pytest.mark.parametrize('screen', ['goggles', 'video360'])
def test_screens_call_only_contract_methods_and_never_inject_markup(screen):
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'screens' / (screen + '.html')).read_text(encoding='utf-8')
    called = set(re.findall(r'api\.(\w+)\.(\w+)\(', html))
    allowed = {('goggles', m) for m in js.public_methods(js.GogglesApi)} | {('home', 'status'), ('home', 'stop')}
    if screen == 'goggles':
        allowed |= {('home', 'monitors')}                # 1101-n3: the N3 card's choice of the screen (read only)
        allowed |= {('home', 'uninstall'), ('home', 'restore_usb')}      # 1.10.4: the card "Remove this program"
    assert called and called <= allowed
    assert 'innerHTML' not in html                       # bus names and texts from Python go in as textContent only
    assert '#scr-%s ' % screen in html and 'ggl.on(' in html
    if screen == 'goggles':
        assert "start_bridge($('gg-risk').checked === true)" in html and "n3_report($('gg-n3ack').checked === true)" in html
        # 172-n3: the experimental N3 picture is wired to the contract method and gated by its own consent box;
        # 181-n3: and by the firmware pick, which goes along to the backend gate
        # 1101-n3: and by the picked screen, null while the card shows no choice
        assert "n3_stream($('gg-n3streamack').checked === true, fw, mon)" in html
        assert "const mon = $('gg-n3monbox').hidden ? null : $('gg-n3mon').value || null;" in html
    else:
        assert "watch('deovr')" in html and 'api.goggles.pose()' in html


# -- 172-n3: the experimental N3 picture from the window --------------------------------------------------------

def test_n3_stream_needs_the_consent_box_first():
    # neg control: GogglesApi.n3_stream does not exist on origin/main
    api, session = make_api([])
    res = api.n3_stream(False)
    assert res['ok'] is False and res['error']['code'] == 'risk_not_accepted'
    res = api.n3_stream(None)
    assert res['ok'] is False and res['error']['code'] == 'risk_not_accepted'
    assert session.calls == []                              # nothing was started


def test_n3_stream_runs_the_existing_stream_flag():
    import shramko_goggles_link as sl
    api, session = make_api([])
    res = api.n3_stream(True, '01.00.0900')
    assert res['ok'] is True
    # exactly the flag the console uses (--experimental-n3-stream) plus the picked firmware: no new device command
    assert session.calls == [('n3_stream', [sl.N3_STREAM_FLAG, '--n3-firmware=01.00.0900'])]
    assert sl.N3_STREAM_FLAG == '--experimental-n3-stream'


# -- 181-n3 (bug B-063): the firmware pick in the window; nothing starts before the gate says yes ---------------------

def test_n3_stream_without_a_firmware_pick_starts_nothing():
    # neg control: on origin/train-181 n3_stream(True) started the session with no firmware at all
    api, session = make_api([])
    for args in ((True,), (True, None), (True, ''), (True, '   ')):
        res = api.n3_stream(*args)
        assert res['ok'] is False and res['error']['code'] == 'n3_firmware_missing', args
        assert 'Settings > About' in res['error']['text'] and 'DJI Assistant 2' in res['error']['text']
    assert session.calls == []


def test_n3_stream_refuses_a_blocked_pick_and_offers_the_help_page():
    api, session = make_api([])
    for fw in ('01.00.1100', '01.00.11.00', '01.00.1300', '01.00.0600', '01.00.0500'):
        res = api.n3_stream(True, fw)
        assert res['ok'] is False and res['error']['code'] == 'n3_firmware_blocked', fw
        assert res.get('help') is True                       # the window shows the help-page button
        assert 'crashed Windows' in res['error']['text']
    assert '01.00.1100' in api.n3_stream(True, '01.00.11.00')['error']['text']   # the canonical number is named
    for fw in ('other', '01.00.1000', 'not a number'):
        res = api.n3_stream(True, fw)
        assert res['error']['code'] == 'n3_firmware_blocked' and res.get('help') is True, fw
        assert '01.00.0900 or 01.00.0400' in res['error']['text']
    assert session.calls == []                                # nothing was sent: no session started


def test_n3_stream_passes_an_allowed_pick_on_as_the_canonical_number():
    import shramko_goggles_link as sl
    api, session = make_api([])
    assert api.n3_stream(True, '01.00.04.00')['ok'] is True
    assert session.calls == [('n3_stream', [sl.N3_STREAM_FLAG, '--n3-firmware=01.00.0400'])]


def test_n3_stream_passes_the_picked_monitor_on():
    # 1101-n3 (OpenN3Display lets the person pick the monitor); neg control: n3_stream took no monitor in 1.10.0
    import shramko_goggles_link as sl
    for picked in ('1', '0', '12'):
        api, session = make_api([])
        assert api.n3_stream(True, '01.00.0900', picked)['ok'] is True
        assert session.calls == [('n3_stream', [sl.N3_STREAM_FLAG, '--n3-firmware=01.00.0900', '--monitor=' + picked])]


@pytest.mark.parametrize('bad', [None, '', ' ', '1 ', '-1', '1.0', 'DISPLAY1', '1 --stop', '1\n', '\u0661', '1234', 1, True, ['1']])
def test_n3_stream_drops_a_monitor_that_is_not_a_row_id(bad):
    # no pick, or anything but a short number: exactly the options of a start without a choice, nothing added
    import shramko_goggles_link as sl
    api, session = make_api([])
    assert api.n3_stream(True, '01.00.0900', bad)['ok'] is True
    assert session.calls == [('n3_stream', [sl.N3_STREAM_FLAG, '--n3-firmware=01.00.0900'])]


def test_a_picked_monitor_opens_no_gate():
    api, session = make_api([])
    assert api.n3_stream(False, '01.00.0900', '1')['error']['code'] == 'risk_not_accepted'
    assert api.n3_stream(True, '', '1')['error']['code'] == 'n3_firmware_missing'
    assert api.n3_stream(True, '01.00.1100', '1')['error']['code'] == 'n3_firmware_blocked'
    assert session.calls == []


def test_n3_firmware_help_opens_the_firmware_page():
    import n3_firmware
    from gui import goggles as gg
    opened = []
    api, session = make_api([], page_opener=lambda url: opened.append(url) or True)
    res = api.n3_firmware_help()
    assert res['ok'] is True and opened == [gg.N3_FIRMWARE_URL]
    assert gg.N3_FIRMWARE_URL == n3_firmware.REPO + '/blob/main/' + n3_firmware.GATE_DOC
    assert session.calls == []
    api, _ = make_api([], page_opener=lambda url: False)
    assert api.n3_firmware_help()['error']['code'] == 'no_browser'


N3_GATE_KEYS = ('goggles.n3_which_firmware', 'goggles.n3_firmware', 'goggles.n3_choose_firmware',
                'goggles.n3_another_firmware', 'goggles.n3_firmware_help_page', 'py.goggles.n3_firmware_ask',
                'py.goggles.n3_firmware_blocked', 'py.goggles.n3_firmware_other')


def test_every_window_language_has_the_firmware_gate_texts():
    # 181-n3: the picker and the gate texts in all 14 window languages, not the English fallback; {fw} kept
    import json
    from pathlib import Path
    files = sorted((Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n').glob('*.json'))
    assert len(files) == 16
    en = json.loads(files[[p.stem for p in files].index('en')].read_text(encoding='utf-8'))
    for p in files:
        t = json.loads(p.read_text(encoding='utf-8'))
        for k in N3_GATE_KEYS:
            assert t.get(k), (p.stem, k)
            if p.stem != 'en' and k not in ('goggles.n3_firmware',):
                assert t[k] != en[k], (p.stem, k)                   # translated, not English copied in
        assert '{fw}' in t['py.goggles.n3_firmware_blocked'], p.stem
        for k in ('goggles.n3_which_firmware', 'py.goggles.n3_firmware_blocked', 'py.goggles.n3_firmware_other'):
            assert '01.00.0900' in t[k] and '01.00.0400' in t[k], (p.stem, k)


RISK_KEY = 'goggles.this_turns_on_root_adb_on_the_n3'


def test_the_n3_risk_note_tells_the_truth_in_every_language():
    # Lead decision 1 (review 39, High): the risk note must say plainly, in every window language, that root is
    # opened on the goggles. 1101-n3: since 1.8.7 that is root adb over the USB cable (n3_transport.
    # enable_developer_access), not a command channel, and Stop does not end it (on_stop undoes nothing there; the
    # USB composition is not persisted), so the note says it stays on until the goggles are switched off and on.
    # English, the note the rules are written against, also names the copied receiver, its folder, the paused
    # screen, what Stop does, the driver question of Windows, and that nothing starts at boot.
    import json
    from pathlib import Path
    files = sorted((Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'i18n').glob('*.json'))
    assert len(files) == 16
    for p in files:
        note = json.loads(p.read_text(encoding='utf-8'))[RISK_KEY]
        assert 'root' in note.lower() and 'adb' in note.lower(), p.stem          # root adb is named, not hidden
    en = json.loads((files[[q.stem for q in files].index('en')]).read_text(encoding='utf-8'))[RISK_KEY]
    low = en.lower()
    assert 'developer access (root adb)' in low and 'over the usb cable' in low
    assert 'a small receiver is copied into their temporary folder' in low
    assert 'the dji screen is paused' in low
    assert 'nothing is written to the system area' in low
    assert 'stop brings the dji screen back and removes the receiver' in low
    assert 'stays on until you switch the goggles off and on' in low   # Stop does not close it
    assert 'closes the root' not in low
    assert 'usb driver' in low and 'only dji device on usb' in low
    assert 'nothing starts when the goggles are switched on' in low   # nothing at boot
    # the HTML default card carries the same truthful note
    html = (Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'screens' / 'goggles.html').read_text(encoding='utf-8')
    assert 'turns on developer access (root adb) in the goggles' in html


def test_the_screen_asks_the_firmware_before_the_n3_start():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / 'gui' / 'ui' / 'screens' / 'goggles.html').read_text(encoding='utf-8')
    assert '<select id="gg-n3fw"' in html
    for fw in ('01.00.0900', '01.00.0400', '01.00.1100'):
        assert '<option value="%s">' % fw in html
    assert '<option value="" data-i18n="goggles.n3_choose_firmware">' in html   # no pick = empty value
    assert "!$('gg-n3fw').value" in html                       # the start button stays off without a pick
    assert 'if (!fw) return;' in html
    assert 'r.help' in html and 'api.goggles.n3_firmware_help()' in html


def test_n3_stream_is_a_known_session_kind():
    assert 'n3_stream' in js.SESSION_KINDS
    assert 'goggles.n3_stream' in __import__('gui.host', fromlist=['START_METHODS']).START_METHODS
