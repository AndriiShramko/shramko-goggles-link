"""Opt-in 360 mouse input. CDP events stay in one browser tab, never the OS mouse.

A real Alt+M in the player arms the isolated-world guard. Only the PC side sends
Input events. Relative steps let the player keep its own projection and zoom.
"""
import json
import math
import time

from . import cdp_ws, sites

WORLD = 'Shramko360Drag'
GAP = 0.35


def parse_gains(value):
    xy = tuple(float(n) for n in value.split(','))
    if len(xy) != 2 or not all(0.1 <= abs(v) <= 5 for v in xy):
        raise ValueError('expected two signed gains, magnitude 0.1 to 5')
    return xy


# The site cannot arm this by invoking a binding or by synthesizing a keyboard event.
# Keep the original element, not just a rectangle: replacing the player disarms it.
GUARD = r"""(()=>{
if (window !== top || window.__gglDrag || !/^https?:$/.test(location.protocol)) return;
let [gx, gy] = GAINS, target=null, hover=null, epoch=0, note=null, timer=0, until=0, page='';
const zh=navigator.language.startsWith('zh');
const tip=(cn,en)=>{
  clearTimeout(timer);
  if(note) note.remove();
  note=document.createElement('div');
  note.textContent=zh?cn:en;
  note.style.cssText='position:fixed;left:50%;top:9%;transform:translateX(-50%);padding:10px 20px;'+
    'background:#101927eb;color:white;border-radius:12px;font:16px sans-serif;z-index:2147483647;'+
    'pointer-events:none;white-space:nowrap';
  (document.fullscreenElement||document.body||document.documentElement).append(note);
  timer=setTimeout(()=>note.remove(),2000);
};
const stop=()=>{target=null; epoch++};
const reset=()=>{if(target) stop()};
const blocked='a,button,input,textarea,select,summary,[contenteditable=true],[role=button],[role=slider],'+
              '[role=link],[role=dialog],[role=menu],[role=menuitem],iframe';
function rect(el){
  if(!el || !el.isConnected || document.hidden || !document.hasFocus() || document.pointerLockElement) return;
  if(el.tagName==='VIDEO' && (el.ended || el.error)) return;
  const f=document.fullscreenElement;
  if(f && !f.contains(el)) return;
  const r=el.getBoundingClientRect(), w=r.width, h=r.height;
  const x=Math.round(r.x+w/2), y=Math.round(r.y+h/2);
  if(w<240 || h<130 || x-w*.3<0 || y-h*.3<0 || x+w*.3>=innerWidth || y+h*.3>=innerHeight) return;
  const style=getComputedStyle(el);
  if(style.visibility!=='visible'||Number(style.opacity)===0) return;
  const hit=document.elementFromPoint(x,y);
  if(!hit || hit.closest(blocked)) return;
  // Permit transparent interaction layers above the canvas within the same player.
  const shared=p=>p && p!==document.body && p!==document.documentElement && p.contains(hit);
  if(hit!==el && !shared(el.parentElement) && !shared(el.parentElement?.parentElement) && !shared(f)) return;
  return [x,y,Math.round(w),Math.round(h)];
}
function choose(){
  const f=document.fullscreenElement;
  if(hover && !f && document.elementFromPoint(...hover)?.closest(blocked)) return;
  return [...document.querySelectorAll('canvas,video')].filter(el=>{
    const r=rect(el);
    return r && (f || (hover && Math.abs(hover[0]-r[0])<r[2]/2 && Math.abs(hover[1]-r[1])<r[3]/2));
  }).sort((a,b)=>b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight)[0];
}
addEventListener('mousemove',e=>{if(e.isTrusted && !e.buttons) hover=[e.clientX,e.clientY]},true);
addEventListener('blur',reset);
addEventListener('pagehide',reset);
document.addEventListener('visibilitychange',reset);
document.addEventListener('fullscreenchange',reset);
addEventListener('resize',reset);
addEventListener('keydown',e=>{
  if(!e.isTrusted || e.repeat) return;
  if(e.code==='Escape'){reset(); return}
  if(!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey ||
     e.composedPath()[0]?.matches?.('input,select,textarea,[contenteditable=true]')) return;
  if(e.code!=='KeyM' && (!target || !['KeyX','KeyY','BracketLeft','BracketRight','Digit0','Numpad0'].includes(e.code))) return;
  e.preventDefault();e.stopImmediatePropagation();
  if(e.code==='KeyM'){
    if(target){stop();tip('头部追踪已暂停 · Alt+M 恢复','Drag paused · Alt+M to resume');return}
    target=choose();
    if(!target){tip('请将鼠标移到视频画面中间，再按 Alt+M','Point at the video, then press Alt+M');return}
    page=location.href;
  }
  if(e.code==='KeyX') gx=-gx;
  if(e.code==='KeyY') gy=-gy;
  if(e.code==='BracketLeft'||e.code==='BracketRight'){
    const scale=e.code==='BracketLeft'?1/1.2:1.2;
    const adjust=v=>Math.sign(v)*Math.min(5,Math.max(.1,Math.abs(v)*scale));
    gx=adjust(gx); gy=adjust(gy);
  }
  epoch++;
  const gains=' · X '+gx.toFixed(2)+'  Y '+gy.toFixed(2)+' · Alt+M';
  if(e.code==='Digit0'||e.code==='Numpad0') tip('已重设起点'+gains,'Reference reset'+gains);
  else tip('头部追踪已开启'+gains,'Drag on'+gains);
},true);
// Chromium can generate a click after a drag. Do not let it toggle play or full screen.
for(const type of ['click','dblclick']) addEventListener(type,e=>{
  if(e.isTrusted && (target || performance.now()<until) && e.detail){
    e.preventDefault();e.stopImmediatePropagation();
  }
},true);
window.__gglDrag=(action)=>{
  if(action==='release'){until=performance.now()+150;return null}
  if(!target) return null;
  if(page!==location.href){stop();return null}
  const box=rect(target);
  if(!box){stop();return null}
  return [...box,gx,gy,epoch];
};
})()"""


def script(gains):
    return GUARD.replace('GAINS', json.dumps(gains, allow_nan=False))


def install(cdp, gains):
    cdp.send('Page.addScriptToEvaluateOnNewDocument',
             {'source': script(gains), 'worldName': WORLD}, timeout=3.0)


class Drag:
    """Single writer for press/move/release. Drop discontinuities, keep fractional motion."""

    def __init__(self, cdp):
        self.cdp = cdp
        self.context = None
        self.down = None
        self.box = self.last = None
        self.at = 0.0
        self.frac = 0.0, 0.0

    def evaluate(self, js):
        reply = self.cdp.send('Runtime.evaluate', {'contextId': self.context, 'expression': js,
                                                   'returnByValue': True}, timeout=0.5)
        if 'exceptionDetails' in reply:
            raise cdp_ws.CDPError('drag guard unavailable')
        return reply['result'].get('value')

    def attach(self, gains):
        frame = self.cdp.send('Page.getFrameTree', timeout=1.0)['frameTree']['frame']['id']
        self.context = self.cdp.send('Page.createIsolatedWorld', {'frameId': frame, 'worldName': WORLD},
                                     timeout=1.0)['executionContextId']
        self.evaluate(script(gains))

    def read(self):
        return self.evaluate('window.__gglDrag ? window.__gglDrag() : null')

    def mouse(self, event, xy):
        up = event == 'mouseReleased'
        hovering = event == 'mouseMoved' and self.down is None
        # A full-screen transition may defer Chromium's input acknowledgement
        # for several frames. Preserve the order without blocking on each move.
        self.cdp.send_nowait('Input.dispatchMouseEvent',
                             {'type': event, 'x': xy[0], 'y': xy[1], 'button': 'none' if hovering else 'left',
                              'buttons': 0 if up or hovering else 1, 'clickCount': 0 if event == 'mouseMoved' else 1})

    def release(self):
        if self.down is not None:
            try:
                self.evaluate("window.__gglDrag('release')")
            except cdp_ws.CDPError:
                pass
            self.mouse('mouseReleased', self.down)
            self.down = None

    def reset(self):
        self.box = self.last = None
        self.frac = 0.0, 0.0
        self.release()

    def step(self, box, pose, now):
        if not box or not pose or not all(map(math.isfinite, pose[:3])):
            self.reset()
            return
        # Keep only the newest pose until the previous input batch drains.
        # A release must always get through, including during a tab stall.
        pending, age = self.cdp.inflight()
        if pending >= 3:
            if age > GAP or self.box != box:
                self.reset()
            return
        x, y, w, h, gx, gy, epoch = box
        yaw, pitch, _ = sites.PoseMap.head(*pose[:3])
        prev = self.last
        if self.box != box or now - self.at > GAP:
            self.reset()
            prev = None
        self.at, self.box, self.last = now, box, (yaw, pitch)
        if prev is None:
            return
        dyaw, dpitch = sites.wrap180(yaw - prev[0]), pitch - prev[1]
        if max(abs(dyaw), abs(dpitch)) > 35:
            self.reset()
            return
        # Rightward look drags the image left. Equal angular gain on both axes.
        px = w / 120.0
        dx = self.frac[0] - dyaw * px * gx
        dy = self.frac[1] + dpitch * px * gy
        if self.down is None and max(abs(dx), abs(dy)) < 3:
            self.frac = dx, dy
            return
        self.frac = dx - round(dx), dy - round(dy)
        dx, dy = round(dx), round(dy)
        if not (dx or dy):
            return
        # Re-grab before reaching the edges or the transport controls.
        if self.down and (abs(self.down[0]+dx-x) > w*.28 or abs(self.down[1]+dy-y) > h*.25):
            self.release()
        if self.down is None:
            # Establish movementX/Y at the centre before pressing. Re-check controls
            # in case the hover just revealed an overlay above the player.
            self.mouse('mouseMoved', (x, y))
            if self.read() != box:
                self.reset()
                return
            self.down = x, y
            self.mouse('mousePressed', self.down)
        dx = max(-int(w*.28), min(int(w*.28), dx))
        dy = max(-int(h*.25), min(int(h*.25), dy))
        self.down = self.down[0]+dx, self.down[1]+dy
        self.mouse('mouseMoved', self.down)


def run(session, read_pose):
    """One bounded loop, no queue of input on a slow tab. Never attach to the user's regular browser."""
    session.say('web360: mouse drag ready. Point at the video and use Alt+M to start or pause.')
    driver = Drag(session.cdp)
    active = False
    try:
        while not session._stop.is_set():
            start = time.perf_counter()
            # Another open tab must never take over the original player's mouse input.
            if session.cdp.dead:
                return
            session._drain()
            try:
                if session._nav is not None:
                    kind, _ = session._nav
                    session._nav = None
                    if kind == 'new':
                        driver.reset()
                        driver.context = None
                if driver.context is None:
                    driver.attach(session.drag)
                box = driver.read()
                if bool(box) != active:
                    active = bool(box)
                    session.say('web360: mouse drag ' + ('on' if active else 'paused'))
                pose = read_pose(session.pose_source) if active and session._stream_sending() else None
                _, pt = session._pose_meta()
                now = time.perf_counter()
                if pt is not None and now - pt > GAP:
                    pose = None
                if session._nav is None and not session._stop.is_set():
                    driver.step(box, pose, now)
                else:
                    driver.reset()
            except cdp_ws.CDPError:
                # A reload can destroy the JS context between checking and sending.
                driver.context = None
                try:
                    driver.reset()
                except cdp_ws.CDPError:
                    pass
                session._stop.wait(0.1)
            session._stop.wait(max(0, (0.01 if active else 0.06) - (time.perf_counter()-start)))
    finally:
        try:
            driver.reset()
        except cdp_ws.CDPError:
            pass
