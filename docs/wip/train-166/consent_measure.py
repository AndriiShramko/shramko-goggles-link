"""Lane u166-yt60 S5a: what the YouTube consent lightbox looks like while it is shown and after "Reject all".

Fresh profile, the product's own `Browser.launch` (window off-screen, not activated, muted, as `yt60_probe.py`),
film A. Every second: the host `ytd-consent-bump-v2-lightbox` (rect, client rects, display) and its descendants with a
non-zero rect, plus the old DETECT consent test and the product's current DETECT answer. After the dialog has been
shown for 2 samples the harness clicks "Reject all", then measures for `--after` seconds more.
Writes OUT/<name>/measure.json and one line per sample to OUT/<name>/run.log. Never starts the launcher or the program.
"""
import argparse
import json
import os
import subprocess
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
import yt60_probe as yp                            # noqa: E402  (puts eyepiece-pc on sys.path)
from web360 import browser as wb                  # noqa: E402
from web360 import sites                          # noqa: E402

MEASURE_JS = r"""(()=>{const R=e=>{const r=e.getBoundingClientRect();return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
const sz=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0};
const d=e=>{if(!e)return null;const cs=getComputedStyle(e);return {tag:e.tagName.toLowerCase(),id:e.id,rect:R(e),rects:e.getClientRects().length,
 display:cs.display,position:cs.position,visibility:cs.visibility,hidden:e.hidden,ariaHidden:e.getAttribute('aria-hidden'),
 attrs:[...e.attributes].map(a=>a.name).join(' ')}};
const H=[...document.querySelectorAll('ytd-consent-bump-v2-lightbox')];
const vis=q=>[...document.querySelectorAll(q)].some(e=>!e.hidden&&e.getClientRects().length>0);
return {host:location.hostname,n:H.length,old:/^consent\./.test(location.hostname)||vis('ytd-consent-bump-v2-lightbox'),
 hosts:H.map(h=>{const all=[...h.querySelectorAll('*')],sized=all.filter(sz),sr=h.shadowRoot?[...h.shadowRoot.querySelectorAll('*')]:[];
  return Object.assign(d(h),{children:h.children.length,desc:all.length,sized:sized.length,first:sized.slice(0,3).map(d),
   dialog:d(h.querySelector('tp-yt-paper-dialog')),shadow:!!h.shadowRoot,srSized:sr.filter(sz).length})})}})()"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', default='consent-m1')
    ap.add_argument('--film', default='A')
    ap.add_argument('--after', type=float, default=25.0)
    ap.add_argument('--wall', type=float, default=90.0)
    a = ap.parse_args(argv)
    run = os.path.join(yp.OUT, a.name)
    os.makedirs(run, exist_ok=True)
    yp.LOG = os.path.join(run, 'run.log')
    profile = os.path.join(run, 'profile')
    yp.prepare_profile('fresh', profile)
    real = wb.subprocess.Popen

    def popen(args, *x, **k):
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 4          # SW_SHOWNOACTIVATE
        k['startupinfo'] = si
        return real(args, *x, **k)
    wb.subprocess.Popen = popen
    try:
        b = wb.Browser.launch(profile, url='about:blank', extra_args=yp.OFFSCREEN + ['--mute-audio'])
    finally:
        wb.subprocess.Popen = real
    samples, clicked, shown = [], None, 0
    try:
        c = b.connect_page()
        c.send('Page.navigate', {'url': yp.FILMS.get(a.film, a.film)}, timeout=10.0)
        t0 = time.monotonic()
        while True:
            w = round(time.monotonic() - t0, 1)
            r = c.evaluate(MEASURE_JS, timeout=5.0) or {}
            det = c.evaluate(sites.DETECT, timeout=5.0) or {}
            r.update(w=w, detect={k: v for k, v in det.items() if k != 'fs'}, phase='after' if clicked else 'before')
            samples.append(r)
            hs = r.get('hosts') or []
            yp.say('w=%5.1f %s old=%s detect=%s n=%s %s' % (w, r['phase'], r.get('old'), r['detect'], r.get('n'), json.dumps(
                [{k: h.get(k) for k in ('rect', 'rects', 'display', 'hidden', 'desc', 'sized', 'srSized')} for h in hs])))
            on = r.get('host', '').startswith('consent.') or any(h.get('sized') or h.get('srSized') for h in hs)
            if not clicked:
                shown = shown + 1 if on else 0
                if shown >= 2:
                    got = yp.answer_consent(c, 'reject')
                    yp.say('  reject ->', got)
                    if got:
                        clicked = w
            elif w - clicked >= a.after:
                break
            if w >= a.wall:
                break
            time.sleep(1.0)
        c.close()
    finally:
        b.close()
    with open(os.path.join(run, 'measure.json'), 'w', encoding='utf-8') as f:
        json.dump({'clicked_at': clicked, 'samples': samples}, f, indent=1)
    yp.say('DONE clicked_at', clicked, 'samples', len(samples))
    return 0


if __name__ == '__main__':
    sys.exit(main())
