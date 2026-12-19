// u167-recv-tab (181-recv: + receive.state): a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_gui_u167_recv_tab.py).
// window.RECV (set by the test) = the recv links of the real community.build_with_us. EVERY api call is recorded in
// `calls` (name only); community.open also records its url. window.BREAK = 'goggles' makes the harness call a device API
// when the tab opens (negative control: the test must then fail). The harness writes JSON into <pre id="recv-out">.
(function(){
  const calls = [], opened = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const raw = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.6.7'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    // 181-recv: the tab polls receive.state() while it shows (read-only status; the u167 checks allow only this call)
    receive: {state: () => ok({phase: 'idle', message: 'shell.rx_msg_idle', detail: '', preview_url: '', recording: false,
                               record_file: '', folder: '', can_start: true, net: 'unknown',
                               stats: {width: null, height: null, fps: null, mbps: null, pictures: null, dropped: null, seconds: null}})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}, analog: {}, recv: window.RECV || {}}),
                open: url => { opened.push(url); return ok({url: url}); }},
  };
  const api = {};
  for (const ns of Object.keys(raw)) {
    api[ns] = {};
    for (const fn of Object.keys(raw[ns])) api[ns][fn] = (...a) => { calls.push(ns + '.' + fn); return raw[ns][fn](...a); };
  }
  window.pywebview = {api: api};
  let fetches = 0;
  const realFetch = window.fetch.bind(window);
  window.fetch = (...a) => { fetches++; return realFetch(...a); };
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const key = (k, shift) => (document.activeElement || document.body).dispatchEvent(
    new KeyboardEvent('keydown', {key: k, shiftKey: !!shift, bubbles: true}));
  const shown = el => !!el && el.offsetParent !== null;
  const sel = () => ['tab-pc', 'tab-recv'].map(i => $(i).getAttribute('aria-selected') === 'true');
  async function run(){
    const out = {};
    ggl.go('home'); await wait(100);
    const pcBefore = $('tp-pc').innerHTML, runBefore = $('bar-run').outerHTML;
    document.body.dataset.state = 'picture';           // a running stream: its state stays through the tab switch
    const stateBefore = document.body.dataset.state, runBeforeStream = $('bar-run').outerHTML;
    const topBefore = Math.round($('scr-home').getBoundingClientRect().top);
    out.tablist = $('tabbar').getAttribute('role');
    out.tabRoles = ['tab-pc', 'tab-recv'].map(i => $(i).getAttribute('role') + ':' + $(i).getAttribute('aria-controls'));
    out.panelRoles = ['tp-pc', 'tp-recv'].map(i => $(i).getAttribute('role') + ':' + $(i).getAttribute('aria-labelledby'));
    out.defaultSel = sel(); out.defaultShown = [shown($('tp-pc')), shown($('tp-recv'))];
    out.tabbarShown = shown($('tabbar'));
    // 1. click: no device API, no fetch
    const c0 = calls.length, f0 = fetches;
    $('tab-recv').click(); await wait(200);
    if (window.BREAK === 'goggles') api.goggles.devices();      // negative control only
    out.afterClickSel = sel(); out.afterClickShown = [shown($('tp-pc')), shown($('tp-recv'))];
    out.callsOnOpen = calls.slice(c0); out.fetchesOnOpen = fetches - f0;
    out.statusText = $('tp-recv').querySelector('.anastatus').textContent;
    out.panelText = $('tp-recv').innerText;
    out.panelDoors = Array.from($('tp-recv').querySelectorAll('[data-door]')).map(b => b.dataset.door);
    out.stateKept = document.body.dataset.state === stateBefore;
    out.runKept = $('bar-run').outerHTML === runBeforeStream;
    // 2. keys
    $('tab-recv').focus(); key('ArrowLeft'); await wait(30);
    out.leftSel = sel(); out.leftFocus = document.activeElement.id; out.leftShown = [shown($('tp-pc')), shown($('tp-recv'))];
    key('ArrowRight'); await wait(30);
    out.rightSel = sel(); out.rightFocus = document.activeElement.id;
    key('Home'); await wait(30); out.homeSel = sel();
    key('End'); await wait(30); out.endSel = sel();
    out.tabIndexes = ['tab-pc', 'tab-recv'].map(i => $(i).tabIndex);
    // 3. the doors
    const doorEls = Array.from($('tp-recv').querySelectorAll('[data-door]'));
    for (const b of doorEls) { b.click(); await wait(80); }
    out.opened = opened.slice();
    out.msg = $('recv-msg').textContent;
    // 4. back: the PC tab is as it was
    $('tab-pc').click(); await wait(100);
    out.backSel = sel(); out.backShown = [shown($('tp-pc')), shown($('tp-recv'))];
    out.pcSame = $('tp-pc').innerHTML === pcBefore;
    out.runSame = $('bar-run').outerHTML === runBeforeStream;
    out.topSame = Math.round($('scr-home').getBoundingClientRect().top) === topBefore;
    document.body.dataset.state = 'idle';
    // 5. leaving Home returns to the PC tab and hides the tab bar; every screen works
    $('tab-recv').click(); await wait(50);
    ggl.go('faq'); await wait(50);
    out.faqSel = sel(); out.faqBar = shown($('tabbar')); out.faqShown = [shown($('tp-pc')), shown($('tp-recv'))];
    out.faqPcRole = [$('tp-pc').getAttribute('role'), $('tp-pc').getAttribute('aria-labelledby')];
    ggl.go('home'); await wait(50);
    out.homeBar = shown($('tabbar'));
    out.homePcRole = [$('tp-pc').getAttribute('role'), $('tp-pc').getAttribute('aria-labelledby')];
    // 6. layout in this window
    const r1 = $('tab-pc').getBoundingClientRect(), r2 = $('tab-recv').getBoundingClientRect();
    out.win = {w: window.innerWidth, h: window.innerHeight, scrollW: document.documentElement.scrollWidth};
    out.tabRects = [r1, r2].map(r => ({l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top)}));
    $('tab-recv').click(); await wait(100);
    const p = $('tp-recv').getBoundingClientRect();
    out.panelRect = {l: Math.round(p.left), r: Math.round(p.right)};
    out.panelScrollW = document.documentElement.scrollWidth;
    out.reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    out.tabTransition = getComputedStyle($('tab-recv')).transitionDuration + '|' + getComputedStyle($('tp-recv')).animationName;
    const pre = document.createElement('pre'); pre.id = 'recv-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(run, 1500));
})();
