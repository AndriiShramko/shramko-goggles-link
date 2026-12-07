"""Lane u166-yt60 S5b: DeoVR and the simulator page through the product's own `Browser.launch` (the new switches).

The program's session (`yt60_probe.ProbeSession`, `--product-launch` path) on one page, fresh profile, <= `--wall` s.
DeoVR engages only after the player's full screen (session `_engage`), which in a window would open on the user's
monitor: run it `--headless` (the session's real full screen, inside the headless browser). The simulator page engages
without full screen: run it off-screen (window, no activation, muted). `--play-click`: while the session says PLAY_LINE,
click the player's canvas centre (at most 3 times), as a user presses Play. `--old-switches`: drop the two switches of
0ef22ce from the launch (comparison only). Writes OUT/<name>/run.log, end.png and one line to OUT/summary.tsv.
"""
import argparse
import base64
import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
import yt60_probe as yp                            # noqa: E402  (puts eyepiece-pc on sys.path)
from web360 import browser as wb                  # noqa: E402
from web360 import proof                          # noqa: E402
from web360 import session as ws                  # noqa: E402

NEW = ('--disable-blink-features=AutomationControlled', '--test-type')


class Session(yp.ProbeSession):
    def _fullscreen(self):
        return ws.Web360Session._fullscreen(self) if self.headless else False


def drawn(png_path, rect):
    """Spread of the canvas area in the screenshot: (min, max) luma of a 16x16 grid; None without PIL."""
    try:
        from PIL import Image
    except ImportError:
        return None
    im = Image.open(png_path).convert('L')
    x0, y0 = int(rect['x']), int(rect['y'])
    w, h = max(1, int(rect['w'])), max(1, int(rect['h']))
    vals = [im.getpixel((min(im.width - 1, x0 + w * (i + 0.5) / 16), min(im.height - 1, y0 + h * (j + 0.5) / 16)))
            for i in range(16) for j in range(16)]
    return [min(vals), max(vals)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--url', required=True)
    ap.add_argument('--headless', action='store_true')
    ap.add_argument('--play-click', action='store_true')
    ap.add_argument('--old-switches', action='store_true')
    ap.add_argument('--wall', type=float, default=90.0)
    ap.add_argument('--until', default='', help='stop 10 s after a session line containing this text')
    a = ap.parse_args(argv)
    run = os.path.join(yp.OUT, a.name)
    os.makedirs(run, exist_ok=True)
    yp.LOG = os.path.join(run, 'run.log')
    yp.PRODUCT[0] = True
    real_launch = wb.Browser.launch.__func__
    if a.old_switches:
        def launch(cls, *x, **k):
            real = wb.subprocess.Popen

            def popen(args, *y, **z):
                return real([v for v in args if v not in NEW], *y, **z)
            wb.subprocess.Popen = popen
            try:
                return real_launch(cls, *x, **k)
            finally:
                wb.subprocess.Popen = real
        wb.Browser.launch = classmethod(launch)
    profile = os.path.join(run, 'profile')
    yp.prepare_profile('fresh', profile)
    yp.say('s5b', vars(a))
    s = Session(a.url, pose=lambda: (0.0, 0.0, 0.0), say=lambda ln: yp.say('  session:', ln),
                headless=a.headless, profile_dir=profile, exe=wb.find_browser())
    out = {'args': vars(a), 'clicks': 0}
    try:
        s.start()
        t0 = time.monotonic()
        while s.cdp is None and time.monotonic() - t0 < 30:
            time.sleep(0.1)
        out['browser_args'] = [x for x in s.browser.proc.args if x.startswith('--') and 'user-data' not in x]
        hit = None
        while time.monotonic() - t0 < a.wall:
            time.sleep(1.0)
            lines = list(s.lines)
            if hit is None and a.until and any(a.until in ln for ln in lines):
                hit = time.monotonic()
            if hit is not None and time.monotonic() - hit >= 10.0:
                break
            if a.play_click and out['clicks'] < 3 and s.state != 'track' and lines and lines[-1] == ws.PLAY_LINE \
                    and time.monotonic() - t0 > 6.0:
                rect = proof.canvas_rect(s.cdp)
                if rect:
                    yp.sites.click(s.cdp, rect['x'] + rect['w'] / 2, rect['y'] + rect['h'] / 2)
                    out['clicks'] += 1
                    yp.say('  harness: clicked the player (Play)', out['clicks'])
                    time.sleep(2.0)
        out['state'] = s.state
        out['wd'] = s.cdp.evaluate('navigator.webdriver', timeout=3.0)
        rect = proof.canvas_rect(s.cdp)
        png = base64.b64decode(s.cdp.send('Page.captureScreenshot', {'format': 'png'}, timeout=10.0)['data'])
        with open(os.path.join(run, 'end.png'), 'wb') as f:
            f.write(png)
        out['canvas'] = rect and {k: round(rect[k]) for k in ('x', 'y', 'w', 'h')}
        out['luma'] = drawn(os.path.join(run, 'end.png'), rect) if rect else None
    finally:
        s.stop()
    out['lines'] = [ln for ln in s.lines if 'direct hook' in ln or 'ShramkoGSFPV' in ln or 'head tracking' in ln]
    with open(os.path.join(run, 'run.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1)
    res = '%s state=%s webdriver=%s canvas=%s luma=%s clicks=%d | %s' % (
        'old switches' if a.old_switches else 'new switches', out.get('state'), out.get('wd'), out.get('canvas'),
        out.get('luma'), out['clicks'], ' || '.join(x[:160] for x in out['lines'][:3]))
    with open(os.path.join(yp.OUT, 'summary.tsv'), 'a', encoding='utf-8') as f:
        f.write('%s\t%s\t%s\n' % (time.strftime('%m-%d %H:%M'), a.name, res))
    yp.say('RESULT', a.name, res)
    return 0


if __name__ == '__main__':
    sys.exit(main())
