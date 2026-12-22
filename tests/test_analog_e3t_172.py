"""172-keep-screen, lead item 6: a Goggles 3 that Windows calls e3t-<serial> (switched on by its cable) was shown as
"This DJI device is not one analog supports" (the owner's first complaint about 1.7.1).

The one DJI device on USB with that name and the layout Goggles 3 and Integra share (device_profiles.asks_model) is a
Goggles 3 candidate: before Check its row says the model is read on Check and nothing is sent; Check asks the identity
alone (the stream path's goggles_usb asks path) and raises service mode only after "ZV902"; ZV900/ZV901 -> the
other-goggles row, nothing more sent; two DJI devices -> never a candidate. In service mode the adb identity (getprop
e3t_zv902) decides. No goggles, no adb, no USB: the World of tests/test_analog_read.py with fakes.
"""
import os

import pytest

import goggles_usb
import test_analog_read as trd
from gui import analog as an

E3_ID = 'USB\\VID_2CA3&PID_0020\\E3G'
E3_BUS = 'e3t-753XN9N702FSPF'


def _child(mi, service='WinUSB', name=''):
    n = trd.node('USB\\VID_2CA3&PID_0020&MI_%02d\\9&%d' % (mi, mi), mi=mi, parent=E3_ID)
    n.update(service=service, name=name)
    return n


# a Goggles 3 switched on by its cable (1.7.1 field finding): MI_00 RNDIS, MI_02 mass storage, MI_03..07 bulk
E3T_G3 = [trd.node(E3_ID, E3_BUS), _child(0, 'usb_rndis'), _child(2, 'USBSTOR')] + [_child(mi) for mi in range(3, 8)]
# the same device in service (ADB) mode: MI_00 serial, MI_02 adb
E3T_G3_ADB = [trd.node(E3_ID, E3_BUS), _child(0, 'usbser'), _child(2)]
# the bench's Integra (tests/test_analog_multi_goggles.py): e3t name, bulk interfaces only, not the shared layout
E3T_BULK = [trd.node(E3_ID, E3_BUS), _child(3), _child(4)]


class Ask:
    """The identity request to the candidate: records the bus name and the pinned SHRAMKO_GOGGLES of each ask."""

    def __init__(self, answer, log):
        self.answer, self.log, self.calls = answer, log, []

    def __call__(self, bus):
        self.calls.append((bus, os.environ.get(an.GOGGLES_ENV)))
        self.log.append('ask')
        return self.answer


def world(tmp_path, nodes, answer='zv902', adb=None, to_adb=True):
    stock = an.usb_census(nodes)[0]['adb'] is False
    w = trd.World(tmp_path, nodes=nodes, adb=adb or trd.FakeAdb(online=not stock))   # stock: adb lists nothing
    w.log = []
    w.ask = Ask(answer, w.log)
    w.api._ask_model = w.ask

    def reach(a):
        w.log.append('reach')
        w.reached.append(a)
        if to_adb:
            w.nodes[:] = E3T_G3_ADB             # service mode raised: the device comes back in ADB mode
            w.adb.is_online = True

    w.api._reach = reach
    return w


# -- the USB list -----------------------------------------------------------------------------------------------------------
def test_the_one_e3t_device_with_the_shared_layout_is_a_goggles3_candidate():
    census = an.usb_census(E3T_G3)
    assert len(census) == 1 and census[0]['asks'] is True and census[0]['g3'] is False
    f = an.usb_facts(census)
    assert f == {'usb': 'goggles3', 'guard': False, 'bus': E3_BUS, 'adb': False, 'asks': True}
    assert an.usb_facts(census, E3_BUS)['asks'] is True      # the row chosen on the Goggles screen


def test_before_check_the_row_says_the_model_is_read_on_check_and_nothing_is_sent(tmp_path):
    w = world(tmp_path, E3T_G3)
    r = w.api.open()
    assert r['row']['row'] == 'goggles3_asks' and r['row']['primary'] == 'check'
    assert r['goggles'] == E3_BUS
    assert w.ask.calls == [] and w.adb.calls == [] and w.reached == [] and w.fp.verbs == []
    en = trd.json.loads((trd.REPO / 'gui' / 'ui' / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert 'Check my goggles' in en['analog.row.goggles3_asks']


# -- Check: the identity first ---------------------------------------------------------------------------------------------
def test_check_asks_the_model_first_then_reaches_and_reads_a_goggles3(tmp_path):
    w = world(tmp_path, E3T_G3)
    r = w.api.check()
    assert r['ok'], r
    assert w.ask.calls == [(E3_BUS, E3_BUS)]               # pinned to the candidate's bus name
    assert w.log == ['ask', 'reach']
    assert w.api._read['ok'] and w.api._read['device'] == an.GOGGLES3_DEVICE
    assert w.fp.verbs == ['status']                          # the device in ADB mode is still the chosen goggles
    assert r['row']['row'] not in ('other_dji', 'goggles3_asks')


@pytest.mark.parametrize('answer, model', [('zv901', 'DJI Goggles Integra'), ('zv900', 'DJI Goggles 2')])
def test_another_model_is_refused_with_its_name_and_nothing_else_is_sent(tmp_path, answer, model):
    w = world(tmp_path, E3T_G3, answer=answer)
    r = w.api.check()
    assert r['row']['row'] == 'other_goggles' and r['row']['params']['model'] == model
    assert w.log == ['ask'] and w.reached == []              # never service mode
    assert set(w.adb.calls) <= {('devices',)} and not w.adb.shells   # the adb server's list only, no device asked
    assert w.fp.verbs == []


def test_no_answer_is_not_read_with_check_and_no_reach(tmp_path):
    w = world(tmp_path, E3T_G3, answer=None)
    r = w.api.check()
    assert w.api._read == {'ok': False, 'why': 'model_unread', 'detail': '', 'guard': False}
    assert r['row']['row'] == 'not_read' and r['row']['primary'] == 'check'
    assert w.reached == [] and w.fp.verbs == []


# -- never a candidate ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('nodes, chosen, code', [
    (E3T_G3 + trd.OTHER, None, 'usb_no_goggles3'),           # another DJI device on USB
    (trd.G3 + E3T_G3, E3_BUS, 'usb_chosen_not_g3'),          # beside a Goggles 3 its row is not one
    (E3T_BULK, None, 'usb_other_dji'),                       # not the shared layout
])
def test_two_dji_devices_or_another_layout_never_make_a_candidate(tmp_path, nodes, chosen, code):
    w = world(tmp_path, nodes)
    r = w.api.check(chosen)
    assert not r['ok'] and r['code'] == code
    assert w.ask.calls == [] and w.adb.calls == [] and w.reached == []


def test_beside_a_goggles3_the_e3t_device_is_never_asked(tmp_path):
    w = world(tmp_path, trd.G3 + E3T_G3, to_adb=False)
    assert w.api.check()['ok']
    assert w.ask.calls == [] and w.api._read['ok']           # the Goggles 3 by its name, as before


# -- service mode: the adb identity decides -------------------------------------------------------------------------------
def test_a_candidate_in_service_mode_is_read_by_adb_without_any_usb_packet(tmp_path):
    w = world(tmp_path, E3T_G3_ADB)
    assert w.api.check()['ok']
    assert w.ask.calls == [] and w.reached == []
    assert w.api._read['ok'] and w.fp.verbs == ['status']


def test_a_candidate_in_service_mode_that_is_not_a_goggles3_is_refused_by_its_getprop(tmp_path):
    w = world(tmp_path, E3T_G3_ADB, adb=trd.FakeAdb(device='e3t_zv901\r\n'))
    r = w.api.check()
    # T17-7: the getprop answer names the Integra: its status, read-only getprops, nothing else
    assert w.api._read['why'] == 'not_goggles3' and r['row']['row'] == 'other_goggles'
    assert r['row']['params']['status'] == 'integra'
    assert all(c[2].split()[0] == 'getprop' for c in w.adb.shells)
    assert w.ask.calls == [] and w.reached == [] and w.fp.verbs == []


# -- the default identity request: goggles_usb's asks path ----------------------------------------------------------------
class FakeLink:
    def __init__(self, code):
        self.model_code = code


class FakeGoggles:
    def __init__(self, asked=True, adb_mode=False, codes=('zv901',), refused=True):
        self.asked, self.adb_mode = asked, adb_mode
        self.links = [FakeLink(c) for c in codes]
        self.refused, self.detected = refused, 0

    def detect(self):
        self.detected += 1
        code = self.links[0].model_code
        return {'refused': True, 'device_id': code} if self.refused else {'device_id': None}


@pytest.mark.parametrize('g, want', [
    (FakeGoggles(), 'zv901'),
    (FakeGoggles(codes=('zv902',), refused=False), 'zv902'),
    (FakeGoggles(codes=(None,), refused=False), None),       # silence
    (FakeGoggles(codes=('zv902', 'zv901'), refused=False), None),   # answers that disagree
])
def test_the_default_ask_reads_the_answer_of_the_asks_path(monkeypatch, g, want):
    seen = []
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(lambda cls, bus_name=None, port=None:
                                                                  seen.append(bus_name) or g))
    assert an._default_ask_model(E3_BUS) == want
    assert seen == [E3_BUS] and g.detected == 1


@pytest.mark.parametrize('g', [FakeGoggles(asked=False), FakeGoggles(adb_mode=True)])
def test_the_default_ask_sends_nothing_off_the_asks_path(monkeypatch, g):
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(lambda cls, bus_name=None, port=None: g))
    assert an._default_ask_model(E3_BUS) is None and g.detected == 0


def test_the_default_ask_without_a_driver_reads_nothing(monkeypatch):
    def refuse(cls, bus_name=None, port=None):
        raise goggles_usb.NotGoggles3(bus_name, None, unread='no driver')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', classmethod(refuse))
    assert an._default_ask_model(E3_BUS) is None
