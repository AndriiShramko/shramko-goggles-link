// 1.6.8: a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_gui_168_building.py).
// window.BWU (set by the test) = the result of the real community.build_with_us. community.open records every url it
// gets. The harness opens Build it with us, presses every Being built now button, presses the Analog FPV item (Build
// it with us closes, the drawer opens), presses the drawer's video and project page buttons and writes the result into
// <pre id="b168-out"> as JSON. window.SHOT = 'build' | 'analog' only prepares a screenshot (no checks).
(function(){
  const opened = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const api = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.6.8'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok(window.BWU || {}),
                open: url => { opened.push(url); return ok({url: url}); }},
  };
  window.pywebview = {api: api};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const shown = el => !!el && el.offsetParent !== null;
  async function press(selector, attr){
    const res = [];
    for (const b of document.querySelectorAll(selector)) {
      const before = opened.length;
      b.click(); await wait(200);
      res.push({door: b.dataset[attr], url: opened.length > before ? opened[opened.length - 1] : null});
    }
    return res;
  }
  async function run(){
    const out = {};
    ggl.build(''); await wait(300);
    out.buildOpen = !$('build').hidden && shown($('building'));
    out.built = await press('#build [data-built]', 'built');
    out.buildMsg = $('build-msg').textContent;
    $('building-analog').click(); await wait(300);
    out.buildClosed = $('build').hidden;
    out.analogOpen = !$('analog').hidden;
    out.media = await press('#analog [data-media]', 'media');
    out.analogMsg = $('analog-msg').textContent;
    out.windowStayed = location.pathname.endsWith('/shell.html');
    const pre = document.createElement('pre'); pre.id = 'b168-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(() => {
    if (window.SHOT === 'build') { ggl.build(''); setTimeout(() => $('building').scrollIntoView(), 300); return; }
    if (window.SHOT === 'analog') {
      ggl.analog(null);
      setTimeout(() => document.querySelector('#analog .anapanel').getAnimations().forEach(x => x.finish()), 300);
      return;
    }
    run();
  }, 1500));
})();
