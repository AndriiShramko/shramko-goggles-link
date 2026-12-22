// lane 171-analog 6b-2: a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_analog_panel.py).
// window.CASES (set by the test) = [{name, snap}] where snap is the snapshot gui/analog.py would send for an A2 fixture
// row (choose_row of its facts). The harness opens the panel, shows every snapshot through ggl.analogRender and writes,
// per case, the visible action buttons, the primary ones, the row text and the visible links out into
// <pre id="analog-out"> as JSON.
(function(){
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const cases = window.CASES || [];
  const opened = [];
  const api = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.7.1'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false}), open: () => ok({})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}, building: {}, recv: {}, discord: ''}),
                open: url => { opened.push(url); return ok({url: url}); }},
    analog: {open: () => ok(cases.length ? cases[0].snap : {}), more: () => { opened.push('more'); return ok({url: 'x'}); }},
  };
  window.pywebview = {api: api};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const shown = el => !!el && el.offsetParent !== null;
  async function run(){
    const out = {cases: []};
    await wait(300);
    const btn = document.querySelector('#side > [data-analog]');
    btn.click(); await wait(400);
    const panel = document.querySelector('#analog .anapanel');
    panel.getAnimations().forEach(x => x.finish());
    out.open = !document.getElementById('analog').hidden;
    for (const c of cases) {
      ggl.analogRender(c.snap); await wait(10);
      const root = document.getElementById('analog');
      const vis = Array.from(root.querySelectorAll('button')).filter(shown);
      out.cases.push({name: c.name,
                      acts: vis.filter(b => b.dataset.act).map(b => b.dataset.act),
                      primary: vis.filter(b => b.classList.contains('run')).map(b => b.dataset.act || b.id || '?'),
                      ext: Array.from(root.querySelectorAll('[data-ext], a[href]')).filter(shown).length,
                      row: document.getElementById('ana-row').textContent,
                      cards: shown(document.getElementById('ana-start')),
                      limits: Array.from(document.querySelectorAll('#ana-limits li')).filter(shown).length,
                      chip: document.getElementById('ana-chip').textContent,
                      // T17-4: the shown cards top to bottom, and the action buttons whole in the viewport unscrolled
                      order: Array.from(root.querySelectorAll('.anacard')).filter(shown)
                        .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top).map(e => e.id),
                      inview: vis.filter(b => b.dataset.act).filter(b => {
                        const r = b.getBoundingClientRect();
                        return r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight;
                      }).map(b => b.dataset.act),
                      scrolled: panel.scrollTop, vh: window.innerHeight});
    }
    document.getElementById('ana-more').click(); await wait(200);
    out.opened = opened.slice();
    const pre = document.createElement('pre');
    pre.id = 'analog-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => { run().catch(e => {
    const pre = document.createElement('pre'); pre.id = 'analog-out'; pre.textContent = JSON.stringify({error: String(e && e.stack || e)});
    document.body.appendChild(pre);
  }); });
})();
