/* Dashboard and Decision board */
'use strict';

function kpiTile(label, value, of, p, note) {
  return h('div', { class: 'card kpi' }, h('div', { class: 'lab' }, label), h('div', { class: 'val' }, value),
    h('div', { class: 'of' }, of || ''), p != null ? h('div', { class: 'bar', role: 'img', 'aria-label': label + ' ' + p + '% of goal' }, h('i', { style: `width:${Math.min(100, p)}%` })) : null,
    note ? h('div', { class: 'mut', style: 'font-size:12px;margin-top:5px' }, note) : null);
}

V.dashboard = async el => {
  const q = asofq();
  const [k, f, eco, ts, board, arr] = await Promise.all([api('/api/kpis' + q), api('/api/funnel' + q), api('/api/channels' + q), api('/api/timeseries' + q), api('/api/board' + q), api('/api/arrivals' + q)]);
  setBanner(k);
  const g = k.goals || {}, p = k.pct_of_goal || {};
  const started = k.days_to_event <= 0;
  el.append(h('h2', {}, 'Attendee growth dashboard'), h('p', { class: 'sub' }, 'Every figure is a live query over the stored rows. Edit the data (Data tab) or move the as-of date and the numbers, the decision board and the chatbot all change.'));
  el.append(h('div', { class: 'grid g4' },
    kpiTile('Verified visitors', num(k.verified_visitors), `of ${num(g.verified_visitors)} goal · ${pct(p.verified_visitors)}`, p.verified_visitors,
      started ? 'Distinct external people, admitted + verified' : 'Event has not started at this date: check-ins not yet possible'),
    kpiTile('Registered', num(k.registered), `of ${num(g.registered)} goal · ${pct(p.registered)}`, p.registered, `${num(k.confirmed)} currently confirmed (latest status)`),
    kpiTile('Identified external people', num(k.identified), `of ${num(g.identified)} goal · ${pct(p.identified)}`, p.identified, `${num(k.identified_from_campaigns)} from campaigns + ${num(k.walkins_identified)} walk-ins`),
    kpiTile('Net marketing spend', inr(k.spend_net), `of ${inr(g.spend_limit)} limit · ${pct(p.spend_limit)}`, p.spend_limit, `${k.cost_per_visitor ? inr(k.cost_per_visitor) + ' per verified visitor' : 'no visitors yet'} · credits netted: ${inr(k.credits_in_spend)}`)));

  // funnel
  const maxp = Math.max(...f.stages.filter(s => s.unit === 'people').map(s => s.count), 1);
  const ev = f.stages.filter(s => s.unit === 'events'), pe = f.stages.filter(s => s.unit === 'people');
  const evMax = Math.max(...ev.map(s => s.count), 1);
  const rows = [...ev.map((s, i) => ({ label: s.stage, value: s.count, color: RAMP[i], text: num(s.count) + (s.conv_from_prev != null ? `  (${s.conv_from_prev}%)` : ''), tip: `${s.stage}: ${num(s.count)} events` })),
  ...pe.map((s, i) => ({ label: s.stage, value: s.count, color: RAMP[4 + i], text: num(s.count) + (s.conv_from_prev != null ? `  (${s.conv_from_prev}%)` : ''), tip: `${s.stage}: ${num(s.count)} people` }))];
  const fun = h('div');
  fun.innerHTML = `<div class="mut" style="font-size:12.5px;margin-bottom:4px">Events (anonymous counts), scaled to ${num(evMax)}</div>` +
    hbar({ rows: rows.slice(0, ev.length), max: evMax, labelW: 205 }) +
    `<div class="mut" style="font-size:12.5px;margin:8px 0 4px">People (distinct external people), scaled to ${num(maxp)}</div>` +
    hbar({ rows: rows.slice(ev.length), max: maxp, labelW: 205 }) +
    `<div class="mut" style="font-size:12px">% = share of the previous stage. ${esc(f.note)} Walk-ins attended: ${num(f.walkins_attended)} (no campaign).</div>`;
  const tsBox = h('div'), spBox = h('div');
  el.append(h('div', { class: 'grid g2', style: 'margin-top:14px' }, panel('Funnel', fun),
    panel('People over time (cumulative)', tsBox)));
  lineChart(tsBox, { days: ts.days, markers: [{ date: ts.event_starts_at.slice(0, 10), label: 'Event' }],
    series: [{ name: 'Identified', color: '#257de0', values: ts.cum_identified }, { name: 'Registered', color: '#f47230', values: ts.cum_registered }] });

  // channel table
  const stat = {}; board.rows.forEach(r => stat[r.campaign_id] = r);
  const maxc = Math.max(...eco.channels.map(c => c.cost_per_attendee || 0), 1);
  const t = h('table'), tb = h('tbody');
  t.append(h('thead', {}, h('tr', {}, ...['Channel', 'Spend', 'Identified', 'Registered', 'Attended', 'Show rate', '₹ / registration', '₹ / attendee', 'Decision'].map((x, i) => h('th', { class: i && i < 8 ? 'n' : '' }, x)))), tb);
  eco.channels.slice().sort((a, b) => (a.cost_per_attendee ?? 1e9) - (b.cost_per_attendee ?? 1e9)).forEach(c => {
    const tr = h('tr'); tr.innerHTML = `<td><b>${esc(c.name)}</b><div class="mut" style="font-size:11.5px">${esc(c.campaign_id)}</div></td><td class="n">${inr(c.spend)}</td><td class="n">${num(c.identified)}</td><td class="n">${num(c.registered)}</td><td class="n">${num(c.attended)}</td><td class="n">${pct(c.show_rate_pct)}</td><td class="n">${inr(c.cost_per_registration)}</td>` +
      `<td class="n"><div style="display:flex;gap:6px;align-items:center;justify-content:flex-end"><span style="width:70px;height:8px;background:#e2e8f0;border-radius:3px;display:inline-block"><i style="display:block;height:8px;border-radius:3px;background:#257de0;width:${(c.cost_per_attendee || 0) / maxc * 100}%"></i></span><b>${inr(c.cost_per_attendee)}</b></div></td><td>${chip(stat[c.campaign_id]?.status)}</td>`;
    tb.append(tr);
  });
  const tt = eco.totals, tr = h('tr', { class: 'key' }); tr.innerHTML = `<td>All campaign channels</td><td class="n">${inr(tt.spend)}</td><td class="n">${num(tt.identified)}</td><td class="n">${num(tt.registered)}</td><td class="n">${num(tt.attended_from_campaigns)}</td><td class="n">${pct(tt.show_rate_pct)}</td><td class="n"></td><td class="n">${inr(tt.cost_per_attributed_attendee)}</td><td></td>`; tb.append(tr);
  el.append(h('div', { style: 'margin-top:14px' }, panel('Channel economics ' + '(first-touch credit; cheapest first)', h('div', { class: 'scroll' }, t),
    h('div', { class: 'mut', style: 'font-size:12px;margin-top:6px' }, `Walk-ins (${num(tt.walkins_attended)} attended) have no campaign: they are unattributed, not free, and sit outside this table. Decision = scale / change / stop from the Decision board.`))));

  // spend + event day
  const sp = ts.cum_spend, lim = g.spend_limit;
  el.append(h('div', { class: 'grid g2', style: 'margin-top:14px' }, panel('Cumulative net marketing spend vs limit', spBox), panel('Event days', evBox = h('div'))));
  lineChart(spBox, { days: ts.days, series: [{ name: 'Net spend', color: '#257de0', values: sp }], ref: lim ? { v: lim, label: 'limit ' + inr(lim) } : null, fmt: v => v >= 1000 ? '₹' + Math.round(v / 1000) + 'k' : '₹' + v });
  const hrs = arr.distinct_people_scanned_by_hour, days = Object.keys(arr.unique_per_day);
  if (days.length) {
    const hs = [...new Set(hrs.map(r => r.hour))].sort((a, b) => a - b);
    const lab = d => new Date(d + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
    evBox.innerHTML = `<div class="row" style="margin-bottom:6px">${days.map(d => `<span><b style="font-size:20px;color:#0b1f44">${num(arr.unique_per_day[d])}</b> <span class="mut">unique on ${lab(d)}</span></span>`).join('')}<span><b style="font-size:20px;color:#0b1f44">${num(arr.attended_both_days)}</b> <span class="mut">came both days</span></span></div><div id="hrchart"></div><div class="mut" style="font-size:12px">${esc(arr.note)}</div>`;
    columnChart($('#hrchart', evBox), { cats: hs.map(x => x + ':00'), series: days.slice(0, 2).map((d, i) => ({ name: lab(d), color: i ? '#f47230' : '#257de0', values: hs.map(hh => (hrs.find(r => r.day === d && r.hour === hh) || {}).people || 0) })) });
  } else evBox.innerHTML = '<p class="mut">No check-ins at this as-of moment.</p>';

  // notes
  const rules = h('div', { class: 'grid g2', style: 'margin-top:14px' },
    h('div', { class: 'note' }, h('b', {}, 'How the data is counted '), fact('DATA RULES'), h('ul', { style: 'margin:6px 0 0 18px;padding:0' },
      ...['Only external people count; internal, staff and test people are excluded.', 'Attended = distinct person with an admitted + verified check-in. Pending, denied and unverified scans are ignored.',
        'Import-retry duplicates are ignored by stable id (kept in the table, flagged, never deleted).', 'Registration status is a history: the latest version on or before the as-of moment is the current one.',
        'Spend is net of credit rows. Targets use the version in force at the as-of moment.', 'Impressions, clicks, sessions and form starts are event counts, never added to people.'].map(x => h('li', {}, x)))),
    h('div', { class: 'assume' }, assume(), h('ul', { style: 'margin:6px 0 0 18px;padding:0' },
      ...['Entry is free (the data has no ticket price or revenue).', 'Delhi-NCR is the setting from the assignment; the data has no city field.', 'Walk-ins count in "identified" (setting in Data tab).',
        'Credit is first touch; in this dataset first-touch, registration and check-in campaigns agree for every person.'].map(x => h('li', {}, x)))));
  el.append(rules);
};
let evBox;

V.board = async el => {
  const q = asofq();
  const [b, pace] = await Promise.all([api('/api/board' + q), api('/api/pacing' + q)]);
  const k = await api('/api/kpis' + q); setBanner(k);
  const th = b.thresholds;
  el.append(h('h2', {}, 'Decision board'), h('p', { class: 'sub' }, 'One rule for every channel, read weekly from T-28. Move the as-of date to replay any past week; nothing after that moment is read.'));
  const sc = h('input', { type: 'number', value: th.scale_line, style: 'width:80px', 'aria-label': 'Scale line' }), st = h('input', { type: 'number', value: th.stop_line, style: 'width:80px', 'aria-label': 'Stop line' });
  el.append(h('div', { class: 'note' }, h('b', {}, 'Rule '), fact('DECISION RULE'), ' ', b.rule,
    h('div', { class: 'row', style: 'margin-top:8px' }, h('span', {}, 'Scale at or below ₹'), sc, h('span', {}, 'Stop above ₹'), st,
      h('button', { class: 'btn sm', onclick: async () => { try { await api('/api/settings', { method: 'POST', body: { thresholds: { scale_line: +sc.value, stop_line: +st.value } } }); toast('Thresholds saved'); refresh(); } catch (e) { toast(e.message, true); } } }, 'Save thresholds'),
      h('span', { class: 'mut' }, `Previous read: ${b.previous_read_as_of.slice(0, 10)} · expected show rate = each channel's 2025 show rate (editable in Data tab)`))));
  const t = h('table'), tb = h('tbody');
  t.append(h('thead', {}, h('tr', {}, ...['Bet / channel', 'Spend', 'Registered', '₹ / registration', 'Expected show', '₹ / expected attendee', 'Previous read', 'Status', 'What to do', 'Early signals', ''].map((x, i) => h('th', { class: i > 0 && i < 7 ? 'n' : '' }, x)))), tb);
  const mx = Math.max(300, ...b.rows.map(r => r.cost_per_expected_attendee || 0));
  b.rows.forEach(r => {
    const tr = h('tr');
    const w = v => (v || 0) / mx * 100;
    tr.innerHTML = `<td style="min-width:150px"><b>${esc(r.channel)}</b><div class="mut" style="font-size:11.5px">${esc(r.bet || '')}</div></td><td class="n">${inr(r.spend)}</td><td class="n">${num(r.registered)}</td><td class="n">${inr(r.cost_per_registration)}</td><td class="n">${pct(r.expected_show_rate_pct)}</td>` +
      `<td class="n"><b>${inr(r.cost_per_expected_attendee)}</b><div style="position:relative;height:8px;background:#e2e8f0;border-radius:3px;margin-top:3px"><i style="display:block;height:8px;border-radius:3px;background:#257de0;width:${w(r.cost_per_expected_attendee)}%"></i><u style="position:absolute;left:${w(th.scale_line)}%;top:-2px;height:12px;border-left:2px solid #067647;text-decoration:none"></u><u style="position:absolute;left:${w(th.stop_line)}%;top:-2px;height:12px;border-left:2px solid #b42318;text-decoration:none"></u></div></td>` +
      `<td class="n">${inr(r.previous_read)}</td><td>${chip(r.status)}${r.raw_read_status === 'stop' && !r.confirmed_by_reads ? '<div class="mut" style="font-size:11.5px">first read above the stop line</div>' : ''}</td><td style="min-width:180px">${esc(r.action)}</td>` +
      `<td style="min-width:190px">${(r.signals || []).map(s => `<div style="font-size:12px"><b>${esc(s.signal)}:</b> ${esc(s.value)} ${chip(s.status)}<div class="mut">${esc(s.rule)}</div></div>`).join('') || '<span class="mut">–</span>'}</td>`;
    const td = h('td', {}, h('button', { class: 'btn sm sec', onclick: () => addTaskModal({ title: `${({ scale: 'Scale', change: 'Fix', stop: 'Review stop for' })[r.status] || 'Review'} ${r.channel}`, campaign_id: r.campaign_id, bet: r.bet || '', description: r.action, priority: r.status === 'stop' ? 'high' : 'medium' }) }, '+ Task'));
    tr.append(td); tb.append(tr);
  });
  el.append(h('div', { class: 'panel scroll', style: 'margin-top:12px' }, t, h('div', { class: 'mut', style: 'font-size:12px;margin-top:6px' }, 'Bar marks: green tick = scale line, red tick = stop line. Cost per expected attendee = cost per registration ÷ expected show rate; it is readable before the event because it does not need the outcome.')));

  // pacing
  const pt = h('table'), ptb = h('tbody'); pt.append(h('thead', {}, h('tr', {}, ...['Checkpoint', 'Registered then', 'Needed for base plan', 'Pace'].map((x, i) => h('th', { class: i ? 'n' : '' }, x)))), ptb);
  pace.checkpoints.forEach(c => { const tr = h('tr'); tr.innerHTML = `<td>T-${c.t_minus_days} <span class="mut">${c.as_of.slice(0, 10)}</span></td><td class="n">${c.registered == null ? '–' : num(c.registered)}</td><td class="n">${num(c.needed_for_base_plan)}</td><td class="n">${c.pace_pct == null ? '–' : c.pace_pct + '%'}</td>`; ptb.append(tr); });
  el.append(h('div', { class: 'grid g2', style: 'margin-top:14px' }, panel('Registration pace vs the base plan', h('p', { style: 'margin:0 0 8px' },
    pace.pace_pct != null ? `At this date: ${num(pace.registered_now)} registered vs about ${num(pace.expected_now_if_on_2025_curve)} needed on the 2025 curve (${pace.pace_pct}%). Status: ` : `At this date: ${num(pace.registered_now)} registered. Status: `, h('b', {}, pace.status || '–')),
    h('div', { class: 'scroll' }, pt), h('div', { class: 'mut', style: 'font-size:12px;margin-top:6px' }, pace.rule + ` Base plan = ${num(pace.base_plan_registrations)} registrations (from the Plan model).`)),
    panel('Reading this board', h('ul', { style: 'margin:0 0 0 18px;padding:0' }, ...['Replaying 2025 at T-21 (pick it in the As-of menu) already separates the channels: Paid Social (about ₹263) and Creator Partners (about ₹452) sit above the ₹150 stop line, while Referrals, Search and Community are at or under the ₹110 scale line, three weeks before the event.',
      'A stop needs the same read twice in a row (one week apart); a single read above the line is shown as "change".', 'Early signals are the idea-specific checks from the strategy (brochure share, opt-outs, search registrations vs 2025).',
      'On the 2025 data itself the search comparison is 1.0x by construction; it becomes informative once new-cycle data is loaded.'].map(x => h('li', {}, x))))));
};
