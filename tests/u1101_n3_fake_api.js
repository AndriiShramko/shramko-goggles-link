// 1101-n3: a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_gui_1101_n3_card.py): one
// DJI Goggles N3 on USB. window.MONS (set by the test) = what home.monitors() answers, or null = a list that cannot be
// read. The harness opens the Goggles screen, ticks the consent box, picks the firmware (and window.PICK in the screen
// choice, if set), presses "Show my screen on the N3" and writes what was seen and the arguments of every
// goggles.n3_stream call into <pre id="n3-out"> as JSON. window.SHOT only prepares the card for a screenshot.
(function(){
  const starts = [], ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  let reads = 0;
  const N3 = {model: 'DJI Goggles N3', code: 'zv300', bus_name: 'GogglesN3-FAKE01', state: 'normal', path: 'refused',
              supported: false, selected: false, kind: 'goggles', risk: true};
  const api = {
    home: {status: () => ok({state: 'ready', path: 'n3', text: '', device: 'DJI Goggles N3', risk: true}), stats: () => ok({stats: {}}),
           environment: () => ok({text: ''}),
           monitors: () => { reads++; return window.MONS ? ok({monitors: window.MONS}) : Promise.resolve({ok: false, error: {code: 'failed', text: 'x'}}); },
           get_settings: () => ok({settings: {language: 'en'}, language: 'en', languages: [{code: 'en', name: 'English'}]}),
           set_settings: () => ok({}), about: () => ok({version: '1.10.1'}), start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [N3], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false}),
              n3_stream: function(){ starts.push(Array.from(arguments)); return Promise.resolve({ok: false, error: {code: 'x', text: 'stopped here by the test'}}); }},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    argates: {state: () => ok({card: false, link: 'https://example.invalid/', guide: 'https://example.invalid/g', paste: 'x'}), open: () => ok(), hide_card: () => ok()},
    moves: {state: () => ok({card: false}), news: () => ok({items: []}), open: () => ok(), hide_card: () => ok()},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}}), open: () => ok()},
  };
  window.pywebview = {api: api};
  const $ = id => document.getElementById(id), wait = ms => new Promise(r => setTimeout(r, ms));
  const shown = el => !!el && el.offsetParent !== null;
  async function run(){
    const out = {readsOnHome: reads};
    ggl.go('goggles'); await wait(500);
    const pick = $('gg-n3mon');
    out.card = shown($('gg-n3streambox'));
    out.row = $('gg-rows').innerText;
    out.choice = shown(pick);
    out.locked = !!pick.closest('fieldset[data-lock]') && pick.closest('.card').id === 'gg-n3streambox';
    out.options = Array.from(pick.options).map(o => [o.value, o.textContent]);
    out.preselected = pick.value;
    if (window.SHOT) { $('gg-n3streambox').scrollIntoView(); return; }
    if (window.PICK) pick.value = window.PICK;
    await wait(4500);                                    // the 4 s USB refresh runs once: it must not undo the pick
    out.kept = pick.value; out.reads = reads;
    $('gg-n3streamack').checked = true; $('gg-n3streamack').dispatchEvent(new Event('change'));
    $('gg-n3fw').value = '01.00.0900'; $('gg-n3fw').dispatchEvent(new Event('change'));
    out.startEnabled = !$('gg-n3stream').disabled;
    $('gg-n3stream').click(); await wait(400);
    out.starts = starts;
    out.text = document.querySelector('[data-screen="goggles"].screen').innerText;
    ggl.go('home'); await wait(100); ggl.go('goggles'); await wait(400);
    out.keptAfterVisit = pick.value; out.readsAfterVisit = reads;
    const pre = document.createElement('pre'); pre.id = 'n3-out'; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', () => setTimeout(run, 1500));
})();
