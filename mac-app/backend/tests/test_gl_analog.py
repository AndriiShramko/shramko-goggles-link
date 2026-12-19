"""The Mac's Analog FPV panel backend (gl_analog.py): the shared gui/analog.py panel with the Mac's parts, driven by
JSON lines. No goggles, no adb, no network: USB devices, ps and the panel are fakes."""
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent.parent
for p in (BACKEND, ROOT / 'orchestrator', ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import gl_analog  # noqa: E402
import gl_backend  # noqa: E402
import gl_events  # noqa: E402
from gui import analog  # noqa: E402


def intf(number, cls, sub, proto):
    return SimpleNamespace(bInterfaceNumber=number, bInterfaceClass=cls, bInterfaceSubClass=sub,
                           bInterfaceProtocol=proto)


ADB_LAYOUT = [intf(0, 0x02, 0x02, 0x01), intf(2, 0xFF, 0x42, 0x01)]
STOCK_LAYOUT = [intf(0, 0xE0, 0x01, 0x03), intf(2, 0x08, 0x06, 0x50)] + [intf(n, 0xFF, 0xFF, 0x00) for n in range(3, 8)]


def device(product, layout, bcd=0x0100, port=(1, 2), vid=0x2CA3):
    return SimpleNamespace(idVendor=vid, idProduct=0x0020, iProduct=2, bus=20, port_numbers=port, bcdDevice=bcd,
                           product=product, get_active_configuration=lambda: list(layout))


def facts(*devices, chosen=None):
    nodes = gl_analog.mac_usb_nodes(devices=list(devices), string=lambda dev, _i: dev.product)
    return analog.usb_facts(analog.usb_census(nodes), chosen)


def emitter():
    out = io.StringIO()
    return gl_events.Emitter(stream=out), out


def events_of(out):
    return [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]


class FakeApi:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)

        def call(*args):
            self.calls.append((name, args))
            return {'ok': True, 'state': 'idle'}
        return call


def now(target, args):
    return SimpleNamespace(start=lambda: target(*args))


# -- the USB list -------------------------------------------------------------------------------------------------------
def test_goggles3_in_adb_mode_is_the_panels_goggles_by_its_bus_name():
    f = facts(device('Goggles3-AB12CD', ADB_LAYOUT))
    assert f == {'usb': 'goggles3', 'guard': False, 'bus': 'Goggles3-AB12CD', 'adb': True}


def test_goggles3_in_stock_mode_is_not_adb():
    f = facts(device('Goggles3-AB12CD', STOCK_LAYOUT))
    assert f['usb'] == 'goggles3' and f['adb'] is False


def test_tinkerglass_revision_is_seen_as_the_guard():
    assert facts(device('Goggles3-AB12CD', STOCK_LAYOUT, bcd=0x0540))['guard'] is True


def test_n3_is_model_unread_with_its_bus_name_for_the_models_section():
    f = facts(device('DJI Goggles N3-77', ADB_LAYOUT))
    assert f['usb'] == 'model_unread' and f['adb'] is True and f['bus'] == 'DJI Goggles N3-77'


def test_two_goggles3_are_refused_and_another_vendor_is_not_listed():
    assert facts(device('Goggles3-A', ADB_LAYOUT), device('Goggles3-B', ADB_LAYOUT, port=(1, 3)))['usb'] == 'two'
    assert gl_analog.mac_usb_nodes(devices=[device('x', ADB_LAYOUT, vid=0x18D1)], string=lambda *_: 'x') == []


def test_a_chosen_bus_name_that_is_not_on_usb_is_refused():
    assert facts(device('Goggles3-A', ADB_LAYOUT), chosen='Goggles3-Z')['usb'] == 'chosen_gone'


def test_assistant_from_ps_names_only():
    names = ['/sbin/launchd', '/Applications/DJI Assistant 2.app/Contents/MacOS/DJI Assistant 2']
    assert gl_analog.mac_assistant(names=lambda: names) == [names[1]]
    assert gl_analog.mac_assistant(names=lambda: ['/bin/zsh']) == []


def test_reach_refusal_is_the_panels_not_read(monkeypatch):
    import gl_session

    def refuse(deps, adb, events):
        raise gl_session.Fatal('usb_busy', 'busy')
    monkeypatch.setattr(gl_session, 'reach_service_mode', refuse)
    with pytest.raises(analog.NotRead) as e:
        gl_analog.mac_reach(None, None, None, assistant=lambda: ['DJI Assistant 2'])
    assert e.value.why == 'dji_assistant'
    with pytest.raises(analog.NotRead) as e:
        gl_analog.mac_reach(None, None, None, assistant=lambda: [])
    assert e.value.why == 'reach'


# -- requests -----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('consent, given', [(True, True), ('true', False), (1, False), (None, False), (False, False)])
def test_consent_is_only_the_json_true(consent, given):
    assert gl_analog.parse_request(json.dumps({'id': 1, 'call': 'install', 'args': {'consent': consent}})) == (
        1, 'install', [given])


@pytest.mark.parametrize('line', ['nope', '[]', '{"id": 1, "call": "closing"}', '{"id": 1, "call": "facts"}',
                                  '{"id": "1", "call": "check"}', '{"id": 1, "call": "boot", "args": {}}',
                                  '{"id": 1, "call": "start", "args": {"accept_risk": true}}',
                                  '{"id": 1, "call": "check", "args": {"goggles": "%s"}}' % ('x' * 81)])
def test_anything_else_is_usage(line):
    with pytest.raises(gl_analog.Usage):
        gl_analog.parse_request(line)


def test_serve_calls_the_panel_and_answers_each_request_then_closes():
    api, (events, out) = FakeApi(), emitter()
    lines = [json.dumps({'id': 1, 'call': 'check', 'args': {'goggles': 'Goggles3-A'}}),
             json.dumps({'id': 2, 'call': 'start', 'args': {'version': None, 'consent': True}}),
             json.dumps({'id': 3, 'call': 'boot', 'args': {'on': True, 'consent': 'yes'}}),
             json.dumps({'id': 4, 'call': 'closing'}), '']
    gl_analog.serve(api, lines, events, spawn=now)
    assert api.calls == [('check', ('Goggles3-A',)), ('start', (None, True)), ('boot', (True, False)), ('closing', ())]
    replies = {e['id']: e['result'] for e in events_of(out) if e['event'] == 'analog_reply'}
    assert replies[1]['ok'] and replies[2]['ok'] and replies[3]['ok']
    assert replies[4] == {'ok': False, 'code': 'usage'}


def test_build_api_gives_the_shared_panel_the_macs_parts(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    events, out = emitter()
    api = gl_analog.build_api(None, events)
    assert isinstance(api, analog.AnalogApi)
    assert api._usb_nodes is gl_analog.mac_usb_nodes and api._assistant is gl_analog.mac_assistant
    assert Path(api._runner.base).is_relative_to(tmp_path)
    api._set('idle')
    pushed = [e for e in events_of(out) if e['event'] == 'analog']
    assert pushed and pushed[-1]['snapshot']['state'] == 'idle' and pushed[-1]['snapshot']['row']['row'] == 'none'


def test_data_root_is_application_support_unless_set():
    env = {}
    assert gl_analog.data_root(env).endswith(str(Path('Library') / 'Application Support'))
    assert gl_analog.data_root({'LOCALAPPDATA': '/x'}) == '/x'


def test_backend_has_the_analog_command_and_finds_the_shared_gui():
    assert gl_backend.parse_cli(['analog']).command == 'analog'
    gl_backend.add_upstream_to_path(ROOT)
    assert str(ROOT) in sys.path
