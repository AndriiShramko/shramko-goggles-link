"""The film of the PC screen and one goggles eyepiece (tools/latcam/film_show.py and film_read.py), without goggles or camera.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
- the test screen: never more than 3 changes of light in a second, four different runs, no start with an open command;
- the driver: starts the program, waits for READY, shows the test, goes on after a run that failed, ends what it started;
- the reader on a drawn film with known delays, a trail, a picture that stands still, goggles that show nothing, and a wrong
  speed in the file.
"""
import json
import math
import os
import statistics
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'tools', 'latcam')
sys.path.insert(0, TOOL)
import film_show as show  # noqa: E402

SHORT = dict(lead_ms=300, calib=2, flips=4, hold_ms=(340, 400), pause_ms=400, motion_ms=600, tail_ms=100)
FILM = dict(show.PLAN, flips=16, motion_ms=5000)
FAST = dict(settle=0.1, ready=8.0, end=8.0, gap=0.1)


# ---------------------------------------------------------------- the test screen

def test_the_screen_never_changes_more_than_three_times_a_second():
    for seed in range(300):
        rows = show.build_run(seed)
        show.check_safe(rows)
        at = [b[0] for a, b in zip(rows, rows[1:]) if a[1] != b[1]]
        assert min(at[i + 3] - at[i] for i in range(len(at) - 3)) >= 1000.0
        assert rows[-1][0] / 1000.0 <= show.run_seconds()
    fast = [(0.0, 0, 'x')] + [(i * 300.0 + 300, 255 * (i % 2 == 0), 'e') for i in range(8)]
    with pytest.raises(ValueError, match='unsafe'):
        show.check_safe(fast)


def test_the_runs_of_a_film_differ():
    assert show.build_run(5) == show.build_run(5)
    assert len({tuple(show.build_run(5 + k)) for k in range(4)}) == 4


def config(tmp_path, *cmds):
    path = tmp_path / 'runs.json'
    path.write_text(json.dumps(dict(runs=[dict(name='r%d' % i, label='R%d' % i, cmd=c) for i, c in enumerate(cmds)])), 'utf-8')
    return str(path)


def test_a_config_with_an_open_command_never_starts(tmp_path):
    example = os.path.join(TOOL, 'film-runs.example.json')
    runs = show.load_config(example, live=False)
    assert [(r['name'], r['env'].get('SHRAMKO_BRIDGE_X264')) for r in runs] == [
        ('card-60', None), ('x264-60', '60'), ('x264-45', '45'), ('x264-30', '30')]
    assert all('--encoder' not in w for r in runs for w in r['cmd'])        # with it the switch has no effect
    with pytest.raises(ValueError, match='not filled in'):
        show.load_config(example, live=True)
    out = tmp_path / 'out'
    assert show.main(['--config', example, '--out', str(out)]) == 2
    assert not out.exists()


@pytest.mark.parametrize('cmd', [['p'], ['p', '--bridge-seconds=20'], ['p', '--bridge-seconds=0'], ['p', '--bridge-seconds=900']])
def test_a_program_that_would_not_end_by_itself_in_time_never_starts(tmp_path, cmd):
    with pytest.raises(ValueError, match='--bridge-seconds'):
        show.load_config(config(tmp_path, cmd), live=True)
    assert show.load_config(config(tmp_path, ['p', '--bridge-seconds=36']), live=True)


# ---------------------------------------------------------------- the driver

def run_of(name, code):
    return dict(name=name, label=name.upper(), cmd=[sys.executable, '-c', code], env={'FILM_TEST': name})


def test_the_driver_goes_through_all_runs(tmp_path):
    long = show.run_seconds(SHORT) + 0.6
    talks = 'import time; print(%r, flush=True); time.sleep(1); print("now 45 fps", flush=True); time.sleep(%r)'
    runs = [run_of('good', talks % (show.READY, long - 1)),
            run_of('no-picture', 'import os; print("no goggles, " + os.environ["FILM_TEST"])'),
            run_of('short', 'print(%r, flush=True); import time; time.sleep(0.8)' % show.READY),
            dict(run_of('last', ''), cmd=show.stand_in(long))]
    screen = show.NoScreen()
    doc = show.drive(runs, screen, str(tmp_path), plan=SHORT, start_s=0.2, end_s=0.0, seed=7, times=FAST)
    assert json.loads((tmp_path / 'film-log.json').read_text('utf-8')) == json.loads(json.dumps(doc))
    assert [r['ok'] for r in doc['runs']] == [True, False, False, True]
    assert doc['runs'][1]['note'] == 'no picture: the program ended' and 't_ns' not in doc['runs'][1]
    assert doc['runs'][2]['note'] == 'the program ended before the test did'
    assert (tmp_path / 'program-no-picture.txt').read_text('utf-8').strip() == 'no goggles, no-picture'
    assert all(r['end'] == 'ended by itself' and r['rc'] == 0 for r in doc['runs'])
    for k in (0, 3):
        r, plan = doc['runs'][k], show.build_run(7 + k, SHORT)
        assert r['phase'] == ''.join(p[2] for p in plan) and r['level'] == [p[1] for p in plan]
        for (at, _level, _phase), ns in zip(plan, r['t_ns']):
            assert -1 <= (ns - r['t_ns'][0]) / 1e6 - at <= 60       # shown when planned, the log has the true time
        assert r['motion_frames'] > 5
    assert doc['runs'][0]['said'] == ['now 45 fps'] and doc['runs'][3]['said'] == []
    words = [e[1] for e in screen.log if e[0] == 'card']
    assert words[0] == 'START FILMING NOW' and words[-1].startswith('STOP FILMING')
    assert ('flip', 255, 'GOOD', '1 / 6') in screen.log
    assert not doc['stopped']


def test_a_run_that_is_not_what_its_label_says_is_marked(tmp_path):
    """A build without the switch encodes with the card, under the label of the processor."""
    long = show.run_seconds(SHORT) + 0.4
    code = 'import time; print("the processor does it (45 fps)"); print(%r, flush=True); time.sleep(%r)' % (show.READY, long)
    runs = [dict(run_of('a', code), says='(45 fps)'), dict(run_of('b', code), says_not='the processor does it'),
            dict(run_of('c', code), says='(30 fps)')]
    doc = show.drive(runs, show.NoScreen(), str(tmp_path), plan=SHORT, start_s=0.0, end_s=0.0, seed=1, times=FAST)
    assert [r['ok'] for r in doc['runs']] == [True, False, False]
    assert doc['runs'][2]['note'].startswith('NOT THE RUN OF ITS LABEL') and doc['runs'][2]['phase']


def test_escape_ends_the_program_too(tmp_path):
    screen = show.NoScreen()
    polls = iter([True] * 40)
    screen.poll = lambda: next(polls, False)
    doc = show.drive([dict(run_of('a', ''), cmd=show.stand_in(60)), run_of('b', '')], screen, str(tmp_path), plan=SHORT,
                     start_s=0.1, seed=1, times=FAST)
    assert doc['stopped'] and len(doc['runs']) == 1
    assert doc['runs'][0]['end'] == 'ended after Ctrl+Break'


@pytest.mark.skipif(sys.platform != 'win32', reason='consoles of Windows')
def test_a_program_with_a_console_of_its_own_is_ended_too(tmp_path):
    """The built program: a starter without a console and the program in a console of its own. Ctrl+Break does not get there."""
    inner = ("import ctypes, time; ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)\n"
             "try:\n    print('up', flush=True); time.sleep(40)\nexcept KeyboardInterrupt:\n    print('Stopped.', flush=True)")
    outer = ("import ctypes, subprocess, sys; ctypes.windll.kernel32.FreeConsole()\n"
             "sys.exit(subprocess.run([sys.executable, '-c', %r], stdout=sys.stdout, creationflags=0x08000000).returncode)" % inner)
    program = show.Program([sys.executable, '-c', outer], {}, str(tmp_path / 'out.txt'))
    until = time.monotonic() + 20
    while 'up' not in program.lines() and time.monotonic() < until:
        time.sleep(0.1)
    end = program.stop()
    program.close()
    assert end == 'ended after Ctrl+C in its own console' and program.lines()[-1] == 'Stopped.'


@pytest.mark.skipif(sys.platform != 'win32', reason='consoles of Windows')
def test_no_ctrl_c_into_the_console_of_the_driver():
    assert not show.own_console_ctrl_c(os.getpid())


def test_the_window_can_be_drawn():
    tk = pytest.importorskip('tkinter')
    try:
        screen = show.TkScreen(hidden=True)
    except tk.TclError as e:
        pytest.skip('no display: %s' % e)
    try:
        screen.card('START', 'soon')
        assert screen.canvas.itemcget(screen.big, 'state') == 'normal'
        screen.flip(255, 'ONE', '3 / 38')
        assert screen.canvas['bg'] == '#ffffff' and screen.canvas.itemcget(screen.big, 'state') == 'hidden'
        assert {screen.canvas.itemcget(t[1], 'text') for t in screen.tiles} == {'ONE'} and len(screen.tiles) == 6
        screen.motion(0.5, 'ONE', 1234)
        left = [screen.canvas.coords(b)[0] for b in screen.bars]
        assert left == [-320.0, 320.0, 960.0, 1600.0]
        assert screen.canvas.itemcget(screen.tiles[0][2], 'text') == '01234'
    finally:
        screen.close()


# ---------------------------------------------------------------- the reader on a drawn film

TRUE_FPS = 239.76
RUNS = [dict(name='card-60', delay=80.0, rate=60),
        dict(name='x264-60', delay=103.0, rate=60, trail=0.3),
        dict(name='x264-45', delay=115.0, rate=45, stands=True),
        dict(name='dead', delay=0.0, rate=60, dead=True),
        dict(name='x264-30', delay=99.0, rate=30)]


def truth(r, row):
    """The true delay of each flip: a change waits for the next picture of the stream."""
    at = [ns / 1e9 for ns, phase in zip(row['t_ns'], row['phase']) if phase == 'e']
    return [r['delay'] + (math.ceil(t * r['rate']) / r['rate'] - t) * 1000.0 for t in at]


def bars(np, place, x, trail=0.0):
    """Light at `place` when the bars have moved by `x` (both in distances between bars), a little out of focus."""
    out = 0.0
    for blur in (-0.06, 0.0, 0.06):
        q = np.mod(place + blur - x, 1.0)
        out = out + np.where(q < show.BAR_SHARE, 1.0, trail * np.exp(-(1.0 - q) / 0.3))
    ground = show.GREY / 255.0
    return ground + (1 - ground) * out / 3


def draw(np):
    """(frames, log): one film of all RUNS. The eyepiece is a small disc of light, the PC screen fills the right third."""
    rng = np.random.default_rng(3)
    log, start = [], 2.0
    for k, r in enumerate(RUNS):
        plan = show.build_run(40 + k, FILM)
        ns = [int((start + p[0] / 1000.0) * 1e9) for p in plan]
        log.append(dict(name=r['name'], label=r['name'], ok=True, note='', t_ns=ns, level=[p[1] for p in plan],
                        phase=''.join(p[2] for p in plan), motion_t0_ns=ns[[p[2] for p in plan].index('m')]))
        start = ns[-1] / 1e9 + 3.0
    n = int((start + 1.0) * TRUE_FPS)
    t = np.arange(n) / TRUE_FPS
    gh, gw = 54, 96
    film = np.empty((n, gh, gw), np.float32)
    film[:] = 700.0 + rng.normal(0, 60.0, (n, 1, 1))
    cols = np.arange(62, gw)
    yy, xx = np.mgrid[0:gh, 0:gw]
    disc = np.nonzero((yy - 30) ** 2 + (xx - 24) ** 2 <= 36)
    scr = np.zeros((n, len(cols)))
    eye = np.zeros((n, len(disc[0])))
    at_screen, at_eye = (cols - 62) / 34.0 * show.BARS, (disc[1] - 24) / 40.0 * show.BARS + 1.5
    for r, row in zip(RUNS, log):
        sec, level = np.array(row['t_ns']) / 1e9, np.array(row['level']) / 255.0
        m = row['phase'].index('m')

        def light(when, place, trail=0.0):
            k = np.searchsorted(sec, when, 'right') - 1
            out = np.where(k < 0, 0.0, level[np.maximum(k, 0)])[:, None] * np.ones(len(place))
            on = k == m
            out[on] = bars(np, place[None, :], (when[on] - sec[m])[:, None] * show.BAR_HZ, trail)
            return out
        here = (t >= sec[0] - 1.4) & (t < sec[-1] + 1.4)
        scr[here] = light(t[here], at_screen)
        if r.get('dead'):
            continue
        when = np.floor((t[here] - r['delay'] / 1000.0) * r['rate']) / r['rate']
        if r.get('stands'):
            when = np.where((when > sec[m] + 0.6) & (when < sec[m + 1]), sec[m] + 0.6, when)
        eye[here] = light(when, at_eye, r.get('trail', 0.0))
    film[:, :, 62:] += (scr * 40000.0)[:, None, :]
    film[:, disc[0], disc[1]] += eye * 8000.0
    film += rng.normal(0, 90.0, (64, gh, gw)).astype(np.float32)[np.arange(n) % 61]
    doc = dict(format=show.FORMAT, bars=show.BARS, bar_share=show.BAR_SHARE, bar_hz=show.BAR_HZ, runs=log)
    return film.clip(0, 65535).astype(np.uint16), doc


@pytest.fixture(scope='module')
def film():
    np = pytest.importorskip('numpy')
    return draw(np)


@pytest.fixture(scope='module')
def report(film):
    import film_read
    frames, doc = film
    doc = dict(doc, runs=doc['runs'] + [dict(name='late', label='late', ok=False, note='no picture: the program ended')])
    return film_read.read_film(frames, [30.0], doc)[0]          # a phone writes 30 for its film of 240


def test_the_reader_finds_the_true_speed_and_every_run(report):
    assert abs(report['film_fps'] - TRUE_FPS) < 0.1
    assert [r['name'] for r in report['runs']] == [r['name'] for r in RUNS] + ['late']
    assert not report['ok']


@pytest.mark.parametrize('k', [k for k, r in enumerate(RUNS) if not r.get('dead')])
def test_the_delay_of_each_run(film, report, k):
    row, true = report['runs'][k], truth(RUNS[k], film[1]['runs'][k])
    assert 'refused' not in row, row
    assert row['used'] == row['flips'] == len(true) == 16 and row['near_zero'] == 0
    # light in the middle of a camera picture and the box over 5 pictures: a few ms on one flip, little on the median
    assert abs(row['delay_ms']['p50'] - row['shutter_ms'] - statistics.median(true)) < 2.0
    assert max(abs(a - row['shutter_ms'] - b) for a, b in zip(row['delay_ms']['each'], true)) < 6.0


def test_moving_standing_and_trails(report):
    moves = {r['name']: r['moves'] for r in report['runs']}
    assert moves['card-60'] == moves['x264-60'] == moves['x264-30'] == 'yes'
    assert moves['x264-45'] == 'no' and moves['dead'] == 'no' and moves['late'] == 'no'
    trail = {r['name']: r.get('trail') for r in report['runs']}
    assert abs(trail['card-60']) < 0.02 and abs(trail['x264-30']) < 0.02
    assert trail['x264-60'] > 0.05
    assert trail['x264-45'] is None and trail['dead'] is None


def test_goggles_that_show_nothing_are_no_small_delay(report):
    dead = report['runs'][3]
    assert dead['refused'] in ('one_region', 'screen_light', 'weak_signal') and 'delay_ms' not in dead


@pytest.mark.parametrize('from_flip', [0, 15, 18])  # 15: 5 of the 16 flips without a delay, 18: 2 of them
def test_light_of_the_screen_in_the_eyepiece_is_no_delay(film, from_flip):
    """The first run of 05.12.2026: the stream ended in the test, the lens still showed the light of the PC screen."""
    np = pytest.importorskip('numpy')
    import film_read
    frames, doc = film
    run = doc['runs'][0]
    a = int(run['t_ns'][from_flip] / 1e9 * TRUE_FPS) + 40 * (from_flip > 0)
    frames = frames[:int((run['t_ns'][-1] / 1e9 + 1.5) * TRUE_FPS)].copy()
    yy, xx = np.mgrid[0:54, 0:96]
    disc = (yy - 30) ** 2 + (xx - 24) ** 2 <= 36
    frames[a:, disc] = 700 + (frames[a:, 30, 78].astype(np.float32)[:, None] - 700) * 0.2
    row = film_read.read_film(frames, [TRUE_FPS], dict(doc, runs=[run]))[0]['runs'][0]
    if from_flip == 18:                                     # a few: left out of the delay, and counted
        true = truth(RUNS[0], run)[:14]
        assert (row['used'], row['near_zero']) == (14, 2) and abs(row['delay_ms']['p50'] - statistics.median(true)) < 4.0, row
        assert row['delay_ms']['min'] > 60
        return
    assert 'delay_ms' not in row and row['moves'] in ('no', 'not clear'), row
    if from_flip:
        assert row['refused'] == 'screen_light' and row['moves'] == 'no', row


def test_a_run_the_driver_marked_is_not_a_good_one(film):
    pytest.importorskip('numpy')
    import film_read
    frames, doc = film
    end = int((doc['runs'][0]['t_ns'][-1] / 1e9 + 1.5) * TRUE_FPS)
    run = dict(doc['runs'][0], ok=False, note='NOT THE RUN OF ITS LABEL')
    rep = film_read.read_film(frames[:end], [TRUE_FPS], dict(doc, runs=[run]))[0]
    assert not rep['ok'] and 'NOT THE RUN OF ITS LABEL' in film_read.table(rep) and 'delay_ms' in rep['runs'][0]


def test_an_edited_film_and_a_wrong_film_are_refused(film):
    np = pytest.importorskip('numpy')
    import film_read
    import light_delay
    frames, doc = film
    gap = int(doc['runs'][1]['t_ns'][0] / 1e9 * TRUE_FPS) - 300
    with pytest.raises(light_delay.Refuse) as e:                # one second cut out between two runs
        film_read.read_film(np.concatenate([frames[:gap], frames[gap + 240:]]), [TRUE_FPS], doc)
    assert e.value.code == 'speed'
    with pytest.raises(light_delay.Refuse) as e:
        film_read.read_film(frames[:3000] // 50 + 500, [TRUE_FPS], dict(doc, runs=doc['runs'][3:]))
    assert e.value.code == 'no_pattern'


# ---------------------------------------------------------------- a log that cannot be read

def test_a_missing_log_is_one_clear_line(tmp_path, capsys):
    pytest.importorskip('numpy')
    import film_read
    missing = tmp_path / 'nope' / 'film-log.json'
    rc = film_read.main(['--film', 'x.mov', '--log', str(missing), '--out', str(tmp_path / 'out')])
    out = capsys.readouterr().out
    assert rc == 2
    assert str(missing) in out and 'Traceback' not in out
    assert len(out.strip().splitlines()) == 1


@pytest.mark.parametrize('text', ['not json {', ''])
def test_a_broken_log_is_one_clear_line(tmp_path, capsys, text):
    pytest.importorskip('numpy')
    import film_read
    bad = tmp_path / 'film-log.json'
    bad.write_text(text, 'utf-8')
    rc = film_read.main(['--film', 'x.mov', '--log', str(bad), '--out', str(tmp_path / 'out')])
    out = capsys.readouterr().out
    assert rc == 2
    assert str(bad) in out and 'Traceback' not in out
    assert len(out.strip().splitlines()) == 1
