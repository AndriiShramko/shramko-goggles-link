// lane 1103: a fake window.pywebview.api for the real shell.html in a headless browser (tests/test_1103_stay_on.py).
// window.SNAPS (set by the test) = {none, on, unsure, ready, old} are panel snapshots. The harness shows them as Python
// would (the `analog` event, the page's own question for the snapshot) and writes what the person sees into
// <pre id="stay-out"> as JSON.
(function(){
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const S = window.SNAPS;
  let now = S.none;
  const answers = [];
  const api = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.10.2'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false}), open: () => ok({})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}, building: {}, recv: {}, discord: ''}), open: () => ok({})},
    analog: {open: () => ok(now), snapshot: () => Promise.resolve(now),
             close_window: yes => { answers.push(yes); return ok({}); }},
  };
  window.pywebview = {api: api};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const shown = el => !!el && el.offsetParent !== null;
  function look(id){
    const el = $(id), r = el.getBoundingClientRect(), b = el.querySelector('b');
    const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return {shown: shown(el), title: b.textContent, body: el.querySelector('span').textContent,
            said: el.querySelector('small').textContent, tags: el.querySelectorAll('small *').length,
            px: parseFloat(getComputedStyle(b).fontSize), width: Math.round(r.width),
            inview: r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight, ontop: !!top && el.contains(top)};
  }
  const held = () => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented; };
  async function run(){
    const out = {};
    await wait(300);
    out.none = {bar: look('bar-stay').shown, held: held()};
    now = S.on; ggl.emit('analog', S.on); await wait(20);
    out.on_closed = {bar: look('bar-stay'), panel: look('ana-stay').shown, held: held(),
                     main: Math.round(document.querySelector('main').getBoundingClientRect().width)};
    document.querySelector('#side > [data-analog]').click(); await wait(400);
    const panel = document.querySelector('#analog .anapanel');
    panel.getAnimations().forEach(x => x.finish());
    out.on_open = look('ana-stay');
    panel.scrollTop = panel.scrollHeight; await wait(20);
    out.on_scrolled = {scrolled: panel.scrollTop, stay: look('ana-stay')};
    panel.scrollTop = 0;
    ggl.emit('close_ask', {}); await wait(20);
    out.ask = {shown: !$('ask').hidden && $('ask-yes').offsetParent !== null, title: $('ask-title').textContent, body: $('ask-body').textContent,
               yes: $('ask-yes-label').textContent, no: $('ask-no-label').textContent, focus: document.activeElement.id};
    $('ask-no').click(); await wait(20);
    ggl.emit('close_ask', {}); await wait(20);
    $('ask-yes').click(); await wait(20);
    out.answers = answers.slice();
    now = S.unsure; await wait(2300);                     // no event: the page asks by itself
    out.unsure = {stay: look('ana-stay'), held: held()};
    now = S.none; await wait(2300);
    out.over = {panel: look('ana-stay').shown, held: held()};
    for (const k of ['ready', 'old', 'on']) { ggl.emit('analog', S[k]); await wait(10); out['charge_' + k] = shown($('ana-charge')); }
    const pre = document.createElement('pre');
    pre.id = 'stay-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => run().catch(e => {
    const pre = document.createElement('pre');
    pre.id = 'stay-out'; pre.textContent = JSON.stringify({error: String((e && e.stack) || e)});
    document.body.appendChild(pre);
  }));
})();
