# SPDX-License-Identifier: AGPL-3.0-or-later
"""B-135: the goggles keep going away while wtfosG3 runs on them (report A-20261229-0004).

The log lines of the look before a start say what was really found. A run that saw wtfosG3 ends after the 2nd short
connection in a row and names it, not the cable; a run that did not see it says and does what it did before. The gate is the
real one (deploy_goggles3.coexist_gate) over the fake goggles of tests/test_190_foreign_mods.py. No goggles, no adb."""
import json
import types

import pytest

import deploy_goggles3 as dg
import eyepiece_pc as ep
import foreign_mods as fm
import shramko_goggles_link as sl
import tg_coexist as tc
from gui import stream, texts
from test_190_foreign_mods import ENTRY, GONE, LOADER, ROOT, Device, Loaded, base, memory
from test_launcher_passes_tuning import rig  # noqa: F401 - the fixture
from test_screen_held import LINE as HELD_LINE

NOTE = fm.note_text(ENTRY['wtfosg3'], 'running')
CUT = Device(procs=LOADER).answer()[:60]        # the goggles went away in the middle of the whole look
WAIT = 'Leave this window open: the picture comes back by itself when the goggles are there again.'
INSTALL, AGAIN = 'Service mode is on. Installing the receiver in the goggles...', 'The goggles went away during setup. Starting over...'
PICTURE = 'Receiver is running. Starting the picture...'
ENDED = 'The connection to the goggles ended (the goggles stopped answering (connection closed)).'


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(dg, 'ANALOG_SEEN', lambda: False)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    for k, v in dg.RUN_FLAGS.items():
        monkeypatch.setitem(dg.SESSION, k, v)
    monkeypatch.setattr(sl, 'MODS_SEEN', fm.new_memo())


def goggles(run='4711', dev=None, boot='b2', uptime='41.30'):
    return Loaded(memory(run), dev), base(**GONE, boot_id=boot, uptime=uptime, self_start='')


def look(**k):
    """One look before a start: the gate's answer and its log."""
    adb, adb.text = goggles(**k)
    log = []
    try:
        return dg.coexist_gate(adb, log=log.append, wd_sha='a' * 64), '\n'.join(log)
    except tc.TgRefused as e:
        return e.code, '\n'.join(log)


# ---- the log lines ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('dev', [CUT, '\n', 'error: closed', OSError('gone')])
def test_a_cut_off_answer_is_not_called_a_start_command(dev):
    assert 'wtfos_seen' in dg.SESSION and not dg.SESSION['wtfos_seen']
    code, log = look(dev=dev)
    assert code == 'today' and 'mods: wtfosg3 runs, and the answer to the whole look is missing or cut off: the start goes on' in log
    assert 'may start it' not in log and dg.SESSION['wtfos_seen'] is True
    assert not fm._asked_file().exists()                    # nothing decided: the next whole answer may still stop a start


def test_a_real_finding_keeps_its_words():
    code, log = look(dev=Device(procs=LOADER, gps='e' * 64))
    assert code == 'today' and 'something on the goggles may start it' in log and 'cut off' not in log


@pytest.mark.parametrize('first,boot,uptime,words', [
    ('b1', 'b2', '41.30', 'runs again in another power-on (on for 41 s): the start goes on'),
    ('b1', 'b2', '', 'runs again in another power-on: the start goes on'),
    ('b1', '', '41.30', 'runs again, and it is not known if this is another power-on (its id was not read; on for 41 s): the start'),
    ('b1', '', '', 'runs again, and it is not known if this is another power-on (its id was not read): the start goes on'),
    ('', 'b2', '41.30', 'runs again, and it is not known if this is another power-on (its id was not read; on for 41 s): the start')])
def test_the_second_time_says_what_is_known_of_the_power_on(first, boot, uptime, words):
    assert look(boot=first)[0] == 'wtfos'                   # refused once, then never within the day: as before
    code, log = look(boot=boot, uptime=uptime)
    assert code == 'today' and 'mods: wtfosg3 ' + words in log and 'power cycle' not in log


def test_not_running_is_not_seen():
    assert look(run='')[0] == 'today' and dg.SESSION['wtfos_seen'] is False


# ---- the launcher's rounds -------------------------------------------------------------------------------------------
class Enough(Exception):
    """The fake stops the test: the program was still going round."""


@pytest.fixture
def rounds(monkeypatch):
    """rounds(*steps): one dict per setup round. `seconds`: the connection lasts that long, None: the goggles go away during
    the setup; `look` = the look beside the picture ran; `held` = the goggles' own video held the screen; `timeouts` = that
    many service-mode timeouts first; the rest goes to goggles()."""
    clock = [1000.0]
    monkeypatch.setattr(sl, 'time', types.SimpleNamespace(sleep=lambda s: None, monotonic=lambda: clock[0]))
    monkeypatch.setattr(sl, 'remember_device', lambda name: None)
    monkeypatch.setattr(sl, 'setup_lost_evidence', lambda adb: None)
    monkeypatch.setattr(sl, 'RUN_SEEN', {'firmware': None})

    def go(*steps):
        said, logged, did, left, now = [], [], [], list(steps), {}
        monkeypatch.setattr(sl, 'say', lambda text='', mark=True: said.append(text))
        monkeypatch.setattr(sl, 'log_only', lambda text, mark=True: logged.append(text))
        adb = Loaded('')
        adb.here = 'S'
        adb.find_goggles = lambda: adb.here

        def reach(adb_, first=False):
            did.append('reach' if sl.REACH_DEADLINE['s'] is None else 'reach within %d s' % sl.REACH_DEADLINE['s'])
            if left and left[0].get('timeouts'):
                left[0]['timeouts'] -= 1
                raise sl.ServiceModeTimeout('no service mode')
            adb.here = 'S'
        monkeypatch.setattr(sl, 'reach_service_mode', reach)

        def deploy(adb_, log=None, warn=None, **k):
            did.append('deploy')
            if not left:
                raise Enough
            now.clear()
            now.update(left.pop(0))
            it, adb.text = goggles(**{k: v for k, v in now.items() if k in ('run', 'dev', 'boot', 'uptime')})
            adb.short, adb.dev = it.short, it.dev
            dg.coexist_gate(adb, log=log, wd_sha='a' * 64)
            if now['seconds'] is None:
                adb.here = None
                raise SystemExit(dg.NOT_SUPPORTED)

        def run(args, log=None):
            if now.get('look'):
                adb.dev = Device(procs=LOADER, files=now.get('files', ()))
                fm.now(adb, sl.say, sl.log_only, sl.MODS_SEEN)
            if now.get('held'):
                args.on_goggles_log(HELD_LINE)
            clock[0] += now['seconds']
            raise ep.GogglesLost('the goggles stopped answering (connection closed)')
        fake = types.SimpleNamespace(deploy=deploy, **{k: getattr(dg, k) for k in (
            'SESSION', 'SelinuxWriteMismatch', 'SelinuxNoAnswer', 'TmpRefused', 'TgRefused', 'GOGGLES_SILENT_TEXT')})
        sender = types.SimpleNamespace(run=run, **{k: getattr(ep, k) for k in ('GogglesLost', 'PictureStopped', 'StreamError')})
        args = types.SimpleNamespace(on_goggles_log=lambda ln: None, on_picture=lambda *a: None)
        try:
            sl.stream_rounds([], adb, args, fake, sender)
            end = None
        except (Enough, sl.Fatal) as e:
            end = e
        return types.SimpleNamespace(end=end, text=str(end), said=said, log='\n'.join(logged), did=did, here=adb.here)
    return go


def new_start():
    """What main() does before the rounds of one Start."""
    dg.new_run()
    sl.MODS_SEEN = fm.new_memo()


REPORT = (dict(seconds=None, dev=CUT), dict(seconds=None, uptime='24.90'), dict(seconds=27.0), dict(seconds=13.0), dict(seconds=None))


def test_the_reports_order_ends_after_the_second_short_connection_and_names_wtfos(rounds):
    r = rounds(dict(seconds=20, boot='b1'))
    assert r.text == fm.WTFOS_TEXT and r.did == ['reach', 'deploy']                          # the first Start, as before
    new_start()
    r = rounds(*REPORT)
    assert isinstance(r.end, sl.Fatal) and r.text == texts.WTFOS_LINK_LOST_TEXT
    # the stop round reaches the goggles without a limit, installs nothing, and they are there for main()'s stop_once
    assert r.did == ['reach', 'deploy', 'reach', 'deploy', 'reach', 'deploy', 'reach within %d s' % dg.REACH_AGAIN_S, 'deploy',
                     'reach'] and r.here
    assert r.said[-3:] == [ENDED, NOTE, sl.LINK_DROP_LAST] and not any('cable' in t for t in r.said)
    assert r.log.index('missing or cut off') < r.log.index('in another power-on (on for 25 s)') and 'may start it' not in r.log


def test_the_same_order_without_wtfos_is_word_for_word_as_before(rounds):
    r = rounds(*[{**s, 'run': ''} for s in REPORT])
    assert r.text == '%s\n%s' % (sl.SETUP_LINK_LOST_TEXT, sl.SETUP_LOST_LINE % 3)
    assert r.said == [INSTALL, AGAIN] * 2 + [INSTALL, PICTURE, '', ENDED, WAIT, INSTALL, PICTURE, '', ENDED, sl.LINK_DROP_HINT,
                                             WAIT, sl.RECONNECT_WAIT_LINE % (10, 2, 5), INSTALL]
    within = 'reach within %d s' % dg.REACH_AGAIN_S
    assert r.did == ['reach', 'deploy'] * 3 + [within, 'deploy'] * 2


def test_five_short_connections_without_wtfos_stop_as_before(rounds):
    r = rounds(*[dict(seconds=15, run='')] * 6)
    assert r.text == sl.LINK_DROP_TEXT % 5 and r.did.count('deploy') == 5 and r.did[-1] == 'reach'


@pytest.mark.parametrize('run,words', [('4711', texts.WTFOS_LINK_LOST_TEXT), ('', sl.SETUP_LINK_LOST_TEXT)])
def test_goggles_gone_in_the_last_setup_round(rounds, run, words):
    r = rounds(dict(seconds=None, run=run, dev=CUT), *[dict(seconds=None, run='')] * 4)      # seen in the 1st round only
    assert r.text == '%s\n%s' % (words, sl.SETUP_LOST_LINE % 5) and r.did == ['reach', 'deploy'] * 5


def test_the_look_beside_the_picture_counts_too(rounds):
    r = rounds(dict(seconds=15, run='', look=True, files=['/vendor/openg3/x']), *[dict(seconds=15, run='')] * 3)
    assert r.text == texts.WTFOS_LINK_LOST_TEXT and r.did.count('deploy') == 2
    assert [s.split(' is ')[0] for s in r.said[-4:]] == [ENDED, 'wtfosG3 / ThirdParty', 'OpenG3', sl.LINK_DROP_LAST]
    assert sl.LINK_DROP_HINT not in r.said


def test_seen_late_stops_at_the_next_short_connection(rounds):
    r = rounds(dict(seconds=15, run=''), dict(seconds=15, run=''), dict(seconds=15, dev=CUT), dict(seconds=15))
    assert r.text == texts.WTFOS_LINK_LOST_TEXT and r.did.count('deploy') == 3 and r.said.count(sl.LINK_DROP_HINT) == 1


def test_a_long_connection_starts_the_count_again_with_wtfos_too(rounds):
    r = rounds(dict(seconds=15, dev=CUT), dict(seconds=600, dev=CUT), dict(seconds=15, dev=CUT))
    assert isinstance(r.end, Enough) and r.did.count('deploy') == 4


def test_a_screen_held_by_the_goggles_is_not_the_connection_too_many(rounds):
    r = rounds(dict(seconds=15, run=''), dict(seconds=15, run=''), dict(seconds=5, dev=CUT, held=True))
    assert isinstance(r.end, Enough) and sl.LINK_DROP_LAST not in r.said


def test_goggles_that_stay_out_of_service_mode_keep_their_own_limit(rounds):
    """The clean stop needs them over ADB, so such a round is no reason to end earlier than before."""
    r = rounds(dict(seconds=15, dev=CUT), dict(seconds=15, timeouts=2, dev=CUT), dict(seconds=15))
    assert r.text == texts.WTFOS_LINK_LOST_TEXT and r.did.count('deploy') == 2 and r.did[-1] == 'reach'
    r = rounds(dict(seconds=15, dev=CUT), dict(seconds=15, timeouts=9))
    assert r.text == sl.SERVICE_MODE_STOP_TEXT % round(dg.REACH_AGAIN_S) and r.did.count('deploy') == 1


@pytest.mark.parametrize('by', ['gate', 'picture'])
def test_the_next_start_in_the_window_knows_nothing_of_it(rig, by):  # noqa: F811
    """Two main() in one process: the first saw wtfosG3 and ended with the checked stop, the second did not see it."""
    rig.monkeypatch.setattr(sl, 'RECONNECT_PAUSES_S', (0, 0, 0, 0))
    fm._ask('b1')
    adb = Loaded('')
    adb.find_goggles = lambda: 'S'
    rig.monkeypatch.setattr(rig.deploy, 'Adb', lambda *a, **k: adb)
    here = {'gate': by == 'gate', 'picture': by == 'picture'}

    def deploy(adb_, log=None, warn=None, **k):
        rig.calls.append('deploy')
        it, adb.text = goggles(run='4711' if here['gate'] else '')
        adb.short, adb.dev = it.short, it.dev
        dg.coexist_gate(adb, log=log, wd_sha='a' * 64)
        dg.SESSION['receiver_started'] = True

    def during(args):
        adb.dev = Device(procs=LOADER if here['picture'] else {})
        if by == 'picture':
            fm.now(adb, sl.say, sl.log_only, sl.MODS_SEEN)
        raise ep.GogglesLost('the goggles stopped answering (connection closed)')
    rig.monkeypatch.setattr(rig.deploy, 'deploy', deploy)
    rig.during_run = during

    def start():
        del rig.calls[:]
        with pytest.raises(sl.Fatal) as e:
            rig.main()
        return str(e.value), rig.calls.count('deploy'), rig.calls[-1]
    assert start() == (texts.WTFOS_LINK_LOST_TEXT, 2, 'stop_receiver') and sl.wtfos_seen(dg)
    here.update(gate=False, picture=False)
    assert start() == (sl.LINK_DROP_TEXT % 5, 5, 'stop_receiver') and not sl.wtfos_seen(dg)


# ---- the words -------------------------------------------------------------------------------------------------------
def test_the_words_are_the_same_in_both_places_and_say_can():
    assert sl.WTFOS_LINK_LOST_TEXT == texts.WTFOS_LINK_LOST_TEXT
    assert 'it can cut the connection' in texts.WTFOS_LINK_LOST_TEXT and 'cable' not in texts.WTFOS_LINK_LOST_TEXT
    # no Try again dialog over it: that one speaks of the cable, and here the other program has to be closed first
    assert stream.end_extra(types.SimpleNamespace(end_code=None), texts.WTFOS_LINK_LOST_TEXT) == {}
    assert fm.note_of(texts.WTFOS_LINK_LOST_TEXT) is None


def test_every_language_has_the_words_with_its_own_start_button():
    said = set()
    for path in sorted((ROOT / 'gui' / 'ui' / 'i18n').glob('*.json')):
        table = json.loads(path.read_text(encoding='utf-8'))
        first, close, start, again = table['py.texts.wtfos_link_lost'].split('\n  ')
        assert 'wtfosG3 / ThirdParty' in first and close and table['home.start'] in start, path.name
        # a user, 31.12.2026: with only the Visor plugin off it went on; its own uninstaller helped
        assert 'wtfosG3 / ThirdParty' in again and 'Visor' in again, path.name
        said.add(first + close)
        said.add(again)
    assert len(said) == 30
