/* iLit usage record (browser side). Added to every full page by backend/bug_report.py, next to the Report a bug script.
 * It does nothing unless the person said yes on the sign-in page (the ilit_usage=1 cookie). It sends to /usage/event on this
 * site only, never to another site, and the site keeps it on its own computer (see backend/usage_log.py).
 *
 * Sent: page loads (browser, window size, load times), time on the page, clicks (the name of the button or link, never what
 * is typed in a box), page errors, and requests that never reached the site. At most 300 events per page load.
 */
(function () {
  'use strict';
  if (window.__ilitUsage) return;
  window.__ilitUsage = true;
  if (!/(?:^|;\s*)ilit_usage=1(?:;|$)/.test(document.cookie)) return;

  var URL_EVENT = '/usage/event';
  var MAX_PER_PAGE = 300;
  var queue = [];
  var sent = 0;
  var timer = null;
  var started = Date.now();

  function clip(value, max) {
    var text = value === null || value === undefined ? '' : String(value);
    return text.length > max ? text.slice(0, max) + '\u2026' : text;
  }
  function safe(fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
  }
  function flush() {
    clearTimeout(timer);
    timer = null;
    while (queue.length) {
      var batch = queue.splice(0, 50);
      sent += batch.length;
      var body = JSON.stringify({ events: batch });
      var done = safe(function () { return navigator.sendBeacon && navigator.sendBeacon(URL_EVENT, new Blob([body], { type: 'application/json' })); }, false);
      if (!done) {
        safe(function () {
          fetch(URL_EVENT, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body, keepalive: true, credentials: 'same-origin' }).catch(function () {});
        });
      }
    }
  }
  function add(event) {
    if (sent + queue.length >= MAX_PER_PAGE) return;
    event.path = location.pathname;
    event.at = new Date().toISOString();
    queue.push(event);
    if (queue.length >= 20) flush();
    else if (!timer) timer = setTimeout(flush, 8000);
  }

  // page load: browser, window, timings
  window.addEventListener('load', function () {
    setTimeout(function () {
      var nav = safe(function () { return performance.getEntriesByType('navigation')[0]; }, null);
      var ref = safe(function () { return document.referrer ? new URL(document.referrer).pathname : ''; }, '');
      add({
        type: 'page', title: clip(document.title, 200), ref: ref, ua: clip(navigator.userAgent, 300),
        vw: innerWidth, vh: innerHeight, sw: screen.width, sh: screen.height, lang: navigator.language,
        tz: safe(function () { return Intl.DateTimeFormat().resolvedOptions().timeZone; }, null),
        load_ms: nav ? Math.round(nav.loadEventStart) : null,
        dom_ms: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
        ttfb_ms: nav ? Math.round(nav.responseStart) : null
      });
    }, 0);
  });

  // clicks: what was pressed, by name. Never the value of a box.
  var CLICKABLE = 'a, button, summary, select, input[type=button], input[type=submit], input[type=checkbox], input[type=radio], [role=button], [role=tab], [role=menuitem], [role=link]';
  function selector(el) {
    var part = el.tagName.toLowerCase();
    if (el.id) return part + '#' + clip(el.id, 60);
    var cls = (typeof el.className === 'string' ? el.className : '').split(/\s+/).filter(Boolean).slice(0, 2).join('.');
    return clip(cls ? part + '.' + cls : part, 100);
  }
  document.addEventListener('click', function (e) {
    safe(function () {
      var el = e.target && e.target.closest ? e.target.closest(CLICKABLE) : null;
      if (!el) return;
      var tag = el.tagName.toLowerCase();
      var isBox = tag === 'select' || tag === 'input';
      var label = el.getAttribute('aria-label') || el.getAttribute('title') || (isBox ? (el.name || el.id || el.type || '') : (el.innerText || el.textContent || ''));
      var href = tag === 'a' ? safe(function () { var u = new URL(el.href, location.href); return u.origin === location.origin ? u.pathname + u.search : u.origin + u.pathname; }, '') : '';
      add({ type: 'click', tag: tag, sel: selector(el), label: clip(String(label).replace(/\s+/g, ' ').trim(), 80), url: clip(href, 300) });
    });
  }, true);

  // page errors
  window.addEventListener('error', function (e) {
    safe(function () {
      var target = e.target;
      if (target && target !== window && target.tagName) {
        add({ type: 'error', tag: target.tagName.toLowerCase(), message: 'resource did not load', url: clip(target.currentSrc || target.src || target.href, 300) });
      } else {
        add({ type: 'error', message: clip(e.message, 300), source: clip(e.filename, 200), line: e.lineno, column: e.colno });
      }
    });
  }, true);
  window.addEventListener('unhandledrejection', function (e) {
    safe(function () {
      var reason = e.reason;
      add({ type: 'error', tag: 'promise', message: clip(reason && reason.message ? reason.message : reason, 300) });
    });
  });
  var originalConsoleError = console.error;
  console.error = function () {
    var args = arguments;
    safe(function () {
      add({ type: 'error', tag: 'console.error', message: clip(Array.prototype.map.call(args, function (a) { return a && a.message ? a.message : String(a); }).join(' '), 300) });
    });
    return originalConsoleError.apply(console, arguments);
  };

  // requests that never reached the site (the site itself records the ones it answered)
  var originalFetch = window.fetch;
  if (originalFetch) {
    window.fetch = function (input, init) {
      var url = safe(function () { return typeof input === 'string' ? input : input.url; }, '');
      var where = safe(function () { var u = new URL(url, location.href); return u.origin === location.origin ? u.pathname : u.origin + u.pathname; }, clip(url, 200));
      if (where.indexOf(URL_EVENT) === 0) return originalFetch.apply(this, arguments);
      var method = safe(function () { return ((init && init.method) || (input && input.method) || 'GET').toUpperCase(); }, 'GET');
      return originalFetch.apply(this, arguments).catch(function (err) {
        add({ type: 'net', tag: method, url: clip(where, 300), error: clip(err && err.message, 120) });
        throw err;
      });
    };
  }

  // leaving the page: time spent, then send what is waiting
  var left = false;
  function leave() {
    if (left) return;
    left = true;
    add({ type: 'leave', dwell_ms: Date.now() - started });
    flush();
  }
  window.addEventListener('pagehide', leave);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') { flush(); }
  });
})();
