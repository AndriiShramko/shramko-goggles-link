// B-070 (review of 595c72f0 #3): runs the real script of gui/ui/screens/report.html in Node with a small fake page and
// fake ggl / api objects, plays the steps given as JSON and prints what each Send would send (the note and the
// trigger of the last build). No browser, no network. Used by tests/test_b070_report_kind.py.
//   node tests/b070_report_kind.js <report.html> '<steps json>'
// steps: {"open": {...report_open ctx}} | {"click": "Idea" | "Problem"} | {"append": "text"} | {"send": true}
'use strict';
const fs = require('fs');
const vm = require('vm');

const html = fs.readFileSync(process.argv[2], 'utf8');
const steps = JSON.parse(process.argv[3]);
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error('no script in ' + process.argv[2]); process.exit(2); }

function element(id) {
  const el = {
    id, value: '', hidden: false, disabled: false, checked: false, textContent: '', className: '', dataset: {},
    _on: {},
    classList: {toggle() {}, add() {}, remove() {}},
    setAttribute() {}, focus() {},
    addEventListener(type, fn) { (el._on[type] = el._on[type] || []).push(fn); },
    fire(type) { (el._on[type] || []).forEach(fn => fn({currentTarget: el, target: el, preventDefault() {}})); },
  };
  el.firstElementChild = {setAttribute() {}, firstElementChild: {setAttribute() {}}};
  el.lastElementChild = {textContent: ''};
  return el;
}
const els = {};
const byId = id => (els[id] = els[id] || element(id));
const radios = ['Problem', 'Idea'].map(v => Object.assign(element('rp-kind-' + v), {value: v, checked: v === 'Problem'}));
const document = {
  getElementById: byId,
  querySelectorAll(sel) { return sel.indexOf('rp-kind') >= 0 ? radios : []; },
  querySelector() { return null; },
};

const out = [];
const seen = {build: null};
const handlers = {};
const api = {report: {
  build(t) { seen.build = t; return Promise.resolve({ok: false, error: {text: 'fake'}}); },
  set_note(note, contact) { out.push({note, trigger: seen.build, radios: radios.filter(r => r.checked).map(r => r.value)}); return Promise.resolve({ok: false}); },
  send() { return Promise.resolve({ok: false}); },
  toggle() { return Promise.resolve({ok: false}); },
}};
const ggl = {
  ready: Promise.resolve(api),
  on(name, fn) { handlers[name] = fn; },
  emit() {}, go() {},
  t(key) { return key; },
  act(btn, fn) { return Promise.resolve().then(fn); },
};
const context = {document, ggl, window: {open() {}}, navigator: {clipboard: {writeText: () => Promise.resolve()}},
                 setTimeout: () => 0, clearTimeout() {}, console, Promise};
vm.createContext(context);
vm.runInContext(m[1], context);

const ticks = () => new Promise(r => setImmediate(r));
(async () => {
  for (let i = 0; i < 5; i++) await ticks();
  byId('rp-contact').value = 'tester@example.org';
  for (const s of steps) {
    if (s.open) handlers.report_open(s.open);
    if (s.click) radios.forEach(r => { r.checked = r.value === s.click; if (r.checked) r.fire('change'); });
    if (s.append) byId('rp-text').value += s.append;     // the person types after the automatic text
    if (s.send) byId('rp-send').fire('click');
    for (let i = 0; i < 10; i++) await ticks();
  }
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(String(e && e.stack || e)); process.exit(1); });
