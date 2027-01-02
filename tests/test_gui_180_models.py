"""T17-7 (1.8.0, analog lead 17.12): the model and the exact firmware of goggles come only from the goggles themselves
(getprop over adb, or the identity answer of item 6), never from the USB name (#169: 1.7.0 once took a Goggles 3 for an
Integra by its name). The Analog FPV panel shows an honest status per model and never Keep or Try on N3, Goggles 2 or
Integra; the channel never offers an entry whose `model` is not Goggles 3 and does not fail on unknown sections.

No goggles, no adb, no USB: the World of tests/test_analog_read.py with fakes; the window in headless Edge through the
harness of tests/test_analog_panel.py. Screenshots only with GGL_180_MODELS_SHOTS=<folder>.
"""
import copy
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

import test_analog_channel as tac
import test_analog_e3t_172 as e3
import test_analog_panel as tap
import test_analog_read as trd
from gui import analog as an
from gui import analog_channel as ch

N3_ID = 'USB\\VID_2CA3&PID_0020\\N3A'


def _n3_node(mi=None, service='WinUSB'):
    if mi is None:
        return trd.node(N3_ID, 'DJI Goggles N3-1581F6Z')
    n = trd.node('USB\\VID_2CA3&PID_0020&MI_%02d\\8&%d' % (mi, mi), mi=mi, parent=N3_ID)
    n.update(service=service)
    return n


N3_STOCK = [_n3_node(), _n3_node(3), _n3_node(4)]                    # named N3 by Windows, no adb interface
N3_ADB = [_n3_node(), _n3_node(0, 'usbser'), _n3_node(2)]           # the same name, already in ADB mode


def listing(fw):
    """A `getprop` list as the goggles print it; the DJI firmware number sits in a *version* property."""
    rows = [('ro.build.version.incremental', '1234'), ('ro.product.device', 'e3t_zv300')]
    if fw:
        rows.insert(1, ('ro.build.display.version', fw))
    return ''.join('[%s]: [%s]\r\n' % r for r in rows)


# name, ro.product.device answer, getprop list, model, status, firmware
CASES = [
    ('g3', 'e3t_zv902\r\n', listing('01.00.1600'), 'g3', None, None),
    ('n3_0900', 'e3t_zv300\r\n', listing('01.00.0900'), 'n3', 'n3_fw', '01.00.0900'),
    ('n3_other', 'e3t_zv300\r\n', listing('01.00.1000'), 'n3', 'n3', '01.00.1000'),
    ('goggles2', 'e3t_zv900\r\n', listing(None), 'g2', 'g2', None),
    ('integra', 'e3t_zv901\r\n', listing(None), 'integra', 'integra', None),
    ('unknown', 'e3t_zv999\r\n', listing('01.00.0900'), 'unknown', None, None),
    ('empty', '', '', 'unknown', None, None),
]
INSTALL_ACTS = {'install', 'start', 'update', 'remove', 'clean_up', 'boot_switch', 'retry_restore'}


# -- reading the model: pure ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('name, device, lst, model, status, fw', CASES, ids=[c[0] for c in CASES])
def test_the_model_and_firmware_come_from_the_properties_only(name, device, lst, model, status, fw):
    assert an.model_of(device=an.strict_device(device.strip('\r\n'))) == model
    assert an.model_status(model, an.firmware_in(lst)) == status
    if model in ('n3',):
        assert an.firmware_in(lst) == fw


def test_the_usb_name_is_never_a_model_and_unknown_answers_are_not_a_goggles3():
    for name in ('DJI Goggles N3-1581F6Z', 'Integra-1234', 'Goggles3-753XN9N702FSPF', 'e3t-753XN9N702FSPF'):
        assert an.model_of(device=None, code=None) == 'unknown'
        assert an.model_of(code=name) == 'unknown'          # a name is no model code
    for junk in (None, '', ' ', 'e3t', 'zv9020', 'E3T_ZV902 ', 42):
        assert an.model_of(device=junk) in ('unknown', 'g3')
    assert an.model_of(device='E3T_ZV902 ') == 'g3'           # the same answer with case and spaces
    assert an.model_of(code='zv901') == 'integra' and an.model_status('unknown') is None
    assert an.model_status('g3', '01.00.0900') is None        # a Goggles 3 keeps its own rows
    assert an.firmware_in('[ro.build.date]: [01.00.0900]\n') is None     # only a *version* property counts
    assert an.firmware_in(None) is None and an.firmware_in('[ro.x.version]: [1.0.900]') is None


# -- Check in ADB mode: getprop only, nothing written ------------------------------------------------------------------------
def _check_adb(tmp_path, device, lst, nodes=e3.E3T_G3_ADB):
    adb = trd.FakeAdb(device=device)
    adb.answers['getprop'] = lst
    w = e3.world(tmp_path, nodes, adb=adb)
    return w, w.api.check()


@pytest.mark.parametrize('name, device, lst, model, status, fw', CASES, ids=[c[0] for c in CASES])
def test_check_shows_the_status_of_the_model_the_goggles_answered(tmp_path, name, device, lst, model, status, fw):
    w, r = _check_adb(tmp_path, device, lst)
    row = r['row']
    if model == 'g3':                                         # Goggles 3: as before, the package's status runs
        assert w.api._read['ok'] and w.fp.verbs == ['status']
        return
    assert not INSTALL_ACTS & set(row['actions'] + [row['primary']]), row
    assert w.fp.verbs == [] and w.reached == [] and w.ask.calls == []    # no CLI, no service mode, no USB packet
    cmds = [c[2] for c in w.adb.calls if c[0] == 'shell']
    assert all(c.split()[0] == 'getprop' for c in cmds), cmds              # reads only
    # the Goggles 3 gate stops before the firmware read; 1.8.1 rule 1: a known other model is then read by getprop
    # ro.build.product and its incremental too (read-only), for the channel's `models`
    assert ('getprop ro.build.version.incremental' in cmds) == (status is not None), cmds
    assert ('getprop ro.build.product' in cmds) == (status is not None), cmds
    if status:
        assert row['row'] == 'other_goggles' and row['primary'] == 'ask_analog', row
        assert row['params']['status'] == status and row['params']['fw'] == fw, row
        assert row['params']['need'] == '01.00.0900'
    elif name == 'unknown':
        assert w.api._read['why'] == 'wrong_model' and row['row'] == 'adb_other'
    else:
        assert w.api._read['why'] == 'model_unread' and row['row'] == 'not_read'


def test_an_integra_by_its_identity_answer_gets_its_status_and_nothing_else(tmp_path):
    w = e3.world(tmp_path, e3.E3T_G3, answer='zv901')
    row = w.api.check()['row']
    assert row['row'] == 'other_goggles' and row['params']['status'] == 'integra' and row['primary'] == 'ask_analog'
    assert w.log == ['ask'] and w.reached == [] and w.fp.verbs == []


def test_goggles_named_n3_by_windows_in_stock_mode_get_no_model_and_nothing_is_asked(tmp_path):
    f = an.usb_facts(an.usb_census(N3_STOCK))
    assert f['usb'] == 'model_unread' and f['adb'] is False and 'model' not in f
    w = e3.world(tmp_path, N3_STOCK)
    r = w.api.open()
    assert r['row']['row'] == 'model_unread' and r['row']['primary'] is None and r['row']['actions'] == []
    c = w.api.check()
    assert not c['ok'] and c['code'] == 'usb_model_unread'
    assert w.ask.calls == [] and w.adb.calls == [] and w.reached == [] and w.fp.verbs == []


def test_goggles_named_n3_in_adb_mode_are_read_by_getprop_on_check(tmp_path):
    adb = trd.FakeAdb(device='e3t_zv300\r\n')
    adb.answers['getprop'] = listing('01.00.0900')
    w = e3.world(tmp_path, N3_ADB, adb=adb)
    before = w.api.open()['row']
    assert before['row'] == 'model_unread' and before['primary'] == 'check' and w.adb.calls == []
    row = w.api.check()['row']
    assert row['row'] == 'other_goggles' and row['params']['status'] == 'n3_fw', row
    assert w.reached == [] and w.ask.calls == [] and w.fp.verbs == []
    assert [c[2] for c in w.adb.calls if c[0] == 'shell'] == ['getprop ro.product.device', 'getprop',
                                                               'getprop ro.build.product',      # 1.8.1 rule 1
                                                               'getprop ro.build.version.incremental']
    # the read belongs to that device only: another device on USB is not shown its status
    w.nodes[:] = [dict(n, id=n['id'].replace('N3A', 'N3B'), parent=n['parent'] and n['parent'].replace('N3A', 'N3B'))
                  for n in N3_STOCK]
    assert w.api.open()['row']['row'] == 'model_unread'


def test_a_goggles3_answer_from_a_device_named_n3_gets_nothing(tmp_path):
    w, r = _check_adb(tmp_path, 'e3t_zv902\r\n', listing('01.00.1600'), nodes=N3_ADB)
    assert r['row']['row'] == 'model_unread' and w.fp.verbs == [] and w.reached == []


# -- the channel --------------------------------------------------------------------------------------------------------
def _builtin_doc():
    return json.loads(Path(ch.BUILTIN_COPY).read_text(encoding='utf-8'))


def test_the_channel_never_offers_an_entry_whose_model_is_not_goggles3_and_ignores_unknown_fields():
    doc = _builtin_doc()
    base = ch.validate(copy.deepcopy(doc), None)
    fw0 = doc['firmwares'][0]
    v0 = fw0['versions'][0]
    doc['firmwares'][0]['radio'] = 'sparrow2'                             # unknown field of a firmware
    doc['firmwares'][0]['versions'][0]['shiny'] = {'x': [1, 2]}           # unknown field of a version
    n3v = dict(copy.deepcopy(v0), model='DJI Goggles N3', version='9.9.9-n3')
    doc['firmwares'][0]['versions'].append(n3v)                            # a non-G3 version inside a G3 firmware
    doc['firmwares'].append({'model': 'n3', 'device': 'e3t_zv300', 'incremental': '900', 'name': '01.00.0900',
                             'versions': [{'any': 'format', 'modes': ['warp']}]})   # fields 1.8.0 cannot check
    doc['firmwares'].append(dict(copy.deepcopy(fw0), model='Goggles 3', incremental='99999', name='01.00.9999'))
    got = ch.validate(doc, None)
    assert set(got['firmwares']) == set(base['firmwares']) | {'e3t_zv902/99999'}
    versions = [v['version'] for fw in got['firmwares'].values() for v in fw['versions']]
    assert '9.9.9-n3' not in versions and not any(k.startswith('e3t_zv300') for k in got['firmwares'])
    view = ch.ChannelView('builtin', got)
    assert view.for_goggles('e3t_zv300', '900')['known'] is False
    for bad in (None, 3, '', 'zv300', 'Goggles 2', 'Integra', 'goggles 33'):
        assert ch.model_is_goggles3({'model': bad}) is False, bad
    for good in ('goggles3', 'DJI Goggles 3', 'e3t_zv902', 'ZV902', 'G3'):
        assert ch.model_is_goggles3({'model': good}) is True, good


@pytest.mark.parametrize('section', ['models', 'other_goggles', 'n3', 'firmwares_by_model'])
def test_a_new_section_for_other_goggles_is_not_read_yet(section):
    doc = _builtin_doc()
    entry = {'model': 'e3t_zv300', 'incremental': '900', 'versions': [{'version': '0.1', 'zip_url': 'x'}]}
    doc[section] = [entry] if section != 'n3' else {'firmwares': [entry]}
    got = ch.validate(doc, None)
    assert got == ch.validate(_builtin_doc(), None)                       # the section changes nothing
    assert ch.other_models(doc) == {}                                     # the one place its reading will come


# -- F2 (review 39, lead 17.12): withdrawals and the Keep signer rule read every entry, before the model filter ---------
OTHER_OR_UNREAD = [None, ['goggles3'], 'DJI Goggles 3 (zv902)', 7, 'n3', 'Goggles 2']


def _offered(view, incremental='38460'):
    g = view.for_goggles(tac.G3, incremental)
    if not g['known']:
        return []
    return ([g['main']['version']] if g['main'] else []) + [o['version'] for o in g['others']]


@pytest.mark.parametrize('model', OTHER_OR_UNREAD)
def test_a_withdrawal_whose_model_is_another_or_not_read_still_takes_the_entry_down(tmp_path, model):
    kit = tac.kit
    st, net = tac._online(tmp_path)                                       # serial 5: both 1600 versions offered
    assert _offered(st.refresh()) == ['v0.5.1-alpha', 'v0.5.2-alpha']
    doc = kit.channel(serial=6)
    doc['firmwares'][0]['versions'].append(kit.version('v0.5.1-alpha', status='withdrawn', model=model))
    doc['firmwares'].append({'model': model, 'name': '01.00.1600', 'incremental': '38460',      # a firmware entry
                             'versions': [kit.version('v0.5.2-alpha', status='withdrawn', model=model)]})
    tac._serve_both(net, *kit.signed(doc))
    view = st.refresh()
    assert view.source == 'online' and st.stored_serial() == 6
    assert _offered(view) == []                                           # neither is offered any more
    assert {kit.sha('v0.5.1-alpha'), kit.sha('v0.5.2-alpha')} <= st.withdrawn()
    gone = view.installed_withdrawn(tac.G3, '38460', kit.sha('v0.5.1-alpha'))
    assert gone is not None and gone['next_version'] is None              # the row "withdrawn, remove it"
    tac._serve_both(net, *kit.signed(kit.channel(serial=7)))              # a later channel lists both again
    assert _offered(st.refresh()) == [] and st.stored_serial() == 7       # sticky
    # the firmware listed only under a `model` not read here: the installed package is still reported withdrawn
    only = kit.channel(serial=8, fws=[doc['firmwares'][-1]])
    alone = ch.ChannelView('online', ch.validate(only, 'mainpc-2026-12'))
    assert alone.for_goggles(tac.G3, '38460')['known'] is False
    assert alone.installed_withdrawn(tac.G3, '38460', kit.sha('v0.5.2-alpha')) == {
        'reason': '', 'remover': None, 'next_version': None}


@pytest.mark.parametrize('where', ['version', 'firmware'])
@pytest.mark.parametrize('model', OTHER_OR_UNREAD)
def test_a_keep_entry_of_any_model_without_the_main_pc_key_is_refused_before_the_model_filter(tmp_path, model, where):
    kit = tac.kit

    def laptop_channel(modes, status='recommended'):
        doc = tac._temporary_only(5)                                      # what the laptop key may publish
        v = kit.version('v0.9.0-n3', status=status, modes=modes, model=model)
        if where == 'version':
            doc['firmwares'][0]['versions'].append(v)
        else:
            doc['firmwares'].append({'model': model, 'name': '01.00.0900', 'incremental': '900',
                                     'device': 'e3t_zv300', 'versions': [v]})
        return doc

    net = kit.FakeNet()
    tac._serve_both(net, *kit.signed(laptop_channel(['temporary', 'permanent']), label='laptop'))
    st = tac._store(tmp_path, net)
    view = st.refresh()
    assert (view.source, view.problem) == (None, 'check_failed') and st.stored_serial() == 0
    assert [why for _h, why in st.errors] == ['signature', 'signature']
    with pytest.raises(ch.ChannelError) as e:
        ch.validate(laptop_channel(['permanent']), 'laptop-2026-12')
    assert e.value.why == 'signature'
    # controls: the laptop key may publish that model's Temporary and withdrawals; the main PC key its Keep
    for modes, status, signer in ((['temporary'], 'recommended', 'laptop-2026-12'),
                                  (['permanent'], 'withdrawn', 'laptop-2026-12'),
                                  (['temporary', 'permanent'], 'recommended', 'mainpc-2026-12')):
        got = ch.validate(laptop_channel(modes, status), signer)
        assert not any(v['version'] == 'v0.9.0-n3' for fw in got['firmwares'].values() for v in fw['versions'])


@pytest.mark.parametrize('model', OTHER_OR_UNREAD + ['Integra'])
def test_an_entry_of_another_or_unread_model_is_never_offered(tmp_path, model):
    kit = tac.kit
    doc = kit.channel(serial=5)
    doc['firmwares'][0]['versions'].insert(0, kit.version('v0.9.0-n3', model=model))     # first: would be the main
    doc['firmwares'].append({'model': model, 'name': '01.00.1700', 'incremental': '38461',
                             'versions': [kit.version('v0.9.1-n3', model=model)]})
    st, _net = tac._online(tmp_path, doc)
    view = st.refresh()
    assert _offered(view) == ['v0.5.1-alpha', 'v0.5.2-alpha']
    assert view.for_goggles(tac.G3, '38460')['main']['cards'] == ['temporary', 'permanent']
    assert view.for_goggles(tac.G3, '38461')['known'] is False and _offered(view, '38461') == []
    assert not any(v['version'].endswith('-n3') for fw in view.channel['firmwares'].values() for v in fw['versions'])
    assert view.maintenance_entry(tac.G3, '38460')['version'] == 'v0.5.1-alpha'


# -- F3 (review 39): Install on the `ready` row only with a Keep card ----------------------------------------------------
@pytest.mark.parametrize('cards, primary, install', [
    (['temporary'], 'start', False),                    # a recommended version for Try only: Try, never Install
    (['temporary', 'permanent'], 'install', True),      # Keep open: Install first, Try second
])
def test_install_on_the_ready_row_only_with_a_keep_card(cards, primary, install):
    f = {'usb': 'goggles3', 'channel_present': True, 'install_allowed': True,
         'read': {'ok': True, 'known': True, 'main_fw': True, 'state': 'not_installed', 'fw_name': '01.00.1600',
                  'main': {'version': 'v0.5.1-alpha', 'cards': cards}}}
    r = an.choose_row(f)
    assert (r['row'], r['primary']) == ('ready', primary)
    assert ('install' in r['actions']) is install and 'start' in r['actions']


# -- texts ---------------------------------------------------------------------------------------------------------------
KEYS = ('analog.row.model_n3_fw', 'analog.row.model_n3', 'analog.row.model_g2', 'analog.row.model_integra',
        'analog.row.model_fw_unread', 'analog.row.model_unread')


def test_the_texts_are_in_all_14_languages_beside_the_panel_rows_with_their_values():
    assert len(tap.LANGS) == 16
    for p in tap.LANGS:
        text = p.read_text(encoding='utf-8')
        data = json.loads(text)
        order = list(data)
        at = order.index('analog.row.other_dji')
        assert tuple(order[at + 1:at + 1 + len(KEYS)]) == KEYS, p.name
        for k in KEYS:
            assert data[k].strip(), (p.name, k)
            assert set(re.findall(r'\{\w+\}', data[k])) == set(re.findall(r'\{\w+\}', tap.EN[k])), (p.name, k)
    assert '{need}' in tap.EN['analog.row.model_n3'] and '{fw}' in tap.EN['analog.row.model_n3_fw']


# -- the window: headless Edge ----------------------------------------------------------------------------------------------
def _snaps(tmp_path):
    out = []
    for name, nodes, device, lst in (('n3_0900', e3.E3T_G3_ADB, 'e3t_zv300\r\n', listing('01.00.0900')),
                                     ('n3_other', e3.E3T_G3_ADB, 'e3t_zv300\r\n', listing('01.00.1000')),
                                     ('goggles2', e3.E3T_G3_ADB, 'e3t_zv900\r\n', listing(None)),
                                     ('integra', e3.E3T_G3_ADB, 'e3t_zv901\r\n', listing(None))):
        _w, r = _check_adb(tmp_path / name, device, lst, nodes)
        out.append({'name': name, 'snap': {k: v for k, v in r.items() if k != 'ok'}})
    w = e3.world(tmp_path / 'stock', N3_STOCK)
    out.append({'name': 'model_unread', 'snap': {k: v for k, v in w.api.open().items() if k != 'ok'}})
    return out


WANT = {'n3_0900': ('DJI Goggles N3 (firmware: 01.00.0900)', 'prepared for this firmware'),
        'n3_other': ('DJI Goggles N3 (firmware: 01.00.1000)', 'firmware 01.00.0900 only'),
        'goggles2': ('DJI Goggles 2', 'research only'),
        'integra': ('DJI Goggles Integra', 'not possible yet'),
        'model_unread': ('never from the name', 'firmware 01.00.0900 only')}


def test_in_the_window_n3_goggles2_and_integra_show_their_status_and_no_keep_or_try(tmp_path):
    if not os.path.exists(tap.EDGE):
        pytest.skip('Edge not on this PC')
    cases = _snaps(tmp_path)
    out = tap._edge(tmp_path, cases, '1100,760')
    assert [c['name'] for c in out['cases']] == list(WANT)
    for got in out['cases']:
        assert all(s in got['row'] for s in WANT[got['name']]), got
        assert '{' not in got['row'], got
        assert not INSTALL_ACTS & set(got['acts']) and not got['cards'] and got['order'] == [], got
        assert got['limits'] == 0, got
        assert got['primary'] == ([] if got['name'] == 'model_unread' else ['ask_analog']), got


# -- the common path: a Goggles 3 plugged in normally (stock mode, Windows' name Goggles3-<serial>) --------------------------
# Lead 17.12: the USB name only lets the goggles into the Goggles 3 path (service mode, then the getprop model gate
# decides), it never decides the model; this path is the same as on 76b8cf4 (this block passes there unchanged).
G3_ID = 'USB\\VID_2CA3&PID_0020\\G3S'
G3_BUS = 'Goggles3-753XN9N702FSPF'


def _g3_node(mi=None, service='WinUSB'):
    if mi is None:
        return trd.node(G3_ID, G3_BUS)
    n = trd.node('USB\\VID_2CA3&PID_0020&MI_%02d\\6&%d' % (mi, mi), mi=mi, parent=G3_ID)
    n.update(service=service)
    return n


G3_STOCK = [_g3_node(), _g3_node(0, 'usb_rndis'), _g3_node(2, 'USBSTOR')] + [_g3_node(mi) for mi in range(3, 8)]
G3_ADB = [_g3_node(), _g3_node(0, 'usbser'), _g3_node(2)]


def _g3_world(tmp_path, incremental):
    fws = trd.kit.firmwares()[:1] + [{'name': '01.00.1400', 'incremental': '32055',
                                       'versions': [trd.kit.version('v0.4.3-alpha', modes=['temporary'])]}]
    w = trd.World(tmp_path, nodes=G3_STOCK, adb=trd.FakeAdb(online=False, incremental=incremental),
                  chan=trd.view(trd.kit.channel(serial=5, fws=fws)))

    def reach(a):                       # service mode raised: the same goggles come back in ADB mode
        w.reached.append(a)
        w.nodes[:] = G3_ADB
        w.adb.is_online = True

    w.api._reach = reach
    return w


@pytest.mark.parametrize('incremental, row, primary, actions', [
    ('38460\r\n', 'ready', 'install', ['install', 'start']),      # 01.00.1600: Keep first, Try second
    ('32055\r\n', 'ready_older', 'start', ['start']),             # 01.00.1400: Try
], ids=['fw1600_keep_first', 'fw1400_try'])
def test_a_goggles3_plugged_in_normally_goes_the_goggles3_path_as_before(tmp_path, incremental, row, primary, actions):
    census = an.usb_census(G3_STOCK)
    assert census[0]['g3'] is True and census[0]['adb'] is False and census[0]['asks'] is False
    assert an.usb_facts(census) == {'usb': 'goggles3', 'guard': False, 'bus': G3_BUS, 'adb': False}
    w = _g3_world(tmp_path, incremental)
    before = w.api.open()
    assert before['row']['row'] == 'goggles3' and before['row']['primary'] == 'check', before['row']
    assert before['goggles'] == G3_BUS and w.adb.calls == [] and w.reached == []
    r = w.api.check()
    assert r['ok'] and w.reached == [w.adb] and w.api._read['ok'], r
    cmds = [c[2] for c in w.adb.shells]              # the model gate first; it is asked again before the CLI's status
    assert cmds[:2] == ['getprop ro.product.device', 'getprop ro.build.version.incremental'], cmds
    assert set(cmds) == {'getprop ro.product.device', 'getprop ro.build.version.incremental'}, cmds
    assert (r['row']['row'], r['row']['primary'], r['row']['actions']) == (row, primary, actions), r['row']
    assert w.fp.verbs == ['status']
    if os.path.exists(tap.EDGE):
        got = tap._edge(tmp_path, [{'name': row, 'snap': {k: v for k, v in r.items() if k != 'ok'}}],
                        '1100,760')['cases'][0]
        assert got['primary'] == [primary] and got['order'] == (['ana-keep', 'ana-try'] if primary == 'install'
                                                                 else ['ana-try']), got


def test_screenshots_of_the_panel_per_model(tmp_path):
    folder = os.environ.get('GGL_180_MODELS_SHOTS')
    if not folder or not os.path.exists(tap.EDGE):
        pytest.skip('screenshots only with GGL_180_MODELS_SHOTS and Edge')
    Path(folder).mkdir(parents=True, exist_ok=True)
    for case in _snaps(tmp_path):
        srv, url = tap._serve(tmp_path / case['name'], 'window.CASES = %s;'
                              % json.dumps([case]).replace('</', '<\\/'))
        png = Path(folder) / ('analog-panel-%s-1100x760.png' % case['name'])
        try:
            subprocess.run([tap.EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars',
                            '--user-data-dir=' + str(tmp_path / case['name'] / 'edge'), '--window-size=1100,760',
                            '--virtual-time-budget=15000', '--screenshot=' + str(png), url],
                           capture_output=True, timeout=120)
        finally:
            srv.shutdown()
        assert png.exists() and png.stat().st_size > 10000, png
