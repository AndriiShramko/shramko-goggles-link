"""1.10.4, lane 1103-remove-button: "Remove from the goggles" and "Give the USB driver back to DJI" on the Goggles screen.

Python side: the two sessions end with the launcher's own result in window words, never with a success it did not say.
The result lines come from the launcher's real functions (shramko_goggles_link.restore_usb on a fake PnP list,
notices.UNINSTALL_DONE, deploy_goggles3's reasons), so a changed line there fails here. Page side: the screen's own script
runs in node on a small fake DOM. No goggles, no USB, no adb, no pnputil, no elevation, no window.
"""
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

import shramko_goggles_link as sl
import winpnp
from gui import goggles as gg_mod
from gui import home as home_mod
from gui import host, i18n, stream, texts
from test_gui_goggles import make_api
from test_gui_ui_rules import SCREENS, parse, shown_in
from test_restore_usb_log import normal

ROOT = Path(__file__).resolve().parents[1]
PAGE = SCREENS / 'goggles.html'
LANGS = sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json'))


class Core:
    """The session's core: `work(events)` is the launcher's main(); its `say` lines reach events.line as through LineTap."""

    def __init__(self, work):
        self.work, self.options = work, None
        self.go = threading.Event()

    def run(self, options, events):
        self.options = list(options)
        events.checks_passed()
        out = self.work(events)
        return out if isinstance(out, tuple) else (out or 0, '')

    def request_stop(self):
        return 'none'

    def interrupt(self, th):
        self.go.set()

    stop_once = web360_stop = begin_stop = lambda self: None


def run(kind, work, monkeypatch):
    """The session_end payload of one session of `kind`, its statuses and the options it got."""
    seen, done = [], threading.Event()
    bus = host.Bus()

    def emit(name, payload):
        bus.emit(name, payload)
        seen.append((name, dict(payload)))
        if name == 'status' and payload.get('state') in ('ended', 'error'):
            done.set()
    core = Core(work)
    session = stream.Session(core, emit=emit)
    home = home_mod.HomeApi(session, bus)
    r = {'uninstall': home.uninstall, 'restore_usb': home.restore_usb}[kind]('Goggles3-TEST')
    assert r['ok'], r
    assert done.wait(10)
    end = [p for n, p in seen if n == 'session_end']
    assert len(end) == 1 and end[0]['kind'] == kind
    return end[0], [p for n, p in seen if n == 'status'], core.options


def restore(monkeypatch, before, after=None, elevated=0, admin=False):
    """work() = the launcher's own restore_usb() on this fake PC."""
    lists = [before] + ([after] if after is not None else [])
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: lists.pop(0))
    monkeypatch.setattr(winpnp, 'is_admin', lambda: admin)
    monkeypatch.setattr(winpnp, 'run_elevated', lambda *a, **k: elevated)
    monkeypatch.setattr(sl.subprocess, 'run', lambda *a, **k: type('R', (), {'returncode': 0})())
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)

    def work(events):
        monkeypatch.setattr(sl, 'say', lambda *a, **k: [events.line(x) for x in ' '.join(map(str, a)).split('\n')])
        return sl.restore_usb()
    return work


# -- the USB driver: every end of the launcher's step ---------------------------------------------------------------

WINUSB = dict(mi4='WINUSB')
RESTORE = {
    'done': (normal(**WINUSB), normal(), 0, texts.RESTORE_DONE_TEXT, True),
    'no goggles': ([], None, 0, texts.RESTORE_NO_GOGGLES_TEXT, True),
    'nothing of ours': (normal(), None, 0, texts.RESTORE_NOTHING_TEXT, True),
    'service mode': ([n for n in normal() if n['mi'] in (None, 0, 1, 2)], None, 0, texts.RESTORE_OTHER_MODE_TEXT, True),
    'declined': (normal(**WINUSB), None, winpnp.ELEVATION_DECLINED, texts.RESTORE_DECLINED_TEXT, False),
    'no answer': (normal(**WINUSB), None, winpnp.ELEVATION_NO_ANSWER, texts.RESTORE_NO_ANSWER_TEXT, False),
    'unfinished': (normal(**WINUSB), None, winpnp.ELEVATION_UNFINISHED, texts.RESTORE_UNFINISHED_TEXT, False),
    'not started': (normal(**WINUSB), None, winpnp.ELEVATION_FAILED, texts.RESTORE_NOT_STARTED_TEXT, False),
    'failed': (normal(**WINUSB), normal(**WINUSB), 3, texts.RESTORE_FAILED_TEXT.replace('{n}', '3'), False),
    # the launcher prints "Done." for exit code 0 also when MI_05 stayed on WinUSB: the window does not
    'one interface left': (normal(mi4='WINUSB', mi5='WINUSB'), normal(mi5='WINUSB'), 0, texts.RESTORE_STILL_TEXT, False),
    'no driver of DJI': (normal(**WINUSB), normal(mi4=None), 0, texts.RESTORE_NO_DRIVER_TEXT, True),
    'not listed': (normal(**WINUSB), [], 0, texts.RESTORE_UNLISTED_TEXT, False),
}


@pytest.mark.parametrize('case', sorted(RESTORE))
def test_the_usb_driver_step_ends_with_the_launchers_own_result(case, monkeypatch):
    before, after, elevated, want, clean = RESTORE[case]
    end, states, options = run('restore_usb', restore(monkeypatch, before, after, elevated), monkeypatch)
    assert (end['text'], end['clean']) == (want, clean)
    assert states[-1]['state'] == ('ended' if clean else 'error') and states[-1]['text'] == want
    assert options == ['--restore-usb', '--goggles', 'Goggles3-TEST']
    assert 'VID_2CA3' not in end['text'] and '--' not in end['text']


@pytest.mark.parametrize('left, want, clean', [((), texts.RESTORE_DONE_TEXT, True),
                                               (('mi4',), texts.RESTORE_STILL_TEXT, False)])
def test_the_usb_driver_step_run_as_administrator_says_the_same(left, want, clean, monkeypatch):
    work = restore(monkeypatch, normal(**WINUSB), normal(**{k: 'WINUSB' for k in left}), admin=True)
    end, _, _ = run('restore_usb', work, monkeypatch)
    assert (end['text'], end['clean']) == (want, clean)


def test_the_usb_driver_step_says_that_windows_asks_and_never_speaks_of_a_picture(monkeypatch):
    _, states, _ = run('restore_usb', restore(monkeypatch, normal(**WINUSB), normal()), monkeypatch)
    steps = [(s['step_id'], s['step_n'], s['steps_total']) for s in states if 'step_id' in s]
    assert steps == [('starting', 0, 2), ('looking', 1, 2), ('windows', 2, 2)]
    asked = next(s for s in states if s.get('step_id') == 'windows')
    assert 'click Yes' in asked['step'] and asked['text'] == asked['step']
    assert not [s for s in states if 'first start' in str(s.get('hint'))]


# -- the goggles ----------------------------------------------------------------------------------------------------

def test_uninstall_ends_with_the_launchers_finished_line_and_shows_its_steps(monkeypatch):
    import notices

    def work(events):
        for line in ['Goggles found on USB (DJI Goggles 3).',
                     '  Service mode is on. Removing the receiver files from the goggles...',
                     'bridge stopped'] + notices.UNINSTALL_DONE.split('\n'):
            events.line(line)
    end, states, options = run('uninstall', work, monkeypatch)
    assert (end['text'], end['clean']) == (texts.UNINSTALL_DONE_TEXT, True)
    assert end['text'].startswith(notices.UNINSTALL_DONE.split('\n')[0])
    assert options == ['--uninstall', '--goggles', 'Goggles3-TEST']
    assert [s['step_id'] for s in states if 'step_id' in s] == ['starting', 'looking', 'service', 'remove', 'selinux']
    assert "say('Service mode is on. Removing the receiver files" in (ROOT / 'shramko_goggles_link.py').read_text('utf-8')


def test_uninstall_without_the_finished_line_claims_nothing(monkeypatch):
    end, _, _ = run('uninstall', lambda events: 0, monkeypatch)
    assert end['text'] == stream.ENDED_TEXT
    end, _, _ = run('uninstall', lambda events: events.line('Uninstall finished: the receiver files were removed from the '
                                                            'goggles.') or 1, monkeypatch)
    assert end['clean'] is False and end['text'] == stream.PROBLEM_TEXT


def test_every_reason_of_a_failed_uninstall_says_what_is_left_and_what_to_do(monkeypatch):
    import deploy_goggles3 as dg
    src = (ROOT / 'orchestrator' / 'deploy_goggles3.py').read_text('utf-8')
    raised = re.findall(r"raise UninstallFailed\((?:'([^']+)'|(\w+)\()", src)
    assert raised and all(text or fn == '_left_text' for text, fn in raised)
    reasons = [t for t, _ in raised if t] + [dg._left_text(x) for x in (['/data/local/tmp/a'], [dg.RECEIVER_UNREAD],
                                                                       [dg.UNINSTALL_UNCHECKED])]
    for why in reasons:
        end, _, _ = run('uninstall', lambda events, why=why: (1, why), monkeypatch)
        assert end['clean'] is False
        assert end['text'] == '%s\n  (%s)' % (texts.UNINSTALL_LEFT_TEXT, why)


def test_a_refusal_of_the_uninstall_is_shown_as_it_is(monkeypatch):
    why = 'Analog FPV runs on these goggles, so the receiver files were not removed.'
    end, _, _ = run('uninstall', lambda events: (1, why), monkeypatch)
    assert (end['text'], end['clean']) == (why, False)


def test_analog_fpv_keep_is_refused_with_todays_words_before_anything_starts(monkeypatch):
    monkeypatch.setattr(stream, '_analog_gate', lambda *a, **k: 'keep')
    core = Core(lambda events: 0)
    home = home_mod.HomeApi(stream.Session(core, emit=lambda *a: None), host.Bus())
    r = home.uninstall()
    assert r['ok'] is False and r['error'] == {'code': 'analog_busy', 'text': stream.ANALOG_KEEP_TEXT}
    assert core.options is None


def test_the_recovery_list_names_the_button_not_the_option():
    import notices
    out = texts.window_text(notices.RECOVERY)
    assert '--' not in out and '2. Press "Remove from the goggles" on the Goggles screen.' in out


# -- Stop during a removal ------------------------------------------------------------------------------------------

@pytest.mark.parametrize('kind, want', [('uninstall', texts.UNINSTALL_STOPPED_TEXT),
                                        ('restore_usb', texts.RESTORE_STOPPED_TEXT)])
def test_a_stopped_removal_says_that_it_did_not_finish(kind, want):
    seen, box = [], []

    def work(events):
        assert box[0].go.wait(5)
        raise KeyboardInterrupt
    box.append(Core(work))
    session = stream.Session(box[0], emit=lambda n, p: seen.append((n, p)))
    assert session.run_session(kind, ['--uninstall' if kind == 'uninstall' else '--restore-usb'])['ok']
    assert session.clean_stop('button')['text'] == want
    assert [p['text'] for n, p in seen if n == 'session_end'] == [want]


@pytest.mark.parametrize('kind, want', [('uninstall', texts.UNINSTALL_LATE_TEXT),
                                        ('restore_usb', texts.RESTORE_STOPPED_TEXT)])
def test_a_removal_that_does_not_stop_in_time_promises_no_seconds(kind, want):
    let_go, box = threading.Event(), []

    def work(events):
        assert let_go.wait(20)
        raise KeyboardInterrupt
    box.append(Core(work))
    session = stream.Session(box[0], emit=lambda n, p: None, join_s=0.2)
    assert session.run_session(kind, ['--uninstall' if kind == 'uninstall' else '--restore-usb'])['ok']
    try:
        got = session.clean_stop('button')
    finally:
        let_go.set()
    assert got['clean'] is False and got['text'] == want and '20 s' not in got['text']


def test_a_removal_that_finished_before_the_stop_reached_it_keeps_its_result():
    seen, box = [], []

    def work(events):
        assert box[0].go.wait(5)
        events.line('Uninstall finished: the receiver files were removed from the goggles.')
        return 0
    box.append(Core(work))
    session = stream.Session(box[0], emit=lambda n, p: seen.append((n, p)))
    assert session.run_session('uninstall', ['--uninstall'])['ok']
    session.clean_stop('button')
    assert [p['text'] for n, p in seen if n == 'session_end'] == [texts.UNINSTALL_DONE_TEXT]


def test_a_stop_while_windows_still_asks_says_nothing_about_the_goggles():
    free, seen = threading.Event(), []
    core = Core(lambda events: free.wait(10) and 0)
    session = stream.Session(core, emit=lambda n, p: seen.append((n, p)), join_s=0.2)
    assert session.run_session('restore_usb', ['--restore-usb'])['ok']
    try:
        session.clean_stop('button')
        end = [p for n, p in seen if n == 'session_end']
        assert end[0]['text'] == texts.RESTORE_STOPPED_TEXT and end[0]['clean'] is False
    finally:
        free.set()


def test_the_other_sessions_keep_their_ends():
    ev = type('E', (), {'result': None})()
    for kind in ('picture', 'web360', 'bridge', 'n3_report'):
        assert stream.own_end(ev, kind, 0, stream.STOPPED_TEXT) == (0, stream.STOPPED_TEXT)
        assert stream.own_end(ev, kind, 1, '') == (1, '')
    assert stream.stop_texts('picture') == (stream.STOPPING_TEXT, stream.STOPPED_TEXT)


# -- the goggles of the table, and what the page is told ------------------------------------------------------------

def test_the_chosen_goggles_go_along_and_a_bad_name_starts_nothing():
    calls = []

    class S:
        def run_session(self, kind, options):
            calls.append((kind, options))
            return {'ok': True}
    home = home_mod.HomeApi(S(), host.Bus(), base_options=['--fps=60'])
    home.uninstall()
    home.uninstall('A')
    home.restore_usb(None)
    assert calls == [('uninstall', ['--uninstall']), ('uninstall', ['--uninstall', '--goggles', 'A']),
                     ('restore_usb', ['--restore-usb'])]
    assert all(sl.check_argv(o) is None for _, o in calls)
    assert home.uninstall('--cli')['error']['code'] == 'invalid' and len(calls) == 3


@pytest.mark.parametrize('gate, receiving, taken', [(None, False, False), ('analog_busy', False, True), ('keep', False, False),
                                                    (None, True, True)])
def test_the_device_list_says_who_uses_the_goggles_and_where_a_driver_can_go_back(gate, receiving, taken, monkeypatch):
    monkeypatch.setattr(stream, '_analog_gate', lambda *a, **k: gate)
    monkeypatch.setattr(stream, '_receiving', lambda: receiving)
    api, _ = make_api([])
    r = api.devices()
    assert r['taken'] is taken                       # 'keep': the button stays, its refusal is the answer
    assert r['usb_restore'] is (gg_mod.os.name == 'nt')


# -- the page -------------------------------------------------------------------------------------------------------

def test_the_card_is_on_the_goggles_screen_locked_while_a_session_runs():
    root = parse(PAGE)
    by_id = {n.attrs['id']: n for n in root.iter() if 'id' in n.attrs}
    for ident in ('gg-uninstall', 'gg-usb'):
        chain = list(by_id[ident].chain())
        assert 'disabled' in by_id[ident].attrs and by_id['gg-removebox'] in chain
        assert any(n.tag == 'fieldset' and 'data-lock' in n.attrs for n in chain)
    assert 'hidden' in by_id['gg-usbbox'].attrs and by_id['gg-usbbox'] in list(by_id['gg-usb'].chain())
    assert all(shown_in(by_id['gg-removebox'], s) for s in ('checking', 'nogoggles', 'ready', 'picture', 'error'))
    assert '  ggl.ask = askUser;' in (ROOT / 'gui' / 'ui' / 'shell.html').read_text('utf-8')


HARNESS = r"""
const fs = require('fs'), html = fs.readFileSync(process.argv[2], 'utf8'), en = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
function el(){
  const cls = new Set(), e = {hidden: false, disabled: false, checked: false, value: '', textContent: '', on: {}, selectedOptions: [], dataset: {},
    classList: {toggle(c, on){ on ? cls.add(c) : cls.delete(c); }, add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c)},
    setAttribute(){}, removeAttribute(){}, append(){}, appendChild(){}, replaceChildren(){}, querySelectorAll: () => [],
    addEventListener(t, f){ e.on[t] = f; }};
  let a, b;
  Object.defineProperty(e, 'firstElementChild', {get: () => a = a || el()});
  Object.defineProperty(e, 'lastElementChild', {get: () => b = b || el()});
  return e;
}
const els = {'scr-goggles': el()};
for (const m of html.replace(/<script>[\s\S]*/, '').matchAll(/<\w+([^>]*?)\bid="([^"]+)"([^>]*)>/g)) {
  const e = els[m[2]] = el(), at = m[1] + m[3]; e.hidden = /\shidden\b/.test(at); e.disabled = /\sdisabled\b/.test(at);
}
els['scr-goggles'].classList.add('on');
global.document = {getElementById: id => { if (!els[id]) throw new Error('no element ' + id); return els[id]; },
  querySelector: () => null, createElement: el, createElementNS: el, createTextNode: () => el()};
let scrolled = 0; global.window = {scrollTo(){ scrolled++; }}; global.setInterval = () => 0;
const on = {}, calls = [], asked = []; let list = {ok: true, devices: []}, yes = false, reply = {ok: true};
const api = {goggles: {devices: () => list}, home: {monitors: () => ({ok: true, monitors: []}), stop(){},
  uninstall: n => { calls.push(['uninstall', n]); return reply; }, restore_usb: n => { calls.push(['restore_usb', n]); return reply; }}};
const ggl = global.ggl = {state: 'ready', t: (k, v) => { if (!(k in en)) throw new Error('no key ' + k); return en[k]; },
  on(n, f){ (on[n] = on[n] || []).push(f); }, go(){}, act: (b, f) => Promise.resolve(f()), ready: Promise.resolve(api),
  ask: (...a) => { asked.push(a.map(k => en[k] || k)); return Promise.resolve(yes); }};
const settle = () => new Promise(r => setTimeout(r, 20));
const emit = (n, p) => on[n].forEach(f => f(p));
async function state(s, p){ ggl.state = s; emit('state', {state: s, status: p || {}}); await settle(); }
const line = id => els[id].hidden ? '' : els[id].lastElementChild.textContent;
const look = () => ({un: !els['gg-uninstall'].disabled, usb: !els['gg-usbbox'].hidden && !els['gg-usb'].disabled, need: line('gg-unneed'), taken: line('gg-taken')});
async function show(devices, more){ list = Object.assign({ok: true, devices: devices, taken: false, usb_restore: true}, more); emit('screen', 'goggles'); await settle(); return look(); }
async function click(id){ calls.length = asked.length = 0; els[id].on.click({currentTarget: els[id]}); await settle(); return {asked: asked.slice(), calls: calls.slice()}; }
const G3 = {bus_name: 'G3-A', model: 'DJI Goggles 3', code: 'zv902', path: 'receiver', supported: true, state: 'x'};
const IN = {bus_name: 'E3T-B', model: 'DJI Goggles Integra', code: 'zv900', path: 'bridge', supported: true, risk: false, state: 'x'};
(async () => {
  const src = html.match(/<script>([\s\S]*)<\/script>/)[1], out = {};
  new Function(src)(); await settle();
  out.none = await show([]);
  out.integra = await show([IN]);
  out.two = await show([G3, IN]);
  out.one = await show([G3]);
  out.no = await click('gg-uninstall');
  yes = true;
  const pressed = els['gg-uninstall'].on.click({currentTarget: els['gg-uninstall']}); await settle();
  out.yes = {calls: calls.slice(), scrolled: scrolled, during: look()};
  await state('starting'); out.running = look();
  await state('ended'); emit('session_end', {kind: 'uninstall', clean: true, text: 'RESULT'});
  out.end = [els['gg-end'].hidden, els['gg-endtext'].textContent, els['gg-endnext'].hidden];
  emit('session_end', {kind: 'restore_usb', clean: false, text: 'LEFT'});
  out.bad = [els['gg-end'].hidden, els['gg-endtext'].textContent, els['gg-endnext'].hidden];
  out.after = await show([Object.assign({selected: true}, G3), IN]);
  reply = {ok: false, error: {code: 'analog_busy', text: 'ANALOG WORDS'}};
  out.refused = await click('gg-uninstall'); out.refusal = line('gg-unmsg');
  out.usb = await click('gg-usb'); out.usbrefusal = line('gg-usbmsg');
  await state('picture'); out.picture = look(); await state('ready');
  out.taken = await show([G3], {taken: true});
  out.mac = await show([G3], {usb_restore: false});
  out.nonechosen = await show([G3, IN]);
  console.log(JSON.stringify(out));
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope='module')
def page(tmp_path_factory):
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed: the page script is not run')
    js = tmp_path_factory.mktemp('page') / 'harness.js'
    js.write_text(HARNESS, encoding='utf-8')
    r = subprocess.run([node, str(js), str(PAGE), str(i18n.LANG_DIR / 'en.json')], capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


EN = json.loads((ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').read_text('utf-8'))


def test_page_the_uninstall_needs_a_goggles_3_and_the_window_says_so(page):
    assert page['none'] == {'un': False, 'usb': True, 'need': EN['goggles.uninstall_connect'], 'taken': ''}
    assert page['integra'] == {'un': False, 'usb': True, 'need': EN['goggles.uninstall_only_g3'], 'taken': ''}
    assert page['two']['un'] is False and page['two']['need'] == EN['goggles.click_a_row_to_choose_the']
    assert page['one'] == {'un': True, 'usb': True, 'need': '', 'taken': ''}


def test_page_a_question_comes_first_and_no_starts_nothing(page):
    assert page['no']['calls'] == []
    assert page['no']['asked'] == [[EN['goggles.uninstall_ask_title'], EN['goggles.uninstall_ask_body'],
                                    EN['goggles.uninstall_btn'], EN['goggles.cancel'], 'check']]
    assert page['yes']['calls'] == [['uninstall', 'G3-A']] and page['yes']['scrolled'] == 1      # 1.10.4: by name, chosen or not
    assert page['yes']['during']['un'] is page['yes']['during']['usb'] is False      # no second start beside it
    assert page['usb']['asked'][0][:3] == [EN['goggles.restore_ask_title'], EN['goggles.restore_ask_body'],
                                           EN['goggles.restore_btn']]


def test_page_the_result_stands_on_the_end_card(page):
    assert page['end'] == [False, 'RESULT', True]
    assert page['bad'] == [False, 'LEFT', False]                                     # with "See the report"


def test_page_a_refusal_is_shown_as_it_is_and_the_chosen_goggles_go_along(page):
    assert page['refused']['calls'] == [['uninstall', 'G3-A']] and page['refusal'] == 'ANALOG WORDS'
    assert page['usb']['calls'] == [['restore_usb', 'G3-A']] and page['usbrefusal'] == 'ANALOG WORDS'


def test_page_nothing_is_offered_beside_another_use_of_the_goggles(page):
    for case in ('running', 'picture', 'taken'):
        assert page[case]['un'] is page[case]['usb'] is False, case
    assert page['taken']['taken'] == EN['goggles.removal_taken']
    assert page['mac'] == {'un': True, 'usb': False, 'need': '', 'taken': ''}        # no driver to give back there


def test_page_two_pairs_and_none_chosen_starts_neither(page):
    assert page['nonechosen'] == {'un': False, 'usb': False, 'need': EN['goggles.click_a_row_to_choose_the'], 'taken': ''}


# -- words ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', LANGS, ids=lambda p: p.stem)
def test_the_texts_name_the_button_of_their_language(path):
    t = json.loads(path.read_text('utf-8'))
    for key in ('py.texts.uninstall_stopped', 'py.texts.uninstall_left'):
        assert t['goggles.uninstall_btn'] in t[key], key
    assert t['shell.report_a_problem'] in t['py.texts.restore_failed']
    ours = {k: v for k, v in t.items() if k.startswith(('goggles.uninstall_', 'goggles.restore_', 'py.texts.uninstall_',
                                                       'py.texts.restore_', 'goggles.remov'))}
    assert len(ours) == 29
    if path.stem != 'en':
        assert not [k for k in ours if ours[k] == EN[k]]
    if path.stem == 'ru':
        assert not [k for k, v in ours.items() if re.search(r'(?i)\w+(?:йте|ите)\b|\bвы\b|\bваш', v)]


def test_the_faq_names_the_buttons_before_the_options():
    faq = (ROOT / 'docs' / 'FAQ.md').read_text('utf-8')
    for option, key in (('--uninstall', 'goggles.uninstall_btn'), ('--restore-usb', 'goggles.restore_btn')):
        for para in faq.split('\n'):
            if '`%s`' % option in para:
                assert EN[key] in para and para.index(EN[key]) < para.index('`%s`' % option), para[:90]
