/* iLit "Report a bug": a floating button, a form, a screenshot taken in this browser, and the page details a report needs.
 * Added to every full page by backend/bug_report.py. Nothing here contacts any other site: the report goes to /feedback/report
 * on this site and is saved on the site's own computer. The screenshot library (html2canvas, MIT) is served from /vendor.
 *
 * Opens with: the "Report a bug" button, Alt+B, the ` key (when not typing in a box), and Shift + right click on the spot that is
 * wrong. A plain right click is never touched: the browser's own menu stays. Shift + right click again moves the mark and keeps the text.
 * A page can add its own details: window.iLitBugContext = function () { return { case_id: 123 }; }  (returned under "page_extra").
 */
(function () {
  'use strict';
  if (window.__ilitBug) return;
  window.__ilitBug = true;

  var REPORT_URL = '/feedback/report';
  var H2C_URL = '/vendor/html2canvas-1.4.1.min.js';
  var PREFS_KEY = 'ilitBugPrefs';
  var errors = [];
  var failed = [];

  function clip(value, max) {
    var text = value === null || value === undefined ? '' : String(value);
    return text.length > max ? text.slice(0, max) + '\u2026' : text;
  }
  function keep(list, item) {
    list.push(item);
    if (list.length > 12) list.shift();
  }
  function safe(fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
  }

  // ---- what the page has been doing: errors and failed requests (kept in memory, sent only with a report) ----
  safe(function () {
    window.addEventListener('error', function (e) {
      var target = e.target;
      if (target && target !== window && target.tagName) {
        keep(errors, { kind: 'resource', tag: target.tagName.toLowerCase(), url: clip(target.currentSrc || target.src || target.href, 300), at: new Date().toISOString() });
      } else {
        keep(errors, { kind: 'error', message: clip(e.message, 300), source: clip(e.filename, 200), line: e.lineno, column: e.colno, at: new Date().toISOString() });
      }
    }, true);
    window.addEventListener('unhandledrejection', function (e) {
      var reason = e.reason;
      keep(errors, { kind: 'promise', message: clip(reason && reason.message ? reason.message : reason, 300), at: new Date().toISOString() });
    });
    var originalError = console.error;
    console.error = function () {
      safe(function () {
        keep(errors, { kind: 'console.error', message: clip(Array.prototype.map.call(arguments, function (a) { return a && a.message ? a.message : String(a); }).join(' '), 300), at: new Date().toISOString() });
      });
      return originalError.apply(console, arguments);
    };
    var originalFetch = window.fetch;
    if (originalFetch) {
      window.fetch = function (input, init) {
        var url = safe(function () { return typeof input === 'string' ? input : input.url; }, '');
        var method = safe(function () { return ((init && init.method) || (input && input.method) || 'GET').toUpperCase(); }, 'GET');
        var where = safe(function () { var u = new URL(url, location.href); return u.origin === location.origin ? u.pathname + u.search : u.origin + u.pathname; }, clip(url, 200));
        if (where.indexOf(REPORT_URL) === 0) return originalFetch.apply(this, arguments);
        return originalFetch.apply(this, arguments).then(function (response) {
          if (!response.ok) keep(failed, { method: method, url: clip(where, 300), status: response.status, at: new Date().toISOString() });
          return response;
        }, function (err) {
          keep(failed, { method: method, url: clip(where, 300), error: clip(err && err.message, 120), at: new Date().toISOString() });
          throw err;
        });
      };
    }
  });

  // ---- reading the page: the element that was pointed at, what is open, what is typed in search boxes ----
  function cssPath(el) {
    var parts = [];
    for (var node = el, i = 0; node && node.nodeType === 1 && i < 7; node = node.parentElement, i++) {
      var part = node.tagName.toLowerCase();
      if (node.id) { parts.unshift(part + '#' + node.id); break; }
      var cls = (typeof node.className === 'string' ? node.className : '').split(/\s+/).filter(Boolean).slice(0, 2).join('.');
      if (cls) part += '.' + cls;
      parts.unshift(part);
    }
    return clip(parts.join(' > '), 400);
  }
  function describe(el) {
    if (!el || el.nodeType !== 1 || el === document.documentElement || el === document.body) return null;
    var rect = el.getBoundingClientRect();
    var style = getComputedStyle(el);
    return {
      tag: el.tagName.toLowerCase(), id: el.id || null,
      classes: clip(typeof el.className === 'string' ? el.className : '', 200),
      selector: cssPath(el),
      text: clip((el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim(), 200),
      href: el.getAttribute('href') ? clip(el.getAttribute('href'), 300) : null,
      role: el.getAttribute('role'), aria_label: el.getAttribute('aria-label'),
      rect: { x: Math.round(rect.left), y: Math.round(rect.top), w: Math.round(rect.width), h: Math.round(rect.height) },
      style: { color: style.color, background: style.backgroundColor, font: style.fontSize + ' ' + style.fontFamily.split(',')[0], display: style.display, position: style.position, visibility: style.visibility }
    };
  }
  function dataAttributes(el) {
    var found = {};
    for (var node = el, i = 0; node && node.nodeType === 1 && i < 10; node = node.parentElement, i++) {
      for (var a = 0; a < node.attributes.length; a++) {
        var attr = node.attributes[a];
        if (attr.name.indexOf('data-') === 0 && !(attr.name in found) && attr.value.length <= 200 && Object.keys(found).length < 25) found[attr.name] = attr.value;
      }
    }
    return found;
  }
  function visible(el) { return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length); }
  function fieldLabel(el) {
    var label = el.labels && el.labels[0] ? el.labels[0].innerText : '';
    return clip(label || el.getAttribute('aria-label') || el.placeholder || el.name || el.id || el.type, 80);
  }
  function fields() {
    var out = [];
    var list = document.querySelectorAll('input, select');
    for (var i = 0; i < list.length && out.length < 30; i++) {
      var el = list[i];
      if (!visible(el) || /^(password|hidden|file|submit|button|image|reset)$/.test(el.type)) continue;
      if (/password/i.test(el.autocomplete || '')) continue;
      if (el.type === 'checkbox' || el.type === 'radio') {
        if (el.checked) out.push({ field: fieldLabel(el), checked: true });
      } else if (el.value) {
        var shown = el.tagName === 'SELECT' && el.selectedOptions[0] ? el.selectedOptions[0].text : el.value;
        out.push({ field: fieldLabel(el), value: clip(shown, 200) });
      }
    }
    return out;
  }
  function texts(selector, max, size) {
    var out = [];
    var list = document.querySelectorAll(selector);
    for (var i = 0; i < list.length && out.length < max; i++) {
      if (!visible(list[i])) continue;
      var t = (list[i].innerText || '').replace(/\s+/g, ' ').trim();
      if (t && out.indexOf(clip(t, size)) < 0) out.push(clip(t, size));
    }
    return out;
  }
  function gather(target, point, skipSelection) {
    var doc = document.documentElement;
    var selection = skipSelection ? '' : safe(function () { return clip(String(getSelection()), 1000); }, '');
    return {
      url: clip(location.href, 1200), path: location.pathname, title: clip(document.title, 200),
      client_time: new Date().toISOString(),
      time_zone: safe(function () { return Intl.DateTimeFormat().resolvedOptions().timeZone; }, null),
      language: navigator.language, user_agent: clip(navigator.userAgent, 300),
      viewport: { w: innerWidth, h: innerHeight }, screen: { w: screen.width, h: screen.height }, pixel_ratio: window.devicePixelRatio,
      scroll: { x: Math.round(scrollX), y: Math.round(scrollY), page_height: doc.scrollHeight, page_width: doc.scrollWidth },
      online: navigator.onLine,
      point: point || null,
      element: safe(function () { return describe(target); }, null),
      data_attributes: safe(function () { return target ? dataAttributes(target) : {}; }, {}),
      selected_text: selection,
      headings: safe(function () { return texts('h1, h2', 6, 120); }, []),
      open_tabs: safe(function () { return texts('[aria-selected="true"], [role="tab"].active, .tab.active, button.active, a.active', 10, 60); }, []),
      form_fields: safe(fields, []),
      page_extra: safe(function () { return typeof window.iLitBugContext === 'function' ? JSON.parse(JSON.stringify(window.iLitBugContext())) : null; }, null),
      recent_errors: errors.slice(), recent_failed_requests: failed.slice()
    };
  }

  // ---- screenshot: what this page shows right now, with a red mark at the spot that was pointed at ----
  var h2cPromise = null;
  function loadH2c() {
    if (window.html2canvas) return Promise.resolve(window.html2canvas);
    if (!h2cPromise) {
      h2cPromise = new Promise(function (resolve, reject) {
        var s = document.createElement('script');
        s.src = H2C_URL; s.onload = function () { resolve(window.html2canvas); };
        s.onerror = function () { h2cPromise = null; reject(new Error('screenshot library did not load')); };
        document.head.appendChild(s);
      });
    }
    return h2cPromise;
  }
  function withTimeout(promise, ms) {
    return new Promise(function (resolve, reject) {
      var timer = setTimeout(function () { reject(new Error('timeout')); }, ms);
      promise.then(function (v) { clearTimeout(timer); resolve(v); }, function (e) { clearTimeout(timer); reject(e); });
    });
  }
  function takeScreenshot(point, target) {
    var rect = safe(function () { var d = describe(target); return d && d.rect; }, null);
    return withTimeout(loadH2c().then(function (h2c) {
      return h2c(document.documentElement, {
        x: scrollX, y: scrollY, width: innerWidth, height: innerHeight, windowWidth: innerWidth, windowHeight: innerHeight,
        scale: 1, logging: false, useCORS: false, allowTaint: false,
        ignoreElements: function (el) { return el.id === 'ilit-bug-host'; }
      });
    }).then(function (canvas) {
      var g = canvas.getContext('2d');
      g.lineWidth = 3; g.strokeStyle = '#d11a2a';
      if (rect && rect.w > 0 && rect.h > 0 && rect.w < innerWidth && rect.h < innerHeight) { g.setLineDash([8, 5]); g.strokeRect(rect.x, rect.y, rect.w, rect.h); g.setLineDash([]); }
      if (point) {
        g.beginPath(); g.arc(point.x, point.y, 14, 0, Math.PI * 2); g.stroke();
        g.beginPath(); g.moveTo(point.x - 22, point.y); g.lineTo(point.x + 22, point.y); g.moveTo(point.x, point.y - 22); g.lineTo(point.x, point.y + 22); g.stroke();
      }
      var png = canvas.toDataURL('image/png');
      if (png.length < 2500000) return png;
      var jpg = canvas.toDataURL('image/jpeg', 0.8);
      return jpg.length < 2500000 ? jpg : canvas.toDataURL('image/jpeg', 0.5);
    }), 20000);
  }

  // ---- the form (in a shadow root, so the page's own styles cannot change it) ----
  var host = document.createElement('div');
  host.id = 'ilit-bug-host';
  host.setAttribute('data-html2canvas-ignore', 'true');
  var root = host.attachShadow({ mode: 'open' });
  root.innerHTML =
    '<style>' +
    ':host{all:initial}*{box-sizing:border-box}' +
    '.fab{position:fixed;right:0;top:45%;writing-mode:vertical-rl;z-index:2147483646;width:30px;padding:14px 0;border:1px solid #8795a3;border-right:0;border-radius:4px 0 0 4px;background:#fff;color:#1c2630;font:600 16px "IBM Plex Sans",system-ui,sans-serif;cursor:pointer}' +
    '.fab:hover,.fab:focus-visible{background:#1b4f8f;border-color:#1b4f8f;color:#fff}' +
    '.panel{position:fixed;right:48px;top:30%;max-height:calc(100vh - 72px);overflow:auto;z-index:2147483647;width:min(350px,calc(100vw - 62px));padding:10px 12px 12px;background:#fff;color:#1c2630;border:1px solid #8795a3;border-radius:2px;font:16px/1.4 "IBM Plex Sans",system-ui,sans-serif}' +
    '.panel[hidden],.fab[hidden]{display:none}' +
    '.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-weight:700}.x{border:0;background:none;font:700 20px/1 system-ui;color:#1c2630;cursor:pointer;padding:0 2px}' +
    '.mark{margin:0 0 6px;padding:2px 6px;background:#fde8e8;border:1px solid #d11a2a;border-radius:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}' +
    'textarea{display:block;width:100%;min-height:96px;padding:6px 8px;border:1px solid #1c2630;border-radius:4px;background:#fff;color:#1c2630;font:inherit;resize:vertical}' +
    '.row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:8px}.row label{display:flex;align-items:center;gap:6px;cursor:pointer}' +
    'button.go{height:36px;padding:0 16px;border:1px solid #1b4f8f;border-radius:2px;background:#1b4f8f;color:#ffffff;font:600 16px "IBM Plex Sans",system-ui;cursor:pointer}button.go:disabled{opacity:.55;cursor:default}' +
    '.hint{margin-top:8px}.status{margin-top:6px;font-weight:700}.status:empty{display:none}.err{color:#8a2d16}' +
    '@media(max-width:760px){.fab{top:auto;bottom:12px;writing-mode:horizontal-tb;width:auto;height:36px;padding:0 12px}.panel{top:auto;bottom:56px;right:8px;width:calc(100vw - 16px)}}' +
    '@media print{.fab,.panel{display:none}}' +
    '</style>' +
    '<button class="fab" type="button" title="Report a bug (Alt+B)" aria-keyshortcuts="Alt+B">Report a bug</button>' +
    '<div class="panel" role="dialog" aria-label="Report a bug" hidden>' +
    '<div class="top"><span>Report a bug</span><button class="x" type="button" aria-label="Close">\u00d7</button></div>' +
    '<div class="mark" hidden></div>' +
    '<textarea id="d" maxlength="5000" placeholder="What is wrong?" aria-label="What is wrong?"></textarea>' +
    '<div class="row"><label><input id="s" type="checkbox" checked>Screenshot</label><button class="go" type="button">Send</button></div>' +
    '<div class="hint">(Shift + right click again to point at the issue you are reporting)</div>' +
    '<div class="status" role="status" aria-live="polite"></div>' +
    '</div>';

  var $ = function (sel) { return root.querySelector(sel); };
  var fab = $('.fab'), panel = $('.panel'), markBox = $('.mark'), desc = $('#d');
  var shotBox = $('#s'), status = $('.status'), go = $('.go');
  var state = { context: null, screenshot: null, shotPromise: null, ticket: 0 };

  function prefs() { return safe(function () { return JSON.parse(localStorage.getItem(PREFS_KEY)) || {}; }, {}); }
  function savePrefs(p) { safe(function () { localStorage.setItem(PREFS_KEY, JSON.stringify(p)); }); }
  function say(text, isError) { status.textContent = text; status.className = 'status' + (isError ? ' err' : ''); }

  function open(point, target, skipSelection) {
    var ticket = ++state.ticket;
    state.context = gather(target, point, skipSelection);
    state.screenshot = null;
    go.disabled = false;   // a report sent earlier leaves Send switched off until the form is opened again
    say('');
    if (point) {
      var el = state.context.element;
      markBox.hidden = false;
      markBox.textContent = 'Marked: ' + (el ? (el.text ? '\u201c' + clip(el.text, 60) + '\u201d' : '<' + el.tag + '>') : 'spot ' + point.x + ', ' + point.y);
    } else markBox.hidden = true;
    panel.hidden = false;
    desc.focus();
    // The screenshot is taken while the person types; Send waits for it if it is not ready.
    state.shotPromise = takeScreenshot(point, target).then(function (url) {
      if (ticket === state.ticket) state.screenshot = url;
    }, function () {
      if (ticket === state.ticket) { state.screenshot = null; if (!panel.hidden) say('No screenshot could be taken; the report will go without it.'); }
    });
  }
  function close() { panel.hidden = true; state.ticket++; go.disabled = false; }

  function send() {
    var text = desc.value.trim();
    if (!text) { say('Type what is wrong first.', true); desc.focus(); return; }
    go.disabled = true; say('Sending\u2026');
    var wait = shotBox.checked && state.shotPromise ? state.shotPromise : Promise.resolve();
    wait.then(function () {
      var body = JSON.stringify({ description: text, context: state.context, screenshot: shotBox.checked ? state.screenshot : null });
      return fetch(REPORT_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body, credentials: 'same-origin' });
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) { return { status: r.status, data: data }; });
    }).then(function (res) {
      if (res.status === 200 && res.data.ok) {
        say('Sent. Thank you.');
        desc.value = ''; setTimeout(function () { if (status.textContent.indexOf('Sent') === 0) close(); }, 1500);
      } else if (res.status === 401) {
        say('Your sign-in has ended. Sign in in another tab, then press Send.', true); go.disabled = false;
      } else {
        say(res.data.detail || ('Not sent (error ' + res.status + ').'), true); go.disabled = false;
      }
    }, function () { say('Not sent. Check your connection and try again.', true); go.disabled = false; });
  }

  fab.addEventListener('click', function () { if (panel.hidden) open(null, null); else close(); });
  $('.x').addEventListener('click', close);
  go.addEventListener('click', send);

  function typing(el) {
    return !!el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);
  }
  // Keys typed in the form stay in the form: the page's own shortcuts (the reader's n and p, for example) never see them.
  // Stopping the event does not stop the letter from being typed. This listener is on the window in the capture phase and is the first one added,
  // so it runs before the page's own key handlers.
  ['keydown', 'keyup', 'keypress'].forEach(function (type) {
    window.addEventListener(type, function (e) {
      if (e.composedPath().indexOf(host) >= 0) {
        e.stopImmediatePropagation();
        if (type === 'keydown' && e.key === 'Escape') close();
        return;
      }
      if (type !== 'keydown') return;
      if (e.key === 'Escape' && !panel.hidden) { close(); return; }
      if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code === 'KeyB') { e.preventDefault(); open(null, null); return; }
      if (e.code === 'Backquote' && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && !typing(document.activeElement) && !typing(e.composedPath()[0])) {
        e.preventDefault(); open(null, null);
      }
    }, true);
  });
  document.addEventListener('contextmenu', function (e) {
    if (e.composedPath().indexOf(host) >= 0) return;
    if (!e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;   // only Shift + right click; a plain right click keeps the browser's menu
    e.preventDefault();
    open({ x: e.clientX, y: e.clientY }, e.target, e.shiftKey);   // Shift + click makes the browser select text, so that selection is not the person's
  }, true);

  function mount() { if (!document.getElementById('ilit-bug-host')) document.body.appendChild(host); }
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
})();
