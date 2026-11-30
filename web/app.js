/* CampusFest Growth Center: core helpers, navigation, charts, chat dock. Views live in views_a.js / views_b.js. */
'use strict';
const V = {};                       // view registry: V.name = async (el) => {...}
const state = { tab: 'dashboard', asof: '', meta: null, chat: [], chatOpen: true };
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = n => (n == null || n === '' || isNaN(n)) ? '–' : Number(n).toLocaleString('en-IN');
const inr = n => (n == null || isNaN(n)) ? '–' : '₹' + Math.round(n).toLocaleString('en-IN');
const pct = n => n == null ? '–' : n + '%';
const NAMES = { C01: 'Campus Ambassadors', C02: 'Paid Social', C03: 'Creator Partners', C04: 'College Partnerships', C05: 'Student Referrals', C06: 'Organic Search', C07: 'Community Groups' };

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'html') e.innerHTML = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, '');
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
}

async function api(path, opts = {}) {
  const o = { method: opts.method || 'GET', headers: {} };
  if (opts.body !== undefined) { o.body = JSON.stringify(opts.body); o.headers['Content-Type'] = 'application/json'; }
  const r = await fetch(path, o);
  const t = await r.text();
  let j; try { j = JSON.parse(t); } catch { j = { error: t.slice(0, 200) }; }
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
const asofq = (extra = '') => { const p = []; if (state.asof) p.push('asof=' + encodeURIComponent(state.asof)); if (extra) p.push(extra); return p.length ? '?' + p.join('&') : ''; };
function toast(msg, bad) {
  const t = h('div', { style: `position:fixed;left:50%;bottom:22px;transform:translateX(-50%);background:${bad ? '#b42318' : '#0b1f44'};color:#fff;padding:9px 16px;border-radius:9px;z-index:99;max-width:80vw` }, msg);
  document.body.append(t); setTimeout(() => t.remove(), bad ? 5000 : 2600);
}
function modal(title, body, actions) {
  const d = $('#modal'); d.innerHTML = '';
  d.append(h('h3', {}, title), body, h('div', { class: 'row', style: 'margin-top:14px;justify-content:flex-end' },
    ...actions.map(a => h('button', { class: 'btn ' + (a.cls || ''), onclick: async ev => { try { const keep = await a.fn(); if (!keep) d.close(); } catch (e) { toast(e.message, true); } } }, a.label)),
    h('button', { class: 'btn sec', onclick: () => d.close() }, 'Cancel')));
  d.showModal();
}
function confirmBox(title, text, label, fn, cls = 'red') { modal(title, h('p', {}, text), [{ label, cls, fn }]); }

// ---------------------------------------------------------------- tooltip
const tip = $('#tip');
document.addEventListener('mousemove', e => {
  const t = e.target.closest && e.target.closest('[data-tip]');
  if (!t) { tip.style.opacity = 0; return; }
  tip.textContent = t.getAttribute('data-tip');
  tip.style.opacity = 1;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - 290) + 'px'; tip.style.top = (e.clientY + 14) + 'px';
});

// ---------------------------------------------------------------- charts (SVG strings, hairline grid, thin marks)
const RAMP = ['#84b9f3', '#6aabf1', '#519ced', '#338ced', '#257de0', '#2370cd', '#1b64be', '#1757ac'];
function hbar({ rows, max, fmt = num, refs = [], labelW = 170, width = 620 }) {
  const rh = 26, top = 6, valW = 120, bw = width - labelW - valW;
  const mx = max || Math.max(1, ...rows.map(r => r.value || 0), ...refs.map(r => r.v));
  const x = v => labelW + (v / mx) * bw;
  let s = `<svg viewBox="0 0 ${width} ${rows.length * rh + top + 16}" width="100%" role="img">`;
  rows.forEach((r, i) => {
    const y = top + i * rh, w = Math.max(0, x(r.value || 0) - labelW);
    s += `<text x="0" y="${y + 15}" font-size="12.5" fill="#334155">${esc(r.label)}</text>`;
    s += `<rect x="${labelW}" y="${y + 3}" width="${w}" height="15" rx="3" fill="${r.color || '#257de0'}" data-tip="${esc(r.tip || (r.label + ': ' + fmt(r.value)))}"/>`;
    s += `<text x="${labelW + w + 6}" y="${y + 15}" font-size="12.5" font-weight="700" fill="#0b1f44" stroke="#f3f6fa" stroke-width="3" paint-order="stroke">${esc(r.text ?? fmt(r.value))}</text>`;
  });
  refs.forEach(r => {
    s += `<line x1="${x(r.v)}" x2="${x(r.v)}" y1="0" y2="${rows.length * rh + top}" stroke="${r.color || '#b42318'}" stroke-width="1.5" stroke-dasharray="4 3"/>`;
    s += `<text x="${x(r.v)}" y="${rows.length * rh + top + 13}" font-size="11" font-weight="700" fill="${r.color || '#b42318'}" text-anchor="middle">${esc(r.label)}</text>`;
  });
  return s + '</svg>';
}

function niceMax(v) { if (v <= 0) return 1; const p = Math.pow(10, Math.floor(Math.log10(v))); const f = v / p; return ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(x => f <= x + 1e-9) || 10) * p; }

function lineChart(el, { days, series, markers = [], ref = null, height = 230, fmt = num }) {
  const W = 640, H = height, L = 52, R = 104, T = 14, B = 28, pw = W - L - R, ph = H - T - B;
  const n = days.length;
  const mx = niceMax(Math.max(1, ref ? ref.v : 0, ...series.flatMap(s => s.values)));
  const X = i => L + (n <= 1 ? 0 : (i / (n - 1)) * pw), Y = v => T + ph - (v / mx) * ph;
  const mon = d => new Date(d + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Line chart">`;
  for (let g = 0; g <= 4; g++) { const v = mx * g / 4, y = Y(v); s += `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" stroke="${g ? '#e7e7e7' : '#c2c2c2'}"/><text x="${L - 6}" y="${y + 4}" font-size="11" fill="#666" text-anchor="end">${fmt(v)}</text>`; }
  const step = Math.max(1, Math.round(n / 7));
  for (let i = 0; i < n; i += step) s += `<text x="${X(i)}" y="${H - 8}" font-size="11" fill="#666" text-anchor="middle">${mon(days[i])}</text>`;
  markers.forEach(m => { const i = days.indexOf(m.date); if (i >= 0) s += `<line x1="${X(i)}" x2="${X(i)}" y1="${T}" y2="${T + ph}" stroke="#94a3b8" stroke-dasharray="3 3"/><text x="${X(i)}" y="${T + 10}" font-size="11" fill="#475569" text-anchor="middle">${esc(m.label)}</text>`; });
  if (ref) s += `<line x1="${L}" x2="${W - R}" y1="${Y(ref.v)}" y2="${Y(ref.v)}" stroke="#b42318" stroke-width="1.5" stroke-dasharray="5 3"/><text x="${W - R + 4}" y="${Y(ref.v) + 4}" font-size="11" font-weight="700" fill="#b42318">${esc(ref.label)}</text>`;
  series.forEach(se => {
    const pts = se.values.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(' ');
    s += `<polyline points="${pts}" fill="none" stroke="${se.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    if (series.length <= 4) { const lv = se.values[n - 1]; s += `<text x="${X(n - 1) + 5}" y="${Y(lv) + 4}" font-size="11.5" font-weight="700" fill="#0b1f44">${esc(se.name)} ${fmt(lv)}</text>`; }
  });
  s += `<line id="cx" x1="0" x2="0" y1="${T}" y2="${T + ph}" stroke="#334155" stroke-width="1" opacity="0"/>`;
  series.forEach((se, k) => s += `<circle class="dot${k}" r="4" fill="${se.color}" stroke="#fff" stroke-width="2" opacity="0"/>`);
  s += `<rect class="hit" x="${L}" y="${T}" width="${pw}" height="${ph}" fill="transparent"/></svg>`;
  const leg = series.length > 1 ? `<div class="legend">${series.map(se => `<span><i style="background:${se.color}"></i>${esc(se.name)}</span>`).join('')}</div>` : '';
  el.innerHTML = leg + s;
  const svg = el.querySelector('svg'), hit = svg.querySelector('.hit'), cx = svg.querySelector('#cx');
  const hide = () => { cx.setAttribute('opacity', 0); svg.querySelectorAll('circle').forEach(c => c.setAttribute('opacity', 0)); tip.style.opacity = 0; };
  hit.addEventListener('mousemove', ev => {
    const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(n - 1, Math.round((px - L) / pw * (n - 1))));
    cx.setAttribute('x1', X(i)); cx.setAttribute('x2', X(i)); cx.setAttribute('opacity', 1);
    series.forEach((se, k) => { const c = svg.querySelector('.dot' + k); c.setAttribute('cx', X(i)); c.setAttribute('cy', Y(se.values[i])); c.setAttribute('opacity', 1); });
    tip.innerHTML = `<b>${esc(mon(days[i]))}</b><br>` + series.map(se => `${esc(se.name)}: ${fmt(se.values[i])}`).join('<br>');
    tip.style.opacity = 1; tip.style.left = Math.min(ev.clientX + 14, innerWidth - 290) + 'px'; tip.style.top = (ev.clientY + 14) + 'px';
  });
  hit.addEventListener('mouseleave', hide);
}

function columnChart(el, { cats, series, height = 200, fmt = num }) {
  const W = 640, H = height, L = 46, R = 10, T = 12, B = 26, pw = W - L - R, ph = H - T - B;
  const mx = niceMax(Math.max(1, ...series.flatMap(s => s.values)));
  const gw = pw / cats.length, bw = Math.max(3, Math.min(18, (gw - 6) / series.length - 2));
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  for (let g = 0; g <= 4; g++) { const v = mx * g / 4, y = T + ph - v / mx * ph; s += `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" stroke="${g ? '#e7e7e7' : '#c2c2c2'}"/><text x="${L - 6}" y="${y + 4}" font-size="11" fill="#666" text-anchor="end">${fmt(v)}</text>`; }
  cats.forEach((c, i) => {
    const x0 = L + i * gw + (gw - series.length * (bw + 2)) / 2;
    s += `<text x="${L + i * gw + gw / 2}" y="${H - 8}" font-size="11" fill="#666" text-anchor="middle">${esc(c)}</text>`;
    series.forEach((se, k) => { const v = se.values[i] || 0, hh = v / mx * ph; s += `<rect x="${x0 + k * (bw + 2)}" y="${T + ph - hh}" width="${bw}" height="${hh}" rx="2" fill="${se.color}" data-tip="${esc(se.name + ' · ' + c + ': ' + fmt(v))}"/>`; });
  });
  el.innerHTML = `<div class="legend">${series.map(se => `<span><i style="background:${se.color}"></i>${esc(se.name)}</span>`).join('')}</div>` + s + '</svg>';
}

const chip = (st) => { const m = { scale: ['▲', 'Scale'], change: ['◆', 'Change'], stop: ['■', 'Stop'] }[st]; return m ? `<span class="chip ${st}">${m[0]} ${m[1]}</span>` : `<span class="chip none">–</span>`; };
const panel = (title, ...kids) => h('div', { class: 'panel' }, title ? h('h3', {}, title) : null, ...kids);
const card = (title, ...kids) => h('div', { class: 'card' }, title ? h('h3', {}, title) : null, ...kids);
const fact = t => h('span', { class: 'tag fact' }, t || 'DATA');
const assume = t => h('span', { class: 'tag assume' }, t || 'ASSUMPTION');

// ---------------------------------------------------------------- shell
const TABS = [['dashboard', 'Dashboard'], ['board', 'Decision board'], ['campaigns', 'Campaigns & tasks'], ['plan', 'Plan model'], ['data', 'Data']];
function buildNav() {
  const nav = $('#nav'); nav.innerHTML = '';
  TABS.forEach(([k, label]) => nav.append(h('button', { class: state.tab === k ? 'on' : '', onclick: () => { state.tab = k; location.hash = k; render(); } }, label)));
}
function buildAsof() {
  const sel = $('#asof'); sel.innerHTML = '';
  const cp = state.meta.checkpoints;
  const opts = [['', 'End of data (20 Apr 2025)']].concat(Object.keys(cp).map(k => [k, `${k} · ${cp[k].slice(0, 10)}`]));
  opts.forEach(([v, l]) => sel.append(h('option', { value: v }, l)));
  sel.append(h('option', { value: 'custom' }, 'Custom date →'));
  sel.value = /^\d{4}/.test(state.asof) ? 'custom' : state.asof;
  sel.onchange = () => { if (sel.value === 'custom') { $('#asof-date').focus(); return; } state.asof = sel.value; $('#asof-date').value = ''; render(); };
  $('#asof-date').onchange = e => { state.asof = e.target.value; sel.value = state.asof ? 'custom' : ''; render(); };
}
function setBanner(k) {
  const b = $('#banner');
  const when = state.asof ? (/^T-/.test(state.asof) ? `${state.asof} (${k.as_of.slice(0, 16)})` : k.as_of.slice(0, 16)) : 'end of data, 20 Apr 2025';
  const dte = k.days_to_event > 0 ? `${k.days_to_event} days to the event` : 'event over';
  b.innerHTML = `<span>Snapshot as of ${esc(when)}</span><small>${esc(dte)} · targets: ${esc(k.target_version || '–')} · only rows on or before this moment are read</small>`;
}
async function render() {
  buildNav();
  const main = $('#main'); main.innerHTML = '<p class="mut">Loading…</p>';
  try {
    const el = h('div');
    await V[state.tab](el);
    main.innerHTML = ''; main.append(el);
  } catch (e) { main.innerHTML = ''; main.append(h('div', { class: 'note' }, 'Could not load this view: ' + e.message)); }
}
async function refreshMeta() { state.meta = await api('/api/meta'); buildAsof(); setChatMode(); }
async function refresh() { await refreshMeta(); await render(); }

// ---------------------------------------------------------------- chat dock
const SUGGEST = ['How many verified visitors did we get, and how does that compare with the goal?', 'Which channel is cheapest per attendee?',
  'Which channels should we scale or stop as of T-21?', 'Are we on pace at T-14?', 'Why is Paid Social so expensive per attendee?',
  'What does the plan for the next edition deliver?', 'What revenue did the festival make?', 'Which colleges did attendees come from?',
  'Create a task to cap Creator Partners spend'];
function setChatMode() {
  const m = $('#chat-mode'), l = state.meta.llm;
  m.textContent = l.enabled ? 'LLM · ' + l.model : 'Offline mode (no API key)';
  m.className = 'badge' + (l.enabled ? '' : ' off');
  m.title = l.enabled ? 'Tool-calling LLM over the same query functions as the dashboard' : 'No LLM key set: a rule-based router calls the same query tools. Set LLM_API_KEY to enable the LLM.';
}
const md = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/^- /gm, '• ');
function addMsg(role, html, extra) {
  const m = h('div', { class: 'msg ' + role, html }); if (extra) m.append(extra);
  $('#chat-log').append(m); $('#chat-log').scrollTop = 1e9; return m;
}
function proposalCard(p) {
  const c = h('div', { class: 'proposal' });
  c.append(h('div', { html: `<b>Proposed task</b> <span class="mut">(not created yet)</span><br>${esc(p.title)}<br><span class="mut">${esc([p.campaign_id && (NAMES[p.campaign_id] || p.campaign_id), p.priority, p.due_date, p.owner].filter(Boolean).join(' · '))}</span>` }));
  c.append(h('div', { class: 'row', style: 'margin-top:6px' },
    h('button', { class: 'btn sm', onclick: async ev => { ev.target.disabled = true; try { const t = await api('/api/tasks', { method: 'POST', body: { ...p, source: 'chatbot' } }); c.innerHTML = `<b>Created task #${t.id}</b>: ${esc(t.title)}`; if (state.tab === 'campaigns') render(); refreshMeta(); } catch (e) { toast(e.message, true); ev.target.disabled = false; } } }, 'Confirm & create'),
    h('button', { class: 'btn sm sec', onclick: () => c.remove() }, 'Dismiss')));
  return c;
}
async function sendChat(text) {
  text = text.trim(); if (!text) return;
  state.chat.push({ role: 'user', content: text }); addMsg('user', esc(text));
  const wait = addMsg('bot', '<span class="dots"><span></span><span></span><span></span></span>');
  $('#chat-send').disabled = true;
  try {
    const r = await api('/api/chat', { method: 'POST', body: { messages: state.chat.slice(-12) } });
    wait.remove(); state.chat.push({ role: 'assistant', content: r.reply });
    const extra = h('div');
    if (r.trace && r.trace.length) extra.append(h('details', {}, h('summary', {}, `Computed with ${r.trace.length} tool call${r.trace.length > 1 ? 's' : ''}`),
      ...r.trace.map(t => h('details', {}, h('summary', {}, `${t.tool}(${Object.entries(t.args || {}).map(([k, v]) => k + '=' + JSON.stringify(v)).join(', ')}) → ${t.summary}`), h('pre', {}, t.result)))));
    if (r.notice) extra.append(h('div', { class: 'notice' }, r.notice));
    (r.proposals || []).forEach(p => extra.append(proposalCard(p)));
    addMsg('bot', md(r.reply), extra);
  } catch (e) { wait.remove(); addMsg('bot', esc('Sorry, that failed: ' + e.message)); }
  $('#chat-send').disabled = false;
}
function initChat() {
  const sg = $('#chat-suggest');
  SUGGEST.forEach(q => sg.append(h('button', { onclick: () => sendChat(q) }, q)));
  $('#chat-form').addEventListener('submit', e => { e.preventDefault(); const t = $('#chat-input'); const v = t.value; t.value = ''; sendChat(v); });
  $('#chat-input').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#chat-form').requestSubmit(); } });
  $('#chat-toggle').onclick = () => { state.chatOpen = !state.chatOpen; $('#chat').classList.toggle('hidden', !state.chatOpen); $('#chat-toggle').setAttribute('aria-expanded', state.chatOpen); };
  if (innerWidth < 1000) { state.chatOpen = false; $('#chat').classList.add('hidden'); }
  addMsg('bot', md('Ask me about the data. Every number comes from a query tool, and I will say when the data cannot answer (for example revenue or which college someone is from). Tasks are only created after you confirm them.'));
}

async function init() {
  initChat();
  state.meta = await api('/api/meta');
  const hsh = location.hash.replace('#', ''); if (V[hsh]) state.tab = hsh;
  buildAsof(); setChatMode(); render();
}
window.addEventListener('load', init);
