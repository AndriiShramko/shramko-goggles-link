// 1.8.0 B-001: a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_reconnect_limit_180.py,
// the harness of tests/test_gui_180_fund.py). After the start the page gets the session_end of the launcher's stop
// after short connections in a row (code 'reconnect_limit', window.END = its text), as gui/host.Bus.emit sends it.
// The harness reads the dialog, presses Try again and writes the result into <pre id="f180-out"> as JSON.
// window.SHOT = 'reconnect' only opens the dialog for a screenshot (no press, no checks).
(function(){
  const calls = [];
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
                open: url => ok({url: url}), fund: () => ok({balance: null, pending: false}),
                support: () => ok({url: 'recorded'})},
    analog: {open: () => ok(snap()), snapshot: () => ok(snap()), more: () => ok(snap())},
  };
  const api = {};
  Object.keys(raw).forEach(ns => {
    api[ns] = new Proxy(raw[ns], {get(t, k){
      const f = t[k];
      if (typeof f !== 'function') return f;
      return function(){ calls.push(ns + '.' + k); return f.apply(t, arguments); };
    }});
  });
  window.pywebview = {api: api};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  function end(){
    const text = window.END || '';
    // review-39 F1: the harness' FUND slot carries another end code ({code: 'service_mode_limit'}); default as before
    const code = (window.FUND && window.FUND.code) || 'reconnect_limit';
    ggl.emit('session_end', {kind: 'screen', reason: 'ended', clean: false, text: text, text_en: text, code: code});
    ggl.emit('status', {state: 'error', kind: null, text: text, text_en: text, code: code});
  }
  async function run(){
    const out = {};
    const before = calls.length;
    end(); await wait(400);
    out.asked = !$('ask').hidden;
    out.title = $('ask-title').textContent; out.body = $('ask-body').textContent;
    out.yes = $('ask-yes-label').textContent; out.no = $('ask-no-label').textContent;
    out.yesIcon = $('ask-yes').querySelector('use').getAttribute('href');
    $('ask-yes').click(); await wait(600);
    out.after = calls.slice(before);
    out.closed = $('ask').hidden;
    const pre = document.createElement('pre'); pre.id = 'f180-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(() => {
    if (window.SHOT === 'reconnect') { end(); return; }
    run();
  }, 1500));
})();
