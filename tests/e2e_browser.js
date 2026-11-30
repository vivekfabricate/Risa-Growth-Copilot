// End-to-end UI check through Chrome DevTools (Node 22+, Google Chrome installed).
// Usage: start the app (python3 app.py), then:  node tests/e2e_browser.js [http://localhost:8000] [chrome-binary]
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const BASE = process.argv[2] || 'http://localhost:8000';
const CHROME = process.argv[3] || 'google-chrome';
const PORT = 9400 + Math.floor(Math.random() * 300);
const sleep = ms => new Promise(r => setTimeout(r, ms));
let failures = 0;
const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) failures++; };

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'gc-chrome-'));
  const chrome = spawn(CHROME, ['--headless=new', '--no-sandbox', '--disable-gpu', `--remote-debugging-port=${PORT}`, `--user-data-dir=${dir}`, '--window-size=1500,1400', 'about:blank'], { stdio: 'ignore' });
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); if (targets.find(t => t.type === 'page')) break; } catch (e) {} await sleep(200); }
  const ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise(r => ws.addEventListener('open', r));
  let id = 0; const pend = {}; const errors = [];
  ws.addEventListener('message', m => { const d = JSON.parse(m.data); if (d.id && pend[d.id]) { pend[d.id](d); delete pend[d.id]; } else if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); else if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') errors.push(d.params.args.map(a => a.value).join(' ')); });
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pend[i] = r; ws.send(JSON.stringify({ id: i, method, params })); });
  const js = async expr => { const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }); if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 300)); return r.result.result.value; };
  const waitFor = async (expr, ms = 8000) => { const t = Date.now(); while (Date.now() - t < ms) { try { if (await js(expr)) return true; } catch (e) {} await sleep(150); } return false; };
  await send('Runtime.enable'); await send('Page.enable');
  const api = (p, o) => js(`fetch('${BASE}${p}', ${JSON.stringify(o || {})}).then(r => r.json())`);

  try {
    await send('Page.navigate', { url: BASE + '/#dashboard' });
    ok(await waitFor(`document.querySelector('.kpi .val') && document.querySelector('.kpi .val').textContent.includes('2,050')`), 'dashboard shows 2,050 verified visitors');
    ok(await js(`document.querySelectorAll('#main svg').length >= 4`), 'dashboard charts rendered');
    ok(await js(`document.querySelector('#main').textContent.includes('Student Referrals')`), 'channel table rendered');

    for (const [tab, needle] of [['Decision board', 'cost per expected attendee'], ['Campaigns & tasks', 'Campaign plan'], ['Plan model', 'Expected verified visitors'], ['Data', 'Reset to original']]) {
      await js(`[...document.querySelectorAll('#nav button')].find(b => b.textContent === ${JSON.stringify(tab)}).click()`);
      ok(await waitFor(`document.querySelector('#main').textContent.includes(${JSON.stringify(needle)})`), `tab "${tab}" loads`);
    }
    await js(`[...document.querySelectorAll('#nav button')].find(b => b.textContent === 'Plan model').click()`);
    ok(await waitFor(`document.querySelector('#main').textContent.includes('2,465')`), 'plan model shows central 2,465 visitors');

    // as-of replay
    await js(`[...document.querySelectorAll('#nav button')].find(b => b.textContent === 'Decision board').click()`);
    await js(`(() => { const s = document.querySelector('#asof'); s.value = 'T-21'; s.dispatchEvent(new Event('change')); })()`);
    ok(await waitFor(`document.querySelector('#main').textContent.includes('₹452')`), 'T-21 replay shows Creator Partners at ₹452');

    // chat: question, tool trace
    await js(`(() => { const s = document.querySelector('#asof'); s.value = ''; s.dispatchEvent(new Event('change')); })()`);
    await js(`[...document.querySelectorAll('#chat-suggest button')].find(b => b.textContent.startsWith('Which channel is cheapest')).click()`);
    ok(await waitFor(`[...document.querySelectorAll('.msg.bot')].some(m => m.textContent.includes('Student Referrals') && m.textContent.includes('tool call'))`), 'chatbot answers from tools and shows the tool trace');
    await js(`[...document.querySelectorAll('#chat-suggest button')].find(b => b.textContent.startsWith('What revenue')).click()`);
    ok(await waitFor(`[...document.querySelectorAll('.msg.bot')].some(m => m.textContent.toLowerCase().includes('no revenue'))`), 'chatbot says the data cannot answer revenue');

    // chat: propose -> confirm -> task exists only after click
    const before = (await api('/api/tasks')).tasks.length;
    await js(`[...document.querySelectorAll('#chat-suggest button')].find(b => b.textContent.startsWith('Create a task')).click()`);
    ok(await waitFor(`document.querySelector('.proposal')`), 'proposal card shown');
    ok((await api('/api/tasks')).tasks.length === before, 'no task created before confirmation');
    await js(`[...document.querySelectorAll('.proposal button')].find(b => b.textContent.startsWith('Confirm')).click()`);
    ok(await waitFor(`document.querySelector('.proposal') && document.querySelector('.proposal').textContent.includes('Created task')`), 'confirm creates the task');
    ok((await api('/api/tasks')).tasks.length === before + 1, 'task count +1 after confirmation');

    // data change flows to dashboard + chatbot, reset restores
    const ext = await js(`fetch('${BASE}/api/data/people?limit=400&offset=100').then(r=>r.json()).then(d=>d.rows.filter(r=>r.person_type==='external').map(r=>r.person_id))`);
    const have = new Set((await js(`fetch('${BASE}/api/data/checkins?limit=5000&q=admitted').then(r=>r.json()).then(d=>d.rows.map(r=>r.person_id))`)));
    const target = ext.find(p => !have.has(p));
    await api('/api/data/checkins', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ values: { person_id: target, occurred_at: '2025-04-13 12:00:00', result: 'admitted', verification: 'verified', source: 'manual' } }) });
    await js(`[...document.querySelectorAll('#nav button')].find(b => b.textContent === 'Dashboard').click()`);
    ok(await waitFor(`document.querySelector('.kpi .val') && document.querySelector('.kpi .val').textContent.includes('2,051')`), 'adding a verified check-in moves the dashboard to 2,051');
    await js(`(() => { document.querySelector('#chat-input').value = 'How many verified visitors did we get?'; document.querySelector('#chat-form').requestSubmit(); })()`);
    ok(await waitFor(`[...document.querySelectorAll('.msg.bot')].some(m => m.textContent.includes('2,051'))`), 'chatbot reports 2,051 after the edit');
    await api('/api/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ scope: 'data' }) });
    await js(`[...document.querySelectorAll('#nav button')].find(b => b.textContent === 'Data').click()`);
    await js(`[...document.querySelectorAll('#nav button')].find(b => b.textContent === 'Dashboard').click()`);
    ok(await waitFor(`document.querySelector('.kpi .val') && document.querySelector('.kpi .val').textContent.includes('2,050')`), 'reset restores 2,050');
    ok(errors.length === 0, 'no JavaScript errors' + (errors.length ? ': ' + errors.slice(0, 3).join(' | ') : ''));
  } catch (e) { console.log('FAIL exception: ' + e.message); failures++; }
  ws.close(); chrome.kill();
  console.log(failures ? `${failures} FAILED` : 'ALL PASSED');
  process.exit(failures ? 1 : 0);
})();
