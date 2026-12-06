"""Train 1.6.4 lane u164-res: "Switch to 1920x1080 while streaming" is on by default for Goggles 3.

R1 the default: the launcher gives a stream `--match-display=auto` unless `--match-display` / `--no-match-display`
is given (not with --web360 or --play360); the sender switches with 'auto' only a monitor larger than 1920x1080 or
not 16:9; the window passes a saved choice as its flag and nothing for "never set" (new install, saved OFF, saved ON,
Integra). R2 the restore paths the 1.6.2 tests did not cover: the dead-man's exit step, a reconnect round (second
start of the same session), a second Start after Stop in the same process.

Every Windows call goes to the fake user32 / kernel32 of test_web360_display: no test changes the real display mode
(and Win32Display refuses a real switch under pytest). No adb, no USB, no goggles, no launcher run.
"""
import os
from types import SimpleNamespace
from unittest import mock

import pytest
from settings_guard import SETTINGS, real_settings_untouched, real_settings_watch  # noqa: F401  (the guard)

import eyepiece_pc as ep_pc
import shramko_goggles_link as sgl
from gui import home
from gui import jsapi as js
from test_web360_display import D1, THIS_PC, FakeKernel32, FakeUser32, state  # noqa: F401
from web360 import display as d

FHD = (1920, 1080, 60)
SMALL_169 = ((1600, 900, 60), [(1600, 900, 60), (1280, 720, 60), FHD])      # lists a 1080 mode, is 16:9
WIDE_1610 = ((1920, 1200, 60), [(1920, 1200, 60), FHD])                    # not 16:9


@pytest.fixture(autouse=True)
def _flags(monkeypatch):
    monkeypatch.setattr(ep_pc, '_MATCH_RUN', [False])
    monkeypatch.setattr(ep_pc, '_WEB360_RUN', [False])


def _args(mode='auto', **k):
    a = SimpleNamespace(match_display=mode, web360=None, play360=None, display=ep_pc.DdaOutput(0, name=D1),
                        display_kernel32=FakeKernel32())
    for key, v in k.items():
        setattr(a, key, v)
    return a


def _fake(monkeypatch, mon):
    u = FakeUser32(**{D1: mon})
    monkeypatch.setattr(ep_pc, 'DISPLAY_USER32', u)
    return u


# ---- R1: the launcher's default ---------------------------------------------------------------------------------

def test_launcher_default_is_auto_and_the_off_flag_wins():
    assert sgl.stream_options([]) == ['--match-display=auto']
    assert sgl.stream_options(['--preset', 'fps']) == ['--preset=fps', '--match-display=auto']
    assert sgl.stream_options(['--no-match-display']) == ['--no-match-display']
    assert sgl.stream_options(['--match-display']) == ['--match-display']
    assert sgl.check_argv(['--no-match-display']) is None
    with pytest.raises(SystemExit) as e:
        sgl.stream_options(['--match-display', '--no-match-display'])
    assert 'cannot be combined' in str(e.value)
    assert sgl.sender_args([], sgl.stream_options([])).match_display == 'auto'
    assert sgl.sender_args([], sgl.stream_options(['--no-match-display'])).match_display is False


def test_launcher_no_default_for_the_360_modes():
    assert not [o for o in sgl.stream_options(['--web360']) if 'match' in o]
    assert not [o for o in sgl.stream_options(['--play360', 'a.mp4']) if 'match' in o]


def test_sender_alone_stays_off():
    assert ep_pc.parse_args([]).match_display is False             # selftest, latprobe fake: never a switch
    assert ep_pc.parse_args(['--match-display']).match_display is True
    assert ep_pc.parse_args(['--match-display=auto']).match_display == 'auto'
    assert ep_pc.parse_args(['--no-match-display']).match_display is False
    with pytest.raises(SystemExit):
        ep_pc.parse_args(['--match-display=on'])


# ---- R1: the sender's condition ---------------------------------------------------------------------------------

def test_condition_is_the_quality_screens():
    m = d.Mode
    for w, h, want in ((3840, 2160, True), (2560, 1440, True), (1920, 1200, True), (2560, 1080, True),
                       (1280, 1024, True), (1920, 1080, False), (1600, 900, False), (1280, 720, False)):
        assert d.match_wanted(m(w, h, 60, 32)) is want, (w, h)
        assert bool(home.screen_fit(w, h)) is want, (w, h)
    assert d.match_wanted(None) is False


@pytest.mark.parametrize('mon', [((3840, 2160, 30), THIS_PC), WIDE_1610])
def test_auto_switches_a_larger_or_not_169_monitor_and_stop_restores(monkeypatch, state, mon):  # noqa: F811
    u = _fake(monkeypatch, mon)
    lines, a = [], _args()
    assert ep_pc.match_display_switch(a, lines.append) is True
    assert a.match_display_ok is True and u.mon[D1]['cur'] == FHD
    assert '--no-match-display' in lines[0] and 'Quality screen' in lines[0]
    ep_pc.web360_stop(a)
    assert u.mon[D1]['cur'] == mon[0] and u.calls[1:] == [(D1, 'registry', 0)] and not os.path.exists(state)


@pytest.mark.parametrize('mon', [(FHD, [FHD]), SMALL_169])
def test_auto_leaves_a_1080_or_smaller_169_monitor_as_without_the_flag(monkeypatch, state, mon):  # noqa: F811
    u = _fake(monkeypatch, mon)
    lines, a = [], _args()
    assert ep_pc.match_display_switch(a, lines.append) is False
    assert u.calls == [] and a.match_display_ok is False and not hasattr(a, 'web360_display_hold')
    assert 'the mode stays' in lines[0] and not os.path.exists(state)


def test_explicit_flag_keeps_the_162_switch(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, SMALL_169)
    a = _args(mode=True)
    assert ep_pc.match_display_switch(a, lambda *x: None) is True and u.mon[D1]['cur'] == FHD
    ep_pc.web360_stop(a)
    assert u.mon[D1]['cur'] == SMALL_169[0]


@pytest.mark.parametrize('k', [dict(play360='a.mp4'), dict(web360='deovr'), dict(mode=False)])
def test_auto_never_with_the_360_modes_or_off(monkeypatch, state, k):  # noqa: F811
    u = _fake(monkeypatch, ((3840, 2160, 30), THIS_PC))
    a = _args(**k)
    assert ep_pc.match_display_switch(a, lambda *x: None) is False
    assert u.calls == [] and not os.path.exists(state)


# ---- R2: restore paths not covered by the 1.6.2 tests --------------------------------------------------------------

def test_dead_man_exit_step_restores_once(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, ((3840, 2160, 30), THIS_PC))
    steps = []
    fake_dm = SimpleNamespace(add_before_exit=steps.append, remove_before_exit=steps.remove)
    monkeypatch.setattr(d, '_deadman', lambda: fake_dm)
    a = _args()
    assert ep_pc.match_display_switch(a, lambda *x: None) is True
    assert len(steps) == 1                           # the switch handed its restore to the dead-man's exit
    steps[0]()                                       # window close / log-off / shutdown: the dead-man's step
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state) and steps == []
    ep_pc.web360_stop(a)                             # the session's own end afterwards: nothing more
    assert u.calls[1:] == [(D1, 'registry', 0)]


def test_reconnect_round_keeps_the_mode_and_the_end_restores(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, ((3840, 2160, 30), THIS_PC))
    monkeypatch.setattr(ep_pc, 'web360_prepare', lambda *x, **k: None)
    rounds = []

    def one_round(args, log=print):
        ep_pc.match_display_switch(args, log)
        rounds.append((args.match_display_ok, u.mon[D1]['cur']))
        if len(rounds) == 1:
            raise ep_pc.GogglesLost('cable')         # dead-man fired / cable out: the launcher starts a round again
    monkeypatch.setattr(ep_pc, '_run', one_round)
    a = _args(quiet=True)
    with pytest.raises(ep_pc.GogglesLost):
        ep_pc.run(a, log=lambda *x: None)
    assert u.mon[D1]['cur'] == FHD                   # held for the next round
    ep_pc.run(a, log=lambda *x: None)                # the second start of the same session
    assert rounds == [(True, FHD), (True, FHD)]
    assert u.calls == [(D1, FHD, d.CDS_FULLSCREEN), (D1, 'registry', 0)]   # one switch, one restore
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state)


def test_second_start_after_stop_switches_and_restores_again(monkeypatch, state):  # noqa: F811
    u = _fake(monkeypatch, ((3840, 2160, 30), THIS_PC))
    for _ in range(2):                               # the window: Start, Stop, Start, Stop in one process
        a = _args()
        assert ep_pc.match_display_switch(a, lambda *x: None) is True
        ep_pc.web360_stop(a)
    assert u.calls == [(D1, FHD, d.CDS_FULLSCREEN), (D1, 'registry', 0)] * 2
    assert u.mon[D1]['cur'] == (3840, 2160, 30) and not os.path.exists(state)


# ---- R1: the window (new install, saved OFF, saved ON, Integra) --------------------------------------------------

@pytest.fixture
def appdata(tmp_path, monkeypatch):
    monkeypatch.setattr(SETTINGS, 'settings_dir', lambda: tmp_path)
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    yield tmp_path


class _Session:
    def __init__(self):
        self.runs = []

    def busy(self):
        return False

    def run_session(self, kind, options):
        self.runs.append((kind, list(options)))
        return js.ok(kind=kind)


def _start(payload, opts=None):
    s = _Session()
    api = home.HomeApi(s, bus=mock.MagicMock(), base_options=())
    with mock.patch.object(home.HomeApi, '_start_payload', return_value=payload):
        api.start(opts or {})
    return api, s.runs[-1]


def test_window_new_install_shows_on_and_leaves_it_to_the_launcher(appdata):
    api, run = _start({})
    assert api.get_settings()['settings']['match_display'] is True and home.match_display_choice() is None
    assert run == ('picture', [])                    # the launcher adds --match-display=auto
    assert sgl.stream_options(run[1]) == ['--match-display=auto']


def test_window_saved_off_stays_off(appdata):
    home.save_match_display(False)
    api, run = _start({}, {'preset': 'fps'})
    assert api.get_settings()['settings']['match_display'] is False
    assert run == ('picture', ['--preset', 'fps', '--no-match-display'])
    assert 'match-display=auto' not in ' '.join(sgl.stream_options(run[1]))


def test_window_saved_on_passes_the_flag(appdata):
    home.save_match_display(True)
    _, run = _start({})
    assert run == ('picture', ['--match-display'])


@pytest.mark.parametrize('saved', [None, False, True])
def test_window_integra_start_has_no_display_flag(appdata, saved):
    if saved is not None:
        home.save_match_display(saved)
    _, run = _start({'path': 'bridge', 'risk': False, 'bus_name': 'Integra-1'})
    assert run[0] == 'bridge' and not [o for o in run[1] if 'match' in o], run
