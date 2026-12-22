"""Lane 171-multi-panel GAP 1: the Analog FPV panel acts on ONE chosen Goggles 3 while other DJI devices stay on USB.

The goggles: the row chosen on the Goggles screen (the page passes its bus name to open()/check()), else the only
Goggles 3 on USB. Refused with nothing read or written (no adb, no reach, no CLI run): two Goggles 3, a chosen row that
is not a Goggles 3, a chosen device not on USB, another DJI device in ADB mode, more than one adb device. Service mode
is raised with the chosen bus name pinned; every adb command goes to the one verified transport; before every CLI run
the panel checks the USB list, adb's one device, its transport and its product again.

No goggles, no adb, no network: the fakes of tests/test_analog_read.py.
"""
import os

import pytest

from analog import panel as an
from test_analog_read import G3, INTEGRA, SERIAL, FakeAdb, World, node

G3_BUS = 'Goggles3-753XN9N702FSPF'
# the bench (14.12): an Integra in stock mode next to the Goggles 3, its name e3t-<serial>, its bulk interfaces
E3T = [node('USB\\VID_2CA3&PID_0020\\E3', 'e3t-5ED1A7C0'),
       node('USB\\VID_2CA3&PID_0020&MI_03\\8&3', mi=3, parent='USB\\VID_2CA3&PID_0020\\E3'),
       node('USB\\VID_2CA3&PID_0020&MI_04\\8&4', mi=4, parent='USB\\VID_2CA3&PID_0020\\E3')]
# the same Integra in ADB (service) mode: MI_00 serial, MI_02 adb
E3T_ADB = [node('USB\\VID_2CA3&PID_0020\\E3', 'e3t-5ED1A7C0'),
           node('USB\\VID_2CA3&PID_0020&MI_00\\8&0', mi=0, parent='USB\\VID_2CA3&PID_0020\\E3'),
           node('USB\\VID_2CA3&PID_0020&MI_02\\8&2', mi=2, parent='USB\\VID_2CA3&PID_0020\\E3')]
G3B = [node('USB\\VID_2CA3&PID_0020\\G3B', 'Goggles3-SECONDPAIR01')]


class TwoRowsAdb(FakeAdb):
    """adb lists a second device (a phone with USB debugging, other goggles in service mode)."""

    def devices(self):
        rows = super().devices()
        return rows + [('R58M12ABCDE', 'device', 'transport_id:9')]


def world(tmp_path, nodes, adb=None, monkeypatch=None):
    w = World(tmp_path, nodes, adb=adb)
    w.pinned = []
    w.api._reach = lambda adb: w.pinned.append(os.environ.get(an.GOGGLES_ENV))
    return w


def untouched(w):
    return w.adb.calls == [] and w.pinned == [] and w.fp.calls == []


# -- which goggles (USB list only) ---------------------------------------------------------------------------------------
@pytest.mark.parametrize('others', [E3T, INTEGRA, E3T + INTEGRA], ids=['e3t', 'integra', 'both'])
def test_the_only_goggles3_beside_other_dji_goggles_is_checked_and_named(tmp_path, monkeypatch, others):
    monkeypatch.delenv(an.GOGGLES_ENV, raising=False)
    w = world(tmp_path, G3 + others)
    r = w.api.check()
    assert r['ok'] and w.api._read['ok'] and r['row']['row'] == 'ready'
    assert r['goggles'] == G3_BUS                                   # the panel says which goggles it acts on
    assert w.pinned == [G3_BUS]                                     # service mode only with that bus name pinned
    assert os.environ.get(an.GOGGLES_ENV) is None                   # and back as it was afterwards
    assert w.adb.shells and all(c[1] == '7' for c in w.adb.shells)
    assert w.fp.verbs == ['status']


def test_the_chosen_goggles3_row_is_the_one_acted_on(tmp_path, monkeypatch):
    monkeypatch.setenv(an.GOGGLES_ENV, 'e3t-OLD')
    w = world(tmp_path, E3T + G3)
    assert w.api.open(G3_BUS)['goggles'] == G3_BUS and untouched(w)
    r = w.api.check(G3_BUS)
    assert r['ok'] and r['goggles'] == G3_BUS and w.pinned == [G3_BUS]
    assert os.environ.get(an.GOGGLES_ENV) == 'e3t-OLD'


@pytest.mark.parametrize('nodes, chosen, code, row', [
    (G3 + E3T, 'e3t-5ED1A7C0', 'usb_chosen_not_g3', 'chosen_not_g3'),     # the Integra's row is chosen
    (G3 + E3T, 'Goggles3-NOTHERE01', 'usb_chosen_gone', 'chosen_gone'),   # the chosen goggles left USB
    (G3 + G3B, G3_BUS, 'usb_two', 'two'),                                 # two Goggles 3: adb cannot tell them apart
    (G3 + G3B, None, 'usb_two', 'two'),
    (G3 + E3T_ADB, None, 'usb_adb_other', 'adb_other'),                   # another DJI device in ADB mode
    (G3 + E3T_ADB, G3_BUS, 'usb_adb_other', 'adb_other'),
])
def test_refusals_read_and_write_nothing(tmp_path, nodes, chosen, code, row):
    w = world(tmp_path, nodes)
    r = w.api.check(chosen)
    assert not r['ok'] and r['code'] == code and r['row']['row'] == row
    assert r['goggles'] is None
    if row.startswith('chosen_'):
        assert r['row']['params']['chosen'] == chosen                     # the text names the row to change
    assert untouched(w)


def test_more_than_one_adb_device_refuses_before_service_mode(tmp_path):
    w = world(tmp_path, G3 + E3T, adb=TwoRowsAdb())
    r = w.api.check()
    assert w.api._read == {'ok': False, 'why': 'adb_other', 'detail': '2 adb devices', 'guard': False}
    assert r['row']['row'] == 'adb_other' and r['row']['primary'] == 'check'
    assert w.pinned == [] and w.adb.shells == [] and w.fp.calls == []


def test_an_adb_device_while_the_goggles_are_in_stock_mode_refuses_before_service_mode(tmp_path):
    stock = [G3[0], node('USB\\VID_2CA3&PID_0020&MI_04\\7&4', mi=4, parent=G3[0]['id'])]
    w = world(tmp_path, stock + E3T)                # adb lists one device, but the Goggles 3 is not in ADB mode
    w.api.check()
    assert w.api._read['why'] == 'adb_other'
    assert w.pinned == [] and w.adb.shells == [] and w.fp.calls == []


# -- every action obeys the choice ------------------------------------------------------------------------------------------
def test_a_new_choice_drops_the_read_so_no_action_runs_on_the_old_goggles(tmp_path):
    w = world(tmp_path, G3 + E3T)
    assert w.api.check()['ok']
    r = w.api.open('e3t-5ED1A7C0')
    assert r['row']['row'] == 'chosen_not_g3' and w.api._read is None and w.api._pin is None
    for res in (w.api.start(consent=True), w.api.install(consent=True), w.api.remove()):
        assert not res['ok'] and res['code'] == 'not_checked'
    assert w.fp.verbs == ['status']


def test_the_chosen_goggles_leaving_usb_refuse_install_with_nothing_asked(tmp_path):
    w = world(tmp_path, G3 + E3T)
    assert w.api.check(G3_BUS)['ok']
    before = list(w.adb.calls)
    w.nodes = list(E3T)
    r = w.api.install(consent=True)
    assert not r['ok'] and r['code'] == 'changed'
    assert w.adb.calls == before and w.fp.verbs == ['status']


def test_try_and_stop_beside_an_integra_run_only_on_the_verified_transport(tmp_path):
    w = world(tmp_path, G3 + E3T)
    assert w.api.check()['ok']
    assert w.api.start(consent=True)['ok']
    w.wait_state('running')
    assert w.fp.verbs == ['status', 'status', 'try']
    for argv, _kw in w.fp.calls:
        assert argv[argv.index('--expect-device') + 1] == SERIAL
    assert all(c[1] == '7' for c in w.adb.shells)
    # before each run the product was read again on that transport (check: identity + status; Try: identity + 2 runs)
    assert [c[2] for c in w.adb.shells].count('getprop ro.product.device') == 5
    assert w.api.stop()['ok']                       # Stop: the Try's end (and its status) on the same goggles
    assert w.wait_state('restored', 'not_restored', 'error') == 'restored'
    assert w.fp.verbs == ['status', 'status', 'try', 'end', 'status']
    for argv, _kw in w.fp.calls:
        assert argv[argv.index('--expect-device') + 1] == SERIAL
    assert all(c[1] == '7' for c in w.adb.shells)


def test_stop_after_the_chosen_goggles_left_usb_starts_no_end(tmp_path):
    w = world(tmp_path, G3 + E3T)
    w.api.check()
    w.api.start(consent=True)
    w.wait_state('running')
    w.nodes = list(E3T)                             # the Goggles 3 left, the Integra stays: never its turn
    w.api.stop()
    # the refused `end` is reported as not restored, never shown as restored or idle
    assert w.wait_state('not_restored', 'restored', 'error', 'idle') == 'not_restored'
    assert 'end' not in w.fp.verbs


def test_the_runner_gate_checks_usb_adb_transport_and_product_again(tmp_path):
    w = world(tmp_path, G3 + E3T)
    assert w.api.check()['ok']
    assert w.api._adb_devices() == [SERIAL]
    w.nodes = G3 + E3T_ADB                          # the Integra went into ADB mode
    assert w.api._adb_devices() == []
    w.nodes = G3 + E3T
    w.adb._t = '8'                                  # the goggles came back under another transport id
    assert w.api._adb_devices() == []
    w.adb._t = '7'
    w.adb.answers['ro.product.device'] = 'e3t_zv901\r\n'
    assert w.api._adb_devices() == []
    w.adb.answers['ro.product.device'] = 'e3t_zv902\r\n'
    w.adb.__class__ = TwoRowsAdb
    assert w.api._adb_devices() == []
    assert all(c[1] == '7' for c in w.adb.shells)


def test_the_page_passes_the_goggles_screen_choice_and_shows_the_goggles():
    from test_analog_panel import SCRIPT, PANEL
    assert 'api.goggles.devices()' in SCRIPT and "anaCall('check', [name])" in SCRIPT
    assert "anaCall('open', [name])" in SCRIPT
    assert 'id="ana-target"' in PANEL and "'analog.target'" in SCRIPT
