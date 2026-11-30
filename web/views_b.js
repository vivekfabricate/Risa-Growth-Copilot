/* Campaigns & tasks, Plan model, Data */
'use strict';

function field(label, input) { return h('div', {}, h('label', {}, label), input); }
function addTaskModal(pre = {}, after) {
  const camp = h('select', {}, h('option', { value: '' }, '(none)'), ...Object.entries(NAMES).map(([id, n]) => h('option', { value: id }, `${id} ${n}`)));
  camp.value = pre.campaign_id || '';
  const f = { title: h('input', { type: 'text', value: pre.title || '' }), description: h('textarea', { rows: 3 }, pre.description || ''), bet: h('input', { type: 'text', value: pre.bet || '' }),
    owner: h('input', { type: 'text', value: pre.owner || '' }), due_date: h('input', { type: 'text', value: pre.due_date || '', placeholder: 'YYYY-MM-DD or T-28' }),
    priority: h('select', {}, ...['high', 'medium', 'low'].map(x => h('option', { value: x }, x))), status: h('select', {}, ...['todo', 'doing', 'done'].map(x => h('option', { value: x }, x))) };
  f.priority.value = pre.priority || 'medium'; f.status.value = pre.status || 'todo';
  const form = h('div', { class: 'form' }, field('Title', f.title), field('Description', f.description), field('Campaign', camp), field('Bet / initiative', f.bet),
    h('div', { class: 'row' }, field('Owner', f.owner), field('Due', f.due_date), field('Priority', f.priority), field('Status', f.status)));
  modal(pre.id ? 'Edit task' : 'New task', form, [{ label: 'Save', fn: async () => {
    const body = { title: f.title.value, description: f.description.value, campaign_id: camp.value, bet: f.bet.value, owner: f.owner.value, due_date: f.due_date.value, priority: f.priority.value, status: f.status.value };
    if (pre.id) await api('/api/tasks/' + pre.id, { method: 'PUT', body }); else await api('/api/tasks', { method: 'POST', body });
    toast('Task saved'); await refreshMeta(); if (after) after(); else if (state.tab === 'campaigns') render();
  } }]);
}

let taskFilter = '';
V.campaigns = async el => {
  const [cp, tk] = await Promise.all([api('/api/campaigns' + asofq()), api('/api/tasks' + (taskFilter ? '?campaign=' + taskFilter : ''))]);
  setBanner(await api('/api/kpis' + asofq()));
  el.append(h('h2', {}, 'Campaigns & tasks'), h('p', { class: 'sub' }, 'Plan the budget per campaign, and track the work. Changes are saved in the database and survive a restart; the Data tab resets them.'));
  const t = h('table'), tb = h('tbody');
  t.append(h('thead', {}, h('tr', {}, ...['Campaign', 'Planned budget ₹', 'Status', 'Owner', 'Notes', '2025 spend', 'Attended', '₹ / attendee', 'Open tasks'].map((x, i) => h('th', { class: i > 4 ? 'n' : '' }, x)))), tb);
  const put = (cid, body) => api('/api/campaign_plan/' + cid, { method: 'PUT', body }).then(() => toast('Saved')).catch(e => toast(e.message, true));
  cp.campaigns.forEach(c => {
    const bud = h('input', { type: 'number', value: c.planned_budget_inr, style: 'width:88px', 'aria-label': 'Planned budget ' + c.campaign_name, onchange: e => put(c.campaign_id, { planned_budget_inr: e.target.value }) });
    const stt = h('select', { 'aria-label': 'Status', onchange: e => put(c.campaign_id, { status: e.target.value }) }, ...['Planned', 'Active', 'Paused', 'Done'].map(x => h('option', { value: x }, x))); stt.value = c.status || 'Planned';
    const own = h('input', { type: 'text', value: c.owner_name || '', style: 'width:105px', 'aria-label': 'Owner', onchange: e => put(c.campaign_id, { owner_name: e.target.value }) });
    const nt = h('input', { type: 'text', value: c.notes || '', style: 'width:130px', 'aria-label': 'Notes', onchange: e => put(c.campaign_id, { notes: e.target.value }) });
    const e = c.economics, tr = h('tr');
    tr.append(h('td', { html: `<b>${esc(c.campaign_name)}</b><div class="mut" style="font-size:11.5px">${esc(c.campaign_id)} · ${esc(c.channel)}</div>` }), h('td', {}, bud), h('td', {}, stt), h('td', {}, own), h('td', {}, nt),
      h('td', { class: 'n' }, inr(e.spend)), h('td', { class: 'n' }, num(e.attended)), h('td', { class: 'n' }, inr(e.cost_per_attendee)), h('td', { class: 'n' }, String(c.open_tasks)));
    tb.append(tr);
  });
  const tot = cp.campaigns.reduce((s, c) => s + (c.planned_budget_inr || 0), 0);
  el.append(panel('Campaign plan', h('div', { class: 'scroll' }, t), h('div', { class: 'mut', style: 'font-size:12px;margin-top:6px' }, `Planned across campaigns: ${inr(tot)} (the plan also holds a show-up reserve; see Plan model). Editing a budget here updates the saved plan allocation.`)));

  const sel = h('select', { 'aria-label': 'Filter tasks by campaign', onchange: e => { taskFilter = e.target.value; render(); } }, h('option', { value: '' }, 'All campaigns'), ...Object.entries(NAMES).map(([id, n]) => h('option', { value: id }, `${id} ${n}`)));
  sel.value = taskFilter;
  el.append(h('div', { class: 'row', style: 'margin:16px 0 8px' }, h('h3', { style: 'margin:0' }, 'Tasks'), sel, h('button', { class: 'btn sm', onclick: () => addTaskModal({ campaign_id: taskFilter }) }, '+ New task'),
    h('a', { href: '/api/export/tasks.csv', class: 'mut' }, 'Export CSV')));
  const cols = h('div', { class: 'cols3' });
  const order = ['todo', 'doing', 'done'], label = { todo: 'To do', doing: 'In progress', done: 'Done' };
  order.forEach((st, i) => {
    const list = tk.tasks.filter(x => x.status === st), col = h('div', { class: 'col panel' }, h('h3', {}, label[st], h('span', { class: 'mut' }, String(list.length))));
    list.forEach(x => {
      const mv = (to) => api('/api/tasks/' + x.id, { method: 'PUT', body: { status: to } }).then(() => { refreshMeta(); render(); }).catch(e => toast(e.message, true));
      col.append(h('div', { class: 'task ' + x.priority },
        h('div', { class: 't' }, x.title), x.description ? h('div', { class: 'meta', style: 'color:#334155' }, x.description) : null,
        h('div', { class: 'meta' }, [x.campaign_id && (NAMES[x.campaign_id] || x.campaign_id), x.owner && 'Owner: ' + x.owner, x.due_date && 'Due: ' + x.due_date, x.priority, x.source !== 'manual' ? x.source : null].filter(Boolean).join(' · ')),
        h('div', { class: 'row', style: 'margin-top:5px;gap:6px' },
          i > 0 ? h('button', { class: 'btn sm sec', 'aria-label': 'Move left', onclick: () => mv(order[i - 1]) }, '←') : null,
          i < 2 ? h('button', { class: 'btn sm sec', 'aria-label': 'Move right', onclick: () => mv(order[i + 1]) }, '→') : null,
          h('button', { class: 'btn sm sec', onclick: () => addTaskModal(x) }, 'Edit'),
          h('button', { class: 'btn sm sec', onclick: () => confirmBox('Delete task?', x.title, 'Delete', async () => { await api('/api/tasks/' + x.id, { method: 'DELETE' }); await refreshMeta(); render(); }) }, 'Delete'))));
    });
    cols.append(col);
  });
  el.append(cols);
};

// ---------------------------------------------------------------- Plan model
V.plan = async el => {
  const [saved, k] = await Promise.all([api('/api/plan'), api('/api/kpis' + asofq())]);
  setBanner(k);
  const plan = state.meta.plan, ev = plan.e_values, goal = 2200;
  const alloc = { ...plan.allocation }; let reserve = plan.reserve, budget = plan.budget;
  const ids = Object.keys(NAMES);
  el.append(h('h2', {}, 'Plan model: next edition'), h('p', { class: 'sub' }, 'Change the spend per channel and see the visitors it should deliver. The base figures come from the stored 2025 data, so edited data changes the model.'));
  const out = h('div'), chart = h('div'), tableBox = h('div'), sens = h('div');
  const inputs = {};
  const ctl = h('div', { class: 'row' });
  const resI = h('input', { type: 'number', value: reserve, style: 'width:90px', onchange: e => { reserve = +e.target.value; recalc(); } });
  const budI = h('input', { type: 'number', value: budget, style: 'width:100px', onchange: e => { budget = +e.target.value; } });
  const eSel = h('select', {}, ...Object.entries(ev).map(([n, v]) => h('option', { value: v }, `e = ${v} (${n})`))); eSel.value = ev.central;
  ctl.append(h('span', {}, 'Show-up reserve ₹'), resI, h('span', {}, 'Total budget ₹'), budI, h('span', {}, 'Optimise with'), eSel,
    h('button', { class: 'btn sec sm', onclick: async () => { try { const r = await api('/api/plan/optimise', { method: 'POST', body: { channel_budget: budget - reserve, e: +eSel.value } }); Object.assign(alloc, r.allocation); ids.forEach(i => inputs[i].value = alloc[i]); recalc(); toast('Optimised allocation loaded (not saved yet)'); } catch (e) { toast(e.message, true); } } }, 'Optimise'),
    h('button', { class: 'btn sm', onclick: async () => { try { await api('/api/plan/save', { method: 'POST', body: { allocation: alloc, reserve, budget } }); toast('Plan saved'); await refreshMeta(); render(); } catch (e) { toast(e.message, true); } } }, 'Save as plan'),
    h('button', { class: 'btn sec sm', onclick: () => { Object.assign(alloc, plan.allocation); reserve = plan.reserve; resI.value = reserve; ids.forEach(i => inputs[i].value = alloc[i]); recalc(); } }, 'Reload saved'));
  async function recalc() {
    try {
      const names = Object.keys(ev);
      const rs = await Promise.all(names.map(n => api('/api/plan/evaluate', { method: 'POST', body: { allocation: alloc, e: ev[n], reserve } })));
      const st = await api('/api/plan/evaluate', { method: 'POST', body: { allocation: alloc, e: ev.high, show_lift_pp: plan.stretch_show_lift_pp, reserve } });
      const central = rs[names.indexOf('central')];
      const t = h('table'), tb = h('tbody');
      t.append(h('thead', {}, h('tr', {}, ...['Channel', '2025 spend', 'Plan spend ₹', '× of 2025', 'Registered', 'Attended', '₹ / attendee'].map((x, i) => h('th', { class: i > 0 ? 'n' : '' }, x)))), tb);
      central.channels.forEach(c => {
        const inp = inputs[c.campaign_id] || (inputs[c.campaign_id] = h('input', { type: 'number', value: alloc[c.campaign_id], step: 500, style: 'width:100px', 'aria-label': 'Plan spend ' + c.channel, onchange: e => { alloc[c.campaign_id] = +e.target.value; recalc(); } }));
        const tr = h('tr'); tr.append(h('td', { html: `<b>${esc(c.channel)}</b>` }), h('td', { class: 'n' }, inr(c.spend_2025)), h('td', { class: 'n' }, inp), h('td', { class: 'n', style: (c.x_of_2025 < 0.5 || c.x_of_2025 > 2) ? 'color:#b42318;font-weight:700' : '' }, c.x_of_2025 + '×'),
          h('td', { class: 'n' }, num(c.registered)), h('td', { class: 'n' }, num(c.attended)), h('td', { class: 'n' }, inr(c.cost_per_attendee))); tb.append(tr);
      });
      const T = central.totals, key = h('tr', { class: 'key' }); key.innerHTML = `<td>Channels total</td><td class="n">${inr(central.channels.reduce((s, c) => s + c.spend_2025, 0))}</td><td class="n">${inr(T.spend)}</td><td></td><td class="n">${num(T.registered)}</td><td class="n">${num(T.attended)}</td><td class="n"></td>`; tb.append(key);
      tableBox.innerHTML = ''; tableBox.append(h('div', { class: 'scroll' }, t));
      const tot = T.spend + reserve;
      tableBox.append(h('div', { class: 'mut', style: 'font-size:12.5px;margin-top:6px' }, `Channels ${inr(T.spend)} + reserve ${inr(reserve)} = ${inr(tot)} `, tot > budget ? h('b', { style: 'color:#b42318' }, `(over the ${inr(budget)} budget by ${inr(tot - budget)})`) : h('b', { style: 'color:#067647' }, `(within the ${inr(budget)} budget)`), '. Spend per channel is modelled only within 0.5× to 2× of its 2025 spend; outside that the numbers are extrapolation.'));
      const rows = [{ label: '2025 actual', value: saved.outcomes.visitors_2025, color: '#9dc8f7' }, ...names.map((n, i) => ({ label: `${n[0].toUpperCase() + n.slice(1)} (e = ${ev[n]})`, value: rs[i].totals.visitors, color: ['#519ced', '#257de0', '#1b64be'][i] })), { label: `Stretch (+${plan.stretch_show_lift_pp} pp show rate)`, value: st.totals.visitors, color: '#0e3d7e' }];
      chart.innerHTML = hbar({ rows, max: 3000, refs: [{ v: goal, label: 'goal 2,200' }], labelW: 190 }) + `<div class="mut" style="font-size:12px">Verified visitors = attributed attendees + ${num(T.walkins)} walk-ins held flat. Cost per visitor (reserve included): 2025 ${inr(saved.outcomes.cost_per_visitor_2025)} → plan ${inr(rs[0].totals.cost_per_visitor)} (base) / ${inr(rs[2].totals.cost_per_visitor)} (optimistic) / ${inr(st.totals.cost_per_visitor)} (stretch).</div>`;
    } catch (e) { toast(e.message, true); }
  }
  const s = saved.sensitivity, sr = h('table'), sb = h('tbody'); sr.append(h('thead', {}, h('tr', {}, ...['Spend cap per channel', 'Base (e 0.5)', 'Central (e 0.6)', 'Optimistic (e 0.7)'].map((x, i) => h('th', { class: i ? 'n' : '' }, x)))), sb);
  s.visitors_by_cap_and_e.forEach(r => { const tr = h('tr'); tr.innerHTML = `<td>${r.cap_x_of_2025}× of 2025</td><td class="n">${num(r.base)}</td><td class="n">${num(r.central)}</td><td class="n">${num(r.high)}</td>`; sb.append(tr); });
  sens.append(sr, h('div', { class: 'mut', style: 'font-size:12px;margin-top:5px' }, `Visitors from re-optimising the ${inr(s.channel_budget)} channel budget under each cap and exponent.`));
  el.append(panel('Spend by channel', ctl, tableBox), h('div', { class: 'grid g2', style: 'margin-top:14px' }, panel('Expected verified visitors', chart), panel('How sensitive is it?', sens)));
  el.append(h('div', { class: 'assume', style: 'margin-top:14px' }, assume('MODEL ASSUMPTIONS'), h('ul', { style: 'margin:6px 0 0 18px;padding:0' }, ...[
    `Each channel scales as (new spend ÷ 2025 spend)^e with e = ${Object.values(ev).join(' / ')}: diminishing returns, not measured in the data. The 2025 data has one spend level per channel, so e cannot be fitted.`,
    'Spend is bounded to 0.5× to 2× of 2025 per channel; walk-ins stay at 2025 level; show rates stay at 2025 per channel in base/central/optimistic.',
    `Stretch adds a ${plan.stretch_show_lift_pp} pp show-rate lift (reminders, QR pass) capped at 95%. It is a target to test with a 20% holdout, not an observed effect.`,
    'The Delhi-NCR audience pool per channel is not in the data, so potential is sized from the top, not from channel pools.'].map(x => h('li', {}, x)))));
  recalc();
};

// ---------------------------------------------------------------- Data
let dataState = { table: 'checkins', q: '', offset: 0, dups: false };
V.data = async el => {
  const meta = state.meta, [aud, k] = await Promise.all([api('/api/audit?limit=25'), api('/api/kpis' + asofq())]);
  setBanner(k);
  el.append(h('h2', {}, 'Data'), h('p', { class: 'sub' }, 'The original dataset is stored as imported (duplicates included, flagged not deleted). Edit rows to test; the dashboard, board, plan and chatbot recompute from the stored rows. Reset restores the original.'));
  // reset + export
  el.append(h('div', { class: 'grid g2' },
    panel('Reset to original', h('p', { style: 'margin:0 0 8px' }, 'Re-load the original CampusFest rows from the seed files (also kept as the original .xlsx in data/original).'),
      h('div', { class: 'row' },
        h('button', { class: 'btn red sm', onclick: () => confirmBox('Reset data?', 'This discards every row you added, changed or deleted. Tasks, plan and settings are kept.', 'Reset data', async () => { await api('/api/reset', { method: 'POST', body: { scope: 'data' } }); toast('Data reset to the original'); await refresh(); }) }, 'Reset data only'),
        h('button', { class: 'btn red sm', onclick: () => confirmBox('Reset everything?', 'This restores the original data AND the starter tasks, plan, thresholds and settings. Your own tasks are deleted.', 'Reset everything', async () => { await api('/api/reset', { method: 'POST', body: { scope: 'all' } }); toast('Everything reset'); await refresh(); }) }, 'Reset everything'))),
    panel('Rows in the database', (() => { const t = h('table'), tb = h('tbody'); t.append(h('thead', {}, h('tr', {}, h('th', {}, 'Table'), h('th', { class: 'n' }, 'Rows'), h('th', { class: 'n' }, 'Duplicates ignored'), h('th', {}, ''))), tb);
      meta.tables.forEach(x => { const c = meta.counts[x.table], tr = h('tr'); tr.innerHTML = `<td>${esc(x.label)}</td><td class="n">${num(c.rows)}</td><td class="n">${c.duplicate_rows_ignored || '–'}</td><td><a href="/api/export/${x.table}.csv">CSV</a></td>`; tb.append(tr); }); return h('div', { class: 'scroll', style: 'max-height:230px' }, t); })())));

  // browse / edit
  const box = h('div'); el.append(h('div', { style: 'margin-top:14px' }, panel('Browse and edit rows', box)));
  async function load() {
    const d = await api(`/api/data/${dataState.table}?limit=25&offset=${dataState.offset}&q=${encodeURIComponent(dataState.q)}${dataState.dups ? '&dups=1' : ''}`);
    const info = meta.tables.find(x => x.table === dataState.table);
    box.innerHTML = '';
    const tsel = h('select', { 'aria-label': 'Table', onchange: e => { dataState = { table: e.target.value, q: '', offset: 0, dups: false }; load(); } }, ...meta.tables.map(x => h('option', { value: x.table }, x.label))); tsel.value = dataState.table;
    const qin = h('input', { type: 'text', placeholder: 'Search…', value: dataState.q, 'aria-label': 'Search rows', onkeydown: e => { if (e.key === 'Enter') { dataState.q = e.target.value; dataState.offset = 0; load(); } } });
    const dchk = h('input', { type: 'checkbox', id: 'dchk', onchange: e => { dataState.dups = e.target.checked; dataState.offset = 0; load(); } }); dchk.checked = dataState.dups;
    box.append(h('div', { class: 'row', style: 'margin-bottom:8px' }, tsel, qin, info.key ? h('label', { for: 'dchk', style: 'display:flex;gap:5px;align-items:center' }, dchk, 'duplicates only') : null,
      h('button', { class: 'btn sm', onclick: () => rowModal(info, null) }, '+ Add row')));
    const t = h('table'), tb = h('tbody');
    const shown = d.columns.filter(c => !['owner_id', 'campaign_name', 'owner_name', 'person_name'].includes(c) || d.columns.length < 8);
    t.append(h('thead', {}, h('tr', {}, ...shown.map(c => h('th', {}, c)), h('th', {}, ''))), tb);
    d.rows.forEach(r => { const tr = h('tr', { style: r.dup ? 'opacity:.55' : '' }); shown.forEach(c => tr.append(h('td', { style: 'max-width:240px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap', title: String(r[c] ?? '') }, r[c] == null ? '' : String(r[c]))));
      tr.append(h('td', { style: 'white-space:nowrap' }, r.dup ? h('span', { class: 'badge off', title: 'Same stable id appeared earlier: ignored by every metric' }, 'duplicate ') : null, h('button', { class: 'btn sm sec', onclick: () => rowModal(info, r) }, 'Edit'), ' ',
        h('button', { class: 'btn sm sec', onclick: () => confirmBox('Delete this row?', `Row ${r._rid} of ${info.label}. Reset restores it.`, 'Delete', async () => { await api(`/api/data/${info.table}/${r._rid}`, { method: 'DELETE' }); toast('Row deleted'); await refresh(); }) }, 'Delete'))); tb.append(tr); });
    box.append(h('div', { class: 'scroll' }, t));
    box.append(h('div', { class: 'row', style: 'margin-top:8px' }, h('button', { class: 'btn sm sec', disabled: dataState.offset === 0, onclick: () => { dataState.offset = Math.max(0, dataState.offset - 25); load(); } }, 'Prev'),
      h('span', { class: 'mut' }, `${d.total ? dataState.offset + 1 : 0}–${Math.min(d.total, dataState.offset + 25)} of ${num(d.total)}`),
      h('button', { class: 'btn sm sec', disabled: dataState.offset + 25 >= d.total, onclick: () => { dataState.offset += 25; load(); } }, 'Next'),
      h('span', { class: 'mut' }, 'Tip: add a check-in with result "admitted" and verification "verified" for an external person and watch Verified visitors rise by 1.')));
  }
  function rowModal(info, r) {
    const inputs = {}; const form = h('div', { class: 'form' });
    info.columns.forEach(c => { const isKey = c === info.key; const inp = h('input', { type: 'text', value: r ? (r[c] ?? '') : '', disabled: !!(r && isKey), placeholder: isKey && !r ? 'auto (U-…) if blank' : (c.endsWith('_at') || c === 'activity_date' ? 'YYYY-MM-DD HH:MM:SS' : '') }); inputs[c] = inp; form.append(field(c + (info.types[c] === 'INTEGER' ? ' (number)' : ''), inp)); });
    modal(r ? `Edit row ${r._rid} · ${info.label}` : `Add row · ${info.label}`, h('div', { style: 'max-height:60vh;overflow:auto' }, form), [{ label: r ? 'Save changes' : 'Add row', fn: async () => {
      const values = {}; for (const [c, i] of Object.entries(inputs)) { if (r && c === info.key) continue; if (r ? i.value !== String(r[c] ?? '') : i.value !== '') values[c] = i.value; }
      if (r) await api(`/api/data/${info.table}/${r._rid}`, { method: 'PUT', body: { values } }); else await api(`/api/data/${info.table}`, { method: 'POST', body: { values } });
      toast('Saved. Numbers recomputed.'); await refresh();
    } }]);
  }
  await load();

  // settings
  const th = meta.thresholds, esr = meta.expected_show_rate, wk = h('input', { type: 'checkbox', id: 'wk' }); wk.checked = meta.walkins_count_as_identified;
  const rateInputs = {}; const grid = h('div', { class: 'row' }, ...Object.keys(NAMES).map(id => h('label', { style: 'font-size:12.5px' }, NAMES[id] + ' ', rateInputs[id] = h('input', { type: 'number', step: '0.01', min: 0, max: 1, value: esr[id], style: 'width:84px' }))));
  el.append(h('div', { class: 'grid g2', style: 'margin-top:14px' },
    panel('Settings', h('div', { class: 'row' }, wk, h('label', { for: 'wk' }, 'Count walk-ins (no campaign) in "identified external people"')),
      h('p', { class: 'mut', style: 'font-size:12.5px;margin:6px 0' }, 'Expected show rate per channel (share of registrants who attend). Defaults come from the 2025 data; used by the decision rule before outcomes are known.'), grid,
      h('div', { class: 'row', style: 'margin-top:8px' }, h('button', { class: 'btn sm', onclick: async () => { try { const e = {}; Object.keys(rateInputs).forEach(id => e[id] = +rateInputs[id].value); await api('/api/settings', { method: 'POST', body: { expected_show_rate: e, walkins_count_as_identified: wk.checked } }); toast('Settings saved'); await refresh(); } catch (er) { toast(er.message, true); } } }, 'Save settings'))),
    panel('Recent changes (audit log)', h('div', { class: 'scroll', style: 'max-height:260px' }, (() => { const t = h('table'), tb = h('tbody'); t.append(h('thead', {}, h('tr', {}, h('th', {}, 'When'), h('th', {}, 'Action'), h('th', {}, 'Where'), h('th', {}, 'Detail'))), tb);
      aud.audit.forEach(a => { const tr = h('tr'); tr.innerHTML = `<td style="white-space:nowrap">${esc(a.ts)}</td><td>${esc(a.action)}</td><td>${esc(a.table_name)} ${esc(a.key)}</td><td style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(a.detail)}">${esc(a.detail)}</td>`; tb.append(tr); }); return t; })()))));
};
