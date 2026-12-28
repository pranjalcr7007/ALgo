'use strict';
const TABS = ['Dashboard', 'Orders', 'Positions', 'Funds', 'Activity', 'Alerts'];
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const number = new Intl.NumberFormat('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const num = v => v == null ? '–' : (v < 0 ? '−' : '') + number.format(Math.abs(v));
const rs = v => v == null ? '–' : (v < 0 ? '−' : '') + '₹' + number.format(Math.abs(v));
const near = v => Math.abs(v) < .005 ? 0 : v;
const signed = (v, format = rs) => { v = near(v); return (v > 0 ? '+' : '') + format(v); };
const tone = v => near(v) > 0 ? 'up' : near(v) < 0 ? 'down' : '';
const words = v => esc(String(v ?? '').replaceAll('_', ' '));
const ist = (v, options) => new Intl.DateTimeFormat('en-IN', {timeZone: 'Asia/Kolkata', hourCycle: 'h23', ...options}).format(typeof v === 'number' ? v * 1000 : new Date(v));
const time = v => ist(v, {hour: '2-digit', minute: '2-digit', second: '2-digit'});
const minute = v => ist(v, {hour: '2-digit', minute: '2-digit'});
const date = v => ist(v, {day: 'numeric', month: 'short'});
const strategy = v => v === 'etf' ? 'ETF' : esc(v[0].toUpperCase() + v.slice(1));
const side = v => `<span class="tag ${v === 'BUY' ? 'buy' : 'sell'}">${esc(v)}</span>`;
const symbolLink = v => `<button class="link" data-symbol="${esc(v)}">${esc(v)}</button>`;
const STATES = {PAPER_PENDING: 'Open', PARTIAL: 'Partly filled', FILLED: 'Complete', CANCELLED: 'Cancelled', REJECTED: 'Rejected', UNKNOWN: 'Unknown'};
const WORKING = ['PAPER_PENDING', 'PARTIAL', 'UNKNOWN'];

let data = null, chart = null, symbol = null, range = 'today', alertError = '', lastHtml = '';
let tab = TABS.find(t => t.toLowerCase() === location.hash.slice(1)) || 'Dashboard';

function table(columns, rows, foot = '') {
  const head = columns.map(c => `<th class="${c[2] || ''}">${c[0]}</th>`).join('');
  const body = rows.map(r => '<tr>' + columns.map(c => `<td class="${c[2] || ''}">${c[1](r)}</td>`).join('') + '</tr>').join('');
  return `<div class="scroll"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody>${foot}</table></div>`;
}
const empty = text => `<div class="empty">${text}</div>`;
const list = rows => '<dl>' + rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('') + '</dl>';
const profit = (v, percent) => `<span class="${tone(v)}">${signed(v)}${percent == null ? '' : ` (${signed(percent, num)}%)`}</span>`;

function lineChart(points, base, label, name) {
  if (points.length < 2) return empty('The line appears after two readings.');
  const W = 900, H = 220, R = 82, B = 22, values = points.map(p => p[1]).concat(base);
  let low = Math.min(...values), high = Math.max(...values);
  const pad = (high - low) * .1 || Math.max(1, Math.abs(high) * .001);
  low -= pad; high += pad;
  const x = i => i / (points.length - 1) * (W - R), y = v => (high - v) / (high - low) * (H - B - 8) + 8;
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p[1]).toFixed(1)}`).join('');
  const grid = [.1, .5, .9].map(f => low + (high - low) * f).map(v => `<line class="grid" x1="0" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${W - R + 8}" y="${y(v) + 4}">${rs(v)}</text>`).join('');
  const ticks = [0, .5, 1].map(f => Math.round(f * (points.length - 1))).map((i, n) => `<text x="${x(i)}" y="${H - 4}" text-anchor="${['start', 'middle', 'end'][n]}">${label(points[i][0])}</text>`).join('');
  hover[name] = {left: 0, width: W - R, count: points.length, total: W, text: i => `${label(points[i][0])}\n${rs(points[i][1])}`};
  return `<svg viewBox="0 0 ${W} ${H}" data-chart="${name}" role="img" aria-label="Account value, now ${rs(points.at(-1)[1])}">${grid}
    <line x1="0" x2="${W - R}" y1="${y(base)}" y2="${y(base)}" stroke="var(--soft)" stroke-dasharray="3 4"/>
    <path d="${path}" fill="none" stroke="var(--series)" stroke-width="2" stroke-linejoin="round"/>${ticks}<line class="cross" y1="0" y2="${H - B}" stroke="var(--soft)" visibility="hidden"/></svg>`;
}

function candleChart(c) {
  const W = 900, H = 330, R = 70, B = 22, bars = c.candles, slot = (W - R) / Math.max(75, bars.length);
  const held = data.positions.find(p => p.symbol === c.symbol);
  const trades = data.orders.filter(o => o.symbol === c.symbol && o.average_price && ist(o.created_at, {dateStyle: 'short'}) === ist(bars[0][0], {dateStyle: 'short'}));
  const values = bars.flatMap(b => [b[2], b[3]]).concat(held ? held.average_price : [], trades.map(t => t.average_price));
  let low = Math.min(...values), high = Math.max(...values);
  const pad = (high - low) * .07 || high * .002; low -= pad; high += pad;
  // Stop and target are usually 6% away; drawing them off-range would flatten the candles.
  const lines = held ? [['Avg', held.average_price], ['Stop', held.stop], ['Target', held.target]].filter(l => l[1] >= low && l[1] <= high) : [];
  const y = v => (high - v) / (high - low) * (H - B - 8) + 8;
  // One slot for each 5 minutes from the open, so gaps in the prices stay visible.
  const open = bars[0][0] - ((bars[0][0] + 19800) % 86400 - 33300), step = c.minutes * 60;
  const x = t => ((t - open) / step + .5) * slot;
  const body = bars.map(([t, o, h, l, close]) => { const color = close >= o ? 'var(--up)' : 'var(--down)', top = y(Math.max(o, close));
    return `<path d="M${x(t)} ${y(h)}V${y(l)}" stroke="${color}"/><rect x="${x(t) - slot * .33}" y="${top}" width="${slot * .66}" height="${Math.max(1.5, Math.abs(y(o) - y(close)))}" fill="${close >= o ? 'var(--bg)' : color}" stroke="${color}"/>`; }).join('');
  const grid = [.08, .36, .64, .92].map(f => low + (high - low) * f).map(v => `<line class="grid" x1="0" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${W - R + 6}" y="${y(v) + 4}">${num(v)}</text>`).join('');
  const levels = lines.map(([n, v]) => `<line x1="0" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--series)" stroke-dasharray="4 4"/><text x="${W - R - 4}" y="${y(v) - 4}" text-anchor="end">${n} ${num(v)}</text>`).join('');
  const marks = trades.map(o => { const px = x(Date.parse(o.created_at) / 1000 - step / 2), py = y(o.average_price), buy = o.side === 'BUY', d = buy ? 1 : -1;
    return `<path d="M${px} ${py + d * 5}l7 ${d * 12}h-14z" fill="var(--${buy ? 'buy' : 'sell'})" stroke="var(--bg)" stroke-width="2"/><text x="${px}" y="${py + (buy ? 30 : -21)}" text-anchor="middle">${esc(o.side)}</text>`; }).join('');
  const hours = [555, 660, 765, 870].map(m => open + (m - 555) * 60).map(t => `<text x="${x(t)}" y="${H - 4}">${minute(t)}</text>`).join('');
  const at = new Map(bars.map(b => [Math.round((b[0] - open) / step), b]));
  hover.candles = {left: 0, width: W - R, slot, total: W, text: i => { const b = at.get(i); return b && `${minute(b[0])}\nOpen ${num(b[1])}\nHigh ${num(b[2])}\nLow ${num(b[3])}\nClose ${num(b[4])}`; }};
  return `<svg viewBox="0 0 ${W} ${H}" data-chart="candles" role="img" aria-label="${esc(c.symbol)} five minute candles today">${grid}${body}${levels}${marks}${hours}<line class="cross" y1="0" y2="${H - B}" stroke="var(--soft)" visibility="hidden"/></svg>`;
}
const hover = {};

function chartPanel() {
  if (!symbol) return '';
  const quote = data.quotes[symbol];
  return `<h2 id="chart">${esc(symbol)} <small>${quote ? `${num(quote.price)} <span class="${tone(quote.change)}">${signed(quote.change, num)}%</span> at ${minute(quote.minute)} · ` : ''}5-minute candles <button class="btn" data-close>Close chart</button></small></h2>`
    + (chart && chart.symbol === symbol ? candleChart(chart) : empty(`No full-minute prices for ${esc(symbol)} today yet.`));
}

const positionColumns = [['Instrument', p => symbolLink(p.symbol)], ['Strategy', p => `${strategy(p.strategy)} <span class="tag">${esc(p.product)}</span>`],
  ['Qty.', p => p.quantity, 'n'], ['Avg. cost', p => num(p.average_price), 'n'], ['Price', p => `<span title="Updated ${time(p.price_at)} IST">${num(p.price)}</span>`, 'n'],
  ['Cur. value', p => num(p.value), 'n'], ['P&L', p => `<span class="${tone(p.profit)}">${signed(p.profit, num)}</span>`, 'n'],
  ['Net chg.', p => `<span class="${tone(p.profit)}">${signed(p.profit_percent, num)}%</span>`, 'n'], ['Stop', p => num(p.stop), 'n'], ['Target', p => num(p.target), 'n']];
function positionTable() {
  if (!data.positions.length) return empty('Nothing is held right now.');
  const sum = key => data.positions.reduce((t, p) => t + p[key], 0);
  return table(positionColumns, data.positions, `<tfoot><tr><td colspan="5">Total</td><td class="n">${num(sum('value'))}</td><td class="n ${tone(sum('profit'))}">${signed(sum('profit'), num)}</td><td colspan="3"></td></tr></tfoot>`);
}
const orderColumns = [['Time', o => `<span title="${date(o.created_at)}">${time(o.created_at)}</span>`], ['Type', o => side(o.side)], ['Instrument', o => symbolLink(o.symbol)],
  ['Strategy', o => `${strategy(o.strategy)} <span class="tag">${esc(o.product)}</span>`], ['Qty.', o => `${o.filled}/${o.quantity}`, 'n'], ['Limit', o => num(o.limit_price), 'n'],
  ['Avg. price', o => num(o.average_price), 'n'], ['Fees', o => num(o.fees), 'n'], ['Reason', o => words(o.reason)], ['Status', o => esc(STATES[o.state] || o.state)]];
const dayOf = v => ist(v, {year: 'numeric', month: '2-digit', day: '2-digit'});
const onDay = v => dayOf(v) === dayOf(data.day + 'T12:00:00+05:30');

function dashboard() {
  const f = data.funds, today = data.orders.filter(o => onDay(o.created_at));
  const swing = data.positions.filter(p => p.strategy === 'swing').length, scan = data.scan;
  const skipped = scan ? Object.values(scan.skipped || {}).reduce((a, b) => a + b, 0) : 0;
  const daily = data.daily_nav.filter(r => r.day < data.day).map(r => [r.day + 'T15:30:00+05:30', r.nav]);
  const points = range === 'today' ? data.equity : [...daily, [data.now, f?.value]];
  const summary = f ? `<div class="summary"><section><div class="soft">Account value</div><div class="big">${rs(f.value)}</div>${list([[data.is_today ? "Today's P&L" : `P&L on ${date(data.day + 'T12:00:00+05:30')}`, profit(f.day_profit, f.day_profit / f.previous * 100)], ['Since start', profit(f.total_profit, f.total_profit / f.initial * 100)], ['Started with', rs(f.initial)]])}</section>
    <section><div class="soft">Available cash</div><div class="big">${rs(f.available)}</div>${list([['Held for open orders', rs(f.reserved)], ['Borrowed (MTF)', rs(f.borrowed)], ['Fees and interest', rs(f.charges)]])}</section>
    <section><div class="soft">Holdings value</div><div class="big">${rs(f.holdings)}</div>${list([['Open positions', `${data.positions.length} (${swing} swing, ${data.positions.length - swing} ETF)`], ['Unrealised P&L', profit(f.unrealized)], ['Realised P&L', profit(f.realized)]])}</section></div>`
    : empty('The paper account appears here after the first session starts.');
  const seg = `<span class="seg">${[['today', 'Day'], ['all', 'Since start']].map(([k, t]) => `<button data-range="${k}" aria-pressed="${range === k}">${t}</button>`).join('')}</span>`;
  return `<h1>${data.is_today ? 'Today' : 'Last session, ' + date(data.day + 'T12:00:00+05:30')}</h1>${summary}${chartPanel()}
    ${f ? `<h2>Account value ${seg}</h2>${lineChart(points, range === 'today' ? f.previous : f.initial, range === 'today' ? minute : date, 'value')}` : ''}
    <h2>Positions <small>${data.positions.length}</small></h2>${positionTable()}
    <h2>Orders <small>${today.length}</small></h2>${today.length ? table(orderColumns, today.slice(0, 8)) : empty('No orders in this session yet.')}
    <h2>Strategy check <small>every 15 minutes</small></h2>${scan ? `<div class="box">${list([['Last check', `${time(scan.at)} IST`], ['Stocks checked', scan.checked], ['Skipped for missing price history', skipped ? `<b class="down">${skipped}</b>` : 0], ['Passed the turnover rule', scan.candidates], ['Signals found', scan.signals], ['Price history saved', `${data.history.ready} stocks and ETFs`]])}</div>` : empty('No strategy check has run in this session yet.')}`;
}

function orders() {
  const open = data.orders.filter(o => WORKING.includes(o.state)), done = data.orders.filter(o => !WORKING.includes(o.state));
  const now = done.filter(o => onDay(o.created_at)), older = done.filter(o => !onDay(o.created_at));
  const dated = [['Date', o => date(o.created_at)], ...orderColumns];
  return `<h1>Orders</h1><h2>Open orders <small>${open.length}</small></h2>${open.length ? table(orderColumns, open) : empty('No open orders. An order fills or is cancelled within 30 seconds.')}
    <h2>Executed and cancelled <small>${now.length}</small></h2>${now.length ? table(orderColumns, now) : empty('None in this session yet.')}
    ${older.length ? `<h2>Earlier days <small>${older.length}</small></h2>${table(dated, older.slice(0, 200))}` : ''}`;
}

function positions() {
  const net = data.closed.reduce((t, c) => t + c.net, 0), wins = data.closed.filter(c => c.net > 0).length;
  const columns = [['Closed', c => `${date(c.exit_at)} ${minute(c.exit_at)}`], ['Instrument', c => symbolLink(c.symbol)], ['Strategy', c => strategy(c.strategy)], ['Qty.', c => c.quantity, 'n'], ['Buy avg.', c => num(c.entry_price), 'n'],
    ['Sell avg.', c => num(c.exit_price), 'n'], ['Fees', c => num(c.fees), 'n'], ['P&L after fees', c => `<span class="${tone(c.net)}">${signed(c.net, num)}</span>`, 'n'], ['Exit reason', c => words(c.reason)]];
  return `<h1>Positions</h1>${chartPanel()}<h2>Open <small>${data.positions.length}</small></h2>${positionTable()}
    <h2>Closed trades <small>${data.closed.length ? `${wins} of ${data.closed.length} made money · ${profit(net)} after fees, before interest` : ''}</small></h2>${data.closed.length ? table(columns, data.closed) : empty('No position has been sold yet.')}`;
}

function funds() {
  const f = data.funds;
  if (!f) return `<h1>Funds</h1>${empty('The paper account appears here after the first session starts.')}`;
  return `<h1>Funds <span class="tag">Simulated money</span></h1><div class="summary"><section><div class="soft">Available cash</div><div class="big">${rs(f.available)}</div>${list([['Cash', rs(f.cash)], ['Held for open orders', rs(f.reserved)]])}</section>
    <section><div class="soft">Account value</div><div class="big">${rs(f.value)}</div>${list([['Cash', rs(f.cash)], ['Holdings', rs(f.holdings)], ['Less borrowed', rs(-f.borrowed)]])}</section>
    <section><div class="soft">Profit since start</div><div class="big ${tone(f.total_profit)}">${signed(f.total_profit)}</div>${list([['Realised', profit(f.realized)], ['Unrealised', profit(f.unrealized)], ['Trading fees', rs(-f.fees)], ['Interest and GST', rs(-f.interest)]])}</section></div>`;
}

const EVENTS = {signal: e => ['Signal', `${e.side} ${e.symbol} (${e.strategy}), ${e.reason}`], order: e => ['Order placed', `${e.side} ${e.quantity} ${e.symbol} at limit ${rs(e.limit_price)}`],
  fill: e => ['Filled', `${e.side} ${e.quantity} ${e.symbol} at ${rs(e.price)}, fees ${rs(e.fees)}`], missed_entry: e => ['Missed entry', `${e.symbol} (${e.strategy}): ${e.reason}`],
  scan: e => ['Strategy check', `${e.checked} stocks checked, ${Object.values(e.skipped || {}).reduce((a, b) => a + b, 0)} skipped, ${e.signals} signals`],
  etf_review: e => ['ETF review', `${e.usable} ETFs with prices, ${(e.missing || []).length} missing, ${e.signals} signals`],
  scanner_ready: () => ['Scanner ready', 'Strategy checks can start'], session_started: e => ['Session started', `${e.symbols} stocks and ETFs`],
  session_stopped: () => ['Session stopped', 'Stopped from Terminal'], session_ended: e => ['Session ended', e.complete ? 'Market closed' : 'The price feed stopped early']};
function activity() {
  const rows = data.events.filter(e => EVENTS[e.event]).map(e => [e.at, ...EVENTS[e.event](e)]);
  return `<h1>Activity</h1>${rows.length ? table([['Time', r => time(r[0])], ['Event', r => esc(r[1])], ['Details', r => words(r[2]), 'wrap']], rows) : empty('Nothing recorded yet.')}`;
}

function alerts() {
  const {settings: s, recent} = data.alerts, label = v => ({sent: 'Sent', waiting: 'Sending', failed: 'Failed', off: 'Off', skipped: 'Too old to send'}[v] || esc(v));
  return `<h1>Order alerts</h1>${alertError ? `<div class="box down">${esc(alertError)}</div>` : ''}
    <div class="box"><h2>Mac</h2><p>${s.mac ? 'On. A notification with sound for every order placed, filled or cancelled.' : 'Off.'}</p><button class="btn" data-set="mac" data-on="${!s.mac}">Turn ${s.mac ? 'off' : 'on'}</button>
      <p class="soft">If nothing appears, open System Settings, Notifications, Script Editor and allow notifications. Check that Focus is off.</p></div>
    <div class="box"><h2>iPhone</h2>${s.phone ? `<ol><li>Install the free <a href="https://apps.apple.com/app/id1625396347" target="_blank" rel="noreferrer">ntfy app</a> and allow notifications.</li><li>Tap + and enter this topic: <code>${esc(s.topic)}</code></li><li>Send a test alert below.</li></ol>
      <p class="soft">Keep the topic private. Anyone who has it can read these alerts.</p>` : '<p>Uses the free ntfy app. The symbol, quantity, price and any profit in each alert pass through ntfy\'s servers and Apple\'s. Your balance and Rupeezy login are never sent.</p>'}
      <button class="btn ${s.phone ? '' : 'main'}" data-set="phone" data-on="${!s.phone}">Turn ${s.phone ? 'off' : 'on iPhone alerts'}</button></div>
    <button class="btn" data-test>Send a test alert</button>
    <h2>Recent alerts</h2>${recent.length ? table([['Time', a => `${date(a.created_at)} ${time(a.created_at)}`], ['Alert', a => `<b>${esc(a.title)}</b><br><span class="soft">${esc(a.body)}</span>`, 'wrap'], ['Mac', a => label(a.mac)], ['iPhone', a => label(a.phone)]], recent) : empty('No alerts yet.')}`;
}

function watch() {
  const query = $('search').value.trim().toUpperCase(), quotes = data.quotes, names = Object.keys(quotes).sort();
  const held = data.positions.map(p => p.symbol), ordered = data.orders.filter(o => onDay(o.created_at)).map(o => o.symbol), passed = data.candidates.map(c => c.symbol);
  const used = new Set(), pick = rows => rows.filter(s => !used.has(s) && used.add(s));
  const groups = query ? [['Results', names.filter(s => s.includes(query)).slice(0, 60)]] : [['Held', pick(held)], ["Today's orders", pick(ordered)], ['Passed the turnover rule', pick(passed)], ['All', pick(names)]];
  const row = s => { const q = quotes[s]; return `<button class="quote ${s === symbol ? 'on' : ''}" data-symbol="${esc(s)}"><b>${esc(s)}</b>${q ? `<span class="${tone(q.change)}">${signed(q.change, num)}%</span><span>${num(q.price)}</span>` : '<span class="soft">No price</span>'}</button>`; };
  const html = groups.filter(g => g[1].length).map(([t, rows]) => `<h3>${t}</h3>${rows.map(row).join('')}`).join('') || `<p class="foot">${query ? 'No match.' : 'Prices appear here after the market opens.'}</p>`;
  if (html !== watch.last) $('watch').innerHTML = watch.last = html;
}

function header() {
  const s = data.state, text = {running: ['good', 'Running'], waiting: ['', 'Connected, market closed'], finished: ['', 'Finished for today'], stopped: ['bad', 'Stopped'], interrupted: ['bad', 'Not updating'], not_started: ['', 'Not started today']}[s.name];
  $('state').innerHTML = `<i class="dot ${text[0]}"></i>${text[1]}${s.updated_at ? ` · ${time(s.updated_at)} IST` : ''}`;
  const messages = [];
  if (s.name === 'interrupted') messages.push('Paper trading has stopped updating. Check its Terminal window; prices and orders here may be old.');
  if (data.funds?.entry_halt) messages.push(`New buys are paused: ${String(data.funds.entry_halt).replaceAll('_', ' ')}.`);
  const skipped = Object.values(data.scan?.skipped || {}).reduce((a, b) => a + b, 0);
  if (data.is_today && skipped && !data.scan.checked) messages.push(`The last strategy check skipped all ${skipped} stocks because price history is missing, so no swing trades can happen yet.`);
  if (data.alerts.error) messages.push('New orders could not be read, so alerts may be late.');
  $('notice').textContent = messages.join(' ');
  $('notice').hidden = !messages.length;
}

function render() {
  $('tabs').innerHTML = TABS.map(t => `<button role="tab" data-tab="${t}" aria-selected="${t === tab}">${t}</button>`).join('');
  if (!data) return;
  header(); watch();
  const html = {Dashboard: dashboard, Orders: orders, Positions: positions, Funds: funds, Activity: activity, Alerts: alerts}[tab]();
  // Unchanged content is left alone, so text selection and keyboard focus survive refreshes.
  if (html === lastHtml) return;
  const active = document.activeElement?.closest('main') && document.activeElement;
  const key = active && ['data-symbol', 'data-range', 'data-set', 'data-test', 'data-close'].find(k => active.hasAttribute(k));
  const again = key && `[${key}="${CSS.escape(active.getAttribute(key))}"]`;
  $('main').innerHTML = lastHtml = html;
  if (again) $('main').querySelector(again)?.focus({preventScroll: true});
}

async function loadChart() {
  if (!symbol) return;
  const wanted = symbol;
  try {
    const response = await fetch('/api/chart?symbol=' + encodeURIComponent(wanted));
    if (symbol === wanted) chart = response.ok ? await response.json() : null;
  } catch { /* The next refresh tries again. */ }
}

async function refresh() {
  try {
    const response = await fetch('/api/status');
    if (!response.ok) throw new Error((await response.json()).error);
    data = await response.json();
    await loadChart();
    render();
  } catch (error) {
    $('state').innerHTML = '<i class="dot bad"></i>Dashboard offline';
    $('notice').textContent = error instanceof TypeError ? 'The dashboard has stopped, so order alerts are off. Start it again from Terminal.' : error.message;
    $('notice').hidden = false;
  }
}
async function poll() { await refresh(); setTimeout(poll, 2000); }

async function change(body) {
  alertError = '';
  try {
    const response = await fetch('/api/alerts', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Dashboard-Token': data.token}, body: JSON.stringify(body)});
    if (!response.ok) alertError = (await response.json()).error;
  } catch { alertError = 'The dashboard is not running.'; }
  await refresh();
}

document.addEventListener('click', async event => {
  const button = event.target.closest('button');
  if (!button) return;
  const d = button.dataset;
  if (d.tab) { tab = d.tab; history.replaceState(null, '', '#' + tab.toLowerCase()); render(); scrollTo(0, 0); $('tabs').querySelector('[aria-selected=true]').focus(); }
  else if (d.symbol) {
    symbol = d.symbol; chart = null;
    if (!['Dashboard', 'Positions'].includes(tab)) tab = 'Dashboard';
    await loadChart(); render(); $('chart')?.scrollIntoView({block: 'center'});
  }
  else if ('close' in d) { symbol = chart = null; render(); }
  else if (d.range) { range = d.range; render(); }
  else if (d.set) change({[d.set]: d.on === 'true'});
  else if ('test' in d) change({test: true});
});
$('search').addEventListener('input', () => data && watch());
document.addEventListener('mousemove', event => {
  const svg = event.target.closest?.('svg[data-chart]'), tip = $('tip');
  document.querySelectorAll('.cross').forEach(c => c.setAttribute('visibility', 'hidden'));
  tip.hidden = true;
  if (!svg) return;
  const info = hover[svg.dataset.chart], box = svg.getBoundingClientRect(), px = (event.clientX - box.left) / box.width * info.total;
  if (px > info.width) return;
  const i = info.slot ? Math.floor(px / info.slot) : Math.round(px / info.width * (info.count - 1)), text = info.text(i);
  if (!text) return;
  const at = info.slot ? (i + .5) * info.slot : i / (info.count - 1) * info.width, cross = svg.querySelector('.cross');
  cross.setAttribute('x1', at); cross.setAttribute('x2', at); cross.setAttribute('visibility', 'visible');
  tip.textContent = text; tip.hidden = false;
  tip.style.left = Math.min(event.clientX + 14, innerWidth - tip.offsetWidth - 8) + 'px';
  tip.style.top = Math.min(event.clientY + 14, innerHeight - tip.offsetHeight - 8) + 'px';
});
render();
poll();
