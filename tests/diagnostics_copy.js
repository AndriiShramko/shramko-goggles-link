// Issue #453: runs the real script of gui/ui/screens/diagnostics.html in Node with a small fake page and fake ggl / api
// objects, plays the steps given as JSON and prints snapshots of the Copy button, diagnostic text, labels and clipboard
// writes. No browser, no network, no real clipboard. Used by tests/test_gui_diagnostics_copy.py.
//   node tests/diagnostics_copy.js <diagnostics.html> '{"sentinel": "...", "steps": [...]}'
// steps: {"screen": "diag"} | {"refresh": true} | {"resolve": {...}} | {"reject": "why"} | {"holdClipboard": true}
//        | {"resolveClipboard": true} | {"clickCopy": true} (normal click: a disabled button ignores it)
//        | {"fireCopy": true} (calls the click listener even when the button is disabled) | {"snap": "name"}
'use strict';
const fs = require('fs');
const vm = require('vm');

const html = fs.readFileSync(process.argv[2], 'utf8');
const plan = JSON.parse(process.argv[3]);
const steps = plan.steps || [];
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error('no script in ' + process.argv[2]); process.exit(2); }

// Initial state comes from the real HTML, not from the test's expectation.
function htmlDisabled(id) {
  const tag = html.match(new RegExp('<button\\b[^>]*\\bid="' + id + '"[^>]*>'));
  return !!(tag && /\sdisabled(?=[\s>=/])/.test(tag[0]));
}
function htmlSpanText(id) {
  const s = html.match(new RegExp('<span\\b[^>]*\\bid="' + id + '"[^>]*>([^<]*)</span>'));
  return s ? s[1] : '';
}

function element(id) {
  const el = {
    id, value: '', hidden: false, disabled: htmlDisabled(id), checked: false, textContent: '', className: '',
    dataset: {}, _on: {},
    classList: {toggle() {}, add() {}, remove() {}},
    setAttribute() {}, removeAttribute() {}, focus() {}, append() {}, prepend() {}, remove() {},
    addEventListener(type, fn) { (el._on[type] = el._on[type] || []).push(fn); },
    fire(type) { (el._on[type] || []).forEach(fn => fn({currentTarget: el, target: el, preventDefault() {}})); },
  };
  return el;
}
const els = {};
const byId = id => (els[id] = els[id] || element(id));
byId('dg-copy-t').textContent = htmlSpanText('dg-copy-t');
const document = {
  getElementById: byId,
  querySelectorAll() { return []; },
  querySelector() { return null; },
  createRange() { return {selectNodeContents() {}}; },
};

const handlers = {};
const last = {};
const snapshots = [];
const writes = [];
const sentinel = plan.sentinel == null ? '' : plan.sentinel;
let holdClipboard = false;
const clipboardPending = [];
const clipboard = {
  value: sentinel,
  writeText(t) {
    t = String(t);
    writes.push(t);
    if (!holdClipboard) { clipboard.value = t; return Promise.resolve(); }
    return new Promise((res, rej) => { clipboardPending.push({t, res, rej}); });
  },
};
const reads = [];
const api = {home: {
  environment() {
    return new Promise((res, rej) => { reads.push({res, rej, settled: false}); });
  },
  open_logs() { return Promise.resolve({ok: true}); },
}};
const ggl = {
  ready: Promise.resolve(api),
  on(name, fn, replay) {
    (handlers[name] = handlers[name] || []).push(fn);
    if (replay && Object.prototype.hasOwnProperty.call(last, name)) fn(last[name]);
  },
  emit(name, payload) {
    last[name] = payload;
    (handlers[name] || []).forEach(fn => fn(payload));
  },
  go() {},
  t(key) { return key; },
  // Same disabled / finally contract as shell.html's ggl.act.
  act(btn, fn, opts) {
    opts = opts || {};
    btn.disabled = true;
    btn.classList.add('pressed');
    let p;
    try { p = Promise.resolve(fn()); } catch (e) { p = Promise.reject(e); }
    return p.finally(() => {
      btn.classList.remove('pressed');
      if (!opts.keep) btn.disabled = false;
    });
  },
};
const window = {getSelection() { return {removeAllRanges() {}, addRange() {}}; }};
const context = {document, ggl, window, navigator: {clipboard}, setTimeout: () => 0, clearTimeout() {}, console, Promise};
vm.createContext(context);
vm.runInContext(m[1], context);

function normalClick(id) {
  const el = byId(id);
  if (el.disabled) return false;       // a browser does not fire click on a disabled button
  el.fire('click');
  return true;
}
function snap(name) {
  return {
    name,
    disabled: byId('dg-copy').disabled,
    text: byId('dg-text').textContent,
    hidden: byId('dg-text').hidden,
    label: byId('dg-copy-t').textContent,
    note: byId('dg-note').textContent,
    writes: writes.slice(),
    clipboard: clipboard.value,
    reads: reads.length,
    pendingReads: reads.filter(r => !r.settled).length,
    clipboardPending: clipboardPending.length,
  };
}
function settleRead(ok, value) {
  const r = reads.find(x => !x.settled);
  if (!r) throw new Error('no pending environment() read');
  r.settled = true;
  if (ok) r.res(value); else r.rej(value);
}
function settleClipboard() {
  const p = clipboardPending.shift();
  if (!p) throw new Error('no pending clipboard write');
  clipboard.value = p.t;
  p.res();
}

const ticks = () => new Promise(r => setImmediate(r));
(async () => {
  for (let i = 0; i < 5; i++) await ticks();
  for (const s of steps) {
    if (s.screen) ggl.emit('screen', s.screen);
    if (s.refresh) byId('dg-refresh').fire('click');
    if (Object.prototype.hasOwnProperty.call(s, 'resolve')) settleRead(true, s.resolve);
    if (Object.prototype.hasOwnProperty.call(s, 'reject')) settleRead(false, new Error(s.reject));
    if (s.holdClipboard) holdClipboard = true;
    if (s.clickCopy) normalClick('dg-copy');
    if (s.fireCopy) byId('dg-copy').fire('click');
    if (s.resolveClipboard) settleClipboard();
    if (s.snap) snapshots.push(snap(s.snap));
    for (let i = 0; i < 10; i++) await ticks();
  }
  process.stdout.write(JSON.stringify({snapshots}));
})().catch(e => { console.error(String(e && e.stack || e)); process.exit(1); });
