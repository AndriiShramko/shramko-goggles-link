"""Stage 3 of web360: the session (session.py): pose pump, advertisement wait, view keys, full screen, status.

Always run: pure helpers, the missing-browser line, and two runs on the LOCAL test page (tests/web360_fixture) in a
headless browser that the session itself starts and that is closed in `finally`:
  YouTube-like page with a 3 s advertisement: one waiting line, no pose and no input reach the page during it,
  tracking after it; full screen, bar and pointer hidden; pose -> drawn frame p95 within 2 frames + 2 ms (the
  session's own number and an independent one from the page's draw log); at most 100 poses a second; Z/X/G view
  keys; R recentre; a mid-video advertisement stops the pump (positive control: the page's counters do count).
  Navigation to a DeoVR-like page re-detects; the DeoVR view set by the wheel is the measured view; G clamps to the
  site's minimum; reload re-detects; closing the window ends the session.

Opt-in GGL_WEB360_LIVE=1: VISIBLE browser on the monitor, deovr.com then youtube.com, each run under 90 s; a
screenshot of the whole monitor per site under U:/Temp/goggles-video/web360-tests/ (look at it), and a scan of the
sites' scripts for the session's keys. The harness (not the product) answers YouTube's consent with "Reject all"
and presses play on DeoVR as a user would.
"""
import collections
import ctypes
import functools
import http.server
import json
import os
import re
import shutil
import struct
import tempfile
import threading
import time
import urllib.request
import zlib

import pytest

from web360 import browser as wb
from web360 import cdp_ws, proof, session, sites

_FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web360_fixture')
_TEST_ROOT = 'U:/Temp/goggles-video/web360-tests'
_EXE = wb.find_browser()
needs_browser = pytest.mark.skipif(_EXE is None, reason='no Chrome or Edge found')


def _root():
    root = _TEST_ROOT if os.path.isdir('U:/Temp') else tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    return root


def _wait(cond, sec, step=0.05):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


class FakeHead:
    """The sender's stats: a thread writes a new pose dict into stats['pose'] at `hz` (500: faster than the cap)."""

    def __init__(self, hz=500.0):
        self.stats = {}
        self.hz = hz
        self.fixed = None          # (yaw, pitch, roll) -> constant pose (a new dict each write)
        self.frozen = False        # True -> stats['pose'] is not replaced (no new pose)
        self._stop = threading.Event()
        self.writes = []
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        t0 = time.monotonic()
        while not self._stop.is_set():
            if not self.frozen:
                t = time.monotonic() - t0
                y, p, r = self.fixed or (20.0 * __import__('math').sin(t * 2.1) + 0.37 * t,
                                         8.0 * __import__('math').sin(t * 1.3), 0.0)
                a = time.perf_counter()
                self.stats['pose'] = {'t_dev_us': int(t * 1e6), 'yaw': y, 'pitch': p, 'roll': r, 'active': 1}
                self.writes.append(time.perf_counter() - a)
                if len(self.writes) > 10000:
                    del self.writes[:5000]
            time.sleep(1.0 / self.hz)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(2)


# ---- pure helpers ----

def test_helpers():
    assert session.start_url('deovr') == 'https://deovr.com/'
    assert session.start_url('YouTube') == 'https://www.youtube.com/'
    assert session.start_url('deovr.com/00ypyv') == 'https://deovr.com/00ypyv'
    assert session.start_url('http://127.0.0.1:5/x') == 'http://127.0.0.1:5/x'
    with pytest.raises(ValueError):
        session.start_url('rm -rf')
    assert session.read_pose({}) is None
    d = {'yaw': 1, 'pitch': 2, 'roll': 3, 't_dev_us': 5}
    assert session.read_pose({'pose': d})[:3] == (1.0, 2.0, 3.0) and session.read_pose({'pose': d})[3] is d
    assert session.read_pose(lambda: (4, 5))[:3] == (4.0, 5.0, 0.0)
    assert session.monitor_notice(1000 / 60.0) is None and session.monitor_notice(1000 / 144.0) is None
    assert '30 frames' in session.monitor_notice(1000 / 30.0)
    assert session.quality_label(7680, 3840) == '8K' and session.quality_label(3840, 1920) == '4K'
    assert session.quality_label(1920, 960) == '960p'
    assert session.p95(list(range(1, 101))) == 95 and session.p95([]) is None
    assert session.monitor_args({'left': -1920, 'top': 0, 'width': 1920, 'height': 1080}) == [
        '--window-position=-1920,0', '--window-size=1920,1080']
    assert session.GOGGLES_HFOV_DEG == 44.0 and session.DEFAULT_VIEW_DEG == 70.0
    assert abs(sites.vfov_from_hfov(proof.hfov_from_vfov(30.0, 1280, 720), 1280, 720) - 30.0) < 1e-9


def test_missing_browser_says_one_line_and_stop_is_safe(monkeypatch):
    lines = []
    monkeypatch.setattr(wb, 'find_browser', lambda: None)
    s = session.Web360Session('deovr', {}, say=lines.append)
    s.stop()                                   # before start
    assert s.start() is False and not s.alive
    assert len(lines) == 1 and 'Chrome' in lines[0]
    s.stop()
    s.stop()


# ---- local page ----

class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def stand():
    if _EXE is None:
        pytest.skip('no Chrome or Edge found')
    tmp = tempfile.mkdtemp(prefix='s3-', dir=_root())
    site = os.path.join(tmp, 'site')
    shutil.copytree(_FIX, site)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Quiet, directory=site))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield tmp, 'http://127.0.0.1:%d/index.html' % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


def _key(c, code):
    for t in ('keyDown', 'keyUp'):
        c.send('Input.dispatchKeyEvent', {'type': t, 'code': code, 'key': code[-1].lower(),
                                          'windowsVirtualKeyCode': ord(code[-1])})


JS_SCREEN = ("(()=>{const e=document.elementFromPoint(innerWidth/2,innerHeight/2);const cv=[...document."
             "querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0].getBoundingClientRect();"
             "const bar=document.getElementById('bar');return {fs:document.fullscreenElement?(document.fullscreenElement"
             ".id||document.fullscreenElement.tagName):null,cursor:e?getComputedStyle(e).cursor:'',bar:!!bar&&"
             "bar.classList.contains('show'),cw:cv.width,ch:cv.height,sw:screen.width,sh:screen.height}})()")


def _independent_p95(c, sent, frame_ms):
    """From the page's own draw log: when each sent yaw was first drawn, plus one frame to reach the screen."""
    drawn = c.evaluate('window.__fixtureDrawn') or []
    first = {}
    for t, yaw in drawn:
        first.setdefault(round(yaw % 360.0, 3), t)
    d = []
    for t, sy, _ in sent:
        k = round(round(sy, 4) % 360.0, 3)
        if k in first and first[k] >= t - 1.0:
            d.append(first[k] + frame_ms - t)
    return session.p95(d), len(d)


def _fullscreen_asked(c, st, lines, element):
    """The session pressed the player's own full-screen button. Headless Chrome refuses full screen even then
    ('not granted'): the session says so in its line; a real window must fill the screen (live check)."""
    f = c.evaluate('window.__fixtureFs') or {}
    print('full screen requests', f)
    assert f.get('n', 0) >= 1, f
    if st['fs']:
        assert st['fs'] == element and (round(st['cw']), round(st['ch'])) == (st['sw'], st['sh']), st
    else:
        assert 'granted' in (f.get('err') or '') or 'Permissions' in (f.get('err') or ''), f
        assert any('full screen did not open' in x for x in lines), lines


@needs_browser
def test_youtube_page_ad_wait_fullscreen_latency_keys_recentre(stand):
    tmp, url = stand
    lines = []
    with FakeHead() as head:
        s = session.Web360Session(url + '?mode=yt&consent=2&ad=4', head.stats, say=lines.append, headless=True,
                                  profile_dir=os.path.join(tmp, 'p-yt'), window_size=(960, 720))
        c = None
        try:
            t0 = time.monotonic()
            assert s.start()
            # the cookie question first (nothing touched), then the advertisement
            assert _wait(lambda: session.CONSENT_LINE in lines, 15), lines
            assert s.state == 'search'
            assert _wait(lambda: session.AD_LINE in lines, 15), lines
            assert lines.count(session.CONSENT_LINE) == 1 and lines.index(session.CONSENT_LINE) < lines.index(
                session.AD_LINE), lines
            assert s.state == 'search'
            assert _wait(lambda: s.state == 'track', 20), lines
            t_track = time.monotonic() - t0
            c = cdp_ws.connect_page(s.browser.port)
            # advertisement: one line, nothing reached the page, tracking only after it
            assert lines.count(session.AD_LINE) == 1
            assert c.evaluate('[window.__fixtureAdPoses||0,window.__fixtureAdInput||0]') == [0, 0]
            assert lines.index(session.AD_LINE) < next(i for i, x in enumerate(lines) if 'head tracking on' in x)
            print('\nad line, tracking after %.1f s (ad 3 s)' % t_track)
            # full screen; bar and pointer hidden after 3 s without input
            time.sleep(3.6)
            st = c.evaluate(JS_SCREEN)
            print('screen', st)
            assert st['cursor'] == 'none' and not st['bar'], st
            _fullscreen_asked(c, st, lines, 'movie_player')
            print('session full-screen check', s.fs, s.fs_check)
            if s.fs:            # the user leaves full screen: one line, not reopened; V reopens it
                c.evaluate('document.exitFullscreen(),1')
                assert _wait(lambda: session.FS_LEFT_LINE in lines, 3), lines
                time.sleep(1.5)
                assert not c.evaluate('!!document.fullscreenElement') and lines.count(session.FS_LEFT_LINE) == 1
                assert s.status_line().endswith('| V full screen')
                _key(c, 'KeyV')
                assert _wait(lambda: 'web360: full screen on' in lines, 8), lines
                assert c.evaluate('!!document.fullscreenElement')
            # pose -> drawn frame, rate cap
            assert c.evaluate("document.getElementById('movie_player').getSphericalProperties().fov") == 70
            s.draw_ms.clear()
            c.evaluate('window.__fixtureDrawn.length=0,1')
            n0 = len(s.sent)
            time.sleep(4.0)
            sent = list(s.sent)[n0:]
            own = session.p95(list(s.draw_ms))
            ind, n_ind = _independent_p95(c, sent, s.frame_ms)
            limit = 2 * s.frame_ms + 2.0
            span = (sent[-1][0] - sent[0][0]) / 1000.0
            rate = (len(sent) - 1) / span
            print('frame %.2f ms; draw p95 own %.1f ms (%d), independent %.1f ms (%d of %d sent); limit %.1f; '
                  'rate %.1f Hz; writer max %.3f ms' % (s.frame_ms, own, len(s.draw_ms), ind, n_ind, len(sent),
                                                         limit, rate, max(head.writes) * 1000))
            assert 10.0 < s.frame_ms < 40.0
            assert own <= limit and ind <= limit and n_ind >= 100
            assert 80.0 <= rate <= 100.5
            gaps = [b[0] - a[0] for a, b in zip(sent, sent[1:])]
            assert min(gaps) >= 9.0, min(gaps)
            st_lines = [x for x in lines if x.startswith('web360: youtube') and 'pose' in x]
            assert st_lines and 'draw p95' in st_lines[-1], lines
            # view keys
            fov = "document.getElementById('movie_player').getSphericalProperties().fov"
            for code, want in (('KeyZ', 65), ('KeyX', 70), ('KeyG', 44), ('KeyX', 49)):
                _key(c, code)
                assert _wait(lambda: c.evaluate(fov) == want, 3), (code, c.evaluate(fov))
            assert 'web360: view 44 degrees (1:1)' in lines
            # recentre: head still at yaw 40 -> view turns to -(40 - yaw0); R -> straight ahead
            head.fixed = (40.0, 0.0, 0.0)
            yaw = "document.getElementById('movie_player').getSphericalProperties().yaw"
            want = (-(40.0 - s.pose_map.yaw0)) % 360.0
            assert _wait(lambda: abs(c.evaluate(yaw) - want) < 0.01, 3), (c.evaluate(yaw), want)
            _key(c, 'KeyR')
            assert _wait(lambda: abs((c.evaluate(yaw) + 180) % 360 - 180) < 0.01, 3), c.evaluate(yaw)
            assert 'web360: centre reset' in lines
            # mid-video advertisement: the pump stops; then a positive control that the counters count
            c.evaluate("document.getElementById('movie_player').classList.add('ad-showing'),1")
            assert _wait(lambda: s.state == 'search', 3)
            time.sleep(1.0)
            assert lines.count(session.AD_LINE) == 2
            before = c.evaluate('[window.__fixtureAdPoses||0,window.__fixtureAdInput||0]')
            assert before == [0, 0], before        # the page side drops poses at once, the pump stops at the poll
            c.evaluate("document.getElementById('movie_player').setSphericalProperties({yaw:1}),1")
            sites.click(c, 100, 100)
            after = c.evaluate('[window.__fixtureAdPoses||0,window.__fixtureAdInput||0]')
            assert after[0] > before[0] and after[1] > before[1], (before, after)
            print('mid-roll ad: %s reached the page; positive control (test call + click) %s' % (before, after))
        finally:
            if c:
                c.close()
            s.stop()
            assert not s.alive and not s.browser.pids()


@needs_browser
def test_navigation_deovr_view_reload_and_window_close(stand):
    tmp, url = stand
    lines = []
    with FakeHead() as head:
        s = session.Web360Session(url + '?mode=yt', head.stats, say=lines.append, headless=True,
                                  profile_dir=os.path.join(tmp, 'p-nav'), window_size=(1280, 720))
        c = None
        try:
            assert s.start()
            assert _wait(lambda: s.state == 'track' and s.site == 'youtube', 20), lines
            c = cdp_ws.connect_page(s.browser.port)
            # reference for the DeoVR view below: the same image measure on the YouTube-like page, whose `fov` IS
            # the horizontal view (the measure over a wide band reads a 10 deg step larger at 70 deg; compare like
            # with like)
            head.frozen = True
            time.sleep(0.2)
            rect_yt = proof.canvas_rect(c)
            m_yt = proof.measure_step(c, sites.Adapter(c).set, proof.Grabber(c, rect_yt), 70.0, 'yaw', 10.0, 0.2)
            head.frozen = False
            # the user picks another page: re-detection
            # DeoVR engages only while its video plays: one "press play" line before (playback after 2 s)
            n_on = sum('head tracking on' in x for x in lines)
            c.send('Page.navigate', {'url': url + '?mode=deovr&play=2'})
            assert _wait(lambda: session.PLAY_LINE in lines, 15), lines
            assert s.state == 'search' and c.evaluate('window.__fixtureQuality||null') is None
            assert _wait(lambda: s.state == 'track' and s.site == 'deovr', 30), lines
            assert lines.count(session.PLAY_LINE) == 1
            assert lines.index(session.PLAY_LINE) < [i for i, x in enumerate(lines) if 'head tracking on' in x][n_on]
            assert isinstance(s.adapter, sites.DeoVRDirect)
            assert c.evaluate('window.__fixtureQuality') == '3840p'
            time.sleep(3.6)
            st = c.evaluate(JS_SCREEN)
            print('\ndeovr screen', st)
            assert st['cursor'] == 'none' and not st['bar'], st
            _fullscreen_asked(c, st, lines, 'HTML')
            # the view set by the wheel is the view drawn (measured by image shift, 10 deg yaw step)
            head.frozen = True
            time.sleep(0.2)
            rect = proof.canvas_rect(c)
            hf = s.adapter.hfov(rect)
            m = proof.measure_step(c, sites.Adapter(c).set, proof.Grabber(c, rect), hf, 'yaw', 10.0, 0.2)
            print('deovr view %.2f deg (asked 70, canvas %dx%d): 10 deg step reads %.4f, YouTube-like fov 70 reads '
                  '%.4f' % (hf, rect['w'], rect['h'], m['meas_deg'], m_yt['meas_deg']))
            assert rect == rect_yt and abs(hf - 70.0) < 0.1
            assert abs(m['meas_deg'] - m_yt['meas_deg']) <= 0.1, (m, m_yt)
            head.frozen = False
            # 1:1 below the site's minimum: clamp and one line
            _key(c, 'KeyG')
            assert _wait(lambda: any('cannot show less than 44' in x for x in lines), 5), lines
            assert abs(s.view_shown - proof.hfov_from_vfov(30.0, rect['w'], rect['h'])) < 0.06
            print([x for x in lines if 'cannot show' in x][0])
            # reload re-detects
            n = sum('head tracking on' in x for x in lines)
            c.send('Page.reload')
            assert _wait(lambda: sum('head tracking on' in x for x in lines) > n and s.state == 'track', 30), lines
            # the user closes the window
            c.close()
            c = None
            bc = cdp_ws.connect_browser(s.browser.port)
            try:
                bc.send('Browser.close', timeout=5)
            except Exception:
                pass
            bc.close()
            assert _wait(lambda: not s.alive, 15), lines
            assert any('window closed' in x for x in lines), lines
        finally:
            if c:
                c.close()
            s.stop()
            assert not s.alive and not s.browser.pids()


# ---- live sites (opt-in, visible window) ----

LIVE_YT = 'https://www.youtube.com/watch?v=tR8ZtyhSDYw'
LIVE_DEOVR = 'https://deovr.com/00ypyv'
needs_live = pytest.mark.skipif(os.environ.get('GGL_WEB360_LIVE') != '1' or _EXE is None,
                                reason='live-site check is opt-in: GGL_WEB360_LIVE=1')


def _grab_screen(path, step=2):
    """The whole desktop (every monitor) as a PNG, every `step`-th pixel (test only, Windows GDI)."""
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    vp = ctypes.c_void_p
    for f in (u.GetDC, g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject):
        f.restype = vp
    x, y, w, h = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    hdc = u.GetDC(None)
    mdc = g.CreateCompatibleDC(vp(hdc))
    bmp = g.CreateCompatibleBitmap(vp(hdc), w, h)
    g.SelectObject(vp(mdc), vp(bmp))
    g.BitBlt(vp(mdc), 0, 0, w, h, vp(hdc), x, y, 0x00CC0020 | 0x40000000)
    hdr = struct.pack('<IiiHHIIiiII', 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bi = ctypes.create_string_buffer(hdr + b'\0' * 16)
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(vp(mdc), vp(bmp), 0, h, buf, bi, 0)
    g.DeleteObject(vp(bmp))
    g.DeleteDC(vp(mdc))
    u.ReleaseDC(None, vp(hdc))
    raw, rows, s4 = buf.raw, bytearray(), 4 * step
    for r in range(0, h, step):
        row = raw[r * w * 4:(r + 1) * w * 4]
        b = row[0::s4]
        rgb = bytearray(len(b) * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::s4], row[1::s4], b
        rows += b'\0' + rgb
    w2, h2 = len(range(0, w, step)), len(range(0, h, step))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w2, h2, 8, 2, 0, 0, 0))
                 + chunk(b'IDAT', zlib.compress(bytes(rows), 6)) + chunk(b'IEND', b''))
    return w, h


KEY_PATTERNS = {
    'code': r'["\']Key[ZXGR]["\']',
    'key': r'\bkey\s*===?\s*["\'][zxgrZXGR]["\']',
    'keyCode': r'\b(?:keyCode|which)\s*===?\s*(?:90|88|71|82)\b',
}


def _scan_keys(c):
    """Count references to our keys in the page's own scripts (fetched again by URL)."""
    urls = c.evaluate("[...new Set(performance.getEntriesByType('resource').map(e=>e.name)"
                      ".filter(n=>/\\.js(\\?|$)/.test(n)))]") or []
    hits = collections.Counter()
    seen = 0
    for u in urls[:40]:
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}),
                                        timeout=10) as r:
                src = r.read().decode('utf-8', 'replace')
        except Exception:
            continue
        seen += 1
        for k, p in KEY_PATTERNS.items():
            n = len(re.findall(p, src))
            if n:
                hits[k + ' ' + u.rsplit('/', 1)[-1][:40]] += n
    return {'scripts': seen, 'hits': dict(hits)}


def _live_run(name, url, tmp, stamp):
    lines = []
    res = {'lines': lines}
    t0 = time.monotonic()
    with FakeHead() as head:
        head.fixed = (0.0, 0.0, 0.0)
        s = session.Web360Session(url, head.stats, say=lines.append, headless=False,
                                  profile_dir=os.path.join(tmp, name))
        c = None
        try:
            assert s.start()
            assert _wait(lambda: s.browser is not None and s.browser.port, 20)
            c = cdp_ws.connect_page(s.browser.port)
            end = t0 + 55
            while time.monotonic() < end and s.state != 'track':
                if name == 'youtube':                 # harness only: consent "Reject all"
                    c.evaluate("(()=>{const b=[...document.querySelectorAll('button')].find(x=>/^Reject all$/i"
                               ".test((x.innerText||'').trim()));if(b)b.click();return 1})()")
                time.sleep(1.0)
            res['tracking_after_s'] = round(time.monotonic() - t0, 1) if s.state == 'track' else None
            res['ad_line'] = session.AD_LINE in lines
            if s.state == 'track' and name == 'deovr':
                head.frozen = True
                rect = proof.canvas_rect(c)
                hf = s.adapter.hfov(rect)
                res['view_hfov'] = hf
                res['view_step10'] = proof.measure_step(c, sites.Adapter(c).set, proof.Grabber(c, rect), hf,
                                                        'yaw', 10.0, 0.3)
                head.frozen = False
                sites.click(c, rect['x'] + rect['w'] / 2, rect['y'] + rect['h'] / 2)   # play, as the user
            res['keys'] = _scan_keys(c)
            time.sleep(max(0.0, min(6.0, 80 - (time.monotonic() - t0))))
            res['page'] = c.evaluate("(()=>{const e=document.elementFromPoint(innerWidth/2,innerHeight/2);"
                                     "return {fs:!!document.fullscreenElement,cursor:e?getComputedStyle(e).cursor:'',"
                                     "w:innerWidth,h:innerHeight,ad:!!document.querySelector('.ad-showing')}})()")
            res['status'] = s.status_line()
            path = os.path.join(_root(), 'session-%s-%s.png' % (name, stamp))
            res['screen'] = _grab_screen(path)
            res['png'] = path
        finally:
            if c:
                c.close()
            s.stop()
            res['visible_s'] = round(time.monotonic() - t0, 1)
            res['left_pids'] = len(s.browser.pids()) if s.browser else 0
    return res


@needs_live
def test_live_fullscreen_snapshots():
    tmp = tempfile.mkdtemp(prefix='live3-', dir=_root())
    stamp = time.strftime('%Y%m%d-%H%M%S')
    out = {'when': time.strftime('%Y-%m-%d %H:%M:%S')}
    try:
        for name, url in (('deovr', LIVE_DEOVR), ('youtube', LIVE_YT)):
            out[name] = _live_run(name, url, tmp, stamp)
    finally:
        with open(os.path.join(_root(), 'live-session-%s.json' % stamp), 'w', encoding='utf-8') as fh:
            json.dump(out, fh, indent=1, default=str)
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(out, default=str)[:3000])
    for name in ('deovr', 'youtube'):
        assert out[name]['visible_s'] < 90 and out[name]['left_pids'] == 0
        assert out[name]['tracking_after_s'] is not None, out[name]['lines']
