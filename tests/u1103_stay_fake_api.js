// lane 1103: a fake window.pywebview.api for the real shell.html in a headless browser (tests/test_1103_stay_on.py).
// window.SNAPS (set by the test) = {none, on, unsure, ready, old, ...} are panel snapshots. The harness shows them as
// Python would (the `analog` event, the page's own question for the snapshot) and writes what the person sees into
// <pre id="stay-out"> as JSON. window.FIRST: the snapshot at page load; then no event ever comes (run of another window).
(function(){
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const S = window.SNAPS;
  let now = S[window.FIRST || 'none'], late = 0;          // late: the next answers are the state of the question, in ms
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
    analog: {open: () => ok(now), snapshot: () => { const was = now; return new Promise(r => late ? setTimeout(() => r(was), late) : r(was)); },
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
  const say = out => {
    const pre = document.createElement('pre');
    pre.id = 'stay-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  };
  async function left(){                                  // window.THEN: the snapshots after it, 2.3 s each
    const out = [], bar = () => out.push(look('bar-stay').shown ? look('bar-stay').title : '');
    await wait(400); bar();
    for (const k of window.THEN) { now = S[k]; await wait(2300); bar(); }
    say(out);
  }
  async function run(){
    if (window.FIRST) return left();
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
    ggl.emit('close_ask', {}); await wait(20);             // X once more: the question stands, nothing is answered
    out.again = {shown: !$('ask').hidden, answers: answers.length};
    $('ask-no').click(); await wait(20);
    ggl.emit('close_ask', {}); await wait(20);
    $('ask-yes').click(); await wait(20);
    ggl.emit('session_end', {code: 'reconnect_limit', clean: true}); await wait(20);
    out.other = [$('ask-title').textContent];              // another question is open when X is pressed
    ggl.emit('close_ask', {}); ggl.emit('close_ask', {}); await wait(20);
    out.other.push($('ask-title').textContent, answers.length);
    $('ask-no').click(); await wait(700);
    out.other.push($('ask').hidden ? '' : $('ask-title').textContent);
    $('ask-yes').click(); await wait(400);
    out.other.push($('ask').hidden);
    out.answers = answers.slice();
    now = S.none; late = 600; ggl.emit('analog', S.on);    // asked after 2 s, answered after 2.6 s, the event between
    await wait(2200); now = S.on; ggl.emit('analog', S.on); late = 0; await wait(700);
    out.late = look('ana-stay').shown;
    now = S.unsure; await wait(2300);                     // no event: the page asks by itself
    out.unsure = {stay: look('ana-stay'), held: held()};
    now = S.none; await wait(2300);
    out.over = {panel: look('ana-stay').shown, held: held()};
    ggl.emit('analog', S.cycle_unsure); await wait(20); out.cycle = [shown($('ana-state'))];
    ggl.emit('analog', S.cycle); await wait(20); out.cycle.push(shown($('ana-state')) && $('ana-state').textContent);
    for (const k of ['ready', 'old', 'on']) { ggl.emit('analog', S[k]); await wait(10); out['charge_' + k] = shown($('ana-charge')); }
    say(out);
  }
  window.addEventListener('load', () => run().catch(e => say({error: String((e && e.stack) || e)})));
})();
