# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lead decisions 14.12 (3), lane 171-analog: D13, the goggles' own state at Start (orchestrator/deploy_goggles3.py
coexist_gate). /vendor/tinkerglass gone but an analog process still in memory: the PC screen is refused with the
power-cycle text, read-only (one TG_STATE read, nothing written). No adb, no goggles."""
import json
import types
from pathlib import Path

import pytest

import deploy_goggles3 as dg
import foreign_mods
import test_analog_read as trd
import tg_coexist as tc
from gui import analog, stream
from gui import analog_channel as ch
from test_analog_facts_1412b import _facts_of, _stock
from test_analog_keep_per_goggles import A, B, SwitchAdb, nodes_of, plug
from test_tg_coexist_detect import SL, SV, UI_START, base, flock

FIX = Path(__file__).resolve().parent / 'fixtures' / 'analog'


def _real_serial2():
    doc = ch.check_bytes((FIX / 'channel_serial2.json').read_bytes(), (FIX / 'channel_serial2.json.sig').read_bytes())
    assert doc['signer'] == 'mainpc-2026-12' and doc['serial'] == 2
    return {(f['incremental'], v['version']): v for f in doc['firmwares'].values() for v in f['versions']}


def test_d16_natartos_watchdog_state_is_the_one_goggles_link_name_the_analog_package_may_write():
    entries = _real_serial2()
    assert ch.start_problems(entries[('38460', 'v0.5.2-alpha')], '37.0.3-16887417') == []
    assert ch.start_problems(entries[('38460', 'v0.5.1-alpha')], '37.0.3-16887417') == []
    assert ch.write_allowed('/data/local/tmp/natartos_watchdog.state') is True
    others = sorted((ch.GGL_TMP_FILES | ch.GGL_TMP_MORE) - {'natartos_watchdog.state'})
    assert len(others) == len(ch.GGL_TMP_FILES) + len(ch.GGL_TMP_MORE) - 1
    for name in others + ['natartos_watchdog.state/', 'sub/natartos_watchdog.state', 'natartos_watchdog.state.tmp',
                          'natartos_watchdog.state.b64', '.ggl_probe_1']:
        assert ch.write_allowed('/data/local/tmp/' + name) is False, name
        v = dict(entries[('38460', 'v0.5.2-alpha')])
        v['writes'] = v['writes'] + ['/data/local/tmp/' + name]
        assert ch.start_problems(v, '37.0.3-16887417') == ['writes'], name


def test_d17_the_whole_data_local_tmp_folder_only_for_the_pinned_v051_and_v031_entries():
    entries = _real_serial2()
    adb = '37.0.3-16887417'
    v51, v31 = entries[('38460', 'v0.5.1-alpha')], entries[('32055', 'v0.3.1-alpha')]
    assert '/data/local/tmp/' in v51['writes'] and '/data/local/tmp/' in v31['writes']
    assert ch.start_problems(v51, adb) == [] and ch.tmp_folder_ok(v31)     # v0.3.1: 'protocol' only (1400, no Start)
    assert ch.start_problems(v31, adb) == ['protocol']
    assert ch.GGL_TMP_WHOLE_OK == {(v51['version'], v51['zip_sha256']), (v31['version'], v31['zip_sha256'])}
    v52 = entries[('38460', 'v0.5.2-alpha')]
    for whole in ('/data/local/tmp/', '/data/local/tmp'):
        for v, why in ((dict(v52, writes=v52['writes'] + [whole]), 'v0.5.2 + the folder'),
                       (dict(v51, zip_sha256='0' * 64), 'v0.5.1 with other bytes'),
                       (dict(v51, version='v0.5.3-alpha'), 'other version, same bytes'),
                       (dict(v31, version='v0.5.1-alpha'), 'v0.3.1 bytes named v0.5.1')):
            v = dict(v, writes=[w for w in v['writes'] if w.rstrip('/') != '/data/local/tmp'] + [whole])
            assert ch.tmp_folder_ok(v) is False, (why, whole)
            assert 'writes' in ch.start_problems(v, adb), (why, whole)
    narrow = dict(v52, writes=v52['writes'] + ['/data/local/tmp/shramko-analog-menu/'])
    assert ch.tmp_folder_ok(narrow) and ch.start_problems(narrow, adb) == []     # a folder inside it: not the whole

# folder gone, nothing of the analog in memory: the stock goggles after a power cycle
GONE = dict(t1='0', t1dir='0', state_rc='1', session='', tgd=[], lock=[], t5a=[], analog_view='',
            ui=[f'600 tg=0 ours=0 start={UI_START}'], p_boot='', p_tg='', p_ui='running')


class StateAdb:
    def __init__(self, text):
        self.text, self.calls = text, []

    def shell(self, cmd, timeout=60):
        self.calls.append(cmd)
        if cmd == tc.TG_STATE:
            return self.text
        raise AssertionError('not a read of the coexist gate: %r' % cmd)


@pytest.fixture
def session(monkeypatch):
    for k in ('tg_installed', 'selinux_owner', 'tg_paused', 'tg_refused'):
        monkeypatch.setitem(dg.SESSION, k, dg.SESSION.get(k))
    monkeypatch.setitem(dg.SESSION, 'tg_paused', False)
    return dg.SESSION


def gate(text, monkeypatch, seen=False, kind='deploy'):
    monkeypatch.setattr(dg, 'ANALOG_SEEN', lambda: seen)
    adb = StateAdb(text)
    try:
        return dg.coexist_gate(adb, log=lambda *_: None, wd_sha='a' * 64, kind=kind), adb.calls
    except tc.TgRefused as e:
        return e, adb.calls


IN_MEMORY = {
    'tgd boot session': dict(tgd=['500 boot']),
    'tgd with its files gone': dict(tgd=['500 other']),
    'session.lock held': dict(lock=[flock(SL)], slock_ino=str(SL)),
    'service.lock held': dict(lock=[flock(SV)], svlock_ino=str(SV)),
    'analog_view': dict(analog_view='321'),
    'UI maps the removed bundle': dict(ui=[f'600 tg=1 ours=0 start={UI_START}']),
    'init runs tinkerglass_boot': dict(p_boot='running'),
    'init runs tinkerglass': dict(p_tg='running'),
}


# B-001: a start that goes on as today asks one short read more, whether wtfosG3 is left in memory (read-only; this StateAdb
# does not answer it, and no answer is today's path; tests/test_190_foreign_mods.py has the answers)
WTFOS_LOOK = foreign_mods.memory_command(next(m for m in foreign_mods.load()['mods'] if m['id'] == foreign_mods.WTFOS))


@pytest.mark.parametrize('name', sorted(IN_MEMORY))
def test_folder_gone_with_the_analog_in_memory_refuses_with_the_power_cycle_text(name, session, monkeypatch):
    got, calls = gate(base(**dict(GONE, **IN_MEMORY[name])), monkeypatch)
    assert isinstance(got, tc.TgRefused), got
    assert got.text == dg.ANALOG_IN_MEMORY_TEXT
    # read-only: no write, no kill, no `tgd status`. Lane 190 H1: the refusal then asks one more read, whether it is
    # Raven's tgd; this StateAdb does not answer it, so the text stays (tests/test_190_foreign_mods.py has the answers)
    assert calls == [tc.TG_STATE, foreign_mods.probe_command(foreign_mods.load())]
    assert session['tg_refused'] is True                # zero writes in this run: its stop hook sends nothing


def test_folder_gone_with_nothing_in_memory_is_today(session, monkeypatch):
    got, calls = gate(base(**GONE), monkeypatch, seen=True)
    assert got == 'today' and calls == [tc.TG_STATE, WTFOS_LOOK]
    assert session['tg_installed'] is False


@pytest.mark.parametrize('cut', ['tg_check', 'locks'])
def test_a_failed_read_counts_as_in_memory_only_where_the_panel_saw_the_analog(cut, session, monkeypatch):
    text = base(**dict(GONE, tg_check=None)) if cut == 'tg_check' else base(**dict(GONE, locks_rc='1'))
    got, _ = gate(text, monkeypatch, seen=True)
    assert isinstance(got, tc.TgRefused) and got.text == dg.ANALOG_IN_MEMORY_TEXT
    got, calls = gate(text, monkeypatch, seen=False)
    assert got == 'today' and calls == [tc.TG_STATE, WTFOS_LOOK]


def test_the_uninstall_path_keeps_todays_decision(session, monkeypatch):
    got, _ = gate(base(**dict(GONE, tgd=['500 boot'])), monkeypatch, kind='uninstall')
    assert got == 'today'


def test_the_refusal_text_is_the_windows_power_cycle_text():
    assert dg.ANALOG_IN_MEMORY_TEXT == stream.ANALOG_POWER_CYCLE_TEXT
    assert dg.ANALOG_PANEL_STATE[-1] == analog.PANEL_STATE


def test_analog_seen_reads_the_panel_state_of_this_pc(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    from gui import analog_runner
    path = analog_runner.default_base() / analog.PANEL_STATE
    assert path == tmp_path.joinpath(*dg.ANALOG_PANEL_STATE)
    assert dg.analog_seen() is False                    # no panel ever ran here
    path.parent.mkdir(parents=True)
    for saved, want in (({}, False), ({'keep_goggles': [], 'try_up': False}, False), ({'analog_seen': True}, True),
                        ({'keep_goggles': ['k']}, True), ({'power_cycle_unknown': True}, True), ([], True)):
        path.write_text(json.dumps(saved), encoding='utf-8')
        assert dg.analog_seen() is want, saved
    path.write_text('{not json', encoding='utf-8')
    assert dg.analog_seen() is True                     # cannot be read: seen (fail closed)


def test_the_panel_records_that_it_saw_the_analog(tmp_path):
    api = types.SimpleNamespace(_saved={}, _state_path=tmp_path / analog.PANEL_STATE)
    api._save = lambda **kw: analog.AnalogApi._save(api, **kw)
    api._keep = lambda key, on: None
    analog.AnalogApi._note_keep(api, 'k', 'not_installed')
    assert analog.ANALOG_SEEN not in api._saved         # stock goggles: nothing seen
    analog.AnalogApi._note_keep(api, 'k', 'leftovers')
    assert json.loads(api._state_path.read_text(encoding='utf-8'))[analog.ANALOG_SEEN] is True
    api._saved = {}
    analog.AnalogApi._save(api, try_up=True, try_on='k')
    assert api._saved[analog.ANALOG_SEEN] is True
    api._saved = {}
    analog.AnalogApi._save(api, try_up=False)
    assert analog.ANALOG_SEEN not in api._saved


# -- D15: a Check reads USB again after the status read --------------------------------------------------------------
def _swap_during_the_read(w, nodes):
    """The goggles on USB change while the status read runs (the read itself answers for the goggles it reached)."""
    read = w.api._read_goggles

    def swapped():
        r = read()
        w.nodes = nodes
        return r
    w.api._read_goggles = swapped


def test_d15_a_check_whose_goggles_changed_during_the_read_notes_no_keep(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    w.fp.state = 'on_at_power_on'                   # installed: would note a Keep for A
    _swap_during_the_read(w, nodes_of(B))
    res = w.api.check()
    assert res['ok'] is False and res['code'] == 'changed'
    assert w.api._read == {'ok': False, 'why': 'changed', 'guard': False}
    assert _facts_of(w) == ([], [], False, None, False) and w.api.pc_screen_gate(A) is None


def test_d15_a_stock_check_whose_goggles_changed_during_the_read_clears_nothing(tmp_path):
    w = trd.World(tmp_path, nodes=nodes_of(A), adb=SwitchAdb())
    ka = analog.bus_key(A)
    w.api._save(**{analog.KEEP_FACTS: [ka], analog.POWER_CYCLE_FACTS: [ka], 'try_up': True, 'try_on': ka,
                   analog.CYCLE_UNKNOWN: True})
    before = (_facts_of(w), True)
    _stock(w)                                       # A reads stock and nothing in memory ...
    _swap_during_the_read(w, nodes_of(B))           # ... but B is on USB when the read ends
    assert w.api.check()['code'] == 'changed'
    assert (_facts_of(w), w.api._saved.get(analog.CYCLE_UNKNOWN)) == before
    _swap_during_the_read(w, list(trd.G3_TG))       # B's key before, the unknown key after: also changed
    assert w.api.check()['code'] == 'changed' and (_facts_of(w), w.api._saved.get(analog.CYCLE_UNKNOWN)) == before
    w.api._read_goggles = type(w.api)._read_goggles.__get__(w.api)
    plug(w, A)                                      # the same goggles before and after: the D7/D14 clear
    assert w.api.check()['ok'] and _facts_of(w) == ([], [], False, None, False)
    assert not w.api._saved.get(analog.CYCLE_UNKNOWN) and w.api.pc_screen_gate(A) is None


# B2b, G8 of 1.7.1 (d6a33f1, 14.12.2026): `tgd boot` never detaches (tinkerglass tgd.c:513, cmd_session(1, 0)), so
# init.svc.tinkerglass_boot reads `running` for the whole Analog Permanent session. Live: Start refused with B2b three
# times at uptime ~8600 s beside a live boot session under Permissive, and the pause path was never reached.
LIVE_BOOT = dict(uptime='8609.55', p_boot='running')


def _decide(**over):
    tc.new_run()
    st = tc.parse_tg_state(base(**over))
    return st, tc.decide(st, 'a' * 64, ram=lambda: False)


def test_b2b_not_beside_a_live_permanent_session_hours_after_power_on(session, monkeypatch):
    st, d = _decide(**LIVE_BOOT)
    assert st['session_ok'] and st['session']['mode'] == 'boot' and st['sel'] == 'permissive' and not st['doubt']
    assert d == 'C'                                     # rule 4: a healthy boot session, the pause order
    from test_tg_coexist_detect import fake
    monkeypatch.setattr(tc.LOCK, 'held', True)
    tc.new_run()
    adb = fake(base(**LIVE_BOOT))
    with pytest.raises(dg.TgRefused) as e:
        dg.coexist_gate(adb, log=lambda s: None, wd_sha='a' * 64)
    assert e.value.code == 'B5'                         # deploy without --pause-analog: the pause path, not B2b
    assert set(adb.calls) <= {tc.TG_STATE, tc.TGD_STATUS}


def test_b2b_early_in_a_boot_even_beside_a_live_session():
    assert _decide(uptime='60.00', p_boot='running')[1] == 'B2b'
    assert _decide(uptime='60.00')[1] == 'B2b'


@pytest.mark.parametrize('over', [
    dict(session='', tgd=[], lock=[]),                  # tgd boot runs, no session yet
    dict(session='', tgd=['500 boot'], lock=[]),        # its tgd is up, the session file not yet written
    dict(ui=['600 tg=0 ours=0 start=1']),               # the session's UI does not map /vendor/tinkerglass yet
])
def test_b2b_while_tgd_boot_runs_without_an_established_session(over):
    st, d = _decide(uptime='600.00', p_boot='running', **over)
    assert not st['session_ok'] and d == 'B2b'
