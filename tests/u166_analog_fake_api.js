// u166-analog: a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_gui_u166_analog.py).
// 1.7.1: the drawer is the Analog FPV panel; api.analog answers open() and snapshot() with an idle snapshot and
// records every call with its arguments (more() must get none: the page never passes an address). community.open
// records every url it gets. window.DISCORD (set by the test) = the Discord link of the real community.build_with_us.
// window.SHOT = 'closed' | 'open' | 'open-end' only prepares a screenshot (no checks); otherwise the harness walks
// every screen and state, opens and closes the drawer three ways, checks the focus trap, presses More on GitHub and
// writes the result into <pre id="analog-out"> as JSON.
(function(){
  const opened = [], analogCalls = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const snap = () => ({ok: true, state: 'idle', still_working: false, step: null, last_code: null, last: null,
                       row: {row: 'none', primary: null, actions: [], params: {}}, news: null, read: null});
  const call = name => function(){ analogCalls.push([name].concat(Array.from(arguments))); return ok(snap()); };
  const api = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.7.1'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}, discord: window.DISCORD || ''}),
                open: url => { opened.push(url); return ok({url: url}); }},
    analog: {open: call('open'), snapshot: call('snapshot'), more: call('more')},
  };
  window.pywebview = {api: api};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const key = (k, shift) => (document.activeElement || document.body).dispatchEvent(
    new KeyboardEvent('keydown', {key: k, shiftKey: !!shift, bubbles: true}));
  const shown = el => !!el && el.offsetParent !== null;
  // the buttons the drawer's own Tab trap walks (shell.html: visible and enabled)
  const focusable = () => Array.from($('analog').querySelectorAll('button')).filter(b => !b.disabled && b.offsetParent !== null);
  async function run(){
    const out = {screens: {}, states: {}, discord: {screens: {}}};
    const btn = document.querySelector('#side > [data-analog]');
    const disc = document.querySelector('#side > [data-discord]');
    out.discord.mob = document.querySelectorAll('#mobtop [data-discord]').length;
    out.sideCount = document.querySelectorAll('#side [data-analog]').length;
    out.mobCount = document.querySelectorAll('#mobtop [data-analog]').length;
    const manifest = await (await fetch('manifest.json')).json();
    for (const s of manifest.screens) { ggl.go(s.id); await wait(50); out.screens[s.id] = shown(btn); out.discord.screens[s.id] = shown(disc); }
    ggl.go('home');
    const keep = document.body.dataset.state;
    for (const s of ['checking', 'nogoggles', 'ready', 'starting', 'waiting', 'picture', 'stopping', 'ended', 'error']) {
      document.body.dataset.state = s; out.states[s] = shown(btn);
    }
    document.body.dataset.state = keep;
    // discord: one press, one address, through community.open
    disc.click(); await wait(200);
    out.discord.opened = opened.splice(0);
    const panel = document.querySelector('#analog .anapanel');
    // 1. Escape
    btn.click(); await wait(400);
    // the slide-in runs on the real clock; headless virtual time holds it at its start, so finish it to measure
    const anims = panel.getAnimations();
    out.slide = anims.map(x => x.animationName);
    // what the stylesheet asks for: the slide, or none when the PC asks for less motion (CI runners do)
    out.reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    out.slideCss = getComputedStyle(panel).animationName;
    anims.forEach(x => x.finish());
    const r = panel.getBoundingClientRect();
    out.open1 = !$('analog').hidden && shown(panel);
    out.focusClose = document.activeElement === $('analog-close');
    out.rect = {left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), bottom: Math.round(r.bottom),
                w: window.innerWidth, h: window.innerHeight};
    $('analog-title').click(); await wait(50);
    out.insideKeepsOpen = !$('analog').hidden;
    out.doorCount = document.querySelectorAll('#analog [data-door]').length;
    out.mediaCount = document.querySelectorAll('#analog [data-media]').length;
    const f = focusable();
    const last = f[f.length - 1];
    last.focus(); key('Tab'); await wait(20);
    out.tabWraps = f.length > 1 && document.activeElement === $('analog-close');
    key('Tab', true); await wait(20);
    out.shiftTabWraps = document.activeElement === last;
    key('Escape'); await wait(50);
    out.escCloses = $('analog').hidden === true;
    out.focusBack = document.activeElement === btn;
    // 2. the close button
    btn.click(); await wait(100);
    out.open2 = !$('analog').hidden;
    $('analog-close').click(); await wait(50);
    out.closeCloses = $('analog').hidden === true;
    // 3. the backdrop
    btn.click(); await wait(100);
    out.open3 = !$('analog').hidden;
    $('analog').click(); await wait(50);
    out.backdropCloses = $('analog').hidden === true;
    // the one link out: More on GitHub, through api.analog.more()
    btn.click(); await wait(200);
    out.moreShown = shown($('ana-more'));
    $('ana-more').click(); await wait(200);
    out.analogCalls = analogCalls.slice();
    out.opened = opened.slice();
    out.msg = $('analog-msg').textContent;
    out.helpMsg = $('ana-help-msg').textContent;
    out.windowStayed = location.pathname.endsWith('/shell.html');
    const pre = document.createElement('pre'); pre.id = 'analog-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(() => {
    if (window.SHOT === 'open' || window.SHOT === 'open-end') {
      ggl.analog(document.querySelector('#side > [data-analog]'));
      setTimeout(() => {
        const panel = document.querySelector('#analog .anapanel');
        panel.getAnimations().forEach(x => x.finish());
        if (window.SHOT === 'open-end') panel.scrollTop = panel.scrollHeight;
      }, 300);
      return;
    }
    if (window.SHOT) return;
    run();
  }, 1500));
})();
