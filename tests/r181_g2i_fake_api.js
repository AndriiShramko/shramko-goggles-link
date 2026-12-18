// 181-recv-g2i: a fake window.pywebview.api for the Goggles 2 / Integra bridge part of the Goggles -> PC tab of the real
// shell.html in headless Edge (tests/test_gui_181_recv_g2i_tab.py). Same fake as r181_recv_fake_api.js (receive.state()
// answers the scripted state S; every receive call is recorded with its argument); this harness picks the bridge, types
// into its fields, presses Start and writes JSON into <pre id="rx-out">. No goggles, no bridge, no network.
(function(){
  const calls = [], fsCalls = [], srcSets = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const NUL = {width: null, height: null, fps: null, mbps: null, pictures: null, dropped: null, seconds: null};
  const S = {phase: 'idle', message: 'shell.rx_msg_idle', detail: '', preview_url: '', recording: false, record_file: '',
             folder: 'C:\\Users\\x\\Videos\\Goggles', stats: Object.assign({}, NUL), can_start: true, net: 'ready'};
  let reply = {ok: true, message: '', detail: ''};
  const rec = (name, arg) => { calls.push(arg === undefined ? name : name + ':' + JSON.stringify(arg));
                               return Promise.resolve(Object.assign({}, reply)); };
  window.pywebview = {api: {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.8.1'}),
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}, recv: {}}), open: url => ok({url: url})},
    receive: {state: () => { calls.push('state'); return Promise.resolve(JSON.parse(JSON.stringify(S))); },
              start: o => rec('start', o), stop: () => rec('stop'), record: on => rec('record', on),
              setup_network: () => rec('setup_network'), choose_folder: () => rec('choose_folder'),
              open_folder: () => rec('open_folder')},
  }};
  const desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
  Object.defineProperty(HTMLImageElement.prototype, 'src', {configurable: true, enumerable: desc.enumerable,
    get(){ return desc.get.call(this); },
    set(v){ if (this.id === 'rx-img') srcSets.push(String(v)); desc.set.call(this, v); }});
  Element.prototype.requestFullscreen = function(){ fsCalls.push(this.id); return Promise.resolve(); };
  let hiddenFlag = false;
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => hiddenFlag});
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const $ = id => document.getElementById(id);
  const shown = el => !!el && el.offsetParent !== null;
  const n = name => calls.filter(c => c === name).length;
  const acts = () => calls.filter(c => c !== 'state');
  const snap = () => ({status: $('rx-status').textContent, ph: $('rx-ph').textContent, phShown: shown($('rx-ph')),
    run: $('rx-run-text').textContent, runDisabled: $('rx-run').disabled, runStop: $('rx-run').classList.contains('stop'),
    runIcon: $('rx-run-ico').getAttribute('href'), fromDisabled: $('rx-from').disabled,
    record: $('rx-record-text').textContent, recordDisabled: $('rx-record').disabled,
    recordPressed: $('rx-record').getAttribute('aria-pressed'), setup: shown($('rx-setup')), help: $('rx-help').open,
    img: $('rx-img').getAttribute('src'), imgShown: shown($('rx-img')), stats: $('rx-stats').textContent,
    quality: $('rx-quality-now').textContent, rec: shown($('rx-rec')), recFile: $('rx-rec-file').textContent,
    folder: $('rx-folder').textContent, say: $('rx-say').textContent});
  const fields = () => ({bridgeShown: shown($('rx-bridge')), pathShown: shown($('rx-bpath')),
    port: $('rx-bport').placeholder, host: $('rx-bhost').value, helpBridge: $('rx-help').classList.contains('bridge'),
    noteShown: shown(document.querySelector('#rx-help .rxnote')), sourceDisabled: $('rx-source').disabled,
    hostDisabled: $('rx-bhost').disabled, steps: Array.from($('rx-steps').children).map(li => li.textContent),
    options: Array.from($('rx-source').options).map(o => o.textContent)});
  async function run(){
    const out = {};
    ggl.go('home'); await wait(1200);
    $('tab-recv').click(); await wait(300);
    $('rx-help').open = true;
    out.cable = Object.assign(snap(), fields());
    S.net = 'needs_setup'; S.message = 'shell.rx_msg_needs_setup'; await wait(700);
    out.cableSetup = snap();
    $('rx-source').value = 'bridge'; $('rx-source').dispatchEvent(new Event('change')); await wait(100);
    out.bridgeSetup = Object.assign(snap(), fields());
    S.net = 'no_adapter'; S.message = 'shell.rx_msg_idle'; $('rx-help').open = false; await wait(700);
    out.bridgeIdle = Object.assign(snap(), fields());
    $('rx-bkind').value = 'srt'; $('rx-bkind').dispatchEvent(new Event('change')); await wait(100);
    out.srt = fields();
    $('rx-bkind').value = 'rtsp'; $('rx-bkind').dispatchEvent(new Event('change')); await wait(100);
    $('rx-bhost').value = ' 192.168.1.50 '; $('rx-bport').value = '8554'; $('rx-bpath').value = '/live';
    $('rx-from').checked = true; calls.length = 0;
    $('rx-run').click(); await wait(300); out.startCalls = acts();
    S.phase = 'waiting_picture'; S.message = 'shell.rx_msg_bridge_waiting'; S.detail = 'tcp: Connection refused';
    S.net = 'ready'; await wait(700);
    out.waiting = Object.assign(snap(), fields());
    S.phase = 'idle'; S.message = 'shell.rx_msg_idle'; S.detail = ''; await wait(700);
    $('rx-source').value = 'cable'; $('rx-source').dispatchEvent(new Event('change')); await wait(100);
    $('rx-from').checked = false; calls.length = 0;
    $('rx-run').click(); await wait(300); out.cableStartCalls = acts();
    out.cableBack = Object.assign(snap(), fields());
    const pre = document.createElement('pre'); pre.id = 'rx-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(() => run().catch(e => {
    const pre = document.createElement('pre'); pre.id = 'rx-out'; pre.textContent = JSON.stringify({crash: String(e && e.stack || e)});
    document.body.appendChild(pre);
  }), 1500));
})();
