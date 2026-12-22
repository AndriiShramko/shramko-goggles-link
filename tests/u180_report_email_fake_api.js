// 1.8.0 (owner 17.12): a fake window.pywebview.api for the real shell.html + Report a problem screen in headless Edge
// (tests/test_gui_180_report_email.py). Set by the test: window.KEPT = the e-mail report.build() answers as kept from
// the last report ('' = none); window.SCEN = 'type' | 'kept' | 'clear' | 'fail'; window.SHOT = 'report' only builds the
// report for a screenshot (no checks). Every set_note(note, contact) and send() is recorded; the clipboard is a
// recorder. The harness writes what it saw into <pre id="r180-out"> as JSON.
(function(){
  const notes = [], sends = [], copied = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const EMAIL_OK = c => /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(c);
  const preview = (note, contact) => JSON.stringify({groups: contact ? [1, 2, 3, 5] : [1, 2, 3], note: note,
                                                     contact: contact, diagnostics: {}}, null, 1);
  const state = (note, contact) => ({ticked: contact ? [1, 2, 3, 5] : [1, 2, 3], groups: {}, preview: preview(note, contact),
                                     sha256: 'x', summary: [], contact_ok: EMAIL_OK(contact)});
  const snap = () => ({ok: true, state: 'idle', still_working: false, step: null, last_code: null, last: null,
                       row: {row: 'none', primary: null, actions: [], params: {}}, news: null, read: null});
  const raw = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.8.0'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok(Object.assign(state('', ''), {contact: window.KEPT || ''})),
             toggle: () => ok(state('', '')),
             set_note: (n, c) => { notes.push([n, c]); return ok(state(n, c)); },
             send: () => { sends.push(1); return window.SCEN === 'fail'
               ? ok({sent: false, queued: false, status: 'refused', id: null, text: 'Not sent.', copy_text: 'Not sent.',
                     issue_url: 'https://github.com/x/y/issues', path: 'x'})
               : ok({sent: true, queued: false, status: 'sent', id: 'R-1', text: 'Sent.'}); }},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                ecosystem: () => ok({projects: [], updated: '', about: '', source: 'none'}),
                build_with_us: () => ok({links: {}, building: {}, recv: {}, discord: '', prompt: '', version: '1.8.0'}),
                open: url => ok({url: url}), fund: () => ok({balance: null, pending: false}), support: () => ok({})},
    analog: {open: () => ok(snap()), snapshot: () => ok(snap()), more: () => ok(snap())},
  };
  const deep = o => new Proxy(o, {get: (t, k) => (k in t) ? t[k] : (typeof k === 'string' && k !== 'then' ? () => ok() : undefined)});
  const api = {};
  Object.keys(raw).forEach(ns => { api[ns] = deep(raw[ns]); });
  window.pywebview = {api: deep(api)};
  try {
    Object.defineProperty(navigator, 'clipboard', {configurable: true,
      value: {writeText: t => { copied.push(t); return Promise.resolve(); }}});
  } catch (e) { /* the copy check then reports nothing copied */ }
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const shown = el => !!el && !el.hidden && el.offsetParent !== null;
  const need = () => ({shown: shown($('rp-need')), text: $('rp-need') ? $('rp-need').textContent.trim() : null});
  const type = v => { $('rp-contact').value = v; $('rp-contact').dispatchEvent(new Event('input')); };
  async function openReport(){
    ggl.go('report'); await wait(500);
    $('rp-build').click(); await wait(900);
  }
  async function run(){
    const out = {};
    await openReport();
    out.built = shown($('rp-contact'));
    out.field = $('rp-contact').value;
    out.label = $('rp-contact').closest('label').querySelector('span').textContent.trim();
    out.placeholder = $('rp-contact').placeholder;
    out.why = shown($('rp-contact-why')) ? $('rp-contact-why').textContent.trim() : null;
    out.send0 = $('rp-send').disabled; out.need0 = need();
    if (window.SCEN === 'type') {
      type('pilot@example'); await wait(700);
      out.send1 = $('rp-send').disabled; out.need1 = need();
      type('pilot@example.com'); await wait(700);
      out.send2 = $('rp-send').disabled; out.need2 = need();
      $('rp-send').click(); await wait(800);
    } else if (window.SCEN === 'kept') {
      $('rp-send').click(); await wait(800);
    } else if (window.SCEN === 'clear') {
      type(''); await wait(700);
      out.send1 = $('rp-send').disabled; out.need1 = need();
      $('rp-send').click(); await wait(800);
    } else if (window.SCEN === 'fail') {
      $('rp-send').click(); await wait(800);
      out.fallback = shown($('rp-fallback'));
      $('rp-copy').click(); await wait(400);
    }
    out.done = shown($('rp-donetext'));
    out.notes = notes.slice(); out.sends = sends.length; out.copied = copied.slice();
    const pre = document.createElement('pre'); pre.id = 'r180-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(() => {
    if (window.SHOT === 'report') { openReport(); return; }
    run();
  }, 1500));
})();
