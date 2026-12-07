"""Lane u166-yt60: YouTube 360 in the program's browser stops at 0:59. One run = one variant, one film, <= ~165 s.

Never starts the launcher or the program window: it imports web360 modules only. The browser is ours: a profile dir
under OUT (fresh, or a COPY), the program's own switches (browser.Browser.launch's list, replicated), plus an
off-screen window started without activation and `--mute-audio` (noted in the lane file); closed by its own handle.
Writes OUT/<name>/run.json and appends one line to OUT/summary.tsv. Network: host + path + status only (no query,
no cookies, long path parts replaced by '*').

Modes
  program   web360.session.Web360Session itself (Page/Runtime enable, binding, page script, Media.enable, DETECT
            every 0.5 s, the YouTube adapter, quality 'highres', the pose pump), except: no full screen (it would open
            on the user's monitor) and no Page.bringToFront (it would take the user's keyboard focus).
  bare      our own driver: only Runtime.evaluate for the 2 s samples; each --with-* adds one step of the session.
  Every mode: --attach-at S starts the browser on the film itself and attaches CDP only after S seconds.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
sys.path.insert(0, os.path.join(_REPO, 'eyepiece-pc'))

from web360 import browser as wb                  # noqa: E402
from web360 import cdp_ws, sites                  # noqa: E402
from web360 import session as ws                  # noqa: E402

OUT = 'U:/Temp/goggles-video/train-166/yt60'
FILMS = {'A': 'https://www.youtube.com/watch?v=Npcv4vnD1LU', 'B': 'https://www.youtube.com/watch?v=cqKpftypHoQ'}
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
PROGRAM_PROFILE = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'ShramkoGogglesLink', 'web360-profile')
OFFSCREEN = ['--window-position=-2600,-2600', '--window-size=1280,720']
SKIP_COPY = ('Singleton*', 'lockfile', 'Cache', 'Code Cache', 'GPUCache', 'DawnCache', 'DawnGraphiteCache',
             'DawnWebGPUCache', 'GrShaderCache', 'GraphiteDawnCache', 'ShaderCache', 'CacheStorage', 'Crashpad',
             'DevToolsActivePort', 'component_crx_cache', 'optimization_guide_model_store', 'Safe Browsing')

SAMPLE_JS = r"""(()=>{if(!window.__yt60Q){window.__yt60Q=[];try{new PerformanceObserver(l=>{for(const e of l.getEntries())
 window.__yt60Q.push([e.name,e.responseStatus|0])}).observe({type:'resource',buffered:true})}catch(_){}}
const Q=window.__yt60Q.splice(0),net={};for(const [n,s] of Q){let u;try{u=new URL(n)}catch(_){continue}
 let h=u.host,p=u.pathname;if(/\.googlevideo\.com$/.test(h)){h='*.googlevideo.com';p='/'+p.split('/')[1]}
 p=p.split('/').map(x=>x.length>24?'*':x).join('/').slice(0,48);const k=h+p+' '+s;net[k]=(net[k]|0)+1}
const mp=document.getElementById('movie_player'),v=(mp&&mp.querySelector('video'))||document.querySelector('video');
let be=null;try{if(v&&v.buffered.length)be=v.buffered.end(v.buffered.length-1)}catch(_){}
const er=[...document.querySelectorAll('#movie_player .ytp-error')].find(e=>e.getClientRects().length);
const vis=q=>[...document.querySelectorAll(q)].some(e=>!e.hidden&&e.getClientRects().length>0);
return {t:v?+v.currentTime.toFixed(2):null,be:be==null?null:+be.toFixed(2),p:v?v.paused:null,rs:v?v.readyState:null,
 d:v&&isFinite(v.duration)?Math.round(v.duration):null,err:er?er.innerText.replace(/\s+/g,' ').slice(0,120):'',
 wd:navigator.webdriver,ad:!!(mp&&mp.classList.contains('ad-showing')),
 st:mp&&mp.getPlayerState?mp.getPlayerState():null,vis:document.visibilityState,host:location.hostname,
 path:location.pathname,consent:/^consent\./.test(location.hostname)||vis('ytd-consent-bump-v2-lightbox'),
 sx:screenX,sy:screenY,net}})()"""

CONSENT_FN = r"""(want=>{const R=want==='accept'?/accept|zaakcept|akceptuj|приня|akzept/i:/reject|odrzu|отклон|ablehn|refus|rechaz/i;
const all=(root,acc=[])=>{for(const e of root.querySelectorAll('*')){if(e.matches('button,[role=button],input[type=submit]'))acc.push(e);
 if(e.shadowRoot)all(e.shadowRoot,acc)}return acc};
const txt=e=>(e.innerText||e.value||'').trim(),lab=e=>(e.getAttribute('aria-label')||'').trim();
const ok=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0};
const B=all(document).filter(ok);
const b=B.find(e=>txt(e).length<40&&R.test(txt(e)))||B.find(e=>lab(e).length<160&&R.test(lab(e)));
if(!b)return null;b.scrollIntoView({block:'center'});const r=b.getBoundingClientRect();
return {x:r.x+r.width/2,y:r.y+r.height/2,t:(b.getAttribute('aria-label')||b.innerText||b.value||'').trim().slice(0,40)}})"""

WEBDRIVER_JS = ("Object.defineProperty(Navigator.prototype,'webdriver',{get(){return false},"
                "configurable:true,enumerable:true})")
LOG = None


def say(*a):
    line = time.strftime('%H:%M:%S ') + ' '.join(str(x) for x in a)
    print(line, flush=True)
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')


def prepare_profile(src, dst):
    if os.path.exists(dst):
        shutil.rmtree(dst, ignore_errors=True)
    if src == 'fresh':
        os.makedirs(dst)
        return 'fresh'
    path = PROGRAM_PROFILE if src == 'program' else src
    if src == 'program' and wb.process_ids_with_profile(PROGRAM_PROFILE):
        raise SystemExit('the program profile is in use by a running browser: not copied')
    shutil.copytree(path, dst, ignore=shutil.ignore_patterns(*SKIP_COPY), ignore_dangling_symlinks=True)
    return 'copy of ' + ('the program profile' if src == 'program' else os.path.basename(os.path.dirname(path)))


EXTRA = []
PRODUCT = [False]


def launch(profile, exe, headless, url='about:blank'):
    """browser.Browser.launch, replicated: the same switches; the window off-screen, not activated, muted."""
    exe = exe or wb.find_browser()
    profile = os.path.abspath(profile)
    port_file = os.path.join(profile, 'DevToolsActivePort')
    if os.path.exists(port_file):
        os.remove(port_file)
    wb.mark_clean_exit(profile)
    args = [exe, '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile,
            wb.HIDE_RESTORE_SWITCH, wb.HIGH_GPU_SWITCH, wb.HIGH_GPU_SWITCH_FLAGS, '--no-first-run',
            '--no-default-browser-check', '--autoplay-policy=no-user-gesture-required',
            '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
            '--disable-background-timer-throttling', '--mute-audio']
    if headless:
        args.append('--headless=new')
    else:
        args += OFFSCREEN
    args += EXTRA
    args.append(url)
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 4          # SW_SHOWNOACTIVATE: never take the user's focus
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            startupinfo=si, creationflags=wb._NOWINDOW if headless else 0)
    b = wb.Browser(proc, profile, None, exe, False)
    try:
        b.port = b._wait_port(port_file, 20.0)
    except BaseException:
        b.close()
        raise
    return b


class ProbeSession(ws.Web360Session):
    """The program's session; only the browser start (off-screen, no focus) and full screen differ."""
    exe_headless = False

    def _launch(self):
        if PRODUCT[0]:      # the product's own Browser.launch; only the window show state differs (no activation)
            real = wb.subprocess.Popen

            def popen(args, *a, **k):
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 4
                k['startupinfo'] = si
                return real(args, *a, **k)
            wb.subprocess.Popen = popen
            try:
                self.browser = wb.Browser.launch(
                    self.profile_dir, url='about:blank', headless=self.headless, exe=self.exe,
                    extra_args=([] if self.headless else OFFSCREEN) + ['--mute-audio'] + EXTRA, stop=self._stop)
            finally:
                wb.subprocess.Popen = real
        else:
            self.browser = launch(self.profile_dir, self.exe, self.headless)
        self._connect()
        self.cdp.send('Page.navigate', {'url': self.url}, timeout=10.0)

    def _fullscreen(self):
        return False


def answer_consent(c, want):
    r = c.evaluate('(%s)(%s)' % (CONSENT_FN, json.dumps(want)), timeout=5.0)
    if r:
        sites.click(c, r['x'], r['y'])
    return r


def summarise(samples, secs):
    film = [s for s in samples if s.get('t') is not None and not s.get('ad')]
    tmax = max((s['t'] for s in film), default=None)
    err = next((s for s in samples if s.get('err')), None)
    stall = None
    for i, s in enumerate(film):
        later = [x for x in film if x['w'] >= s['w'] + 8.0]
        if later and all(abs(x['t'] - s['t']) < 0.05 for x in film if s['w'] <= x['w'] <= later[0]['w']) \
                and not s.get('p') and s['t'] > 1.0:
            stall = s
            break
    if err:
        return 'stopped at %.1f s (error "%s" at wall %.0f s)' % (err.get('t') or tmax or 0, err['err'][:60], err['w'])
    if stall:
        return 'stopped at %.1f s (no progress from wall %.0f s)' % (stall['t'], stall['w'])
    if tmax is None:
        return 'no film time'
    return 'played to %.1f s' % tmax


def main(argv=None):
    global LOG
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--mode', choices=('program', 'bare'), default='program')
    ap.add_argument('--film', default='A')
    ap.add_argument('--edge', action='store_true')
    ap.add_argument('--headless', action='store_true')
    ap.add_argument('--profile-from', default='fresh', help="'fresh', 'program' or the profile dir of an earlier run")
    ap.add_argument('--consent', choices=('reject', 'accept'), default='reject')
    ap.add_argument('--attach-at', type=float, default=0.0)
    ap.add_argument('--secs', type=float, default=150.0)
    ap.add_argument('--wall', type=float, default=165.0)
    ap.add_argument('--product-launch', action='store_true', help="program mode: web360.browser.Browser.launch's own switches")
    ap.add_argument('--extra', action='append', default=[], help='one more browser switch (repeatable)')
    for w in ('no-webdriver', 'webdriver-js', 'page-enable', 'runtime-enable', 'binding', 'page-js', 'media', 'quality', 'poses'):
        ap.add_argument('--with-' + w, action='store_true')
    a = ap.parse_args(argv)
    EXTRA[:] = a.extra
    PRODUCT[0] = a.product_launch
    run = os.path.join(OUT, a.name)
    os.makedirs(run, exist_ok=True)
    LOG = os.path.join(run, 'run.log')
    url = FILMS.get(a.film, a.film)
    exe = EDGE if a.edge else wb.find_browser()
    profile = os.path.join(run, 'profile')
    prof_note = prepare_profile(a.profile_from, profile)
    say('variant', a.name, vars(a), 'browser', os.path.basename(exe), 'profile', prof_note)
    samples, b, s, c, consent_done, extra = [], None, None, None, [], {}
    t0 = time.monotonic()
    try:
        if a.attach_at:
            b = launch(profile, exe, a.headless, url=url)
            t0 = time.monotonic()
            while time.monotonic() - t0 < a.attach_at:
                time.sleep(0.5)
            c = b.connect_page()
        elif a.mode == 'program':
            s = ProbeSession(url, pose=lambda: (0.0, 0.0, 0.0), say=lambda ln: say('  session:', ln),
                             headless=a.headless, profile_dir=profile, exe=exe)
            s.start()
            while s.cdp is None and time.monotonic() - t0 < 30:
                time.sleep(0.1)
            t0 = time.monotonic()
            c = s.cdp
            extra['browser_args'] = [x for x in s.browser.proc.args if x.startswith('--') and 'user-data' not in x]
        else:
            b = launch(profile, exe, a.headless)
            c = b.connect_page()
            if a.with_no_webdriver:
                c.send('Emulation.setAutomationOverride', {'enabled': False}, timeout=5.0)
            if a.with_webdriver_js:
                c.send('Page.addScriptToEvaluateOnNewDocument', {'source': WEBDRIVER_JS}, timeout=5.0)
            if a.with_page_enable:
                c.send('Page.enable', timeout=5.0)
            if a.with_runtime_enable:
                c.send('Runtime.enable', timeout=5.0)
            if a.with_binding:
                c.send('Runtime.addBinding', {'name': '__gglKey'}, timeout=5.0)
            if a.with_page_js:
                js = ws.PAGE_JS % ((ws.IDLE_S * 1000,) + ws.key_js_args())
                c.send('Page.addScriptToEvaluateOnNewDocument', {'source': js}, timeout=5.0)
            if a.with_media:
                c.send('Media.enable', timeout=5.0)
            c.send('Page.navigate', {'url': url}, timeout=10.0)
            t0 = time.monotonic()
        ad = None
        next_pose = 0.0
        while True:
            w = time.monotonic() - t0
            try:
                r = c.evaluate(SAMPLE_JS, timeout=4.0) or {}
            except cdp_ws.CDPError as e:
                r = {'cdp_error': str(e)[:120]}
            r['w'] = round(w, 1)
            samples.append(r)
            say('  w=%5.1f t=%s be=%s p=%s rs=%s st=%s ad=%s err=%r wd=%s vis=%s net=%s' % (
                w, r.get('t'), r.get('be'), r.get('p'), r.get('rs'), r.get('st'), r.get('ad'), r.get('err', ''),
                r.get('wd'), r.get('vis'), ','.join('%s x%d' % kv for kv in (r.get('net') or {}).items())[:400]))
            if r.get('consent') and len(consent_done) < 3 and not a.attach_at:
                got = answer_consent(c, a.consent)
                consent_done.append(got and got.get('t'))
                say('  consent ->', a.consent, got)
            if a.mode == 'bare' and (a.with_quality or a.with_poses) and r.get('t') is not None and not r.get('ad'):
                if ad is None:
                    ad = sites.YouTube(c)
                    try:
                        ad.install()
                        if a.with_quality:
                            extra['quality'] = ad.quality_top()
                    except cdp_ws.CDPError as e:
                        extra['adapter_error'] = str(e)[:120]
            t = r.get('t') or 0.0
            if t >= a.secs and not r.get('ad') or w >= a.wall:
                break
            if r.get('err') and any(x.get('err') for x in samples[-6:-5]):
                break       # the error overlay has stood for 10 s: the answer is clear
            end = time.monotonic() + 2.0
            while time.monotonic() < end:
                if a.mode == 'bare' and a.with_poses and ad is not None and time.monotonic() >= next_pose:
                    ad.set(0.0, 0.0, 0.0)
                    next_pose = time.monotonic() + 1 / 60
                time.sleep(0.005 if a.with_poses else 0.1)
        try:
            import base64
            png = base64.b64decode(c.send('Page.captureScreenshot', {'format': 'png'}, timeout=10.0)['data'])
            with open(os.path.join(run, 'end.png'), 'wb') as f:
                f.write(png)
        except Exception as e:  # noqa: BLE001
            say('  screenshot failed', str(e)[:80])
    finally:
        if s is not None:
            s.stop()
            extra['session_lines'] = [ln for ln in s.lines if 'video' in ln or 'player' in ln or 'consent' in ln][:20]
        if b is not None:
            if c is not None:
                try:
                    c.close()
                except Exception:  # noqa: BLE001
                    pass
            b.close()
    result = summarise(samples, a.secs)
    nets = {}
    for r in samples:
        for k, n in (r.get('net') or {}).items():
            nets[k] = nets.get(k, 0) + n
    gv = {k: n for k, n in nets.items() if 'googlevideo' in k or 'youtubei' in k or 'ServiceLogin' in k
          or k.rsplit(' ', 1)[-1] not in ('0', '200', '204')}
    with open(os.path.join(run, 'run.json'), 'w', encoding='utf-8') as f:
        json.dump({'args': vars(a), 'browser': os.path.basename(exe), 'profile': prof_note, 'result': result,
                   'consent': consent_done, 'extra': extra, 'net': nets, 'samples': samples}, f, indent=1)
    wd = sorted({str(x.get('wd')) for x in samples if 'wd' in x})
    with open(os.path.join(OUT, 'summary.tsv'), 'a', encoding='utf-8') as f:
        f.write('%s\t%s\t%s\t%s\twebdriver=%s\t%s\n' % (time.strftime('%m-%d %H:%M'), a.name, result, prof_note,
                                                       ','.join(wd), json.dumps(gv)[:300]))
    say('RESULT', a.name, result, 'net:', json.dumps(gv)[:500])
    return 0


if __name__ == '__main__':
    sys.exit(main())
