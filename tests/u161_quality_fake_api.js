// u161-quality B1: a fake window.pywebview.api for the real shell.html in headless Edge (test_gui_u161_quality_page.py).
// Loaded before the shell's own script, after plan.js (window.__PLAN = home.quality_plan's answer, made by the test
// from the real gui/home.py). ?scen=restore|click|early|stream|bridge|bridgeclick|savefail|replug. The result goes into
// <pre id="adv-out"> as JSON.
(function(){
  const q = new URLSearchParams(location.search);
  const scen = q.get('scen');
  const calls = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const later = (ms, v) => new Promise(res => setTimeout(() => res(v), ms));
  const saved = {restore: 'quality', early: 'fps', bridge: 'quality', bridgeclick: 'latency', savefail: 'fps'}[scen] || '';
  let plan = Object.assign({}, window.__PLAN, scen.startsWith('bridge') ? {path: 'bridge'} : {});
  const api = {
    home: {status: () => ok({state: 'ready', kind: null, text: 'Ready.'}), stats: () => ok({stats: {}}),
           environment: () => ok({text: ''}), monitors: () => ok({monitors: []}), about: () => ok({version: '1.6.1'}),
           // the saved chip: at once, or 1.5 s late ('early': the person clicks before the answer)
           get_settings: () => { const r = ok({settings: {language: 'en', preset: saved}, language: 'en', languages: []});
                                 return scen === 'early' ? later(1500, null).then(() => r) : r; },
           // savefail: the settings file cannot be written (review 29 m2)
           set_settings: v => { calls.push(['set_settings', v]);
                                return scen === 'savefail' ? Promise.resolve({ok: false, error: {code: 'not_saved',
                                  text: 'The quality choice could not be saved: the file is locked'}})
                                  : ok({settings: Object.assign({language: 'en'}, v)}); },
           quality_plan: p => { calls.push(['quality_plan', p]); return ok(Object.assign({}, plan, {chosen: p})); },
           start: o => { calls.push(['start', o]); return ok({kind: 'picture'}); },
           stop: () => ok({clean: true, text: 'Stopped.'})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({links: {}, prompt: ''})},
  };
  const deep = o => new Proxy(o, {get: (t, k) => (k in t) ? t[k] : (typeof k === 'string' && k !== 'then' ? () => ok() : undefined)});
  Object.keys(api).forEach(k => { api[k] = deep(api[k]); });
  window.pywebview = {api: deep(api)};
  const $ = id => document.getElementById(id);
  const out = {};
  const chip = p => document.querySelector('#pic-presets [data-preset="' + p + '"]');
  const look = () => {
    const on = document.querySelector('#pic-presets .chip.on');
    out.chip = on ? on.dataset.preset : null;
    out.prefs = window.ggl.prefs.preset;
    out.rows = Array.from(document.querySelectorAll('#pic-plan-rows li')).map(li => li.textContent);
    out.on_row = (document.querySelector('#pic-plan-rows li.on') || {}).textContent || null;
    out.heading = (document.querySelector('#pic-plan h2') || {}).textContent || null;
    // an element a page version does not have reads as null (the harness itself never breaks: a negative control
    // on older pages fails on its assertions, not on a missing element)
    const shown = id => ($(id) && !$(id).hidden) ? $(id).textContent : null;
    out.diff = shown('pic-plan-diff');
    out.led = Array.from(document.querySelectorAll('#pic-plan-led li')).map(li => li.textContent);
    out.rule = shown('pic-plan-rule');
    out.screen = shown('pic-screen');
    out.now = shown('pic-now');
    out.sets = shown('home-sets') === null ? null : Array.from($('home-sets-list').children).map(e => e.textContent);
    out.sets_change = shown('home-sets-change');
    out.save_err = shown('pic-save-err');
  };
  const T0 = 2500;
  let end = T0 + 500;
  if (scen === 'click' || scen === 'bridgeclick' || scen === 'savefail') {
    setTimeout(() => chip('quality').click(), T0);
  } else if (scen === 'replug') {
    // an Integra is plugged in while the Quality screen is open: the watch's listing says 'bridge' (review 29 m3)
    setTimeout(() => {
      plan = Object.assign({}, plan, {path: 'bridge'});
      window.ggl.emit('status', {state: 'ready', kind: null, text: 'DJI Goggles Integra connected.',
                                 device: 'DJI Goggles Integra', path: 'bridge', risk: false});
    }, T0);
  } else if (scen === 'early') {
    setTimeout(() => chip('latency').click(), 600);          // before get_settings answers (1.5 s)
    end = T0 + 1000;
  } else if (scen === 'restore') {
    setTimeout(() => $('home-start').click(), T0);           // the restored chip reaches Start
  } else if (scen === 'stream') {
    setTimeout(() => {
      window.ggl.emit('status', {state: 'picture', kind: 'picture', text: 'The goggles are showing your screen.'});
      window.ggl.emit('settings', {path: 'receiver', preset: 'latency', fps: 50, mbit: 30, vbv_frames: 1,
                                   encoder: 'h264_nvenc', encoder_preset: 'p1 ull', capture: 'ddagrab', chain: 'gpu',
                                   change: {why: 'step_down', from: {fps: 100, mbit: 30}, to: {fps: 50, mbit: 30}}});
    }, T0);
  }
  setTimeout(() => {
    look();
    out.calls = calls;
    const pre = document.createElement('pre'); pre.id = 'adv-out';
    pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }, end);
})();
