// 1.8.0 (T17-13): a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_gui_180_fund.py).
// window.FUND (set by the test) = what community.fund() answers: an object (resolved as is) or the string 'reject'
// (the call fails). Every call the window makes is recorded as 'namespace.method'. The harness waits for the start,
// keeps the calls made so far (the start), reads the Support button and the fund line of the top bar, opens the
// Community screen, reads the top bar's line again, its button and line, presses both Support buttons and writes the
// result into
// <pre id="f180-out"> as JSON. window.SHOT = 'home' | 'community' only prepares a screenshot (no checks).
(function(){
  const calls = [], support = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const snap = () => ({ok: true, state: 'idle', still_working: false, step: null, last_code: null, last: null,
                       row: {row: 'none', primary: null, actions: [], params: {}}, news: null, read: null});
  const raw = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.8.0'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                ecosystem: () => ok({projects: [], updated: '', about: '', source: 'none'}),
                build_with_us: () => ok({links: {}, building: {}, recv: {}, discord: '', prompt: '', version: '1.8.0'}),
                open: url => ok({url: url}),
                fund: () => window.FUND === 'reject' ? Promise.reject(new Error('no answer')) : Promise.resolve(window.FUND),
                support: where => { support.push(where); return ok({url: 'recorded'}); }},
    analog: {open: () => ok(snap()), snapshot: () => ok(snap()), more: () => ok(snap())},
  };
  const api = {};
  Object.keys(raw).forEach(ns => {
    api[ns] = new Proxy(raw[ns], {get(t, k){
      const f = t[k];
      if (typeof f !== 'function') { if (typeof k === 'string') calls.push(ns + '.' + k + '?'); return f; }
      return function(){ calls.push(ns + '.' + k); return f.apply(t, arguments); };
    }});
  });
  window.pywebview = {api: api};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const shown = el => !!el && el.offsetParent !== null;
  const line = el => ({hidden: !el || el.hidden || !shown(el), text: el ? el.textContent : null,
                       elements: el ? el.childElementCount : null});
  async function run(){
    const out = {};
    out.start = calls.slice();
    out.headerButton = shown($('bar-support')) && !!$('bar-support').closest('#topbar');
    out.headerLineAtStart = line($('bar-fund'));      // lead 39 (F4): nothing asked yet, so nothing shown
    ggl.go('community'); await wait(600);
    out.headerLine = line($('bar-fund'));
    out.communityButton = shown($('c-support-btn'));
    out.communityLine = line($('c-fund'));
    if ($('bar-support')) $('bar-support').click(); await wait(200);
    if ($('c-support-btn')) $('c-support-btn').click(); await wait(200);
    out.support = support.slice();
    out.barMsg = $('bar-msg').textContent;
    out.after = calls.slice(out.start.length);
    out.windowStayed = location.pathname.endsWith('/shell.html');
    const pre = document.createElement('pre'); pre.id = 'f180-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(() => {
    if (window.SHOT === 'home') return;
    if (window.SHOT === 'community') {
      ggl.go('community');
      return;
    }
    run();
  }, 1500));
})();
