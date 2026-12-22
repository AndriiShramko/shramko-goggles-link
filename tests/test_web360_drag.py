"""Mouse mode, no goggles. The integration test serves a local canvas to a private headless Chromium."""
import functools
import http.server
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import shramko_goggles_link as launcher
from gui.goggles import web360_options
from web360 import browser, drag, session


def test_flags(monkeypatch):
    url = 'https://example.org/film'
    opts = web360_options(url, None, [-1.2, 1])
    assert opts == ['--web360=' + url, '--web360-drag=-1.2,1']
    assert launcher.check_argv(opts) is None
    assert launcher.stream_options(opts) == opts
    assert web360_options('deovr', None, [1, 1]) == ['--web360=deovr']
    assert web360_options('youtube', 90) == ['--web360=youtube', '--web360-fov=90']
    assert web360_options(url, None) == ['--web360=' + url]
    for invalid in ([True, 1], [0, 0], [1, float('nan')], ['--cli', 1], {}, [1]):
        with pytest.raises(ValueError):
            web360_options(url, None, invalid)
    with pytest.raises(SystemExit):
        launcher.stream_options(opts[1:])
    monkeypatch.setattr(browser, 'find_browser', lambda: 'chrome.exe')
    parsed = launcher.sender_args(opts, opts)
    assert parsed.web360 == url and parsed.web360_drag == (-1.2, 1.0) and parsed.headtrack
    for invalid in ['--web360=deovr', '--web360=about:blank', '--web360=file:///test']:
        with pytest.raises(SystemExit):
            launcher.sender_args([invalid, opts[1]], [invalid, opts[1]])
    assert drag.parse_gains('-1.2,1') == (-1.2, 1.0)
    for invalid in ('1', 'NaN,1', '3,-6', '0,1', '1,1,1'):
        with pytest.raises(ValueError):
            drag.parse_gains(invalid)


def test_closed_tab_does_not_reconnect(monkeypatch):
    s = session.Web360Session('https://example.org/', {}, drag=(1, 1))
    s.cdp = SimpleNamespace(dead=True)
    monkeypatch.setattr(s, '_reconnect', lambda: pytest.fail('would attach to a different tab'))
    s._loop()


class FakeCDP:
    def __init__(self):
        self.events = []
        self.backlog = (0, 0)

    def inflight(self):
        return self.backlog

    def send_nowait(self, name, args):
        if name == 'Input.dispatchMouseEvent':
            self.events.append((args['type'], args['x'], args['y'], args['buttons']))

    def send(self, name, args, timeout):
        return {'result': {}}


def test_wrap_fractions_edges_stall_and_release():
    c = FakeCDP()
    box = [600, 300, 1200, 600, 1, 1, 1]
    d = drag.Drag(c)
    d.read = lambda: box
    d.step(box, (179, 0, 0), 0)
    assert not c.events
    d.step(box, (-179, 3, 0), .01)
    assert c.events == [('mouseMoved', 600, 300, 0), ('mousePressed', 600, 300, 1), ('mouseMoved', 580, 330, 1)]
    for i in range(1, 101):
        d.step(box, (-179 + i * .01, 3, 0), .01 + i / 100)
    assert d.down == (570, 330)
    d.step(box, (-147, 3, 0), 1.02)
    assert [e[0] for e in c.events[-4:]] == ['mouseReleased', 'mouseMoved', 'mousePressed', 'mouseMoved']
    d.step(box, (-140, 3, 0), 2)
    assert d.down is None and c.events[-1][-1] == 0
    d.step(box, (-141, 2, 0), 2.01)
    assert d.down == (610, 290)
    c.backlog = 3, .02
    d.step(box, (-145, 2, 0), 2.02)
    assert d.down == (610, 290)
    c.backlog = 3, .4
    d.step(box, (-142, 1, 0), 2.42)
    assert d.down is None
    c.backlog = 0, 0
    d.step(None, None, 2.02)
    assert c.events[-1] == ('mouseReleased', 610, 290, 0)
    d.step(box, (0, 0, 0), 2.03)
    d.step(box, (0.05, 0, 0), 2.04)
    d.step(box, (float('nan'), 0, 0), 2.05)
    assert d.down is None


PAGE = """<!DOCTYPE html><style>body{margin:0}canvas{width:100vw;height:100vh;display:block}</style>
<canvas></canvas><script>
window.trail=[];
for(const k of ['mousedown','mouseup','mousemove','click','dblclick'])
 addEventListener(k,e=>trail.push([k,e.clientX,e.clientY,e.buttons,e.isTrusted]));
</script>"""


def until(fn, timeout=6):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return
        time.sleep(.03)
    assert fn()


@pytest.mark.skipif(not browser.find_browser(), reason='Chrome or Edge needed')
def test_local_player(tmp_path):
    (tmp_path / 'index.html').write_text(PAGE, encoding='utf-8')
    screen = Path(__file__).resolve().parents[1] / 'gui/ui/screens/video360.html'
    shim = """<!doctype html><script>
    window.calls=[];
    window.ggl={t:k=>k, state:'ready', on(){}, act:(btn,fn)=>fn(),
      ready:Promise.resolve({goggles:{watch_web360(...args){calls.push(args);return {ok:true,note:'ok'}}}})};
    </script>"""
    (tmp_path / 'ui.html').write_text(shim + screen.read_text(encoding='utf-8'), encoding='utf-8')
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stats = {'pose': (0, 0, 0)}
    s = session.Web360Session('http://127.0.0.1:%d/' % server.server_port, stats, drag=(1, 1),
                              headless=True, profile_dir=str(tmp_path/'profile'), window_size=(960, 700))
    try:
        assert s.start()
        until(lambda: s.cdp and s.cdp.evaluate('!!window.trail'), 20)
        c = s.cdp

        def key(code):
            for kind in ('rawKeyDown', 'keyUp'):
                c.send('Input.dispatchKeyEvent', {'type': kind, 'code': code, 'modifiers': 1,
                                                 'windowsVirtualKeyCode': ord(code[-1])})

        def count(kind):
            return c.evaluate("trail.filter(t=>t[0]==='%s').length" % kind)

        c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 400, 'y': 250})
        c.evaluate("dispatchEvent(new KeyboardEvent('keydown',{code:'KeyM',altKey:true}))")
        time.sleep(.2)
        assert count('mousedown') == 0 and c.evaluate("typeof window.__gglDrag") == 'undefined'
        key('KeyM')
        until(lambda: 'web360: mouse drag on' in s.lines)
        time.sleep(.1)
        stats['pose'] = (10, 5, 0)
        until(lambda: count('mousedown') == 1)
        until(lambda: c.evaluate("trail.some(t=>t[0]==='mousemove'&&t[3]===1)"))
        down, move = c.evaluate('trail.slice(-2)')
        assert move[1] < down[1] and move[2] > down[2] and move[4]
        key('KeyR')
        time.sleep(.1)
        assert count('mouseup') == 0
        key('Digit0')
        until(lambda: count('mouseup') == 1)
        key('KeyX')
        time.sleep(.15)
        stats['pose'] = (18, 5, 0)
        until(lambda: count('mousedown') == 2)
        until(lambda: c.evaluate("trail.at(-1)[0]==='mousemove'"))
        down, move = c.evaluate('trail.slice(-2)')
        assert move[1] > down[1]
        key('KeyM')
        until(lambda: count('mouseup') == 2)
        stats['pose'] = (20, 0, 0)
        time.sleep(.25)
        assert count('mousedown') == 2 and count('click') == count('dblclick') == 0
        c.send('Runtime.evaluate', {'expression': 'document.documentElement.requestFullscreen()',
                                    'userGesture': True, 'awaitPromise': True})
        until(lambda: c.evaluate('!!document.fullscreenElement'))
        time.sleep(.25)
        key('KeyM')
        until(lambda: s.lines.count('web360: mouse drag on') == 2)
        time.sleep(.15)
        stats['pose'] = (25, 0, 0)
        until(lambda: count('mousedown') == 3)
        stats['paused'] = True
        until(lambda: count('mouseup') == 3)
        stats['pose'] = (30, 0, 0)
        time.sleep(.2)
        assert count('mousedown') == 3
        stats['paused'] = False
        time.sleep(.2)
        assert count('mousedown') == 3
        stats['pose'] = (35, 0, 0)
        until(lambda: count('mousedown') == 4)
        stats['pose_pt'] = time.perf_counter() - 1
        until(lambda: count('mouseup') == 4)
        c.evaluate("document.exitFullscreen()")
        until(lambda: s.lines.count('web360: mouse drag paused') == 2)
        stats.update(pose=(20, 0, 0), pose_pt=time.perf_counter())
        time.sleep(.2)
        assert count('mousedown') == 4
        c.send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 400, 'y': 250})
        key('KeyM')
        until(lambda: s.lines.count('web360: mouse drag on') == 3)
        c.evaluate("location.hash='next-video'")
        until(lambda: s.lines.count('web360: mouse drag paused') == 3)
        key('KeyM')
        until(lambda: s.lines.count('web360: mouse drag on') == 4)
        c.evaluate("document.querySelector('canvas').remove()")
        time.sleep(.2)
        stats.update(pose=(35, 0, 0), pose_pt=time.perf_counter())
        time.sleep(.2)
        assert count('mousedown') == 4
        # Exercise the actual UI script without the API ever touching USB.
        c.send('Page.navigate', {'url': 'http://127.0.0.1:%d/ui.html' % server.server_port})
        until(lambda: c.evaluate("!!document.getElementById('v-urlgo') && !!window.calls"))
        assert c.evaluate("['x','y'].map(a=>document.getElementById('v-gain-'+a).value)") == ['0.33', '0.33']
        c.evaluate("""document.getElementById('v-url').value='https://example.org/';
            document.getElementById('v-drag').click();
            document.getElementById('v-gain-x').value=1.5;
            document.getElementById('v-invert-y').click();
            document.getElementById('v-urlgo').click()""")
        until(lambda: c.evaluate("calls.length===1"))
        assert c.evaluate("calls[0]") == ['https://example.org/', None, [1.5, -0.33]]
        for i, (button, name) in enumerate([('v-deovr', 'deovr'), ('v-yt', 'youtube')], 1):
            c.evaluate("document.getElementById('%s').click()" % button)
            until(lambda: c.evaluate("calls.length") == i+1)
            assert c.evaluate("calls.at(-1)") == [name, None]
        c.evaluate("document.getElementById('v-url').value='YouTube';document.getElementById('v-urlgo').click()")
        until(lambda: c.evaluate("calls.length") == 4)
        assert c.evaluate("calls.at(-1)") == ['YouTube', None]
    finally:
        s.stop()
        server.shutdown()
        server.server_close()
    assert not s.alive
