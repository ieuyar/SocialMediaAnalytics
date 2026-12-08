// A tiny runtime for the dashboard: loads the CSVs, keeps the filters in the address bar,
// and redraws every [data-draw] element when the data or the filters change.
// app.js registers calcs (derived tables) and draws (functions that fill one element).
(() => {
  const SOURCES = { posts: 'data/dashboard_data.csv', followers: 'data/followers_history.csv' };
  const DEFAULTS = {};
  const sources = {};   // name -> {status, data, error}
  const calcs = {};     // name -> {inputs, fn}
  const draws = {};     // name -> fn(el)
  const dataCbs = [];
  let params = {};
  let cache = {};

  // Filters live in the address bar (#platform=Facebook&year=2025), so a view can be bookmarked.
  const readHash = () => {
    const h = location.hash.replace(/^#/, '');
    const legacy = { instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok', threads: 'Threads', youtube: 'YouTube', overview: '' };
    if (h in legacy) return legacy[h] ? { platform: legacy[h] } : {};
    const out = {};
    for (const [k, v] of new URLSearchParams(h)) if (v) out[k] = v;
    return out;
  };
  const writeHash = () => {
    const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    history.replaceState(null, '', s ? '#' + s : location.pathname + location.search);
  };

  // RFC 4180 CSV: quoted cells, doubled quotes, newlines inside quotes.
  const parseCSV = (text) => {
    text = text.replace(/^﻿/, '').replace(/\r/g, '');
    const out = []; let row = [], cell = '', q = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (q) { if (c === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += c; }
      else if (c === '"') q = true;
      else if (c === ',') { row.push(cell); cell = ''; }
      else if (c === '\n') { row.push(cell); out.push(row); row = []; cell = ''; }
      else cell += c;
    }
    if (cell !== '' || row.length) { row.push(cell); out.push(row); }
    const columns = (out.shift() || []).map((h) => h.trim());
    return out.filter((r) => r.length > 1)
      .map((r) => Object.fromEntries(columns.map((h, i) => [h, r[i] === undefined || r[i] === '' ? null : r[i]])));
  };

  const get = (name) => {
    if (sources[name]) return sources[name];
    if (cache[name]) return cache[name];
    const c = calcs[name];
    if (!c) return { status: 'error', error: 'Unknown data: ' + name };
    const ins = c.inputs.map(get);
    let res;
    if (ins.some((d) => d.status === 'error')) res = { status: 'error', error: ins.find((d) => d.status === 'error').error };
    else if (ins.some((d) => d.status !== 'ok')) res = { status: 'loading' };
    else {
      try { res = { status: 'ok', data: c.fn(...ins.map((d) => d.data)) }; }
      catch (e) { console.error(name, e); res = { status: 'error', error: String(e) }; }
    }
    cache[name] = res;
    return res;
  };

  let pending = false;
  const render = () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      cache = {};
      dataCbs.forEach((cb) => { try { cb(); } catch (e) { console.error(e); } });
      document.querySelectorAll('[data-draw]').forEach((el) => {
        const fn = draws[el.dataset.draw];
        // Skip hidden parts and collapsed sections (their summary line still draws).
        if (!fn || el.closest('[hidden]') || (el.closest('details:not([open])') && !el.closest('summary'))) return;
        try { fn(el); } catch (e) { console.error(el.dataset.draw, e); }
      });
    });
  };

  window.dash = {
    colors: ['var(--accent-1)', 'var(--accent-2)', '#7a9a5b', 'var(--accent-1)'],
    calc: (name, spec) => { calcs[name] = spec; },
    draw: (name, fn) => { draws[name] = fn; },
    data: get,
    params: () => ({ ...DEFAULTS, ...params }),
    setParams: (o) => {
      params = { ...params, ...o };
      for (const k of Object.keys(params)) if (params[k] === '' || params[k] == null) delete params[k];
      writeHash(); render();
    },
    // Reset clears the filters but stays on the current tab.
    resetParams: () => { params = params.platform ? { platform: params.platform } : {}; writeHash(); render(); },
    onData: (cb) => dataCbs.push(cb),
    setLink: () => {},
    render
  };

  params = readHash();
  window.addEventListener('hashchange', () => { params = readHash(); render(); });
  let resizeTimer = null;
  window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(render, 150); });

  for (const [name, url] of Object.entries(SOURCES)) {
    sources[name] = { status: 'loading' };
    fetch(url, { cache: 'no-store' })
      .then((r) => { if (!r.ok) throw new Error(`${url.split('/').pop()}: ${r.status} ${r.statusText}`); return r.text(); })
      .then((t) => { sources[name] = { status: 'ok', data: parseCSV(t) }; })
      .catch((e) => {
        sources[name] = { status: 'error', error: e.message };
        const box = document.getElementById('load-error');
        if (box) {
          box.hidden = false;
          box.textContent = `Couldn't read ${url.split('/').pop()}. Run ./run_sync.sh (or python3 build_dashboard_data.py) so it exists in your STATS_DIR, then reload. (${e.message})`;
        }
      })
      .finally(render);
  }
  document.addEventListener('DOMContentLoaded', render);
  // Opening a collapsed section draws what's inside it.
  document.addEventListener('toggle', (e) => { if (e.target.open) render(); }, true);
})();
