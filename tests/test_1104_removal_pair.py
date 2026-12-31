# SPDX-License-Identifier: AGPL-3.0-or-later
"""1.10.4: "Remove from the goggles" and "Give the USB driver back to DJI" act only on the pair the card names.

The page passed a name only when its row was chosen, and the copy with administrator rights got one only then, so with two pairs
the other one could be taken: its files deleted, its driver removed. The page's own script runs in node, the launcher's own
functions run on a made USB list. No goggles, no USB, no adb, no pnputil, no elevation."""
import json
import os
import shutil
import subprocess

import pytest

import shramko_goggles_link as sl
import winpnp
from gui import home as home_mod
from gui import host, i18n, texts
from test_gui_1103_remove import HARNESS, LANGS, PAGE, run


def pair(name, serial, driver='WINUSB'):
    """The USB nodes of one pair of goggles: the parent with its name, and two interfaces on `driver`."""
    parent = 'USB\\VID_2CA3&PID_0020\\' + serial

    def node(mi, service, cls):
        return dict(id=parent if mi is None else 'USB\\VID_2CA3&PID_0020&MI_%02X\\%s&%d' % (mi, serial, mi), mi=mi,
                    parent=None if mi is None else parent, service=service, cls=cls, name=name if mi is None else '',
                    bus_name=name if mi is None else '', problem=0, location=serial if mi is None else '', vid=0x2CA3, pid=0x20, hwids=())
    return [node(None, 'usbccgp', 'USB'), node(3, driver, 'USBDevice'), node(4, driver, 'USBDevice')]


A, B = pair('Goggles2-AAA', 'A1'), pair('Goggles3-BBB', 'B1')


@pytest.fixture
def bus(monkeypatch):
    """What is on USB now (`bus.now`); `bus.removed`: the interfaces pnputil was asked to remove."""
    class Bus:
        now, removed, asked = [], [], []
    b = Bus()
    b.now, b.removed, b.asked = [], [], []
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda *a, **k: [dict(n) for n in b.now])
    monkeypatch.setitem(winpnp.SELECT, 'bus_name', None)
    monkeypatch.setitem(winpnp.SELECT, 'port', None)
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    monkeypatch.setattr(sl.time, 'sleep', lambda s: None)
    monkeypatch.setattr(sl, 'start_log', lambda *a, **k: None)
    monkeypatch.setattr(sl, 'assistant_gate', lambda *a, **k: None)

    def pnputil(cmd, **kw):
        if '/remove-device' in cmd:
            b.removed.append(cmd[-1])
            b.now = [dict(n, service='libusb0_dji') if n['id'] == cmd[-1] else n for n in b.now]
        return subprocess.CompletedProcess(cmd, 0, b'', b'')
    monkeypatch.setattr(sl.subprocess, 'run', pnputil)
    return b


def asks_windows(bus, monkeypatch, meanwhile):
    """The run without administrator rights: while Windows asks, USB changes to `meanwhile`; then the copy with the rights runs, as
    a process of its own does: the launcher's main() with that command line and an environment without our choice."""
    def elevated(args, *a, **k):
        bus.asked.append(list(args))
        bus.now = meanwhile
        kept = os.environ.pop('SHRAMKO_GOGGLES', None)
        monkeypatch.setattr(winpnp, 'is_admin', lambda: True)
        try:
            sl.main(list(args))
        except SystemExit as e:
            return e.code or 0
        finally:
            monkeypatch.setattr(winpnp, 'is_admin', lambda: False)
            os.environ.pop('SHRAMKO_GOGGLES', None)
            if kept is not None:
                os.environ['SHRAMKO_GOGGLES'] = kept
    monkeypatch.setattr(winpnp, 'is_admin', lambda: False)
    monkeypatch.setattr(winpnp, 'run_elevated', elevated)


def window_end(monkeypatch):
    """The launcher's own restore_usb() in a window session: what the end card says."""
    def work(events):
        monkeypatch.setattr(sl, 'say', lambda *a, **k: [events.line(x) for x in ' '.join(map(str, a)).split('\n')])
        return sl.restore_usb()
    end, _, _ = run('restore_usb', work, monkeypatch)
    return end['text'], end['clean']


# -- the driver ---------------------------------------------------------------------------------------------------------

def test_another_pair_that_comes_while_windows_asks_keeps_its_driver(bus, monkeypatch):
    bus.now = A
    asks_windows(bus, monkeypatch, A + B)
    assert window_end(monkeypatch) == (texts.RESTORE_DONE_TEXT, True)
    assert bus.asked == [['--restore-usb-elevated', '--goggles', 'Goggles2-AAA']]
    assert bus.removed == [n['id'] for n in A if n['mi']]


def test_the_pair_left_while_windows_asked_nothing_is_done_and_the_window_says_so(bus, monkeypatch):
    bus.now = A
    asks_windows(bus, monkeypatch, B)
    assert window_end(monkeypatch) == (texts.REMOVAL_GONE_TEXT.format(name='Goggles2-AAA'), False)
    assert bus.removed == []


def test_a_named_pair_that_is_not_there_is_never_replaced_by_another(bus, monkeypatch):
    bus.now = B
    monkeypatch.setenv('SHRAMKO_GOGGLES', 'Goggles2-AAA')
    asks_windows(bus, monkeypatch, B)
    assert window_end(monkeypatch) == (texts.REMOVAL_GONE_TEXT.format(name='Goggles2-AAA'), False)
    assert bus.asked == bus.removed == []
    assert sl.restore_usb() == 0                    # the command line's exit code stays what it was


def test_with_administrator_rights_the_last_look_is_of_the_same_pair(bus, monkeypatch, capsys):
    bus.now = A
    monkeypatch.setattr(winpnp, 'is_admin', lambda: True)
    pnputil = sl.subprocess.run

    def scan(cmd, **kw):
        if '/scan-devices' in cmd:
            bus.now = bus.now + B
        return pnputil(cmd, **kw)
    monkeypatch.setattr(sl.subprocess, 'run', scan)
    said = []
    monkeypatch.setattr(sl, 'say', lambda text='', *a, **k: said.append(str(text)))
    assert sl.restore_usb() == 0                    # B's MI_04 on WinUSB is not ours: it said "not listed" and exit code 1
    assert bus.removed == [n['id'] for n in A if n['mi']]
    assert [s.split(':')[0] for s in said if 'rescan' in s or 'Restored' in s] == ['Restored', 'Restored']


def test_goggles_without_a_name_go_as_before(bus):
    assert sl.elevated_restore_args(pair('', 'C1')) == ['--restore-usb-elevated']
    assert sl.elevated_restore_args(A) == ['--restore-usb-elevated', '--goggles', 'Goggles2-AAA']


# -- the window's own check before it starts ----------------------------------------------------------------------------

@pytest.mark.parametrize('button', ['uninstall', 'restore_usb'])
def test_the_window_starts_nothing_when_the_named_pair_left_usb(bus, button):
    calls = []

    class S:
        def busy(self):
            return False

        def run_session(self, kind, options):
            calls.append((kind, options))
            return {'ok': True}
    home = home_mod.HomeApi(S(), host.Bus())
    home._devices = object()                        # as in the program: there is a USB list
    bus.now = B
    r = getattr(home, button)('Goggles2-AAA')
    assert r['ok'] is False and calls == []
    assert r['error'] == {'code': 'gone', 'text': texts.REMOVAL_GONE_TEXT.format(name='Goggles2-AAA')}
    bus.now = A + B
    assert getattr(home, button)('Goggles2-AAA')['ok']
    assert calls == [(button, ['--' + button.replace('_', '-'), '--goggles', 'Goggles2-AAA'])]


# -- the page -----------------------------------------------------------------------------------------------------------

STORY = r"""(async () => {
  const src = html.match(/<script>([\s\S]*)<\/script>/)[1], out = {};
  const G = n => ({bus_name: n, model: 'DJI Goggles 3', code: 'zv902', path: 'receiver', supported: true, state: 'x'});
  const both = async () => ({un: (await click('gg-uninstall')).calls, usb: (await click('gg-usb')).calls});
  new Function(src)(); await settle(); yes = true; reply = {ok: false, error: {code: 'gone', text: 'IT LEFT'}};
  await show([G('G3-A')]); out.only = await both();
  await show([Object.assign(G('G3-A'), {selected: true}), G('G3-B')], {selected: 'G3-A'}); out.chosen = await both();
  await show([G('G3-B')], {selected: 'G3-A'}); out.left = await both(); out.card = els['gg-seltext'].textContent;
  out.said = [line('gg-unmsg'), line('gg-usbmsg')];
  await show([], {selected: 'G3-A'}); out.empty = (await click('gg-usb')).calls;
  // the other pair comes while the question stands
  await show([G('G3-A')]);
  let answer; ggl.ask = () => new Promise(r => { answer = r; });
  calls.length = 0; els['gg-uninstall'].on.click({currentTarget: els['gg-uninstall']}); await settle();
  await show([G('G3-B')]); answer(true); await settle(); out.during = calls.slice();
  console.log(JSON.stringify(out)); process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope='module')
def page(tmp_path_factory):
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed: the page script is not run')
    js = tmp_path_factory.mktemp('pair') / 'story.js'
    js.write_text(HARNESS[:HARNESS.index('(async () => {')] + STORY, encoding='utf-8')
    r = subprocess.run([node, str(js), str(PAGE), str(i18n.LANG_DIR / 'en.json')], capture_output=True, text=True,
                       encoding='utf-8', timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


def test_page_the_only_pair_and_the_chosen_one_go_by_name(page):
    want = {'un': [['uninstall', 'G3-A']], 'usb': [['restore_usb', 'G3-A']]}
    assert page['only'] == want and page['chosen'] == want


def test_page_the_chosen_pair_left_and_the_other_one_is_never_taken(page):
    assert page['left'] == {'un': [['uninstall', 'G3-A']], 'usb': [['restore_usb', 'G3-A']]}
    assert page['said'] == ['IT LEFT', 'IT LEFT'] and page['empty'] == [['restore_usb', 'G3-A']]


def test_page_the_pair_is_the_one_of_the_press(page):
    assert page['during'] == [['uninstall', 'G3-A']]


# -- words --------------------------------------------------------------------------------------------------------------

def test_the_launcher_and_the_window_say_the_same():
    assert sl.PAIR_GONE_TEXT == texts.REMOVAL_GONE_TEXT


@pytest.mark.parametrize('path', LANGS, ids=lambda p: p.stem)
def test_every_language_has_the_sentence_with_the_name(path):
    text = json.loads(path.read_text('utf-8'))['py.texts.removal_gone']
    assert text.count('{name}') == 1 and '\u2014' not in text
    assert (text == texts.REMOVAL_GONE_TEXT) is (path.stem == 'en')
