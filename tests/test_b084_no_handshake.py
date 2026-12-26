"""B-084 (1.8.5): the goggles answer detect(), then do not answer enable()'s service-mode handshake.

Report A-20261220-0010 (1.8.3, Goggles 3 01.00.1300, libusb0_device): "libusb0_device.dll iface 4: no answer to the
handshake", then goggles_usb.enable() raised RuntimeError('the goggles did not answer on USB (...)'); reach_service_mode
caught only UsbBusy, so the window said "Unexpected problem: ..." with no advice, the log got a traceback and the
report's `problem` and `events` stayed empty. Now enable() raises goggles_usb.NoHandshake (still a RuntimeError) for
that case only; reach_service_mode tries the round again and after NO_ANSWER_TRIES ends with the Fatal NO_ANSWER_TEXT
(switch the goggles off and on, a USB port on the PC itself), which the window shows in its language and the report
carries as its Problem line. A real UsbBusy and another model's answer behave as before.
No goggles, no USB, no adb: the real enable() and reach_service_mode() run on fakes.
"""
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / 'orchestrator'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import device_profiles  # noqa: E402
import duml  # noqa: E402
import feedback  # noqa: E402
import goggles_usb  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402
import tinkerglass_guard  # noqa: E402
import winpnp  # noqa: E402
from gui import i18n, stream, texts  # noqa: E402

LANGS = ROOT / 'gui' / 'ui' / 'i18n'
SUMMARY = ['3 ff/43/01 eps=0x03/0x84', '4 ff/43/01 eps=0x05/0x86']      # synthetic interface rows
WAITING = 'The goggles are connected but not answering yet (they may still be starting up). Waiting...'
ADVICE = ('off and on', 'a USB port on the PC itself', 'not a hub')


class Link:
    def __init__(self, label):
        self.label = label


def bare(codes=('zv902',), answer=lambda: b'', gone=False, every=False):
    """A Goggles object without USB: its links, their identity codes and the handshake's answer are fakes; enable()
    is the real one. `every`: the links are a hand-over's (asked at every open)."""
    g = goggles_usb.Goggles.__new__(goggles_usb.Goggles)
    g.iface_summary, g.driver, g.adb_mode, g.asked = list(SUMMARY), 'libusb0_device.dll', False, False
    links = [Link('libusb0_device.dll iface %d' % (4 + i)) for i in range(len(codes))]
    for link in links:
        link.ask_every_open = every
    code_of = {id(link): code for link, code in zip(links, codes)}

    def handshake(link, plan):
        if gone:
            raise goggles_usb.UsbGone('went away mid-transfer')
        return answer()
    g._each_open_link = lambda: iter(links)
    g._drain = lambda link: None
    g._classify = lambda link: code_of[id(link)]
    g._handshake = handshake
    return g


# ---- goggles_usb.enable(): which "no answer" is NoHandshake --------------------------------------------------------
def test_no_answer_to_the_handshake_is_no_handshake_with_the_old_words():
    said = []
    with pytest.raises(goggles_usb.NoHandshake) as e:
        bare(codes=('zv902', 'zv902')).enable(log=said.append)
    assert isinstance(e.value, RuntimeError)          # callers that catch RuntimeError stay as they were
    assert str(e.value) == 'the goggles did not answer on USB (%s)' % '; '.join(SUMMARY)
    assert said == ['libusb0_device.dll iface 4: no answer to the handshake',
                    'libusb0_device.dll iface 5: no answer to the handshake']


@pytest.mark.parametrize('kind', ['link went away in the handshake', 'a sibling link without identity'])
def test_a_goggles3_link_gone_or_beside_a_silent_one_is_no_handshake(kind):
    g = bare(gone=True) if kind == 'link went away in the handshake' else bare(codes=(None, 'zv902'))
    with pytest.raises(goggles_usb.NoHandshake):
        g.enable(log=lambda s: None)


@pytest.mark.parametrize('kind', ['another model', 'another model beside a silent Goggles 3 link',
                                  'no Goggles 3 link, no identity', 'hand-over identity unproven'])
def test_other_answers_stay_a_plain_runtime_error(kind):
    g = {'another model': lambda: bare(codes=('wm170',)),
         'another model beside a silent Goggles 3 link': lambda: bare(codes=('wm170', 'zv902')),   # review: bool(code)
         'no Goggles 3 link, no identity': lambda: bare(codes=(None,)),
         'hand-over identity unproven': lambda: bare(codes=(None, 'zv902'), every=True)}[kind]()
    with pytest.raises(RuntimeError) as e:
        g.enable(log=lambda s: None)
    assert not isinstance(e.value, goggles_usb.NoHandshake)


def test_a_handshake_that_names_a_refused_model_stays_a_plain_runtime_error(monkeypatch):
    expect = duml.enable_plan()['expect']
    monkeypatch.setattr(duml, 'parse_version', lambda blob: ('wm170', '01.00.0001'))
    monkeypatch.setattr(device_profiles, 'lookup', lambda code: types.SimpleNamespace(service_mode_allowed=False))
    with pytest.raises(RuntimeError) as e:
        bare(answer=lambda: bytes(expect)).enable(log=lambda s: None)
    assert not isinstance(e.value, goggles_usb.NoHandshake)


# ---- reach_service_mode(): the round again, then a Fatal with advice -----------------------------------------------
class Adb:
    def __init__(self):
        self.up = False

    def find_goggles(self):
        return self.up

    def kill_server(self):
        pass


@pytest.fixture
def reach(monkeypatch):
    """go(answers_at=None, busy=0) runs the real reach_service_mode on goggles whose detect() answers and whose
    enable() handshake answers from its `answers_at`-th try (None: never); enable() raises UsbBusy on its first `busy`
    calls. Returns a dict: fatal (its text or None), tries (handshakes), said, logged, adb, run (the call itself)."""
    st = {'fatal': None, 'tries': 0, 'said': [], 'logged': [], 'adb': Adb(), 'busy': 0, 'answers_at': None,
          'leave_at': None, 'absent': 0}
    clock = [0.0]
    expect = bytes(duml.enable_plan()['expect'])

    def sleep(s):
        clock[0] += s
        if clock[0] > 3600:
            raise AssertionError('still waiting after an hour')

    def answer():
        st['tries'] += 1
        if st['tries'] == st['leave_at']:
            st['absent'] = 3            # the next 3 rounds: gone from the bus (switched off and on), then back
        return expect if st['answers_at'] and st['tries'] >= st['answers_at'] else b''

    def opened(*a, **k):
        g = bare(answer=answer)
        g.detect = lambda: {'handshake_ok': True, 'model': 'DJI Goggles 3', 'device_id': 'zv902',
                            'firmware': '01.00.1300'}

        def run_enable(link, plan, log):
            st['adb'].up = True             # the next round finds the goggles in service mode
            return True
        g._run_enable = run_enable
        if st['busy']:
            real = g.enable

            def busy_enable(log=print):
                if st['busy']:
                    st['busy'] -= 1
                    raise goggles_usb.UsbBusy('DJI Assistant 2 holds the interface')
                return real(log=log)
            g.enable = busy_enable
        return g
    for name in ('park_if_deadman_stopping', 'reach_total', 'assistant_gate', 'reach_clock', 'reach_silent',
                 'reach_stopped', 'stamp', 'refuse_service_mode'):
        monkeypatch.setattr(sl, name, lambda *a, **k: None)
    monkeypatch.setattr(sl, 'say', lambda text='', mark=True: st['said'].append(str(text)))
    monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: st['logged'].append(str(text)))
    monkeypatch.setattr(tinkerglass_guard, 'present', lambda *a, **k: False)
    monkeypatch.setattr(winpnp, 'list_goggles', lambda *a, **k: [])
    def mode(nodes):
        if st['absent']:
            st['absent'] -= 1
            return 'absent'
        return 'stock'
    monkeypatch.setattr(winpnp, 'mode', mode)
    monkeypatch.setattr(winpnp, 'describe', lambda n: 'MI_04 libusb0_device')
    monkeypatch.setattr(goggles_usb.Goggles, 'open', staticmethod(opened))
    monkeypatch.setattr(duml, 'parse_version', lambda blob: ('zv902', '01.00.1300'))
    monkeypatch.setattr(sl.time, 'sleep', sleep)
    monkeypatch.setattr(sl.time, 'monotonic', lambda: clock[0])

    def run():
        sl.reach_service_mode(st['adb'])

    def go(answers_at=None, busy=0, leave_at=None):
        st.update(answers_at=answers_at, busy=busy, leave_at=leave_at)
        try:
            run()
        except sl.Fatal as e:
            st['fatal'] = str(e)
        return st
    st['run'] = run
    go.state = st
    return go


def test_handshake_never_answered_ends_with_the_advice_after_the_tries(reach):
    st = reach()
    assert st['fatal'] == sl.NO_ANSWER_TEXT and st['tries'] == sl.NO_ANSWER_TRIES == 3      # review: ~55-60 s, 1 link
    for words in ADVICE:
        assert words in st['fatal']
    assert st['said'].count(sl.NO_ANSWER_WAIT_TEXT) == 1 and WAITING not in st['said']    # "still starting", once
    assert not st['adb'].up
    assert sum('no answer to the service-mode handshake' in x for x in st['logged']) == sl.NO_ANSWER_TRIES


def test_goggles_that_answer_on_a_later_try_go_on(reach):
    st = reach(answers_at=3)
    assert st['fatal'] is None and st['adb'].up and st['tries'] == 3


def test_a_real_usb_busy_in_enable_is_as_before(reach):
    st = reach(answers_at=1, busy=3)
    assert st['fatal'] is None and st['adb'].up and st['tries'] == 1
    assert not [x for x in st['logged'] if 'service-mode handshake' in x] and WAITING not in st['said']
    assert sl.NO_ANSWER_WAIT_TEXT not in st['said']


def test_the_text_names_the_usb_handshake_not_a_service_mode_request(reach):
    """Review of a636297b: the service-mode command (0x64) was never sent; the handshake before it got no answer."""
    fatal = reach()['fatal']
    head = fatal.split('\n')[0]
    assert 'did not answer the USB handshake' in head and 'service mode' not in head
    assert texts.NO_ANSWER_TEXT == fatal and 'handshake' in sl.NO_ANSWER_WAIT_TEXT


def test_goggles_that_leave_the_bus_and_come_back_get_the_tries_again(reach):
    """Switched off and on after the 2nd unanswered handshake: gone from the bus, back, then all NO_ANSWER_TRIES."""
    st = reach(leave_at=2)
    assert st['fatal'] == sl.NO_ANSWER_TEXT and st['tries'] == 2 + sl.NO_ANSWER_TRIES
    assert st['said'].count(sl.NO_ANSWER_WAIT_TEXT) == 2         # the wait line again for the new stretch


@pytest.mark.parametrize('lang', ['en', 'de', 'zh-Hans'])
def test_the_wait_line_shows_the_still_starting_hint_not_switch_on(monkeypatch, lang):
    """Review of a636297b: after the goggles told their firmware the window never says "Switch the goggles on"."""
    from test_gui_bridge_steps import Rec
    monkeypatch.setattr(i18n, 'current', lambda: lang)
    monkeypatch.setattr(stream, '_language', lambda: lang)
    rec = Rec()
    ev = stream.Events(rec, 'picture')                           # Goggles 3
    ev.timer = lambda s, fn: type('T', (), {'daemon': False, 'start': lambda self: None})()
    ev.status('starting')
    ev.checks_passed()
    ev.line('DJI Goggles 3, firmware 01.00.1300 - turning on service mode (temporary, until the goggles are '
            'switched off)...')
    ev.line('  ' + sl.NO_ANSWER_WAIT_TEXT)
    last = rec.of('status')[-1]
    want = json.loads((LANGS / (lang + '.json')).read_text(encoding='utf-8'))['py.texts.still_starting']
    switch_on = json.loads((LANGS / (lang + '.json')).read_text(encoding='utf-8'))['py.texts.switch_on']
    assert (last['step_id'], last['hint']) == ('service', want) and want != switch_on
    assert lang == 'en' or want != texts.STILL_STARTING_HINT


# ---- the window and the report -------------------------------------------------------------------------------------
def test_the_window_and_the_report_get_the_text_not_a_traceback(reach, monkeypatch, tmp_path):
    lines = []
    launcher = types.SimpleNamespace(main=lambda argv=None, hooks=None: reach.state['run'](), Fatal=sl.Fatal,
                                     log_only=lines.append)
    monkeypatch.setattr(stream, 'WindowHooks', lambda *a, **k: object())
    code, text = stream.LauncherCore(guard='g', launcher=launcher).run([], None)
    assert (code, text) == (1, sl.NO_ANSWER_TEXT)
    assert '\nProblem: ' + text in lines and not [x for x in lines if 'Traceback' in x]
    log = tmp_path / 'run.log'
    log.write_text('\n'.join(reach.state['logged'] + lines) + '\n', encoding='utf-8')
    b = feedback.collect(str(log), 'error', release='1.8.5')
    head = sl.NO_ANSWER_TEXT.split('\n')[0]
    assert b.problem == head
    assert [x for x in b.groups[1]['events'] if x.startswith('Problem: ' + head)]


def test_the_window_shows_it_in_each_language(monkeypatch):
    assert sl.NO_ANSWER_TEXT == texts.NO_ANSWER_TEXT
    en = json.loads((LANGS / 'en.json').read_text(encoding='utf-8'))['py.texts.no_answer']
    assert en == sl.NO_ANSWER_TEXT
    for p in sorted(LANGS.glob('*.json')):
        want = json.loads(p.read_text(encoding='utf-8'))['py.texts.no_answer']
        monkeypatch.setattr(i18n, 'current', lambda lang=p.stem: lang)
        assert texts.localize(sl.NO_ANSWER_TEXT) == want, p.name
        out = texts.window_payload('session_end', {'text': sl.NO_ANSWER_TEXT})
        assert out['text'] == want and out.get('text_en', sl.NO_ANSWER_TEXT) == sl.NO_ANSWER_TEXT, p.name
        assert want.count('\n') == 2 and (p.stem == 'en' or want != en), p.name
