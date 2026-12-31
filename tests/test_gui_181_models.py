"""1.8.1 (Andrii 18.12, analog v0.6.0; lead decisions 18.12 09:35 and later): Analog FPV on DJI Goggles N3 and DJI Goggles 2
from the channel's new top-level `models` section, through exactly the Goggles 3 machinery (Keep first, Try second,
Remove / On / Off when installed); Goggles 3 exactly as in 1.8.0.

Rules pinned here: (1) the model only by `getprop ro.build.product` in a shell on the goggles, never by USB strings;
(2) the top-level `firmwares` is Goggles 3 (e3t_zv902) only; (3) `models[product]` present: the Goggles 3 rows driven by
that entry's `modes`, Keep only with the record's `writes` (/system, bootloader, radio never: the record is set aside
for that model), absent: the 1.8.0 row; (4) only over a shell that is already there; no shell: what is needed, nothing
sent. Facts of N3 / Goggles 2 are keyed by model_key (product + bus name), never a Goggles 3 key.
No goggles, no adb: the fakes of tests/test_analog_read.py and tests/test_gui_180_models.py.
"""
import json
from pathlib import Path

import pytest

import test_analog_read as trd
import test_gui_180_models as t180
from fixtures.analog import channel_kit as kit
from gui import analog as an
from gui import analog_channel as ch

G3 = 'e3t_zv902'
N3, G2, INTEGRA = 'e3t_zv300', 'e3t_zv900', 'e3t_zv901'
N3_INC, G2_INC = '900123', '700456'
N3_BUS = 'DJI Goggles N3-1581F6Z'
WRITES = ['/vendor/tinkerglass', '/data/shramko-analog']


def model_version(ver='v0.6.0-alpha', **extra):
    v = kit.version(ver, status='experimental', modes=['permanent', 'temporary'], writes=list(WRITES),
                    tested_live=False)
    v.update(extra)
    return v


def models(n3=None, g2=None, **n3_top):
    m = [{'product': N3, 'name': 'DJI Goggles N3', 'needs': 'root-adb', 'firmwares': [
             {'incremental': N3_INC, 'name': '01.00.0900', 'versions': [n3 or model_version()]}]},
         {'product': G2, 'name': 'DJI Goggles 2', 'needs': 'root-adb-openg2', 'firmwares': [
             {'incremental': G2_INC, 'name': '01.00.0300', 'versions': [g2 or model_version('v0.6.0-g2')]}]}]
    m[0].update(n3_top)
    return m


def doc_with_models(m=None):
    return kit.channel(serial=6, models=m if m is not None else models())


def checked_doc(m=None):
    return ch.validate(doc_with_models(m), 'mainpc-2026-12')


G3_ONLY = ch.validate(kit.channel(serial=6), 'mainpc-2026-12')


# -- the channel ---------------------------------------------------------------------------------------------------------
def test_the_models_section_is_read_by_product_and_the_goggles3_part_is_unchanged():
    got = checked_doc()
    assert got['firmwares'] == G3_ONLY['firmwares'] and G3_ONLY['models'] == {} and set(got['models']) == {N3, G2}
    v0 = got['models'][N3]['firmwares'][N3_INC]['versions'][0]
    assert got['models'][N3]['needs'] == 'root-adb' and v0['status'] == 'experimental' and v0['tested_live'] is False
    for inc in ('38460', '32055'):
        assert trd.view(doc_with_models()).for_goggles(G3, inc) == trd.view(kit.channel(serial=6)).for_goggles(G3, inc)


def test_the_top_level_firmwares_are_goggles3_only_and_models_never_lists_goggles3():
    doc = kit.channel(serial=6, models=[dict(models()[0], product=G3)])
    doc['firmwares'].append({'device': N3, 'name': '01.00.0900', 'incremental': N3_INC, 'versions': [model_version()]})
    got = ch.validate(doc, 'mainpc-2026-12')
    assert not any(k.startswith(N3) for k in got['firmwares']) and got['models'] == {}
    v = trd.view(doc)
    assert v.for_goggles(N3, N3_INC)['known'] is False and not v.model_listed(N3) and not v.model_listed(G3)
    assert v.for_goggles(G3, '38460') == trd.view(kit.channel(serial=6)).for_goggles(G3, '38460')


@pytest.mark.parametrize('bad', [{'product': 'Goggles N3'}, {'product': None}, {'firmwares': 'x'},
                                 {'firmwares': [{'incremental': 'abc', 'versions': []}]},
                                 {'firmwares': [{'incremental': N3_INC, 'versions': [{'status': 'experimental'}]}]}])
def test_a_models_entry_that_does_not_pass_is_set_aside_and_goggles3_keeps_working(bad):
    got = checked_doc(models(**bad))
    assert set(got['models']) == {G2} and got['firmwares'] == G3_ONLY['firmwares']


def test_a_product_listed_twice_is_set_aside():
    m = models()
    assert set(checked_doc([m[0], m[0], m[1]])['models']) == {G2}


@pytest.mark.parametrize('where, path', [('version', '/system/bin/analog'), ('version', '/dev/block/by-name/boot'),
                                         ('version', '/data/bootloader.img'), ('model', '/vendor/firmware/radio.bin'),
                                         ('model', '/system')])
def test_system_bootloader_or_radio_in_the_writes_sets_the_model_aside_and_goggles3_is_untouched(where, path):
    m = models(n3=model_version(writes=WRITES + [path])) if where == 'version' else \
        models(n3={k: v for k, v in model_version().items() if k != 'writes'}, writes=WRITES + [path])
    got = checked_doc(m)
    assert set(got['models']) == {G2} and got['firmwares'] == G3_ONLY['firmwares']


TEMP_FWS = [{'name': '01.00.1600', 'incremental': '38460', 'versions': [kit.version('v0.5.2-alpha', modes=['temporary'])]}]


def test_signer_rule_and_withdrawals_cover_the_models_versions():
    ch.validate(kit.channel(serial=6, fws=TEMP_FWS), 'laptop-2026-12')    # Goggles 3 Temporary only: the laptop may
    with pytest.raises(ch.ChannelError) as e:
        ch.validate(kit.channel(serial=6, fws=TEMP_FWS, models=models()), 'laptop-2026-12')    # a Keep of N3: not
    assert e.value.why == 'signature'
    temp = model_version(modes=['temporary'])
    gone = models(n3=temp, g2=model_version('v0.6.0-g2', status='withdrawn', modes=['temporary']))
    got = ch.validate(kit.channel(serial=6, fws=TEMP_FWS, models=gone), 'laptop-2026-12')
    assert kit.sha('v0.6.0-g2') in got['withdrawn']
    assert trd.view(doc_with_models(gone)).for_goggles(G2, G2_INC)['main'] is None


def test_n3_and_goggles2_get_keep_and_try_from_their_modes():
    v = trd.view(doc_with_models())
    for product, inc, needs in ((N3, N3_INC, 'root-adb'), (G2, G2_INC, 'root-adb-openg2')):
        g = v.for_goggles(product, inc)
        assert g['known'] and g['key'] == '%s/%s' % (product, inc) and g['model']['needs'] == needs
        assert sorted(g['main']['cards']) == ['permanent', 'temporary'] and g['main']['writes'] == WRITES
    assert v.for_goggles(N3, '1')['known'] is False and v.for_goggles(N3, '1')['fw_list'] == ['01.00.0900']


def test_the_model_writes_come_from_the_record_version_else_model():
    m = models(n3={k: v for k, v in model_version().items() if k != 'writes'}, writes=['/vendor/shramko-analog/'])
    g = trd.view(doc_with_models(m)).for_goggles(N3, N3_INC)
    assert g['main']['writes'] == ['/vendor/shramko-analog/'] and 'permanent' in g['main']['cards']


@pytest.mark.parametrize('n3, cards', [
    (model_version(writes=[]), []),                                          # review 39 H1: no writes, no Try either
    (model_version(writes=[], modes=['permanent']), []),                     # no writes, no Try in modes: nothing
    (model_version(modes=['permanent']), ['permanent']),                     # Try missing: only Keep
    (model_version(writes=['/vendor/bin/n3_analog']), []),                   # review 39 M2: not a project folder
    (model_version(writes=['/data/property/']), []),                         # not a project folder
])
def test_keep_only_with_listed_writes_and_try_only_with_temporary(n3, cards):
    g = trd.view(doc_with_models(models(n3=n3))).for_goggles(N3, N3_INC)
    assert sorted(g['main']['cards']) == cards, g['main']['why_not']


def test_keep_needs_a_channel_from_the_last_24_hours_as_on_goggles3():
    v = trd.view(doc_with_models())
    v.validated_at = v.now - ch.INSTALL_FRESH_S - 60
    assert v.for_goggles(N3, N3_INC)['main']['cards'] == ['temporary']


# -- the panel ------------------------------------------------------------------------------------------------------------
def n3_adb(product=N3, device=N3, inc=N3_INC):
    adb = trd.FakeAdb(device=device + '\r\n', incremental=inc + '\r\n')
    adb.answers['getprop'] = t180.listing('01.00.0900')
    if product is not None:
        adb.answers['ro.build.product'] = product + '\r\n'
    return adb


def checked(tmp_path, adb, doc=None):
    w = t180.e3.world(tmp_path, t180.N3_ADB, adb=adb)
    w.chan = trd.view(doc or doc_with_models())
    w.api.open()
    return w, w.api.check()


def shells(w):
    return [c[2] for c in w.adb.calls if c[0] == 'shell']


@pytest.mark.parametrize('product, inc, needs', [(N3, N3_INC, 'root-adb'), (G2, G2_INC, 'root-adb-openg2')])
def test_a_listed_model_gets_the_goggles3_ready_row_keep_first_try_second(tmp_path, product, inc, needs):
    w, r = checked(tmp_path, n3_adb(product, product, inc))
    row, read = r['row'], r['read']
    assert row['row'] == 'ready' and row['primary'] == 'install' and row['actions'][:2] == ['install', 'start'], row
    assert read['model']['needs'] == needs and read['device'] == product and read['main_fw'] is True
    assert read['bus_key'] == an.model_key(product, N3_BUS) and read['bus_key'] != an.bus_key(N3_BUS)
    assert 'getprop ro.build.product' in shells(w) and all(s.startswith('getprop') for s in shells(w))
    assert w.reached == [] and w.ask.calls == [] and w.fp.verbs == ['status']


@pytest.mark.parametrize('product, device', [(G2, N3), (None, N3), (INTEGRA, INTEGRA)])
def test_a_wrong_missing_or_unlisted_product_keeps_the_180_row(tmp_path, product, device):
    w, r = checked(tmp_path, n3_adb(product=product, device=device))
    assert r['row']['row'] == 'other_goggles' and r['row']['primary'] == 'ask_analog'
    assert w.fp.verbs == [] and not w.api.install(consent=True)['ok'] and not w.api.start(consent=True)['ok']
    assert w.fp.verbs == []


def test_n3_without_a_models_entry_keeps_the_180_row(tmp_path):
    w, r = checked(tmp_path, n3_adb(), doc=kit.channel(serial=6))
    assert r['row']['row'] == 'other_goggles' and r['row']['params']['status'] == 'n3_fw' and w.fp.verbs == []


def test_no_shell_says_what_is_needed_and_sends_nothing(tmp_path):
    w = t180.e3.world(tmp_path, t180.N3_STOCK)
    w.chan = trd.view(doc_with_models())
    row = w.api.open()['row']
    assert row['row'] == 'model_no_shell' and row['primary'] is None and row['actions'] == []
    assert row['params']['needs'] == ['root-adb', 'root-adb-openg2']
    assert not w.api.check()['ok'] and not w.api.install(consent=True)['ok']
    assert w.adb.calls == [] and w.ask.calls == [] and w.reached == [] and w.fp.verbs == []


def argv_of(w, verb):
    return next(a for a, _kw in w.fp.calls if a[len(kit_program()) + 1] == verb)


def kit_program():
    import test_analog_runner as tr
    return tr.FAKE_PROGRAM


def test_keep_on_n3_installs_after_consent_with_no_usb_off_and_its_own_key(tmp_path):
    w, r = checked(tmp_path, n3_adb())
    no = w.api.install(consent=False)
    assert not no['ok'] and no['code'] == 'consent' and w.fp.verbs == ['status']
    yes = w.api.install(consent=True)
    assert yes['ok'], yes
    w.wait_state('installed', 'error', 'not_restored', 'not_as_declared')
    assert w.api.snapshot()['state'] == 'installed', w.api.snapshot()
    assert w.fp.verbs == ['status', 'status', 'install'], w.fp.verbs       # no usb-off on N3
    argv = argv_of(w, 'install')
    assert '--accept-risk' in argv and argv[argv.index('--expect-device') + 1] == trd.SERIAL
    assert argv[argv.index('--expect-incremental') + 1] == N3_INC
    saved = json.loads((Path(w.api._base) / an.PANEL_STATE).read_text(encoding='utf-8')) \
        if hasattr(w.api, '_base') else w.api._saved
    keys = saved.get(an.KEEP_FACTS) or []
    assert an.model_key(N3, N3_BUS) in keys and an.bus_key(N3_BUS) not in keys


def test_try_on_goggles2_runs_status_then_try_after_consent(tmp_path):
    w, r = checked(tmp_path, n3_adb(G2, G2, G2_INC))
    assert not w.api.start(consent=False)['ok'] and w.fp.verbs == ['status']
    res = w.api.start(consent=True)
    assert res['ok'], res
    w.wait_state('running', 'error', 'idle')
    assert w.fp.verbs[:3] == ['status', 'status', 'try'], w.fp.verbs


def as_installed(w, ver='v0.6.0-alpha'):
    """The fake package store records one fixed sha256 for every install; the real one records the offer's zip."""
    rec = w.pk._installed.pop(w.pk.pkg.sha256)
    w.pk._installed[kit.sha(ver)] = rec


def test_installed_n3_shows_remove_and_on_off_and_no_update(tmp_path):
    w, r = checked(tmp_path, n3_adb())
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed', 'error')
    as_installed(w)
    row = w.api.check()['row']
    assert row['row'] == 'installed' and set(row['actions']) >= {'remove', 'boot_switch'} and 'update' not in row['actions']


def test_a_press_is_refused_when_the_goggles_changed_since_the_check(tmp_path):
    adb = n3_adb()
    w, r = checked(tmp_path, adb)
    adb.answers['ro.build.product'] = G2 + '\r\n'
    res = w.api.install(consent=True)
    assert not res['ok'] and res['code'] == 'changed' and w.fp.verbs == ['status']


def test_a_press_is_refused_when_the_offer_was_withdrawn_since_the_check(tmp_path):
    w, r = checked(tmp_path, n3_adb())
    w.chan = trd.view(doc_with_models(models(n3=model_version(status='withdrawn'))))
    res = w.api.install(consent=True)
    assert not res['ok'] and w.fp.verbs == ['status']


# -- texts ---------------------------------------------------------------------------------------------------------------
KEYS = ('analog.row.model_no_shell', 'analog.model_note', 'analog.needs.root_adb', 'analog.needs.root_adb_openg2')


def test_the_texts_are_in_all_14_languages_with_their_values():
    folder = Path(an.__file__).parent / 'ui' / 'i18n'
    files = sorted(folder.glob('*.json'))
    assert len(files) == 15
    en = json.loads((folder / 'en.json').read_text(encoding='utf-8'))
    assert 'not checked live by us' in en['analog.model_note']
    for f in files:
        t = json.loads(f.read_text(encoding='utf-8'))
        for k in KEYS:
            assert t.get(k), (f.name, k)
            for var in ('{model}', '{need}'):
                assert (var in en[k]) == (var in t[k]), (f.name, k, var)


# -- gap 1 (lead 18.12): the PC screen's start check knows the N3 / Goggles 2 Keep keys ------------------------------------
G2_BUS = 'DJI Goggles 2-0A1B2C'


def panel_file(tmp_path, monkeypatch, **facts):
    """The window is not open: the gate reads panel-state.json from this folder (console, bridge)."""
    monkeypatch.setattr(an, 'ACTIVE', None)
    monkeypatch.setattr(an.ar, 'default_base', lambda: tmp_path)
    (tmp_path / an.PANEL_STATE).write_text(json.dumps(facts), encoding='utf-8')


def test_a_keep_on_n3_from_this_pc_stops_the_pc_screen_even_with_the_pause_yes(tmp_path):
    """1.8.0 code read a model key as "unknown goggles": the window asked P1 and a yes (or --cli --pause-analog) passed
    it, so the PC screen started over a running Analog FPV that nothing can pause on N3 / Goggles 2."""
    w, r = checked(tmp_path, n3_adb())
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed', 'error')
    assert w.api.pc_screen_gate(N3_BUS) == 'keep_model'
    assert w.api.pc_screen_gate(N3_BUS, pause_ok=True) == 'keep_model'


def test_the_console_start_check_refuses_a_model_keep_with_and_without_pause_analog(tmp_path, monkeypatch):
    import shramko_goggles_link as sl
    panel_file(tmp_path, monkeypatch, **{an.KEEP_FACTS: [an.model_key(N3, N3_BUS)]})
    assert sl.start_gate(['--goggles', N3_BUS]) == 'keep_model'
    assert sl.start_gate(['--goggles', N3_BUS, '--cli', sl.PAUSE_ANALOG_FLAG]) == 'keep_model'
    assert 'cannot pause it on this model' in sl.ANALOG_GATE_TEXTS['keep_model']


def test_a_goggles3_keep_still_takes_the_pause_question_and_a_g3_bus_never_reads_as_a_model():
    g3_bus = 'Goggles3-1581F6Z9'
    saved = {an.KEEP_FACTS: [an.bus_key(g3_bus), an.model_key(N3, N3_BUS)]}
    assert an.keep_gate(saved, g3_bus) == 'keep' and an.keep_gate(saved, g3_bus, pause_ok=True) is None
    assert an.keep_gate(saved, None) == 'keep' and an.keep_gate(saved, None, pause_ok=True) is None
    assert an.keep_gate(saved, N3_BUS, pause_ok=True) == 'keep_model'


def test_the_goggles2_bridge_does_not_start_over_a_keep_from_this_pc(tmp_path, monkeypatch):
    import bridge_goggles2 as bridge
    import device_profiles
    import shramko_goggles_link as sl
    panel_file(tmp_path, monkeypatch, **{an.KEEP_FACTS: [an.model_key(G2, G2_BUS)]})
    monkeypatch.setattr(sl, 'bridge_import_stop', lambda: None)
    monkeypatch.setattr(sl, 'say', lambda text='': None)
    monkeypatch.setattr(sl, 'log_only', lambda text: None)
    monkeypatch.setattr(bridge, 'wait_for_device', lambda *a, **k: {
        'bus_name': G2_BUS, 'instance_id': 'USB\\VID_2CA3&PID_0020\\0A1B2C', 'code': 'zv900', 'verdict': 'zv900'})
    monkeypatch.setattr(device_profiles, 'dispatch', lambda code, verdict, experimental=False: 'bridge')
    # nothing past the gate may run in a test (no process list, no USB): it fails here instead
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a, **k: pytest.fail('the bridge went past the analog gate'))
    monkeypatch.setattr(bridge, 'run_bridge', lambda *a, **k: pytest.fail('the bridge went past the analog gate'))
    with pytest.raises(sl.Fatal) as e:
        sl.bridge_path(['--experimental-bridge', sl.GOGGLES2_CONSENT_FLAG])
    assert 'cannot pause it on this model' in str(e.value) and 'Nothing was sent' in str(e.value)


class ShellFake:
    def __init__(self, product, present):
        self.product, self.present, self.calls = product, present, []

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd == 'getprop ro.build.product':
            return self.product + '\r\n'
        return ''.join(p + '\n' for p in self.present if p in cmd.split())


def test_a_keep_from_another_pc_is_found_on_the_n3_by_the_record_paths_read_only():
    view = trd.view(doc_with_models())
    sh = ShellFake(N3, ['/vendor/tinkerglass'])
    assert an.model_kept_on(sh, view) == ['/vendor/tinkerglass']
    assert sh.calls == ['getprop ro.build.product', 'ls -d /data/shramko-analog /vendor/tinkerglass 2>/dev/null']
    assert an.model_kept_on(ShellFake(N3, []), view) == []
    assert an.model_kept_on(ShellFake(INTEGRA, ['/vendor/tinkerglass']), view) == []     # no record: 1.8.0
    assert an.model_kept_on(ShellFake(G3, ['/vendor/tinkerglass']), view) == []          # Goggles 3: its own path


def n3_receiver_path(monkeypatch, present):
    """187-n3-whole: the N3 PC screen's path with the device bring-up and the v0.6.3 chain replaced by
    fakes; the firmware gate and the Keep check run for real. The launcher hands the Keep check to the device, the chain
    asks it (before_change) when its own checks passed and adb answers; its read-only queries go through device.shell,
    which answers like an N3 with `present` on it."""
    import deadman
    import n3_transport
    import n3_video0
    import shramko_goggles_link as sl
    monkeypatch.setattr(ch.ChannelStore, 'cached', lambda self, problem=None: trd.view(doc_with_models()))
    sh, events, said = ShellFake(N3, present), [], []

    class FakeDev:
        def __init__(self, firmware=None, log=None):
            events.append(('dev',))

        def enable_developer_access(self):
            raise AssertionError('the chain does it, and only when adb has no root yet')

        def shell(self, cmd, timeout=20.0):
            events.append(('channel', cmd))
            return 0, sh(cmd)

        def on_stop(self):
            events.append(('on_stop',))

    monkeypatch.setattr(n3_transport, 'RealN3Device', FakeDev)

    def chain(dev=None, **k):
        events.append(('checks',))
        why = dev.kept()
        if why:
            said.append('[n3] ' + why)
            return 1
        events.append(('receiver',))
        return 0
    monkeypatch.setattr(n3_transport, 'run_screen', chain)
    monkeypatch.setattr(n3_video0, 'run', lambda **k: (events.append(('receiver',)), 0)[1])
    monkeypatch.setattr(deadman, 'install', lambda *a, **k: events.append(('deadman',)))
    monkeypatch.setattr(sl, 'say', said.append)
    monkeypatch.setattr(sl, 'environment_report', lambda: 'Graphics: a card')     # it reads this PC's USB list
    rc = sl.n3_stream_mode(['--experimental-n3-stream', '--n3-firmware=01.00.0900'])
    return rc, events, said, sh


def test_the_n3_pc_screen_stops_before_its_receiver_when_analog_is_kept_there(monkeypatch):
    import shramko_goggles_link as sl
    rc, events, said, sh = n3_receiver_path(monkeypatch, ['/data/shramko-analog'])
    assert rc == 1
    assert said[-1] == '[n3] ' + sl.N3_ANALOG_KEPT_TEXT + ' (found: /data/shramko-analog)', said
    assert 'cannot pause it on this model' in sl.N3_ANALOG_KEPT_TEXT
    assert 'Nothing was changed on the goggles' in sl.N3_ANALOG_KEPT_TEXT
    # the same read-only query the models check makes, over the device adb, after developer access is up
    assert sh.calls == ['getprop ro.build.product', 'ls -d /data/shramko-analog /vendor/tinkerglass 2>/dev/null']
    # asked inside the chain, after its checks: before them the goggles are still coming back on USB (review 25.12)
    assert [e[0] for e in events] == ['dev', 'deadman', 'checks', 'channel', 'channel'], events


def test_a_keep_on_the_n3_pushes_nothing_and_leaves_the_dji_screen_alone(monkeypatch):
    rc, events, said, sh = n3_receiver_path(monkeypatch, ['/vendor/tinkerglass'])
    assert rc == 1
    kinds = [e[0] for e in events]
    assert 'receiver' not in kinds, events          # and the dead man does nothing before the first change (emergency_restore)
    sent = [e[1] for e in events if e[0] == 'channel']
    assert sent == sh.calls and len(sent) == 2, sent            # only the read-only query went to the goggles
    for cmd in sent:
        for change in ('n3_video0_rx', 'shramko-n3', 'printf', 'base64', 'setprop', 'mkdir', 'rm ', 'chmod'):
            assert change not in cmd, cmd


def test_with_no_keep_on_the_n3_the_receiver_path_goes_on_after_the_check(monkeypatch):
    rc, events, said, sh = n3_receiver_path(monkeypatch, [])
    assert rc == 0
    kinds = [e[0] for e in events]
    # the v0.6.3 chain (n3_transport.run_screen) checks first, then the two read-only queries of the Keep question, then
    # with no Keep the receiver
    assert kinds == ['dev', 'deadman', 'checks', 'channel', 'channel', 'receiver'], events


# -- gap 2: Update per model ----------------------------------------------------------------------------------------------
def newer_doc(old, new):
    m = models(n3=old, g2=old)
    for e in m:
        e['firmwares'][0]['versions'] = [new, old]
    return doc_with_models(m)


def installed_then_newer(tmp_path, product, inc):
    w, r = checked(tmp_path, n3_adb(product, product, inc))
    assert w.api.install(consent=True)['ok']
    w.wait_state('installed', 'error')
    as_installed(w)
    w.chan = trd.view(newer_doc(model_version('v0.6.0-alpha'), model_version('v0.6.1-alpha')))
    return w, w.api.check()


def test_goggles2_update_waits_for_the_same_goggles_to_come_back_then_installs(tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(an, 'POLL_S', 0.005)
    w, r = installed_then_newer(tmp_path, G2, G2_INC)
    assert r['row']['row'] == 'update' and r['row']['params']['new'] == 'v0.6.1-alpha', r['row']
    assert w.api.update(consent=True)['ok']
    w.wait_state('power_cycle', 'error')
    assert w.api.status()['state'] == 'power_cycle', w.api.snapshot()
    before = list(w.fp.verbs)
    assert before[-2:] == ['remove', 'status'] or before[-1] == 'remove', before
    w.nodes[:] = []
    time.sleep(0.05)
    assert w.fp.verbs == before                     # nothing while the goggles are away
    w.nodes[:] = list(t180.N3_ADB)
    w.wait_state('installed', 'error')
    assert w.api.snapshot()['state'] == 'installed', w.api.snapshot()
    after = w.fp.verbs[len(before):]
    assert after[-1] == 'install' and 'usb-off' not in w.fp.verbs, after
    argv = [a for a, _kw in w.fp.calls if a[len(kit_program()) + 1] == 'install'][-1]
    assert argv[argv.index('--expect-device') + 1] == trd.SERIAL


def test_goggles2_update_installs_nothing_when_other_goggles_come_back(tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(an, 'POLL_S', 0.005)
    w, r = installed_then_newer(tmp_path, G2, G2_INC)
    assert w.api.update(consent=True)['ok']
    w.wait_state('power_cycle', 'error')
    before = list(w.fp.verbs)
    w.nodes[:] = []
    time.sleep(0.05)
    w.adb.answers['ro.build.product'] = N3 + '\r\n'         # same bus, another product by getprop
    w.nodes[:] = list(t180.N3_ADB)
    w.wait_state('error', 'installed')
    assert w.api.snapshot()['state'] == 'error' and 'install' not in w.fp.verbs[len(before):]


def test_n3_update_stays_hidden_and_says_remove_then_keep(tmp_path):
    w, r = installed_then_newer(tmp_path, N3, N3_INC)
    row = r['row']
    assert row['row'] == 'installed_newer_model' and 'update' not in row['actions'], row
    assert set(row['actions']) >= {'remove', 'boot_switch'} and row['params']['new'] == 'v0.6.1-alpha'
    n = len(w.fp.verbs)
    assert not w.api.update(consent=True)['ok'] and len(w.fp.verbs) == n


GAP_KEYS = ('analog.row.installed_newer_model', 'py.stream.analog_keep_model')


def test_the_gap_texts_are_in_all_14_languages():
    folder = Path(an.__file__).parent / 'ui' / 'i18n'
    en = json.loads((folder / 'en.json').read_text(encoding='utf-8'))
    assert 'Remove, then Keep' in en['analog.row.installed_newer_model']
    from gui import stream
    assert en['py.stream.analog_keep_model'] == stream.ANALOG_KEEP_MODEL_TEXT == stream.ANALOG_GATE_TEXTS['keep_model']
    for f in sorted(folder.glob('*.json')):
        t = json.loads(f.read_text(encoding='utf-8'))
        for k in GAP_KEYS:
            assert t.get(k) and (f.stem == 'en' or t[k] != en[k]), (f.name, k)
            for var in ('{old}', '{new}'):
                assert (var in en[k]) == (var in t[k]), (f.name, k, var)


# -- review 39 (adversary on cce3493a, lead 18.12): the safety fixes --------------------------------------------------------
def model_final(verb, wrote):
    import test_analog_runner as tr
    state = tr.NEXT.get(verb, 'not_installed')
    return tr.final(verb, state, result={'state': state, 'wrote': list(wrote)})


def n3_nodes(name):
    """The N3 of tests/test_gui_180_models.py in ADB mode under the same Windows instance id, with bus name `name`."""
    return [trd.node(t180.N3_ID, name)] + list(t180.N3_ADB[1:])


def checked_on(tmp_path, nodes, adb=None, doc=None):
    w = t180.e3.world(tmp_path, nodes, adb=adb or n3_adb())
    w.chan = trd.view(doc or doc_with_models())
    w.api.open()
    return w, w.api.check()


NO_WRITES = [model_version(writes=[], modes=['temporary']),
             {k: v for k, v in model_version(modes=['temporary']).items() if k != 'writes'}]


def test_h1_a_model_version_without_writes_is_not_runnable_and_the_panel_says_no_analog_yet(tmp_path):
    for n3 in NO_WRITES:
        g = trd.view(doc_with_models(models(n3=n3))).for_goggles(N3, N3_INC)
        assert g['main']['runnable'] is False and g['main']['cards'] == [] and 'writes' in g['main']['why_not'], g
    w, r = checked(tmp_path, n3_adb(), doc=doc_with_models(models(n3=NO_WRITES[0])))
    assert r['row']['row'] == 'model_no_analog' and r['row']['primary'] is None and r['row']['actions'] == [], r['row']
    assert not w.api.start(consent=True)['ok'] and not w.api.install(consent=True)['ok']
    assert 'try' not in w.fp.verbs and 'install' not in w.fp.verbs, w.fp.verbs


def test_h1_the_write_check_of_a_model_run_always_runs_and_none_never_skips_it(tmp_path):
    from gui import analog_runner as ar
    bad = model_final('try', ['/system/bin/x'])
    assert ar.judge('try', 0, bad, writes=None, model=N3)[0] == 'not_as_declared'
    assert ar.judge('try', 0, bad, writes=[], model=N3)[0] == 'not_as_declared'
    assert ar.judge('try', 0, model_final('try', []), writes=None, model=N3)[0] == 'done'
    assert ar.judge('try', 0, bad, writes=None)[0] == 'done'      # Goggles 3 exactly as before
    w, r = checked(tmp_path, n3_adb(G2, G2, G2_INC))
    assert an._model_run(r['read'], None, w.pk, w.pk.pkg) == {'model': G2, 'writes': []}   # nothing installed: []
    assert an._model_run({'device': G3}, None, w.pk, w.pk.pkg) == {}
    assert w.api.start(consent=True)['ok']
    w.wait_state('running', 'error', 'idle')
    s = w.runner.session
    assert s['model'] == G2 and s['writes'] == WRITES, s      # the Try (and its Stop's end) are judged by them


def test_m3_the_post_run_check_of_a_model_uses_its_own_rule_not_the_goggles3_allowlist(tmp_path):
    from gui import analog_runner as ar
    good = model_final('install', ['/vendor/shramko-analog/n3_analog'])
    assert ar.judge('install', 0, good, writes=['/vendor/shramko-analog'], model=N3)[0] == 'done'
    assert ar.judge('install', 0, good, writes=['/vendor/shramko-analog'])[0] == 'not_as_declared'    # the G3 rule
    for wrote in (['/system/bin/x'], ['/vendor/tinkerglass/x'], ['/data/local/tmp/eyepiece_bridge']):
        got = ar.judge('install', 0, model_final('install', wrote), writes=['/vendor/shramko-analog'], model=N3)
        assert got[0] == 'not_as_declared', wrote
    w, r = checked(tmp_path, n3_adb(), doc=doc_with_models(models(n3=model_version(writes=['/vendor/shramko-analog/']))))
    w.fp.script['install'] = {'final': good}
    assert w.api.install(consent=True)['ok']
    assert w.wait_state('installed', 'error', 'not_restored', 'not_as_declared') == 'installed', w.api.snapshot()


@pytest.mark.parametrize('order', ['bad_first', 'good_first', 'case'])
def test_m1_a_product_listed_twice_is_set_aside_also_when_one_copy_fails(order):
    m = models()
    bad = dict(m[0], writes=['/system/bin/analog']) if order != 'case' else dict(m[0], product='E3T_ZV300')
    pair = [m[0], bad] if order == 'good_first' else [bad, m[0]]
    assert set(checked_doc(pair + [m[1]])['models']) == {G2}
    assert trd.view(doc_with_models(pair + [m[1]])).for_goggles(N3, N3_INC)['known'] is False


@pytest.mark.parametrize('path', [
    '/etc/analog', '/cache/upgrade_test', '/tmp/odji_rows.shm', '/mnt/media_rw/sdcard0/DCIM',     # outside the two
    '/vendor', '/vendor/', '/data/', '/data/local/', '/data/local/tmp/x', '/data/local/tmp/eyepiece_bridge',
    '/data/adb/service.d/', '/vendor/etc/init/x.rc', '/vendor/etc/', '/vendor/lib/modules/x.ko',
    '/vendor/lib64/modules/', '/vendor/lib/', '/vendor/firmware/', '/data/modem_cfg', '/vendor/../system/bin/x',
    '/vendor//x', '/data/./shramko-analog'])
def test_m2_the_deny_list_wins_over_any_record_and_sets_the_model_aside(path):
    assert ch._never_written(path) and not ch.model_write_allowed(path, N3)
    for m in (models(n3=model_version(writes=WRITES + [path])),
              models(n3={k: v for k, v in model_version().items() if k != 'writes'}, writes=WRITES + [path])):
        got = checked_doc(m)
        assert set(got['models']) == {G2} and got['firmwares'] == G3_ONLY['firmwares']


@pytest.mark.parametrize('path, ok', [
    ('/vendor/tinkerglass', True), ('/vendor/tinkerglass/', True), ('/vendor/shramko-analog/bin/n3', True),
    ('/data/shramko-analog/', True), ('/data/tinkerglass/x', True),
    ('/vendor/bin/n3_analog', False), ('/data/property/', False), ('/data/system/packages.xml', False),
    ('/data/misc/adb/adb_keys', False), ('/vendor/tinkerglassx', False), ('/VENDOR/tinkerglass', False),
    ('/data/vendor/tinkerglass', False), ('/vendor/lib/libanalog.so', False)])
def test_m2_a_model_writes_only_under_its_project_folders(path, ok):
    assert ch.model_write_allowed(path, N3) is ok and ch.model_write_allowed(path, G2) is ok
    assert ch.model_writes_ok([path], N3) is ok


def test_m2_the_boot_hook_table_is_empty_for_n3_and_goggles2_and_takes_exact_files_only(monkeypatch):
    assert ch.MODEL_BOOT_HOOK_FILES == {N3: (), G2: ()}
    monkeypatch.setitem(ch.MODEL_BOOT_HOOK_FILES, N3, ('/vendor/bin/n3_hook.sh', '/system/bin/hook',
                                                       '/data/local/tmp/hook', '/vendor/etc/init/hook.rc'))
    assert ch.model_write_allowed('/vendor/bin/n3_hook.sh', N3)
    assert not ch.model_write_allowed('/vendor/bin/n3_hook.sh/', N3)     # a folder form: never
    assert not ch.model_write_allowed('/vendor/bin/n3_hook.sh', G2) and not ch.model_write_allowed('/vendor/bin/n3_hook.sh')
    for denied in ('/system/bin/hook', '/data/local/tmp/hook', '/vendor/etc/init/hook.rc'):     # the deny list wins
        assert not ch.model_write_allowed(denied, N3), denied


def test_m4_a_bus_name_without_a_unit_serial_is_the_unknown_key_and_try_and_keep_are_refused(tmp_path):
    for name in ('DJI Goggles N3', 'DJI Goggles-2', 'DJI Goggles N3-ABCDEFG', '', None):
        assert an.model_key(N3, name) is None, name
    assert an.model_key(N3, N3_BUS) == an.model_key(N3, 'DJI Goggles N3-1581f6z') is not None
    assert an.model_key(N3, N3_BUS) != an.model_key(N3, 'DJI Goggles N3-2222X9Y')
    assert an.model_key(N3, N3_BUS) != an.model_key(G2, N3_BUS)
    for press in ('install', 'start'):
        w, r = checked_on(tmp_path / press, n3_nodes('DJI Goggles N3'))
        assert r['read']['model']['product'] == N3 and r['read']['bus_key'] is None, r['read']
        res = getattr(w.api, press)(consent=True)
        assert not res['ok'] and res['code'] == 'changed', res
        assert w.fp.verbs == ['status'], w.fp.verbs


def test_l2_a_press_is_refused_when_another_unit_of_the_same_model_sits_on_the_same_port(tmp_path):
    w, r = checked_on(tmp_path, n3_nodes(N3_BUS))
    assert r['row']['row'] == 'ready' and w.fp.verbs == ['status']
    w.nodes[:] = n3_nodes('DJI Goggles N3-2222X9Y')       # the same Windows instance id, another unit serial
    res = w.api.start(consent=True)
    assert not res['ok'] and res['code'] == 'changed' and w.fp.verbs == ['status'], (res, w.fp.verbs)


def test_l2_the_runners_device_check_reads_the_product_again_before_each_run(tmp_path, monkeypatch):
    adb = n3_adb()
    w, r = checked_on(tmp_path, n3_nodes(N3_BUS), adb=adb)
    assert r['row']['row'] == 'ready' and w.fp.verbs == ['status']
    real = an.identity_model

    def then_another_product(a, device):
        got = real(a, device)
        adb.answers['ro.build.product'] = G2 + '\r\n'   # after the press's own identity read, before the runner's
        return got

    monkeypatch.setattr(an, 'identity_model', then_another_product)
    res = w.api.start(consent=True)
    assert not res['ok'] and w.fp.verbs == ['status'], (res, w.fp.verbs)
    assert w.api._adb_devices() == []
    adb.answers['ro.build.product'] = N3 + '\r\n'
    assert w.api._adb_devices() == [trd.SERIAL]           # the same pin passes again with the product it was taken for


@pytest.mark.parametrize('live', [False, True])
def test_l3_the_not_checked_live_note_follows_tested_live(tmp_path, live):
    doc = doc_with_models(models(n3=model_version(tested_live=live)))
    assert trd.view(doc).for_goggles(N3, N3_INC)['model']['tested_live'] is live
    w, r = checked(tmp_path, n3_adb(), doc=doc)
    assert r['read']['model']['tested_live'] is live
    html = (Path(an.__file__).parent / 'ui' / 'shell.html').read_text(encoding='utf-8')
    line = next(ln for ln in html.splitlines() if "anaShow('ana-model-note'" in ln)
    assert "mdl.tested_live ? '' : ggl.t('analog.model_note'" in line


def test_review39_the_no_analog_text_is_in_all_14_languages_and_inline():
    folder = Path(an.__file__).parent / 'ui' / 'i18n'
    k = 'analog.row.model_no_analog'
    en = json.loads((folder / 'en.json').read_text(encoding='utf-8'))
    assert 'no Analog FPV for this goggles model yet' in en[k] and '{' not in en[k]
    files = sorted(folder.glob('*.json'))
    assert len(files) == 15
    for f in files:
        t = json.loads(f.read_text(encoding='utf-8'))
        assert t.get(k) and (f.stem == 'en' or t[k] != en[k]) and '{' not in t[k], f.name
    assert json.dumps(en[k])[1:-1] in (folder.parent / 'shell.html').read_text(encoding='utf-8')
