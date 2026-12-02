"""Lane d stage 1: feed validation, the start decision, version compare, the state file and the texts."""
import importlib.util
import json
import os
import time
from pathlib import Path

import pytest

import update_notice as un

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / 'update_feed_fixtures'
PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
NOW = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))
DAY = 24 * 3600


def state(**kw):
    st = un.fresh_state()
    st.update({'bucket': 0, 'serial': 5})
    st.update(kw)
    return st


def raw(name):
    return (FIX / name).read_bytes()


def lines_for(name, st=None, version='1.3.1', now=NOW):
    st = st if st is not None else state()
    feed = un.parse_feed(raw(name), st)
    return un.decide(feed, st, version, 'windows', page=PAGE, now=now) if feed else []


# --- fixtures: only normal and safety produce lines --------------------------------------------------------

ALL_FIXTURES = ['normal.json', 'safety.json', 'old.json', 'downgrade.json', 'ansi.json', 'link.json',
                'bad-help-url.json', 'big.json', 'schema2.json', 'garbage.bin']


@pytest.mark.parametrize('name', ALL_FIXTURES)
def test_only_normal_and_safety_produce_lines(name):
    got = lines_for(name)
    if name in ('normal.json', 'safety.json'):
        assert got and any(PAGE in line for line in got)
    else:
        assert got == [], (name, got)


@pytest.mark.parametrize('name', ['old.json', 'ansi.json', 'link.json', 'bad-help-url.json', 'big.json',
                                  'schema2.json', 'garbage.bin'])
def test_bad_fixture_is_refused_at_parse(name):
    assert un.parse_feed(raw(name), state()) is None


def test_fixture_sizes():
    assert len(raw('big.json')) > 5000 and len(raw('normal.json')) < 2048


def test_link_line_refused():
    assert un.parse_feed(raw('link.json'), state()) is None


def test_old_serial_is_a_rollback():
    assert un.parse_feed(raw('old.json'), state(serial=5)) is None
    assert un.parse_feed(raw('old.json'), state(serial=2)) is not None      # same file, lower cached serial
    assert un.parse_feed(raw('normal.json'), state(serial=12)) is None      # equal serial: not a change


def test_downgrade_parses_but_shows_nothing():
    st = state()
    feed = un.parse_feed(raw('downgrade.json'), st)
    assert feed is not None and feed['safety'] is True
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW) == []


def test_normal_text_exact():
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    got = un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    assert got[:5] == ['A newer version, 1.3.2, is out (you have 1.3.1). What was fixed:',
                       '  - The picture no longer stops when the PC wakes from sleep',
                       '  - Back on the goggles now ends the session at once',
                       '  - Less delay with the processor encoder',
                       'Download it when convenient: ' + PAGE]
    assert got[5] == ('Do you use Goggles N3? We would like to hear how it goes. '
                      'https://github.com/AndriiShramko/shramko-goggles-link/issues/60')


def test_safety_text_exact_and_every_start():
    st = state()
    feed = un.parse_feed(raw('safety.json'), st)
    first = un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    assert first == ['Version 1.3.3 fixes a goggles-safety problem (you have 1.3.1). Please install it before '
                     'you use the goggles with this program again: ' + PAGE,
                     'What was fixed:',
                     '  - The goggles go back to their stock state when the cable is pulled during the start']
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + 60) == first


# --- rollout, once per day, after-update, help --------------------------------------------------------------

def test_rollout_bucket_edge():
    feed = un.parse_feed(raw('normal.json'), state())     # rollout_percent 10
    assert un.decide(feed, state(bucket=9), '1.3.1', 'windows', page=PAGE, now=NOW)[0].startswith('A newer')
    shown = un.decide(feed, state(bucket=10), '1.3.1', 'windows', page=PAGE, now=NOW)
    assert not any(line.startswith('A newer') for line in shown)


def test_once_per_day_per_version():
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    feed['help'] = None
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + 3600) == []
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + DAY)
    newer = dict(feed, latest='1.3.3', serial=20)          # a new version shows on the same day
    assert un.decide(newer, st, '1.3.1', 'windows', page=PAGE, now=NOW + DAY)


def test_updated_to_once():
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    feed['help'] = None
    got = un.decide(feed, st, '1.3.2', 'windows', page=PAGE, now=NOW)
    assert got[0] == 'Updated to 1.3.2. What was fixed:' and len(got) == 4
    assert un.decide(feed, st, '1.3.2', 'windows', page=PAGE, now=NOW + 2 * DAY) == []


def test_help_once_per_id_and_version():
    st = state(bucket=50)                                   # update notice hidden by rollout: help only
    feed = un.parse_feed(raw('normal.json'), st)
    assert len(un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)) == 1
    assert un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW + DAY) == []
    assert len(un.decide(feed, st, '1.3.2', 'windows', page=PAGE, now=NOW + DAY)) == 4 + 1   # updated + help


def test_help_filters():
    feed = un.parse_feed(raw('normal.json'), state())
    def help_lines(version='1.3.1', os_name='windows', model=None, **filters):
        f = dict(feed, help=dict(feed['help'], **filters))
        return [x for x in un.decide(f, state(bucket=99, model=model), version, os_name, page=PAGE, now=NOW)
                if 'issues/60' in x]
    assert help_lines()
    assert help_lines(os_name='mac') == []
    assert help_lines(version='1.4.0') == []                # below 1.4.0 only
    assert help_lines(models=['Goggles N3']) == []          # unknown model never matches
    assert help_lines(models=['Goggles N3'], model='Goggles 3') == []
    assert help_lines(models=['Goggles N3'], model='goggles n3')


# --- validation details ------------------------------------------------------------------------------------

def mutate(**kw):
    obj = json.loads(raw('normal.json'))
    obj.update(kw)
    return un.parse_feed(json.dumps(obj).encode(), state())


@pytest.mark.parametrize('bad', ['bidi ‮ line', 'cr\rline', 'tab\tline', 'see www.example.com',
                                 'mail me@example.com', '', 'x' * 101])
def test_text_filters(bad):
    assert mutate(fixed=['ok', bad]) is None


@pytest.mark.parametrize('url', ['https://github.com/AndriiShramko.evil.com/x', 'http://github.com/AndriiShramko/x',
                                 'https://github.com/AndriiShramko/', 'https://evil.com/https://github.com/AndriiShramko/',
                                 'https://github.com/AndriiShramko/x y', 'https://github.com/AndriiShramko/@x',
                                 'https://drony-bydgoszcz.flyreelstudio.eu.evil.com/'])
def test_help_url_prefix_cannot_be_fooled(url):
    obj = json.loads(raw('normal.json'))
    obj['help']['url'] = url
    assert un.parse_feed(json.dumps(obj).encode(), state()) is None


@pytest.mark.parametrize('kw', [{'schema': True}, {'serial': True}, {'serial': '13'}, {'latest': '1.3'},
                                {'latest': '1.3.2-beta'}, {'latest': '1.3.2\n'}, {'safety': 1},
                                {'rollout_percent': 101}, {'rollout_percent': -1}, {'fixed': []},
                                {'fixed': ['a'] * 6}, {'fixed': 'one line'}, {'help': {'id': 'x'}}])
def test_schema_rules(kw):
    assert mutate(**kw) is None


def test_deep_nesting_and_non_object():
    assert un.parse_feed(b'[' * 3000 + b']' * 3000, state()) is None
    assert un.parse_feed(b'[1, 2]', state()) is None
    assert un.parse_feed(None, state()) is None


def test_version_compare():
    assert un.is_newer('1.10.0', '1.9.9') and un.is_newer('2.0.0', '1.99.99')
    assert not un.is_newer('1.3.1', '1.3.1') and not un.is_newer('1.3.0', '1.3.1')
    assert not un.is_newer('1.3.x', '1.3.1') and un.version_tuple('01.2.3') == (1, 2, 3)


# --- state file ---------------------------------------------------------------------------------------------

def test_state_roundtrip_atomic(tmp_path):
    p = tmp_path / 'sub' / 'update-check.json'
    st = un.load_state(str(p))
    assert 0 <= st['bucket'] <= 99 and st['serial'] == 0
    feed = un.parse_feed(raw('normal.json'), st)
    un.store_feed(st, feed)
    un.decide(feed, st, '1.3.1', 'windows', page=PAGE, now=NOW)
    un.save_state(st, str(p))
    assert os.listdir(p.parent) == ['update-check.json']   # no temp file left
    back = un.load_state(str(p))
    assert back == st and back['serial'] == 12
    assert un.parse_feed(raw('normal.json'), back) is None  # cached serial now guards against replays


@pytest.mark.parametrize('content', [b'{not json', b'\xff\xfe\x00', b'[]', b'{"bucket": "x"}', b'x' * 20000])
def test_corrupt_state_is_fresh(tmp_path, content):
    p = tmp_path / 'update-check.json'
    p.write_bytes(content)
    st = un.load_state(str(p))
    assert st['serial'] == 0 and st['feed'] is None and 0 <= st['bucket'] <= 99


def test_tampered_cached_feed_is_dropped(tmp_path):
    p = tmp_path / 'update-check.json'
    st = state()
    feed = un.parse_feed(raw('normal.json'), st)
    st['feed'] = dict(feed, fixed=['\x1b[31mred'])
    p.write_text(json.dumps(st), encoding='utf-8')
    assert un.load_state(str(p))['feed'] is None


def test_save_replaces_existing_file(tmp_path):
    p = tmp_path / 'update-check.json'
    p.write_text('old', encoding='utf-8')
    un.save_state(state(serial=7), str(p))
    assert un.load_state(str(p))['serial'] == 7


def test_check_due_and_future_stamp():
    assert un.check_due(state(), now=NOW)
    assert not un.check_due(state(last_ok=NOW - 3600), now=NOW)
    assert un.check_due(state(last_ok=NOW - DAY - 1), now=NOW)
    assert not un.check_due(state(last_ok=NOW - 2 * DAY, last_fail=NOW - 3600), now=NOW)
    assert un.check_due(state(last_ok=NOW + 2 * DAY), now=NOW)            # clock moved back: due


# --- texts and module safety ---------------------------------------------------------------------------------

def test_texts_pass_the_tone_scan():
    spec = importlib.util.spec_from_file_location('tsn', ROOT / 'tests' / 'test_start_notice.py')
    tsn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tsn)
    for text in (un.UPDATE_AVAILABLE, un.UPDATE_SAFETY, un.UPDATED_TO, un.HELP_WANTED):
        assert not any(b in text.lower() for b in tsn.BANNED), text
        for rx in (tsn.LATENCY_NUMBER, tsn.SHOUTING, tsn.FUTURE_DATE):
            assert not rx.search(text), text


def test_module_cannot_reach_the_goggles():
    import ast
    tree = ast.parse((ROOT / 'orchestrator' / 'update_notice.py').read_text(encoding='utf-8'))
    names = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not names & {'deploy_goggles3', 'goggles_usb', 'winpnp', 'deadman', 'subprocess', 'usb'}
