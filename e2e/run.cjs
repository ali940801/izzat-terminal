// Browser workflows against a private server with throw-away data. Usage: node e2e/run.cjs [--shots dir]
const { chromium } = require('playwright')
const { spawn } = require('child_process')
const fs = require('fs'), os = require('os'), path = require('path'), assert = require('assert')
const ROOT = path.join(__dirname, '..'), PORT = +(process.env.E2E_PORT || 8461), URL = `http://127.0.0.1:${PORT}`
const PY = process.env.PYTHON || 'python3', tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'izzat-e2e-'))
const shots = process.argv.includes('--shots') ? process.argv[process.argv.indexOf('--shots') + 1] : ''
if (shots) fs.mkdirSync(shots, { recursive: true })
if (process.env.E2E_SEED_DB) spawnSeed()
function spawnSeed() {   // reuse downloaded public data only
  require('child_process').execFileSync(PY, ['-c', `
import sqlite3,sys
s,d=sqlite3.connect(sys.argv[1]),sqlite3.connect(sys.argv[2])
for t in ('http_cache','securities'):
    d.execute(s.execute("SELECT sql FROM sqlite_master WHERE name=?",(t,)).fetchone()[0]); r=s.execute(f"SELECT * FROM {t}").fetchall()
    d.executemany(f"INSERT INTO {t} VALUES({','.join('?'*len(r[0]))})",r)
d.commit()`, process.env.E2E_SEED_DB, path.join(tmp, 'izzat.db')])
}
let srv
const start = async () => {
  srv = spawn(PY, ['-m', 'izzat'], { cwd: path.join(ROOT, 'backend'), env: { ...process.env, IZZAT_DATA: tmp, IZZAT_PORT: String(PORT), IZZAT_ALERT_SECONDS: '5' }, stdio: ['ignore', 'ignore', fs.openSync(path.join(tmp, 'log'), 'a')] })
  for (let i = 0; i < 100; i++) { try { if ((await fetch(URL + '/api/health')).ok) return } catch { } await new Promise(r => setTimeout(r, 200)) }
  throw Error('server did not start: ' + fs.readFileSync(path.join(tmp, 'log'), 'utf8').slice(-800))
}
const stop = () => new Promise(r => { srv.once('exit', r); srv.kill('SIGTERM') })
const tests = []
const test = (n, f) => tests.push([n, f])
let page, ctx, browser
const win = i => page.locator('.win').nth(i - 1)
const settle = i => page.waitForFunction(i => { const w = document.querySelectorAll('.win')[i]; return w && !/\bworking\b|^Loading/.test(w.querySelector('header').textContent) && !!w.querySelector('.blk,.gap,canvas') }, i - 1, { timeout: 15000 })
const go = async (cmd, i = 1) => {
  await page.keyboard.press('Control+' + i); await page.keyboard.press('Control+k'); await page.keyboard.type(cmd)
  const r = page.waitForResponse(x => x.url().includes('/api/command')); await page.keyboard.press('Enter'); const j = await (await r).json()
  if (j.fn) { await page.waitForFunction(([i, f]) => document.querySelectorAll('.win')[i].querySelector('.code').textContent === f, [i - 1, j.fn]); await settle(i) }
  return j
}
const shows = async (i, re) => { await page.waitForFunction(([i, s, f]) => new RegExp(s, f).test(document.querySelectorAll('.win')[i].innerText), [i - 1, re.source, re.flags], { timeout: 15000 }).catch(async () => { throw Error(`window ${i} lacks ${re}: ${(await win(i).innerText()).slice(0, 400)}`) }) }
const shot = n => shots && page.screenshot({ path: path.join(shots, n + '.png') })
const act = (n, d) => page.evaluate(([n, d]) => fetch('/api/action/' + n, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(d) }).then(r => r.json()), [n, d])

test('company search by autocomplete, arrows and Enter', async () => {
  await page.keyboard.press('Control+k'); await page.keyboard.type('nvid'); await page.waitForFunction(() => /NVDA/.test(document.querySelector('.deck').innerText))
  await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter'); await shows(1, /NVIDIA/i)
})
test('fundamental statement screen states its result or why not', async () => { await go('AAPL US EQUITY FA'); await shows(1, /Revenue|SEC EDGAR/); await go('AAPL RV', 2); await shows(2, /478|Dell/) })
test('unknown command is refused with help', async () => { assert.ok((await go('ZZQQX')).error); assert.match(await page.locator('.deck').innerText(), /No security or function/) })
test('a slow answer never steals focus from typing', async () => {
  await page.route('**/api/command', async r => { await new Promise(s => setTimeout(s, 700)); r.continue() })
  await page.keyboard.press('Control+1'); await page.keyboard.press('Control+k'); await page.keyboard.type('CMDY'); await page.keyboard.press('Enter')
  await page.keyboard.press('Control+2'); await page.keyboard.press('Control+k'); await page.keyboard.type('FX', { delay: 200 }); await page.waitForTimeout(700); await page.keyboard.type('ST')
  await page.keyboard.press('Enter'); await page.waitForTimeout(1200); await page.unroute('**/api/command')
  assert.equal(await win(1).locator('.code').innerText(), 'CMDY'); assert.equal(await win(2).locator('.code').innerText(), 'FXST')
})
test('chart: study, zoom and drawing', async () => {
  await go('BTC GP', 1); await page.keyboard.press('F8'); await page.waitForTimeout(400)
  const c = page.locator('.win canvas').first(); await c.waitFor(); const sum = () => c.evaluate(x => { const d = x.getContext('2d').getImageData(0, 0, x.width, x.height).data; let s = 0; for (let i = 0; i < d.length; i += 97) s += d[i]; return s })
  let a = 0; for (let i = 0; i < 40 && a < 30000; i++) { await page.waitForTimeout(250); a = await sum() } assert.ok(a > 30000, 'chart is blank ' + a); const b = await c.boundingBox(); await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await page.mouse.wheel(0, -600); await page.waitForTimeout(400); assert.notEqual(await sum(), a)
  await shot('GP'); await page.keyboard.press('Escape'); await page.keyboard.press('F8').then(() => page.keyboard.press('F8'))
})
test('screener returns companies and rejects code', async () => {
  await go('EQS', 2); await shows(2, /Net margin|margin/i)
  const r = await page.evaluate(() => fetch('/api/screen', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ fn: 'EQS', sec: '', params: { q: '__import__("os")' } }) }).then(r => r.status)); assert.equal(r, 400)
})
test('news screen reports feed state', async () => { await go('TOP', 3); await shows(3, /items, newest|feeds|DATA/) })
test('valuation recalculates from typed inputs', async () => {
  await go('YAS', 1); await shows(1, /Modified duration/); const inp = win(1).locator('input').first(); await inp.fill('90'); await inp.press('Enter'); await shows(1, /Clean price\s+90\.0000/)
  await go('AAPL DCF', 2); await shows(2, /Value per share/)
})
test('portfolio: create, import, analyse', async () => {
  await act('portfolio.create', { name: 'E2E' }); const r = await act('trade.import', { pf: 'E2E', csv: 'date,type,security,quantity,price,fee\n2025-01-02,DEPOSIT,,100000,,\n2025-01-06,BUY,BTC,0.5,95000,10\n2025-02-03,BUY,EURUSD CURNCY,1000,1.03,0\n' })
  assert.match(r.msg || '', /^3/, JSON.stringify(r)); await go('PORT', 1); await shows(1, /Net asset value/); await go('MARS', 2); await shows(2, /VaR|loss/i); await shot('PORT')
})
test('option pricing', async () => { await go('BTC OVME', 1); await shows(1, /Delta/); await shows(1, /Gamma/) })
test('backtest separates periods and locks the holdout', async () => { await go('BTC LAB', 1); await shows(1, /TRAIN/); await shows(1, /VALIDATE/); await shows(1, /Holdout data .*locked/); await shot('LAB') })
test('paper order: fills on request, never live', async () => { const r = await act('order.submit', { sec: 'BTCUSDT CRYPTO', side: 'BUY', qty: .05, typ: 'MARKET', allow_stale: true }); assert.match(r.msg, /FILLED/); await go('TRD', 1); await shows(1, /Simulated|paper/i) })
test('spreadsheet export downloads', async () => {
  await go('CMDY', 1); await page.keyboard.press('Control+1'); const d = page.waitForEvent('download'); await page.keyboard.press('Control+e'); const f = await (await d).path(); assert.equal(fs.readFileSync(f).subarray(0, 2).toString(), 'PK')
})
test('alert fires into the terminal', async () => { await act('alert.add', { kind: 'PRICE', sec: 'BTC', op: 'ABOVE', level: 1 }); await page.waitForFunction(() => /BTCUSDT/.test(document.querySelector('.toasts').innerText), null, { timeout: 40000 }) })
test('keyboard: help, history, layout cycle', async () => {
  await go('CMDY', 1); await page.keyboard.press('F1'); await page.waitForFunction(() => document.querySelector('.code').textContent === 'HELP'); await shows(1, /Commodity monitor/); await page.keyboard.press('F3'); await page.waitForFunction(() => document.querySelector('.code').textContent === 'CMDY')
  const n = await page.locator('.win').count(); await page.keyboard.press('F7'); await page.waitForFunction(n => document.querySelectorAll('.win').length !== n, n); for (let i = 0; i < 3; i++) await page.keyboard.press('F7'); assert.equal(await page.locator('.win').count(), n)
})
test('detached window keeps its screen', async () => { const p = ctx.waitForEvent('page'); await page.keyboard.press('Control+1'); await page.keyboard.press('F10'); const q = await p; await q.waitForSelector('.win'); assert.equal(await q.locator('.win').count(), 1); assert.equal(await q.locator('.code').innerText(), 'CMDY'); await q.close() })
test('supply map: lines, evidence on hover, click opens that company, F3 returns', async () => {
  const L = (sym, name, rel, share) => ({ rel, sym, name, share, quote: `Sentence about ${name}.`, n: 1, by: sym, filed: '2026-02-01', form: '10-K', url: 'https://www.sec.gov/x' })
  const put = (cik, links) => require('child_process').execFileSync(PY, ['-c', 'import sqlite3,sys;c=sqlite3.connect(sys.argv[1],timeout=20);c.execute("INSERT OR REPLACE INTO kv VALUES(?,?,?)",("_shared","chain3:"+sys.argv[2],sys.argv[3]));c.commit()', path.join(tmp, 'izzat.db'), cik, JSON.stringify({ at: Date.now() / 1000, links, anon: ['One customer was 12% of sales.'], own: { filed: '2026-02-01', url: 'https://www.sec.gov/y' }, seen: 2, miss: '' })])
  put('0000104169', [L('PG', 'Procter & Gamble', 'SUPPLIER', .16), L('KMB', 'Kimberly-Clark', 'SUPPLIER', .16), L('TGT', 'Target', 'COMPETITOR', null)]); put('0000080424', [L('WMT', 'Walmart', 'CUSTOMER', .16)])
  await go('WMT US EQUITY SPLC', 1); await page.waitForFunction(() => document.querySelectorAll('.graph .ln').length === 2); const n = win(1).locator('.nd').filter({ hasText: 'PG' }); await n.hover(); await shows(1, /PG wrote in its annual report.*Sentence about Procter/)
  await shot('supply-map'); await n.click(); await page.waitForFunction(() => /PG US EQUITY/.test(document.querySelector('.win header').textContent) && document.querySelectorAll('.graph .nd.r').length === 1); await page.keyboard.press('F3'); await page.waitForFunction(() => /WMT US EQUITY/.test(document.querySelector('.win header').textContent))
})
test('US share chart without a key shows the labelled TradingView widget', async () => {
  await page.route('https://www.tradingview-widget.com/**', r => r.fulfill({ contentType: 'text/html', body: '<p>widget</p>' })); await go('AAPL US EQUITY GP', 2); const f = win(2).locator('iframe'); await f.waitFor(); assert.match(await f.getAttribute('src'), /advanced-chart.*NASDAQ%3AAAPL/); await shows(2, /15 minutes delayed/); await shows(2, /AAPL chart by TradingView/)
  await go('AAPL CN', 2); assert.match(await win(2).locator('iframe').getAttribute('src'), /timeline\/\?symbol=NASDAQ%3AAAPL/); await go('WTI COMDTY GP', 2); await win(2).locator('canvas').waitFor(); assert.equal(await win(2).locator('iframe').count(), 0)
})
test('restart: workspace and portfolio survive, connection recovers', async () => {
  await go('FXST', 1); await go('WTI COMDTY GP', 2); await page.waitForTimeout(1500); await stop(); await page.waitForFunction(() => /RECONNECTING/.test(document.body.innerText), null, { timeout: 15000 }); await start()
  await page.waitForFunction(() => /● CONNECTED/.test(document.body.innerText), null, { timeout: 40000 }); await page.reload(); await page.waitForSelector('.win'); await settle(1)
  assert.equal(await win(1).locator('.code').innerText(), 'FXST'); assert.match(await win(2).locator('header').innerText(), /WTI COMDTY/); await go('PORT', 3); await shows(3, /Net asset value/)
})
test('layout holds at 2560x1440 and 3840x2160', async () => {
  for (const [w, h] of [[1920, 1080], [2560, 1440], [3840, 2160]]) { await page.setViewportSize({ width: w, height: h }); await page.waitForTimeout(500); const o = await page.evaluate(() => [document.documentElement.scrollWidth - innerWidth, document.documentElement.scrollHeight - innerHeight]); assert.ok(o[0] <= 0 && o[1] <= 0, `${w}: page overflows ${o}`); await shot('desk-' + w) }
})

;(async () => {
  await start(); browser = await chromium.launch(); ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, acceptDownloads: true }); page = await ctx.newPage()
  page.setDefaultTimeout(12000); const errs = []; page.on('pageerror', e => errs.push(e.message)); let bad = 0
  await page.goto(URL); await page.waitForSelector('.win')
  for (const [n, f] of tests) { const t = Date.now(); try { await f(); console.log('ok   ', n, `${Date.now() - t} ms`) } catch (e) { bad++; console.log('FAIL ', n, '\n      ', String(e.message).slice(0, 700)); if (shots) await shot('fail-' + bad) } }
  if (errs.length) { bad++; console.log('FAIL  page errors', errs.slice(0, 5)) }
  console.log(`${tests.length - bad} of ${tests.length} passed`); await browser.close(); await stop(); fs.rmSync(tmp, { recursive: true, force: true }); process.exit(bad ? 1 : 0)
})().catch(e => { console.error(e); srv?.kill(); process.exit(1) })
