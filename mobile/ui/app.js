/* Shramko Goggles Link Mobile: prototype UI logic (AGPL-3.0-or-later).
 * No framework, no build step, no network except the links a person presses. It reads i18n/<lang>.json and
 * ecosystem.json next to index.html; opened from disk (file://) most browsers block those reads, so the English
 * text in index.html stays and the project list asks for a local server (see README.md).
 * Hash routes: #/connect #/stream #/projects #/build #/help #/about. URL options: ?lang=en|pl|uk|ru, ?audit=1
 * (writes a layout self-check into <meta name="ggl-audit">, used by the screenshot script and contributors).
 * The prototype streams nothing and touches no USB device. */
(function () {
  'use strict';
  var LANGS = ['en', 'pl', 'uk', 'ru'];
  var ROUTES = ['connect', 'stream', 'projects', 'build', 'help', 'about'];
  var STORE = 'ggl-mobile-prototype';
  var STATUS_TONE = {released: 'good', beta: 'accent', alpha: 'warn', experimental: 'warn', community: 'accent',
    in_development: 'warn', research: 'warn', prototype: 'warn', not_supported: 'muted', open: 'good'};
  var params = new URLSearchParams(location.search);
  var fallback = {};      // the English text written in index.html, by key
  var strings = {};       // the chosen language
  var english = {};       // en.json (dynamic texts when the chosen language misses a key)
  var ecosystem = null;
  var settings = load();

  function load() {
    try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch (e) { return {}; }
  }
  function save() {
    try { localStorage.setItem(STORE, JSON.stringify(settings)); } catch (e) { /* private mode: keep in memory */ }
  }
  function t(key) {
    return strings[key] || english[key] || fallback[key] || key;
  }
  function getJSON(path) {
    return fetch(path, {cache: 'no-cache'}).then(function (r) {
      if (!r.ok) { throw new Error(path + ' ' + r.status); }
      return r.json();
    });
  }
  function pickLang() {
    var asked = params.get('lang') || settings.lang;
    if (LANGS.indexOf(asked) >= 0) { return asked; }
    var nav = (navigator.language || 'en').slice(0, 2).toLowerCase();
    return LANGS.indexOf(nav) >= 0 ? nav : 'en';
  }

  function applyTexts() {
    document.querySelectorAll('[data-i18n]').forEach(function (el) {
      el.textContent = t(el.getAttribute('data-i18n'));
    });
    document.querySelectorAll('[data-i18n-aria]').forEach(function (el) {
      el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria')));
    });
    document.title = t('app.name') + ' (' + t('status.prototype') + ')';
    summary();
    renderProjects();
  }
  function setLang(lang) {
    settings.lang = lang; save();
    document.documentElement.lang = lang;
    document.getElementById('lang-pick').value = lang;
    var wanted = lang === 'en' ? Promise.resolve(english) : getJSON('i18n/' + lang + '.json');
    return wanted.then(function (s) { strings = s; }, function () { strings = {}; }).then(applyTexts);
  }
  function setTheme(theme) {
    settings.theme = theme === 'system' ? 'system' : 'dark'; save();
    document.documentElement.classList.toggle('follow-system', settings.theme === 'system');
    document.getElementById('theme-pick').value = settings.theme;
  }

  /* routes */
  function route() {
    var name = (location.hash.match(/^#\/([a-z]+)/) || [])[1];
    if (ROUTES.indexOf(name) < 0) { name = 'connect'; }
    ROUTES.forEach(function (r) {
      document.getElementById('scr-' + r).classList.toggle('on', r === name);
    });
    document.querySelectorAll('[data-route]').forEach(function (a) {
      if (a.getAttribute('data-route') === name) { a.setAttribute('aria-current', 'page'); }
      else { a.removeAttribute('aria-current'); }
    });
    window.scrollTo(0, 0);
    return name;
  }
  function onHash() {
    var name = route();
    var h = document.getElementById('h-' + name);
    if (h) { h.focus({preventScroll: true}); }
  }

  /* connect: the path, the goggles and the status line */
  function bindChoices() {
    ['path', 'goggles', 'preset'].forEach(function (group) {
      var saved = settings[group] || {path: 'b', goggles: 'g3', preset: 'balanced'}[group];
      document.querySelectorAll('input[name="' + group + '"]').forEach(function (input) {
        input.checked = input.value === saved;
        input.addEventListener('change', function () {
          settings[group] = input.value; save(); summary();
        });
      });
    });
  }
  function summary() {
    var path = document.querySelector('input[name="path"]:checked');
    var gog = document.querySelector('input[name="goggles"]:checked');
    document.getElementById('path-b-steps').hidden = !(path && path.value === 'b');
    var parts = [];
    if (path) { parts.push(t('connect.' + path.value + '_title')); }
    if (gog) { parts.push(t('connect.' + gog.value)); }
    document.getElementById('pick-summary').textContent = parts.join(' · ');
  }

  /* projects: cards from ecosystem.json (the same file every app of the family is meant to read) */
  function local(value) {
    if (!value || typeof value === 'string') { return value || ''; }
    return value[settings.lang] || value.en || '';
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (text) { e.textContent = text; }
    return e;
  }
  function linkBtn(href, label, primary) {
    var a = el('a', 'btn ' + (primary ? 'primary' : 'ghost'));
    a.href = href;
    if (/^https:/.test(href)) { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
    a.appendChild(el('span', '', label));
    return a;
  }
  function renderProjects() {
    var box = document.getElementById('proj-list');
    if (!ecosystem) { return; }
    box.textContent = '';
    ecosystem.projects.forEach(function (p) {
      var card = el('article', 'card proj' + (p.self ? ' self' : ''));
      var head = el('div', 'head');
      head.appendChild(el('h2', '', local(p.name)));
      head.appendChild(el('span', 'badge ' + (STATUS_TONE[p.status] || 'muted'),
        p.self ? t('projects.this_app') : t('status.' + p.status)));
      card.appendChild(head);
      card.appendChild(el('p', 'line', local(p.line)));
      if (p.author) { card.appendChild(el('p', 'by', t('projects.by') + ' @' + p.author)); }
      if (p.platforms && p.platforms.length) {
        var chips = el('ul', 'chips');
        chips.setAttribute('aria-label', t('projects.platforms'));
        p.platforms.forEach(function (pl) {
          var li = el('li', '', t('platform.' + pl.id) + ' ');
          li.appendChild(el('small', '', t('status.' + pl.status)));
          chips.appendChild(li);
        });
        card.appendChild(chips);
      }
      if (p.features && p.features.length) {
        var ul = el('ul', 'feat');
        p.features.forEach(function (f) { ul.appendChild(el('li', '', local(f))); });
        card.appendChild(ul);
      }
      var acts = el('div', 'acts');
      if (p.url) { acts.appendChild(linkBtn(p.url, t('projects.open'), false)); }
      if (p.join && p.join.url) { acts.appendChild(linkBtn(p.join.url, local(p.join.text) || t('projects.join'), true)); }
      card.appendChild(acts);
      box.appendChild(card);
    });
  }
  function projectsOffline() {
    document.getElementById('proj-list').hidden = true;
    document.getElementById('proj-offline').hidden = false;
  }

  /* links not posted yet (ISSUE:<slug>, TODO:<what>): a calm note instead of a broken page */
  var toastTimer = 0;
  function toast(text) {
    var box = document.getElementById('toast');
    box.textContent = text; box.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { box.hidden = true; }, 3500);
  }
  document.addEventListener('click', function (ev) {
    var a = ev.target.closest && ev.target.closest('a[href]');
    if (a && /^(ISSUE|TODO):/.test(a.getAttribute('href'))) { ev.preventDefault(); toast(t('toast.token')); }
  });

  /* ?audit=1: a layout self-check for 360-430 px phones (no network, nothing sent) */
  function audit() {
    var w = window.innerWidth, out = {width: w, height: document.documentElement.scrollHeight,
      overflow: document.documentElement.scrollWidth - w, wide: [], clipped: [], small: [], noname: [], missing: []};
    function name(e) { return e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') +
      (e.getAttribute('data-i18n') ? '[' + e.getAttribute('data-i18n') + ']' : '') +
      (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : ''); }
    function shown(e) { return e.getClientRects().length > 0; }
    document.querySelectorAll('body *').forEach(function (e) {
      if (!shown(e) || e.closest('.sprite')) { return; }
      var r = e.getBoundingClientRect();
      if (r.right > w + 1 || r.left < -1) { out.wide.push(name(e)); }
      var cs = getComputedStyle(e);
      if (cs.overflowX !== 'visible' && e.scrollWidth > e.clientWidth + 1 && e.tagName !== 'MAIN') { out.clipped.push(name(e)); }
    });
    document.querySelectorAll('.btn,.tabbar a,.iconbtn,select,.choice,.seg label,.tasks a,.more').forEach(function (e) {
      if (!shown(e)) { return; }
      var r = e.getBoundingClientRect();
      if (r.height < 47.5 || r.width < 47.5) { out.small.push(name(e) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height)); }
    });
    document.querySelectorAll('a,button,select').forEach(function (e) {
      if (shown(e) && !e.textContent.trim() && !e.getAttribute('aria-label')) { out.noname.push(name(e)); }
    });
    document.querySelectorAll('[data-i18n]').forEach(function (e) {
      var k = e.getAttribute('data-i18n');
      if (settings.lang !== 'en' && !strings[k]) { out.missing.push(k); }
    });
    out.wide = out.wide.slice(0, 8); out.clipped = out.clipped.slice(0, 8);
    var m = document.createElement('meta');
    m.name = 'ggl-audit'; m.content = JSON.stringify(out);
    document.head.appendChild(m);
    if (window.parent !== window) { window.parent.postMessage({gglAudit: m.content}, '*'); }   // a phone-sized frame
  }

  function start() {
    document.querySelectorAll('[data-i18n]').forEach(function (e) {
      fallback[e.getAttribute('data-i18n')] = e.textContent;
    });
    if (params.get('theme')) { settings.theme = params.get('theme'); }
    setTheme(settings.theme);
    bindChoices();
    route();
    document.getElementById('lang-pick').addEventListener('change', function (ev) { setLang(ev.target.value); });
    document.getElementById('theme-pick').addEventListener('change', function (ev) { setTheme(ev.target.value); });
    window.addEventListener('hashchange', onHash);
    var lang = pickLang();
    var eco = getJSON('ecosystem.json').then(function (d) { ecosystem = d; }, projectsOffline);
    getJSON('i18n/en.json').then(function (s) { english = s; }, function () { english = {}; })
      .then(function () { return eco; })
      .then(function () { return setLang(lang); })
      .then(function () { if (params.has('audit')) { audit(); } });
  }
  start();
})();
