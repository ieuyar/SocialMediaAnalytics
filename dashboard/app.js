// Calculations and charts. The same logic as the Claude dashboard this was ported from.
window.SV = {
  // Each platform in its own brand color. Threads is black in its brand, so it uses the text color.
  BRAND: { Instagram: '#C13584', Facebook: '#1877F2', TikTok: '#1FB8B8', Threads: 'var(--color-fg)', YouTube: '#FF0000' },
  ORDER: ['Instagram', 'Facebook', 'TikTok', 'Threads', 'YouTube'],
  MONTHS_LONG: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
  MONTHS: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
  DAYS: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
  METRIC_NAMES: { views: 'Views', reach: 'Accounts reached', engagements: 'Engagements', likes: 'Likes & reactions', comments: 'Comments', shares: 'Shares', saves: 'Saves', follows: 'Follows', clicks: 'Clicks', posts: 'Posts' },
  num: (v) => { const n = Number(v); return v === null || v === '' || v === undefined || !isFinite(n) ? 0 : n; },
  has: (v) => v !== null && v !== '' && v !== undefined,
  short: (n) => Math.abs(n) >= 1000 ? d3.format('.3~s')(n).replace('G', 'B') : d3.format(',')(Math.round(n)),
  pct: (n) => d3.format('.2%')(n),
  NONE: 'Not tagged',
  countryName: (c) => c || SV.NONE,
  // Facebook counts post clicks (opening a photo, dragging a 360° photo, following a link) as engagement, so we do too.
  eng: (r) => SV.num(r.likes) + SV.num(r.comments) + SV.num(r.shares) + SV.num(r.saves) + (r.platform === 'Facebook' ? SV.num(r.link_clicks) : 0),
  match: (r, p) => (!p.platform || r.platform === p.platform) && (!p.content || r.content === p.content) &&
    (!p.format || r.format === p.format) && (!p.year || r.year === String(p.year)) && (!p.month || r.month === p.month) &&
    (!p.country || (p.country === '_none' ? !r.country : r.country === p.country)) &&
    (!p.q || String(r.caption || '').toLowerCase().includes(String(p.q).toLowerCase())),
  totals: (rows) => {
    // Engagement-rate base per row is the er_base column (see the notes at the bottom of the page).
    const withBase = rows.filter((r) => SV.num(r.er_base) > 0);
    const engR = d3.sum(withBase, SV.eng), baseR = d3.sum(withBase, (r) => SV.num(r.er_base));
    const withViews = rows.filter((r) => SV.has(r.views));
    const views = d3.sum(rows, (r) => SV.num(r.views));
    return {
      posts: rows.length, views,
      reach: d3.sum(rows, (r) => SV.num(r.reach)),
      engagements: d3.sum(rows, SV.eng),
      eng_rate: baseR ? engR / baseR : 0,
      likes: d3.sum(rows, (r) => SV.num(r.likes)), comments: d3.sum(rows, (r) => SV.num(r.comments)),
      shares: d3.sum(rows, (r) => SV.num(r.shares)), saves: d3.sum(rows, (r) => SV.num(r.saves)),
      follows: d3.sum(rows, (r) => SV.num(r.follows)),
      clicks: d3.sum(rows, (r) => SV.num(r.link_clicks)),
      avg_views: withViews.length ? Math.round(views / withViews.length) : 0
    };
  }
};

// Account name and handle for the title, from settings.env (DASHBOARD_NAME, DASHBOARD_HANDLE).
SV.info = {};
fetch('data/info.json', { cache: 'no-store' }).then((r) => r.ok ? r.json() : {}).catch(() => ({})).then((info) => {
  SV.info = info || {};
  SV.setTitle();
  // Your own platform icons, if you added any to dashboard/icons/: they replace the colored dots.
  for (const [platform, src] of Object.entries(SV.info.icons || {})) {
    const dot = document.querySelector(`#tabs .sv-tab[data-tab="${SV.ORDER.find((p) => p.toLowerCase() === platform)}"] .sv-dot`);
    if (!dot) continue;
    const img = new Image(); img.src = src; img.alt = ''; img.className = 'sv-icon'; img.dataset.platform = platform;
    dot.replaceWith(img);
  }
});

// "Etem Visuals - @ieuyar Instagram Analytics" on a platform tab, "... Social Media Analytics" on Overview.
SV.setTitle = () => {
  const who = [SV.info.name, SV.info.handle ? '@' + SV.info.handle : ''].filter(Boolean).join(' - ');
  const title = (who ? who + ' ' : '') + (dash.params().platform || 'Social Media') + ' Analytics';
  document.getElementById('title').textContent = title;
  document.title = title;
};

// ---------- Calculations ----------

dash.calc('kpi', { inputs: ['posts'], fn: (posts) => { const p = dash.params(); return [SV.totals(posts.filter((r) => SV.match(r, p)))]; } });

dash.calc('platforms', { inputs: ['posts'], fn: (posts) => SV.ORDER.filter((pl) => posts.some((r) => r.platform === pl)) });

dash.calc('followers_now', {
  inputs: ['followers'],
  fn: (followers) => {
    const p = dash.params();
    const latest = new Map();
    for (const r of followers) {
      if (p.platform && r.platform !== p.platform) continue;
      const old = latest.get(r.platform);
      if (!old || r.date >= old.date) latest.set(r.platform, r);
    }
    const rows = [...latest.values()];
    return [{ followers: d3.sum(rows, (r) => SV.num(r.followers)), platforms: rows.map((r) => r.platform).sort().join(', '), as_of: d3.max(rows, (r) => r.date) || '' }];
  }
});

dash.calc('followers_series', {
  inputs: ['followers'],
  fn: (followers) => {
    const p = dash.params();
    return followers.filter((r) => !p.platform || r.platform === p.platform)
      .map((r) => ({ platform: r.platform, date: r.date, followers: SV.num(r.followers) }))
      .sort((a, b) => a.date.localeCompare(b.date));
  }
});

SV.fbRows = (posts) => { const p = { ...dash.params(), platform: 'Facebook' }; return posts.filter((r) => SV.match(r, p)); };
SV.usd = (n) => n >= 1000 ? '$' + d3.format(',.0f')(n) : '$' + d3.format(',.2f')(n);

dash.calc('money', {
  inputs: ['posts'],
  fn: (posts) => {
    const rows = SV.fbRows(posts);
    const earning = rows.filter((r) => SV.num(r.earnings_usd) > 0);
    const earnings = d3.sum(rows, (r) => SV.num(r.earnings_usd));
    const views = d3.sum(earning, (r) => SV.num(r.views));
    const best = d3.greatest(earning, (r) => SV.num(r.earnings_usd));
    return [{ earnings: Math.round(earnings * 100) / 100, rpm: views ? Math.round(earnings / views * 1000 * 100) / 100 : 0,
      earning_posts: earning.length, best_post: best ? Math.round(SV.num(best.earnings_usd) * 100) / 100 : 0 }];
  }
});

dash.calc('money_by_month', {
  inputs: ['posts'],
  fn: (posts) => {
    const m = d3.rollup(SV.fbRows(posts), (rs) => d3.sum(rs, (r) => SV.num(r.earnings_usd)), (r) => r.year + '-' + r.month);
    return [...m].map(([period, earnings]) => ({ period, earnings: Math.round(earnings * 100) / 100 })).sort((a, b) => a.period.localeCompare(b.period));
  }
});

dash.calc('top_earning', {
  inputs: ['posts'],
  fn: (posts) => SV.fbRows(posts).filter((r) => SV.num(r.earnings_usd) > 0)
    .map((r) => ({ id: r.id, date: r.date, format: r.format, caption: r.caption, link: r.link, views: SV.num(r.views),
      earnings: SV.num(r.earnings_usd), rpm: SV.num(r.views) ? Math.round(SV.num(r.earnings_usd) / SV.num(r.views) * 1000 * 100) / 100 : 0 }))
    .sort((a, b) => b.earnings - a.earnings).slice(0, 15)
});

dash.calc('by_period', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    const metric = p.metric || 'views';
    const byMonth = !!p.year;
    const m = new Map();
    for (const r of posts.filter((r) => SV.match(r, p))) {
      const k = byMonth ? r.month : r.year;
      if (!m.has(k)) m.set(k, { period: k, Instagram: 0, Facebook: 0, TikTok: 0, Threads: 0, YouTube: 0, total: 0 });
      const v = metric === 'posts' ? 1 : metric === 'engagements' ? SV.eng(r) : SV.num(r[metric === 'clicks' ? 'link_clicks' : metric]);
      const o = m.get(k); if (r.platform in o) o[r.platform] += v; o.total += v;
    }
    return [...m.values()].sort((a, b) => a.period.localeCompare(b.period));
  }
});

dash.calc('by_format', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    return d3.rollups(posts.filter((r) => SV.match(r, p)), (rs) => ({ posts: rs.length, views: d3.sum(rs, (r) => SV.num(r.views)), avg_views: Math.round(d3.mean(rs, (r) => SV.num(r.views)) || 0) }), (r) => r.format)
      .map(([format, o]) => ({ format, ...o })).sort((a, b) => b.views - a.views);
  }
});

dash.calc('by_split', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    return d3.rollups(posts.filter((r) => SV.match(r, p)), (rs) => SV.totals(rs), (r) => r.platform + ' ' + r.content)
      .map(([key, o]) => ({ key, platform: key.split(' ')[0], content: key.split(' ')[1], ...o }))
      .sort((a, b) => b.views - a.views);
  }
});

dash.calc('by_weekday', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    const g = d3.group(posts.filter((r) => SV.match(r, p) && SV.has(r.views)), (r) => r.weekday);
    return SV.DAYS.map((d) => { const rs = g.get(d) || []; return { weekday: d, posts: rs.length, avg_views: rs.length ? Math.round(d3.mean(rs, (r) => SV.num(r.views))) : 0 }; });
  }
});

dash.calc('by_hour', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    const g = d3.group(posts.filter((r) => SV.match(r, p) && SV.has(r.views) && SV.has(r.hour)), (r) => Number(r.hour));
    return d3.range(24).map((h) => { const rs = g.get(h) || []; return { hour: String(h), posts: rs.length, avg_views: rs.length ? Math.round(d3.mean(rs, (r) => SV.num(r.views))) : 0 }; });
  }
});

dash.calc('by_country', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    return d3.rollups(posts.filter((r) => SV.match(r, p)), (rs) => ({ posts: rs.length, views: d3.sum(rs, (r) => SV.num(r.views)) }), (r) => r.country || '')
      .map(([country, o]) => ({ country: SV.countryName(country), ...o }))
      .sort((a, b) => (a.country === SV.NONE) - (b.country === SV.NONE) || b.views - a.views);
  }
});

SV.postRow = (r) => {
  const base = SV.num(r.er_base);
  // Time posted: HH:MM when the data has it, otherwise the hour.
  const time = r.time || (SV.has(r.hour) ? String(r.hour).padStart(2, '0') + ':00' : '');
  return { id: r.id, date: r.date, time, platform: r.platform, format: r.format, country: r.country || '', caption: r.caption, link: r.link,
    views: SV.num(r.views), reach: SV.num(r.reach), likes: SV.num(r.likes), comments: SV.num(r.comments), shares: SV.num(r.shares),
    saves: SV.num(r.saves), follows: SV.num(r.follows), clicks: SV.num(r.link_clicks), eng_rate: base > 0 ? SV.eng(r) / base : 0 };
};

dash.calc('all_posts', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    const sort = p.asort || 'date';
    const text = ['date', 'platform', 'format', 'country'].includes(sort);
    return posts.filter((r) => SV.match(r, p)).map(SV.postRow)
      .sort((a, b) => text ? (sort === 'date' ? (String(b.date) + b.time).localeCompare(String(a.date) + a.time) : String(a[sort] || '~').localeCompare(String(b[sort] || '~')) || String(b.date).localeCompare(String(a.date))) : b[sort] - a[sort]);
  }
});

dash.calc('top_posts', {
  inputs: ['posts'],
  fn: (posts) => {
    const p = dash.params();
    const sort = p.sort || 'views';
    return posts.filter((r) => SV.match(r, p)).map(SV.postRow).sort((a, b) => sort === 'date' ? (String(b.date) + b.time).localeCompare(String(a.date) + a.time) : b[sort] - a[sort]).slice(0, 50);
  }
});

// ---------- Helpers for drawing ----------

const svMsg = (el, text) => { el.replaceChildren(); const p = document.createElement('div'); p.className = 'sv-empty'; p.textContent = text; el.appendChild(p); };
const svReady = (el, d) => {
  if (d.status === 'ok') return true;
  svMsg(el, d.status === 'error' ? 'This chart couldn’t load.' : 'Loading…');
  return false;
};
const svTip = (el) => { const tip = document.createElement('div'); tip.className = 'sv-tip'; tip.hidden = true; el.appendChild(tip); return tip; };
const svShowTip = (el, tip, ev, title, lines) => {
  tip.replaceChildren();
  const t = document.createElement('div'); t.className = 't'; t.textContent = title; tip.appendChild(t);
  lines.forEach((s) => { const l = document.createElement('div'); l.textContent = s; tip.appendChild(l); });
  tip.hidden = false;
  const [px, py] = d3.pointer(ev, el);
  tip.style.left = Math.min(Math.max(0, px + 12), el.clientWidth - tip.offsetWidth) + 'px';
  tip.style.top = Math.max(0, py - 10) + 'px';
};
const svCaption = (td, r) => {
  const text = r.caption || '(no caption)';
  const box = document.createElement(r.link && /^https:\/\//.test(r.link) ? 'a' : 'span');
  if (box.tagName === 'A') { box.href = r.link; box.target = '_blank'; box.rel = 'noopener'; }
  box.className = 'clamp'; box.textContent = text; box.title = text;
  td.appendChild(box);
};
const svDate = (s) => s ? d3.utcFormat('%b %-d, %Y')(new Date(s + 'T00:00:00Z')) : '';

// Vertical bar chart. series: [{key, color}]; stacked when there are several.
const svColumns = (el, rows, xKey, series, xLabel, tipFn, aria, H, yFmt) => {
  el.replaceChildren();
  if (series.length > 1) {
    const legend = document.createElement('div'); legend.className = 'sv-legend';
    series.forEach((s) => { const sp = document.createElement('span'); sp.style.setProperty('--sw', s.color); sp.textContent = s.key; legend.appendChild(sp); });
    el.appendChild(legend);
  }
  const W = Math.max(el.clientWidth, 260), m = { t: 8, r: 8, b: 26, l: 40 };
  const tot = (r) => d3.sum(series, (s) => r[s.key]);
  const y = d3.scaleLinear().domain([0, d3.max(rows, tot) || 1]).nice().range([H - m.b, m.t]);
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H).attr('role', 'img').attr('aria-label', aria);
  const yAxis = svg.append('g').call(d3.axisLeft(y).ticks(4).tickFormat(yFmt || SV.short).tickSize(0));
  m.l = (d3.max(yAxis.selectAll('text').nodes(), (n) => n.getComputedTextLength()) || 30) + 10;
  yAxis.attr('transform', `translate(${m.l},0)`).call((g) => g.select('.domain').remove());
  svg.insert('g', ':first-child').attr('class', 'sv-gridline').attr('transform', `translate(${m.l},0)`)
    .call(d3.axisLeft(y).ticks(4).tickSize(-(W - m.l - m.r)).tickFormat('')).call((g) => g.select('.domain').remove());
  const x = d3.scaleBand().domain(rows.map((r) => r[xKey])).range([m.l, W - m.r]).padding(0.2);
  const step = Math.ceil(rows.length / Math.max(1, Math.floor((W - m.l) / 40)));
  svg.append('g').attr('transform', `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).tickFormat((v, i) => i % step === 0 ? xLabel(v) : '').tickSizeOuter(0));
  const stack = d3.stack().keys(series.map((s) => s.key))(rows);
  svg.append('g').selectAll('g').data(stack).join('g').style('fill', (s, i) => series[i].color)
    .selectAll('rect').data((s) => s).join('rect')
    .attr('x', (p) => x(p.data[xKey])).attr('width', x.bandwidth())
    .attr('y', (p) => y(p[1])).attr('height', (p) => Math.max(0, y(p[0]) - y(p[1])));
  const tip = svTip(el);
  svg.append('g').selectAll('rect').data(rows).join('rect')
    .attr('x', (r) => x(r[xKey]) - x.step() * x.paddingInner() / 2).attr('width', x.step())
    .attr('y', m.t).attr('height', H - m.b - m.t).style('fill', 'transparent')
    .on('pointerenter pointermove', (ev, r) => { const [t, lines] = tipFn(r); svShowTip(el, tip, ev, t, lines); })
    .on('pointerleave', () => { tip.hidden = true; });
};

// Horizontal bars with printed values.
const svHBars = (el, rows, labelKey, valueKey, valueText, color, aria) => {
  el.replaceChildren();
  const W = Math.max(el.clientWidth, 260), bh = 30, m = { t: 4, r: 8, b: 4, l: 80 };
  const H = m.t + m.b + rows.length * bh;
  const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H).attr('role', 'img').attr('aria-label', aria);
  const names = svg.append('g').selectAll('text').data(rows).join('text').attr('class', 'sv-lbl')
    .attr('x', 0).attr('y', (r, i) => m.t + i * bh + bh / 2).attr('dy', '0.35em').text((r) => r[labelKey]);
  m.l = (d3.max(names.nodes(), (n) => n.getComputedTextLength()) || 50) + 10;
  const vals = svg.append('g').selectAll('text').data(rows).join('text').attr('class', 'sv-lbl')
    .attr('dy', '0.35em').attr('y', (r, i) => m.t + i * bh + bh / 2).text(valueText);
  const vw = d3.max(vals.nodes(), (n) => n.getComputedTextLength()) || 60;
  const x = d3.scaleLinear().domain([0, d3.max(rows, (r) => r[valueKey]) || 1]).range([m.l, Math.max(m.l + 20, W - m.r - vw - 8)]);
  svg.insert('g', ':first-child').selectAll('rect').data(rows).join('rect')
    .attr('x', m.l).attr('y', (r, i) => m.t + i * bh + 5).attr('height', bh - 10)
    .attr('width', (r) => Math.max(1, x(r[valueKey]) - m.l)).attr('rx', 2).style('fill', color);
  vals.attr('x', (r) => x(r[valueKey]) + 6);
};

// ---------- Controls, tabs and headline numbers ----------

const svBind = (sel, key, ev) => document.querySelectorAll(sel).forEach((el) => el.addEventListener(ev || 'change', () => dash.setParams({ [key]: el.value })));
svBind('#f-content', 'content'); svBind('#f-month', 'month'); svBind('#f-metric', 'metric');
let svTimer = null;
document.querySelectorAll('#f-q').forEach((el) => el.addEventListener('input', () => { clearTimeout(svTimer); svTimer = setTimeout(() => dash.setParams({ q: el.value.trim() }), 300); }));
document.querySelectorAll('#reset').forEach((b) => b.addEventListener('click', () => dash.resetParams()));
document.querySelectorAll('#top th[data-sort]').forEach((th) => th.addEventListener('click', () => dash.setParams({ sort: th.dataset.sort })));
document.querySelectorAll('#tabs .sv-tab').forEach((b) => b.addEventListener('click', () => {
  const tab = b.dataset.tab;
  const keepContent = tab === '' || tab === 'Instagram';
  dash.setParams({ platform: tab, content: keepContent ? (dash.params().content || '') : '' });
}));

dash.onData(() => {
  const p = dash.params();
  [['#f-content', 'content', ''], ['#f-month', 'month', ''], ['#f-metric', 'metric', 'views'], ['#f-q', 'q', '']].forEach(([s, k, def]) => {
    document.querySelectorAll(s).forEach((el) => { if (document.activeElement !== el) el.value = p[k] || def; });
  });
  const sort = p.sort || 'views';
  document.querySelectorAll('#top th[data-sort]').forEach((th) => { th.classList.toggle('sorted', th.dataset.sort === sort); th.setAttribute('aria-sort', th.dataset.sort === sort ? 'descending' : 'none'); });

  SV.setTitle();
  // Tabs: only platforms that have data; each tab is the Platform filter.
  const tab = p.platform || '';
  const pl = dash.data('platforms');
  const present = pl.status === 'ok' ? pl.data : SV.ORDER;
  document.querySelectorAll('#tabs .sv-tab').forEach((b) => {
    const on = b.dataset.tab === tab;
    b.hidden = b.dataset.tab !== '' && !present.includes(b.dataset.tab);
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  document.querySelectorAll('[data-only]').forEach((el) => { el.hidden = !el.dataset.only.split(',').includes(tab); });
  document.querySelectorAll('[data-hide]').forEach((el) => { el.hidden = el.dataset.hide.split(',').includes(tab); });
  // TikTok has saves and follows only through the business API: show those cards when there are any.
  if (tab === 'TikTok') {
    const k = dash.data('kpi');
    document.getElementById('kpi-saves').hidden = !(k.status === 'ok' && k.data[0].saves > 0);
    document.getElementById('kpi-follows').hidden = !(k.status === 'ok' && k.data[0].follows > 0);
  }
  // Clicks (on Facebook: every click on a post, such as opening a photo or panning a 360° photo): shown when there are any.
  { const k = dash.data('kpi'); document.getElementById('kpi-clicks').hidden = !(k.status === 'ok' && k.data[0].clicks > 0); }
});

dash.draw('status', (el) => {
  const f = dash.data('followers_now');
  el.textContent = f.status === 'ok' && f.data[0].as_of ? 'Followers as of ' + svDate(f.data[0].as_of) : '';
});

dash.draw('f-format', (sel) => {
  const d = dash.data('posts');
  const p = dash.params();
  const vals = d.status === 'ok' ? [...new Set(d.data.filter((r) => !p.platform || r.platform === p.platform).map((r) => r.format).filter(Boolean))].sort() : [];
  sel.replaceChildren(new Option('All formats', ''), ...vals.map((v) => new Option(v, v)));
  sel.value = p.format || '';
  sel.onchange = () => dash.setParams({ format: sel.value });
});
dash.draw('f-year', (sel) => {
  const d = dash.data('posts');
  const p = dash.params();
  const vals = d.status === 'ok' ? [...new Set(d.data.filter((r) => !p.platform || r.platform === p.platform).map((r) => r.year).filter(Boolean))].sort().reverse() : [];
  sel.replaceChildren(new Option('All years', ''), ...vals.map((v) => new Option(v, v)));
  sel.value = p.year || '';
  sel.onchange = () => dash.setParams({ year: sel.value });
});

[['k-views', 'views'], ['k-reach', 'reach'], ['k-eng', 'engagements'], ['k-er', 'eng_rate'], ['k-likes', 'likes'], ['k-comments', 'comments'],
 ['k-shares', 'shares'], ['k-saves', 'saves'], ['k-follows', 'follows'], ['k-clicks', 'clicks'], ['k-posts', 'posts'],
 ].forEach(([name, f]) => {
  dash.draw(name, (el) => {
    const d = dash.data('kpi');
    if (d.status === 'loading') { el.textContent = '—'; return; }
    el.classList.remove('dash-skeleton');
    if (d.status !== 'ok' || !d.data || !d.data.length) { el.textContent = d.status === 'error' ? 'Couldn’t load' : '—'; return; }
    const v = d.data[0][f];
    el.textContent = f === 'eng_rate' ? SV.pct(v) : f === 'posts' ? d3.format(',')(v) : SV.short(v);
  });
});

// "390M views and 29.2M engagements across 3,672 posts in 2025, Reel, Netherlands"
dash.draw('lede', (el) => {
  const d = dash.data('kpi');
  if (d.status !== 'ok') { el.textContent = d.status === 'error' ? 'Couldn’t load the data.' : 'Loading…'; return; }
  const k = d.data[0], p = dash.params();
  const what = p.content === 'Post' ? 'posts' : p.content === 'Story' ? 'stories' : 'posts and stories';
  const month = p.month ? SV.MONTHS_LONG[+p.month - 1] : '';
  const when = p.year ? (month ? month + ' ' + p.year : p.year) : (month ? month + ' of every year' : '');
  const parts = [];
  if (when) parts.push(when);
  if (p.format) parts.push(p.format);
  if (p.country) parts.push(p.country === '_none' ? 'no country tagged' : p.country);
  if (p.platform) parts.push(p.platform);
  if (p.q) parts.push(`“${p.q}” in the caption`);
  if (parts.length && !when) parts.unshift('all years');
  const b = (s) => { const e = document.createElement('b'); e.textContent = s; return e; };
  el.replaceChildren(b(SV.short(k.views)), ' views and ', b(SV.short(k.engagements)), ' engagements across ',
    b(d3.format(',')(k.posts)), ` ${what}`, ...(parts.length ? [' in ', b(parts.join(', ')), '.'] : [', all time.']));
});

dash.draw('f-country', (sel) => {
  const d = dash.data('posts');
  const p = dash.params();
  const rows = d.status === 'ok' ? d.data.filter((r) => !p.platform || r.platform === p.platform) : [];
  const counts = d3.rollups(rows.filter((r) => r.country), (rs) => rs.length, (r) => r.country).sort((a, b) => b[1] - a[1]);
  const opts = [new Option('All countries', ''), ...counts.map(([c, n]) => new Option(`${c} (${n})`, c))];
  if (rows.some((r) => !r.country)) opts.push(new Option(SV.NONE, '_none'));
  sel.replaceChildren(...opts);
  sel.value = p.country || '';
  sel.onchange = () => dash.setParams({ country: sel.value });
});

dash.draw('k-followers', (el) => {
  const d = dash.data('followers_now');
  if (d.status === 'loading') { el.textContent = '—'; return; }
  el.classList.remove('dash-skeleton');
  if (d.status !== 'ok' || !d.data || !d.data.length) { el.textContent = d.status === 'error' ? 'Couldn’t load' : '—'; return; }
  const r = d.data[0];
  el.textContent = r.platforms ? SV.short(r.followers) : '—';
  el.title = r.platforms ? `${d3.format(',')(r.followers)} on ${r.platforms}, as of ${r.as_of}` : 'No follower count saved for this platform yet';
});

const svMoney = (name, field, fmt) => dash.draw(name, (el) => {
  const d = dash.data('money');
  if (d.status === 'loading') { el.textContent = '—'; return; }
  el.classList.remove('dash-skeleton');
  if (d.status !== 'ok' || !d.data || !d.data.length) { el.textContent = d.status === 'error' ? 'Couldn’t load' : '—'; return; }
  el.textContent = fmt(d.data[0][field]);
});
svMoney('k-earnings', 'earnings', SV.usd);
svMoney('m-earnings', 'earnings', SV.usd);
svMoney('m-rpm', 'rpm', SV.usd);
svMoney('m-posts', 'earning_posts', (v) => d3.format(',')(v));
svMoney('m-best', 'best_post', SV.usd);

// ---------- Charts ----------

dash.draw('followers-chart', (el) => {
  const d = dash.data('followers_series');
  if (!svReady(el, d)) return;
  el.replaceChildren();
  const colors = SV.BRAND;
  const groups = d3.groups(d.data, (r) => r.platform).sort((a, b) => SV.ORDER.indexOf(a[0]) - SV.ORDER.indexOf(b[0]));
  if (!groups.length) { svMsg(el, 'No follower data for this platform yet.'); return; }
  const parse = (s) => new Date(s + 'T00:00:00Z');
  const fmtDay = d3.utcFormat('%b %-d, %Y');
  const cells = groups.map(([platform, rows]) => {
    const cell = document.createElement('div'); cell.className = 'sv-fcell';
    const head = document.createElement('div'); head.className = 'sv-fhead';
    const left = document.createElement('div');
    const name = document.createElement('div'); name.className = 'sv-fname'; name.textContent = platform;
    const now = document.createElement('div'); now.className = 'sv-fnow'; now.textContent = d3.format(',')(rows[rows.length - 1].followers);
    left.append(name, now);
    const delta = document.createElement('div'); delta.className = 'sv-fdelta';
    if (rows.length > 1) {
      const change = rows[rows.length - 1].followers - rows[0].followers;
      const since = d3.utcFormat('%b %Y')(parse(rows[0].date));
      delta.textContent = `${change >= 0 ? '+' : '−'}${d3.format(',')(Math.abs(change))} since ${since}`;
      delta.style.color = change >= 0 ? 'var(--color-ok)' : 'var(--color-bad)';
    } else {
      delta.textContent = `history starts ${fmtDay(parse(rows[0].date))}`;
      delta.style.color = 'var(--color-fg-muted)';
    }
    head.append(left, delta);
    cell.append(head);
    el.appendChild(cell);
    return [platform, rows, cell];
  });
  for (const [platform, rows, cell] of cells) {
    const W = Math.max(cell.clientWidth, 220), H = 120, m = { t: 6, r: 6, b: 22, l: 6 };
    const svg = d3.select(cell).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H)
      .attr('role', 'img').attr('aria-label', `${platform} followers over time`);
    const ext = d3.extent(rows, (r) => r.followers);
    const pad = Math.max(1, (ext[1] - ext[0]) * 0.1);
    const y = d3.scaleLinear().domain([ext[0] - pad, ext[1] + pad]).range([H - m.b, m.t]);
    // Whole numbers only, and full digits when the range is too narrow for 213k-style labels.
    const yFmt = ext[1] - ext[0] < 1000 && ext[1] >= 1000 ? d3.format(',') : SV.short;
    const yTicks = [...new Set(y.ticks(3).filter(Number.isInteger).map((v) => yFmt(v)))].length < y.ticks(3).filter(Number.isInteger).length
      ? [Math.round(ext[0]), Math.round(ext[1])].filter((v, i, a) => a.indexOf(v) === i) : y.ticks(3).filter(Number.isInteger);
    const yAxis = svg.append('g').call(d3.axisLeft(y).tickValues(yTicks.length ? yTicks : [Math.round(ext[1])]).tickFormat(yFmt).tickSize(0));
    m.l = (d3.max(yAxis.selectAll('text').nodes(), (n) => n.getComputedTextLength()) || 30) + 8;
    yAxis.attr('transform', `translate(${m.l},0)`).call((g) => g.select('.domain').remove());
    const xd = d3.extent(rows, (r) => parse(r.date));
    if (+xd[0] === +xd[1]) { xd[0] = d3.utcDay.offset(xd[0], -1); xd[1] = d3.utcDay.offset(xd[1], 1); }
    const x = d3.scaleUtc().domain(xd).range([m.l, W - m.r]);
    // Past years show as the year; the current year shows month names. Short spans show days.
    const thisYear = new Date().getUTCFullYear();
    const spanDays = (xd[1] - xd[0]) / 864e5;
    let tickVals, tickFmt;
    if (spanDays > 120) {
      const years = d3.utcYear.range(d3.utcYear.ceil(xd[0]), xd[1]).filter((t) => t.getUTCFullYear() <= thisYear);
      const monthStep = Math.max(1, Math.ceil(12 / Math.max(1, Math.floor((W - m.l) / 70))));
      const months = d3.utcMonth.range(d3.utcYear.floor(new Date(Date.UTC(thisYear, 0, 1))), xd[1])
        .filter((t) => t > xd[0] && t.getUTCMonth() > 0 && t.getUTCMonth() % monthStep === 0);
      tickVals = years.concat(months).sort((a, b) => a - b);
      const minGap = 34;  // drop ticks that would overlap
      const kept = [];
      for (const t of tickVals) { if (!kept.length || x(t) - x(kept[kept.length - 1]) >= minGap) kept.push(t); }
      tickVals = kept;
      tickFmt = (t) => t.getUTCMonth() === 0 ? String(t.getUTCFullYear()) : d3.utcFormat('%b')(t);
    } else {
      // One tick per day at most, spaced so labels never repeat or touch.
      const every = Math.max(1, Math.ceil(spanDays / Math.max(1, Math.floor((W - m.l - m.r) / 56))));
      tickVals = d3.utcDay.range(d3.utcDay.ceil(xd[0]), d3.utcDay.offset(xd[1], 1)).filter((t, i) => i % every === 0);
      tickFmt = d3.utcFormat('%b %-d');
    }
    svg.append('g').attr('transform', `translate(0,${H - m.b})`)
      .call(d3.axisBottom(x).tickValues(tickVals).tickFormat(tickFmt).tickSizeOuter(0));
    const ln = d3.line().x((r) => x(parse(r.date))).y((r) => y(r.followers));
    if (rows.length > 1) svg.append('path').datum(rows).attr('fill', 'none').style('stroke', colors[platform]).attr('stroke-width', 2).attr('d', ln);
    const dot = svg.append('circle').attr('r', 3.5).style('fill', colors[platform])
      .attr('cx', x(parse(rows[rows.length - 1].date))).attr('cy', y(rows[rows.length - 1].followers));
    const tip = svTip(cell);
    const bis = d3.bisector((r) => parse(r.date)).center;
    svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', W - m.l - m.r).attr('height', H - m.t - m.b).style('fill', 'transparent')
      .on('pointermove', (ev) => {
        const [px] = d3.pointer(ev);
        const r = rows[bis(rows, x.invert(px))];
        dot.attr('cx', x(parse(r.date))).attr('cy', y(r.followers));
        svShowTip(cell, tip, ev, fmtDay(parse(r.date)), [`${platform}: ${d3.format(',')(r.followers)}`]);
      })
      .on('pointerleave', () => {
        tip.hidden = true;
        dot.attr('cx', x(parse(rows[rows.length - 1].date))).attr('cy', y(rows[rows.length - 1].followers));
      });
  }
});

dash.draw('trend-chart', (el) => {
  const d = dash.data('by_period');
  if (!svReady(el, d)) return;
  if (!d.data.length) { svMsg(el, 'No posts match these filters.'); return; }
  const p = dash.params();
  const metric = p.metric || 'views';
  const isMonth = d.data[0].period.length === 2;
  const label = (v) => isMonth ? SV.MONTHS[+v - 1] : v;
  const fmt = (v) => d3.format(',')(Math.round(v));
  const pl = dash.data('platforms');
  const shown = (p.platform ? [p.platform] : pl.status === 'ok' ? pl.data : SV.ORDER);
  svColumns(el, d.data, 'period', shown.map((k) => ({ key: k, color: SV.BRAND[k] })), label,
    (r) => [isMonth ? `${label(r.period)} ${p.year}` : r.period, [`${SV.METRIC_NAMES[metric]}: ${fmt(r.total)}`, ...(shown.length > 1 ? shown.map((k) => `${k}: ${fmt(r[k])}`) : [])]],
    `${SV.METRIC_NAMES[metric]} ${isMonth ? 'by month' : 'by year'}`, 280);
});

dash.draw('weekday-chart', (el) => {
  const d = dash.data('by_weekday');
  if (!svReady(el, d)) return;
  if (!d3.sum(d.data, (r) => r.posts)) { svMsg(el, 'No posts with views match these filters.'); return; }
  svColumns(el, d.data, 'weekday', [{ key: 'avg_views', color: dash.colors[0] }], (v) => v,
    (r) => [r.weekday, [`Average views: ${d3.format(',')(r.avg_views)}`, `Posts: ${d3.format(',')(r.posts)}`]], 'Average views per post by weekday', 220);
});

dash.draw('hour-chart', (el) => {
  const d = dash.data('by_hour');
  if (!svReady(el, d)) return;
  if (!d3.sum(d.data, (r) => r.posts)) { svMsg(el, 'No posts with views match these filters.'); return; }
  svColumns(el, d.data, 'hour', [{ key: 'avg_views', color: dash.colors[0] }], (v) => `${v}h`,
    (r) => [`${r.hour}:00–${r.hour}:59`, [`Average views: ${d3.format(',')(r.avg_views)}`, `Posts: ${d3.format(',')(r.posts)}`]], 'Average views per post by hour published', 220);
});

dash.draw('format-chart', (el) => {
  const d = dash.data('by_format');
  if (!svReady(el, d)) return;
  if (!d.data.length) { svMsg(el, 'No posts match these filters.'); return; }
  svHBars(el, d.data, 'format', 'views', (r) => `${SV.short(r.views)} · avg ${SV.short(r.avg_views)} · ${d3.format(',')(r.posts)} posts`, dash.colors[0], 'Total views by format');
});

dash.draw('country-chart', (el) => {
  const d = dash.data('by_country');
  if (!svReady(el, d)) return;
  if (!d.data.length) { svMsg(el, 'No posts match these filters.'); return; }
  const shown = d.data.slice(0, 12);
  svHBars(el, shown, 'country', 'views', (r) => `${SV.short(r.views)} · ${d3.format(',')(r.posts)} posts`, dash.colors[0], 'Views by country');
  if (d.data.length > shown.length) {
    const more = document.createElement('div'); more.className = 'sv-sub';
    more.textContent = `${d.data.length - shown.length} more countries: pick one in the Country filter.`;
    el.appendChild(more);
  }
});

dash.draw('eng-chart', (el) => {
  const d = dash.data('kpi');
  if (!svReady(el, d)) return;
  const k = d.data[0];
  if (!k || !k.posts) { svMsg(el, 'No posts match these filters.'); return; }
  const rows = [['Likes & reactions', k.likes], ['Comments', k.comments], ['Shares', k.shares], ['Saves', k.saves], ['Follows', k.follows]].map(([name, value]) => ({ name, value }));
  svHBars(el, rows, 'name', 'value', (r) => d3.format(',')(Math.round(r.value)), dash.colors[1], 'Engagement by type');
});

dash.draw('money-chart', (el) => {
  const d = dash.data('money_by_month');
  if (!svReady(el, d)) return;
  if (!d.data.length || !d3.sum(d.data, (r) => r.earnings)) { svMsg(el, 'No earnings in this selection.'); return; }
  const lab = (v) => SV.MONTHS[+v.slice(5) - 1] + ' ' + v.slice(2, 4);
  svColumns(el, d.data, 'period', [{ key: 'earnings', color: SV.BRAND.Facebook }], lab,
    (r) => [lab(r.period), ['Earnings: ' + SV.usd(r.earnings)]], 'Facebook earnings by month posted', 220,
    (v) => '$' + d3.format('~s')(v));
});

// ---------- Tables ----------

const svTableMsg = (tb, cols, t) => { const td = tb.insertRow().insertCell(); td.colSpan = cols; td.className = 'sv-empty'; td.textContent = t; };

dash.draw('split-rows', (tb) => {
  const d = dash.data('by_split');
  tb.replaceChildren();
  if (d.status !== 'ok') { svTableMsg(tb, 9, d.status === 'error' ? 'This table couldn’t load.' : 'Loading…'); return; }
  if (!d.data.length) { svTableMsg(tb, 9, 'No posts match these filters.'); return; }
  const n = (v) => d3.format(',')(Math.round(v));
  for (const r of d.data) {
    const tr = tb.insertRow();
    [r.platform, r.content === 'Story' ? 'Stories' : 'Posts', n(r.posts), n(r.views), n(r.avg_views), n(r.reach), n(r.engagements), SV.pct(r.eng_rate), n(r.follows)]
      .forEach((v, i) => { const td = tr.insertCell(); td.textContent = v; if (i >= 2) td.className = 'num'; });
  }
});

dash.draw('money-rows', (tb) => {
  const d = dash.data('top_earning');
  tb.replaceChildren();
  if (d.status !== 'ok') { svTableMsg(tb, 6, d.status === 'error' ? 'This table couldn’t load.' : 'Loading…'); return; }
  if (!d.data.length) { svTableMsg(tb, 6, 'No posts earned in this selection.'); return; }
  for (const r of d.data) {
    const tr = tb.insertRow();
    const c1 = tr.insertCell(); c1.className = 'nowrap'; c1.textContent = svDate(r.date);
    tr.insertCell().textContent = r.format;
    const cap = tr.insertCell(); cap.className = 'cap'; svCaption(cap, r);
    [d3.format(',')(Math.round(r.views)), SV.usd(r.earnings), SV.usd(r.rpm)].forEach((v) => { const td = tr.insertCell(); td.className = 'num'; td.textContent = v; });
  }
});

dash.draw('top-rows', (tb) => {
  const d = dash.data('top_posts');
  tb.replaceChildren();
  if (d.status !== 'ok') { svTableMsg(tb, 14, d.status === 'error' ? 'This table couldn’t load.' : 'Loading…'); return; }
  if (!d.data.length) { svTableMsg(tb, 14, 'No posts match these filters.'); return; }
  d.data.forEach((r) => svPostRow(tb, r));
});

const svPostRow = (tb, r) => {
  const n = (v) => d3.format(',')(Math.round(v));
  const tr = tb.insertRow();
  const c1 = tr.insertCell(); c1.className = 'nowrap'; c1.textContent = svDate(r.date);
  if (r.time) { const t = document.createElement('div'); t.className = 'sv-time'; t.textContent = r.time; c1.appendChild(t); }
  tr.insertCell().textContent = r.platform;
  tr.insertCell().textContent = r.format;
  const ct = tr.insertCell(); ct.className = 'nowrap'; ct.textContent = r.country || '—';
  const cap = tr.insertCell(); cap.className = 'cap'; svCaption(cap, r);
  [n(r.views), n(r.reach), n(r.likes), n(r.comments), n(r.shares), n(r.saves), n(r.follows), n(r.clicks), SV.pct(r.eng_rate)]
    .forEach((v) => { const td = tr.insertCell(); td.className = 'num'; td.textContent = v; });
};

// ---------- All posts: every post for the current filters, 100 at a time ----------

let svAllLimit = 100, svAllKey = '';
dash.draw('all-count', (el) => {
  const d = dash.data('all_posts');
  el.textContent = d.status === 'ok' ? d3.format(',')(d.data.length) + ' posts' : '';
});
dash.draw('all-status', (el) => {
  const d = dash.data('all_posts');
  if (d.status !== 'ok') { el.textContent = ''; return; }
  el.textContent = `Showing ${d3.format(',')(Math.min(svAllLimit, d.data.length))} of ${d3.format(',')(d.data.length)}, matching the filters above. Click a heading to sort.`;
});
dash.draw('all-rows', (tb) => {
  const d = dash.data('all_posts');
  const p = dash.params();
  const key = JSON.stringify({ ...p, sort: undefined, metric: undefined });
  if (key !== svAllKey) { svAllKey = key; svAllLimit = 100; }  // new filters or sort: back to the first 100
  tb.replaceChildren();
  const more = document.getElementById('all-more');
  if (d.status !== 'ok') { svTableMsg(tb, 14, d.status === 'error' ? 'This table couldn’t load.' : 'Loading…'); more.hidden = true; return; }
  if (!d.data.length) { svTableMsg(tb, 14, 'No posts match these filters.'); more.hidden = true; return; }
  d.data.slice(0, svAllLimit).forEach((r) => svPostRow(tb, r));
  more.hidden = d.data.length <= svAllLimit;
  more.textContent = `Show ${Math.min(100, d.data.length - svAllLimit)} more`;
  const asort = p.asort || 'date';
  document.querySelectorAll('#all th[data-asort]').forEach((th) => th.classList.toggle('sorted', th.dataset.asort === asort));
});
document.getElementById('all-more').addEventListener('click', () => { svAllLimit += 100; dash.render(); });
document.querySelectorAll('#all th[data-asort]').forEach((th) => th.addEventListener('click', () => dash.setParams({ asort: th.dataset.asort })));
document.getElementById('all-csv').addEventListener('click', () => {
  const d = dash.data('all_posts');
  if (d.status !== 'ok') return;
  const cols = ['date', 'time', 'platform', 'format', 'country', 'caption', 'views', 'reach', 'likes', 'comments', 'shares', 'saves', 'follows', 'clicks', 'eng_rate', 'link'];
  const esc = (v) => { const s = v === null || v === undefined ? '' : String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  const text = [cols.join(',')].concat(d.data.map((r) => cols.map((c) => esc(c === 'eng_rate' ? Math.round(r[c] * 10000) / 10000 : r[c])).join(','))).join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\uFEFF' + text], { type: 'text/csv;charset=utf-8' }));
  a.download = 'posts.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});
