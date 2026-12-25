import { useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt, type Source } from './api'
import { Embed } from './blocks'
import { INK, PAL, axisFmt, dlab, minmax, scale, setup, ticks, timeTicks, useSize } from './chart'

type Data = { id: string; name: string; ccy: string; bars: number[][]; ind: Record<string, (number | null)[][]>; source: Source; vs: { id: string; t: number[]; c: number[] }[] }
type Draw = { k: 'TREND' | 'LEVEL' | 'FIB'; a: [number, number]; b: [number, number] }
const OVER = ['SMA20', 'SMA50', 'SMA200', 'EMA20', 'BOLL', 'VWAP'], SUB = ['RSI', 'MACD', 'STOCH', 'ATR', 'HV20'], STY = ['CANDLE', 'OHLC', 'LINE', 'AREA']
const RNG: Record<string, number> = { '1M': 31, '3M': 92, '6M': 183, '1Y': 365, '2Y': 730, '5Y': 1826, 'MAX': 20000 }, IRNG: Record<string, number> = { '1D': 1, '3D': 3, '1W': 7, '2W': 14, '1M': 31, '3M': 92 }
const OC: Record<string, string> = { SMA20: PAL.a, SMA50: PAL.b, SMA200: PAL.e, EMA20: PAL.h, BOLL: PAL.m, VWAP: PAL.f }

export function PriceChart({ sec, intraday, params, setParams, onSource, live }: { sec: string; intraday: boolean; params: any; setParams: (p: any) => void; onSource: (s: Source[], w: string[]) => void; live?: any }) {
  const p = { iv: intraday ? '5m' : '1d', rng: intraday ? '3D' : '1Y', sty: 'CANDLE', ov: intraday ? 'VWAP' : 'SMA50', sub: '', vs: '', log: false, ...params }
  const [tv, setTv] = useState(''), [d, setD] = useState<Data | null>(null), [err, setErr] = useState<any>(null), [busy, setBusy] = useState(false)
  const [tool, setTool] = useState(''), [vsText, setVs] = useState(p.vs)
  const [box, sz] = useSize<HTMLDivElement>(), cv = useRef<HTMLCanvasElement>(null)
  const [view, setView] = useState<[number, number] | null>(null), [hov, setHov] = useState<{ x: number; y: number } | null>(null)
  const key = 'draw:' + sec
  const [draws, setDraws] = useState<Draw[]>([]), pend = useRef<[number, number] | null>(null), drag = useRef<{ x: number; v: [number, number] } | null>(null)
  useEffect(() => { try { setDraws(JSON.parse(localStorage.getItem(key) || '[]')) } catch { setDraws([]) } }, [key])
  const save = (x: Draw[]) => { setDraws(x); localStorage.setItem(key, JSON.stringify(x)) }
  const iv = ['1W', '1Mo'].includes(p.iv) ? '1d' : p.iv, agg = p.iv === '1W' ? 'W' : p.iv === '1Mo' ? 'M' : '', days = (iv === '1d' ? RNG : IRNG)[p.rng] ?? (iv === '1d' ? 365 : 3)
  useEffect(() => {
    const ac = new AbortController(); setBusy(true); setErr(null)
    api(`/api/bars?sec=${encodeURIComponent(sec)}&iv=${iv}&days=${days}&agg=${agg}&ind=${[p.ov, p.sub].filter(Boolean).join(',')}&vs=${encodeURIComponent(p.vs)}`, undefined, ac.signal)
      .then(r => { setBusy(false); setTv(r.tv || ''); if (r.unavailable) { setErr(r.unavailable); setD(null); onSource(r.tv ? [{ source: 'TradingView chart', status: 'DELAYED', asof: '', ingested: '', url: 'https://www.tradingview.com/widget-docs/', note: 'About 15 minutes delayed. Shown by TradingView; not used in any calculation here.', stale: false }] : [], []) } else { setD(r); setView(null); onSource([r.source, ...r.vs.map((v: any) => v.source)], []) } })
      .catch(e => { if (e.name !== 'AbortError') { setBusy(false); setD(null); setErr({ reason: e.message, remedy: '' }) } })
    return () => ac.abort()
  }, [sec, iv, agg, days, p.ov, p.sub, p.vs])
  const bars = useMemo(() => {
    if (!d) return []
    const b = d.bars
    if (live?.id !== sec || iv !== '1d' || agg || !b.length || live.ts !== b[b.length - 1][0]) return b
    return [...b.slice(0, -1), [live.ts, live.o, live.h, live.l, live.px, live.v]]
  }, [d, live])
  const N = bars.length, [i0, i1] = view ?? [0, N - 1], cmp = !!d?.vs.length, sub = p.sub as string, hasV = bars.some(b => b[5] > 0)
  const flat = useMemo(() => bars.every(b => b[1] === b[4] && b[2] === b[3]), [bars]), sty = flat && p.sty !== 'AREA' ? 'LINE' : p.sty
  const geo = useRef<any>(null)

  useEffect(() => {
    const c = cv.current; if (!c || !d || !sz.w || !sz.h || N < 1) return
    const g = setup(c, sz.w, sz.h), k = scale(), a = Math.max(0, Math.floor(i0)), z = Math.min(N - 1, Math.ceil(i1)), vis = bars.slice(a, z + 1)
    const R = 62 * k, B = 16 * k, pw = sz.w - R, H = sz.h - B, hs = sub ? H * .22 : 0, hv = hasV && !cmp ? H * .15 : 0, hp = H - hs - hv
    const X = (i: number) => (i - i0 + .5) / (i1 - i0 + 1) * pw, base = bars[a][4]
    const vsY = d.vs.map(v => { const m = new Map(v.t.map((t, i) => [Math.floor(t / 864e5), v.c[i]])); let last: number | null = null, b0: number | null = null; return vis.map(b => { last = m.get(Math.floor(b[0] / 864e5)) ?? last; if (b0 === null && last !== null) b0 = last; return last === null || b0 === null ? null : last / b0 - 1 }) })
    const over = cmp ? [] : (d.ind[p.ov] || []).map(s => s.slice(a, z + 1))
    const pool = cmp ? [...vis.map(b => b[4] / base - 1), ...vsY.flat().filter(v => v !== null) as number[]] : [...vis.flatMap(b => sty === 'LINE' || sty === 'AREA' ? [b[4]] : [b[2], b[3]]), ...over.flat().filter(v => v !== null) as number[]]
    let [lo, hi] = minmax(pool); const lg = p.log && !cmp && lo > 0
    const T = (v: number) => lg ? Math.log(v) : v; let l = T(lo), h = T(hi); if (l === h) { l -= Math.abs(l) * .01 || 1; h += Math.abs(h) * .01 || 1 } const pd = (h - l) * .05; l -= pd; h += pd
    const Y = (v: number) => 2 + (h - T(v)) / (h - l) * (hp - 4), inv = (y: number) => { const t = h - (y - 2) / (hp - 4) * (h - l); return lg ? Math.exp(t) : t }
    geo.current = { X, Y, inv, pw, hp, a, z }
    const yt = ticks(inv(hp - 2), inv(2), Math.max(3, hp / (34 * k))), st = yt.length > 1 ? yt[1] - yt[0] : 1, yf = cmp ? 'pct' : 'n2'
    for (const v of yt) { const y = Math.round(Y(v)) + .5; g.strokeStyle = cmp && v === 0 ? '#4a4e50' : INK.grid; g.beginPath(); g.moveTo(0, y); g.lineTo(pw, y); g.stroke(); g.fillStyle = INK.dim; if (y > 6 && y < hp - 4) g.fillText(axisFmt(v, yf, st), pw + 6, y) }
    const idx = (t: number) => { let q = a, w = z; while (q < w) { const m = (q + w) >> 1; bars[m][0] < t ? q = m + 1 : w = m } return q }
    for (const [t, s] of timeTicks(vis[0][0], vis[vis.length - 1][0], pw / (64 * k))) { const x = Math.round(X(idx(t))) + .5; g.strokeStyle = INK.grid; g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); g.fillStyle = INK.dim; g.textAlign = 'center'; if (x > 16 && x < pw - 16) g.fillText(s, x, sz.h - B / 2); g.textAlign = 'left' }
    g.save(); g.beginPath(); g.rect(0, 0, pw, H); g.clip()
    const w = Math.max(1, Math.min(14, pw / (i1 - i0 + 1) * .68))
    const path = (v: (number | null)[], f: (x: number) => number, col: string, lw = 1.3) => { g.strokeStyle = col; g.lineWidth = lw; g.beginPath(); let on = false; v.forEach((q, i) => { if (q === null || q === undefined) { on = false; return } const x = X(a + i), y = f(q); on ? g.lineTo(x, y) : g.moveTo(x, y); on = true }); g.stroke(); g.lineWidth = 1 }
    if (cmp) { path(vis.map(b => b[4] / base - 1), Y, PAL.a, 1.6); vsY.forEach((v, i) => path(v, Y, PAL['bcdef'[i]], 1.6)) }
    else if (sty === 'LINE' || sty === 'AREA') { if (sty === 'AREA') { g.fillStyle = '#c9850026'; g.beginPath(); vis.forEach((b, i) => i ? g.lineTo(X(a + i), Y(b[4])) : g.moveTo(X(a), Y(b[4]))); g.lineTo(X(z), hp); g.lineTo(X(a), hp); g.fill() } path(vis.map(b => b[4]), Y, PAL.a, 1.6) }
    else vis.forEach((b, i) => { const x = Math.round(X(a + i)), up = b[4] >= b[1], col = up ? PAL.up : PAL.dn; g.strokeStyle = g.fillStyle = col; g.beginPath(); g.moveTo(x + .5, Y(b[2])); g.lineTo(x + .5, Y(b[3])); if (sty === 'OHLC') { g.moveTo(x - w / 2, Y(b[1])); g.lineTo(x, Y(b[1])); g.moveTo(x, Y(b[4])); g.lineTo(x + w / 2, Y(b[4])) } g.stroke(); if (sty === 'CANDLE') { const y = Math.min(Y(b[1]), Y(b[4])), q = Math.max(1, Math.abs(Y(b[1]) - Y(b[4]))); if (up && w > 4) { g.fillStyle = INK.bg; g.fillRect(x - w / 2 + .5, y, w, q); g.strokeRect(x - w / 2 + .5, y, w, q) } else g.fillRect(x - w / 2 + .5, y, w, q) } })
    over.forEach(s => path(s, Y, OC[p.ov]))
    if (hv) { const mv = Math.max(...vis.map(b => b[5])) || 1; vis.forEach((b, i) => { const q = b[5] / mv * (hv - 6); g.fillStyle = b[4] >= b[1] ? '#2fae6266' : '#e5544f66'; g.fillRect(X(a + i) - w / 2, hp + hv - q, w, q) }) }
    if (hs) {
      const s = d.ind[sub].map(q => q.slice(a, z + 1)), y0 = hp + hv
      let [sl, sh] = sub === 'RSI' || sub === 'STOCH' ? [0, 100] : minmax(s.flat().filter(v => v !== null) as number[]); if (sl === sh) sh = sl + 1
      const SY = (v: number) => y0 + 14 * k + (sh - v) / (sh - sl) * (hs - 18 * k)
      g.strokeStyle = INK.axis; g.beginPath(); g.moveTo(0, y0 + .5); g.lineTo(pw, y0 + .5); g.stroke()
      for (const v of sub === 'RSI' ? [30, 70] : sub === 'STOCH' ? [20, 80] : sub === 'MACD' ? [0] : []) { g.strokeStyle = '#3c4043'; g.setLineDash([2, 3]); g.beginPath(); g.moveTo(0, SY(v)); g.lineTo(pw, SY(v)); g.stroke(); g.setLineDash([]) }
      s.forEach((q, i) => path(q, SY, i ? PAL.b : PAL.a)); g.fillStyle = INK.dim; g.fillText({ RSI: 'RSI 14', STOCH: 'Stochastic 14,3', MACD: 'MACD 12,26,9', ATR: 'ATR 14', HV20: 'Volatility 20' }[sub] || sub, 4, y0 + 8 * k)
      g.restore(); g.save(); for (const v of [sl, sh]) g.fillText(sub === 'HV20' ? fmt(v, 'pct1') : v.toPrecision(3), pw + 6, SY(v)); g.beginPath(); g.rect(0, 0, pw, H); g.clip()
    }
    const all = [...draws, ...(pend.current && hov && tool ? [{ k: tool as any, a: pend.current, b: [bars[Math.max(0, Math.min(N - 1, Math.round(i0 + hov.x / pw * (i1 - i0 + 1) - .5)))][0], inv(hov.y)] as [number, number] }] : [])]
    if (!cmp) for (const q of all) {
      const xa = X(idxAll(bars, q.a[0])), xb = X(idxAll(bars, q.b[0])); g.strokeStyle = g.fillStyle = '#56b8b2'
      if (q.k === 'LEVEL') { g.beginPath(); g.moveTo(0, Y(q.a[1])); g.lineTo(pw, Y(q.a[1])); g.stroke(); g.fillText(fmt(q.a[1], 'n2'), 4, Y(q.a[1]) - 7) }
      else if (q.k === 'TREND') { const m = (Y(q.b[1]) - Y(q.a[1])) / ((xb - xa) || 1); g.beginPath(); g.moveTo(xa, Y(q.a[1])); g.lineTo(pw, Y(q.a[1]) + m * (pw - xa)); g.stroke() }
      else for (const r of [0, .236, .382, .5, .618, .786, 1]) { const v = q.b[1] + (q.a[1] - q.b[1]) * r; g.beginPath(); g.moveTo(Math.min(xa, xb), Y(v)); g.lineTo(pw, Y(v)); g.stroke(); g.fillText(`${(r * 100).toFixed(1)}%  ${fmt(v, 'n2')}`, Math.min(xa, xb) + 3, Y(v) - 6) }
    }
    g.restore()
    const L = bars[N - 1], ly = Y(cmp ? L[4] / base - 1 : L[4]); if (z === N - 1 && ly > 0 && ly < hp) { g.fillStyle = PAL.a; g.fillRect(pw + 1, ly - 7 * k, R - 1, 14 * k); g.fillStyle = '#060708'; g.fillText(cmp ? fmt(L[4] / base - 1, 'pct1') : fmt(L[4], L[4] < 20 ? 'n4' : 'n2'), pw + 5, ly) }
    if (hov && hov.x < pw && hov.y < H) {
      const i = Math.max(a, Math.min(z, Math.round(i0 + hov.x / pw * (i1 - i0 + 1) - .5))), x = Math.round(X(i)) + .5; g.strokeStyle = '#7a7568'; g.setLineDash([2, 2]); g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); if (hov.y < hp) { g.moveTo(0, hov.y); g.lineTo(pw, hov.y) } g.stroke(); g.setLineDash([])
      if (hov.y < hp) { g.fillStyle = '#3a3d3f'; g.fillRect(pw + 1, hov.y - 7 * k, R - 1, 14 * k); g.fillStyle = INK.text; g.fillText(axisFmt(inv(hov.y), yf, st / 20), pw + 5, hov.y) }
      const s = dlab(bars[i][0]), tw = g.measureText(s).width + 8; g.fillStyle = '#3a3d3f'; g.fillRect(Math.min(Math.max(0, x - tw / 2), pw - tw), H, tw, B); g.fillStyle = INK.text; g.fillText(s, Math.min(Math.max(0, x - tw / 2), pw - tw) + 4, sz.h - B / 2)
    }
  }, [d, bars, sz, view, hov, p.sty, p.log, p.ov, sub, draws, tool])

  const hi = hov && geo.current ? Math.max(0, Math.min(N - 1, Math.round(i0 + hov.x / geo.current.pw * (i1 - i0 + 1) - .5))) : N - 1, cur = bars[hi], pv = bars[hi - 1]
  const setP = (q: any) => setParams({ ...p, ...q })
  const zoom = (f: number, at = 1) => { const n = i1 - i0, m = Math.max(8, Math.min(N - 1, n * f)), a = Math.max(0, Math.min(N - 1 - m, i0 + (n - m) * at)); setView([a, a + m]) }
  const Pick = ({ l, k, o }: { l: string; k: string; o: string[] }) => <label>{l}<select value={(p as any)[k]} onChange={e => setP({ [k]: e.target.value })}>{o.map(x => <option key={x} value={x}>{x || 'none'}</option>)}</select></label>
  if (tv && err) return <div className="price"><Embed kind="advanced-chart" symbol={tv} iv={intraday ? '5' : 'D'} /><p className="tvn">Free chart from TradingView, about 15 minutes delayed. Your browser asks TradingView for this ticker. For the terminal's own chart, studies and comparison, add a free key in SET.</p></div>
  return <div className="price">
    <div className="bar">
      <Pick l="Bars" k="iv" o={intraday ? ['1m', '5m', '15m', '1h'] : ['1d', '1W', '1Mo']} /><Pick l="Span" k="rng" o={Object.keys(intraday ? IRNG : RNG)} /><Pick l="Style" k="sty" o={STY} /><Pick l="Overlay" k="ov" o={['', ...OVER]} /><Pick l="Study" k="sub" o={['', ...SUB]} />
      <label><input type="checkbox" checked={p.log} onChange={e => setP({ log: e.target.checked })} />Log</label>
      <label>Compare<input value={vsText} size={16} placeholder="ETH, EURUSD" onChange={e => setVs(e.target.value)} onKeyDown={e => e.key === 'Enter' && setP({ vs: vsText })} /></label>
      <span className="tools">{(['TREND', 'LEVEL', 'FIB'] as const).map(t => <button key={t} className={tool === t ? 'on' : ''} disabled={cmp} onClick={() => { pend.current = null; setTool(tool === t ? '' : t) }}>{t}</button>)}<button onClick={() => save([])} disabled={!draws.length}>Clear</button><button onClick={() => zoom(.6)}>+</button><button onClick={() => zoom(1.7)}>-</button><button onClick={() => setView(null)}>All</button></span>
    </div>
    {cur && !err && <div className="ohlc"><b>{d!.name}</b><span>{dlab(cur[0])}</span>{!flat && <><span>O <b>{fmt(cur[1], 'n4')}</b></span><span>H <b>{fmt(cur[2], 'n4')}</b></span><span>L <b>{fmt(cur[3], 'n4')}</b></span></>}<span>C <b>{fmt(cur[4], 'n4')}</b></span>{pv && <span className={cur[4] >= pv[4] ? 'up' : 'dn'}>{cur[4] >= pv[4] ? '+' : ''}{fmt(cur[4] / pv[4] - 1, 'pct')}</span>}{cur[5] > 0 && <span>Vol <b>{fmt(cur[5], 'big')}</b></span>}
      {p.ov && !cmp && d!.ind[p.ov] && <span><i style={{ background: OC[p.ov] }} />{p.ov} <b>{d!.ind[p.ov].map(s => fmt(s[hi], 'n2')).join(' / ')}</b></span>}{sub && d!.ind[sub] && <span>{sub} <b>{d!.ind[sub].map(s => fmt(s[hi], sub === 'HV20' ? 'pct1' : 'n2')).join(' / ')}</b></span>}
      {cmp && <><span><i style={{ background: PAL.a }} />{sec.split(' ')[0]}</span>{d!.vs.map((v, i) => <span key={v.id}><i style={{ background: PAL['bcdef'[i]] }} />{v.id.split(' ')[0]}</span>)}</>}</div>}
    <div className={'plot' + (busy ? ' busy' : '') + (tool ? ' draw' : '')} ref={box} onPointerLeave={() => setHov(null)}
      onWheel={e => { const r = e.currentTarget.getBoundingClientRect(); zoom(e.deltaY > 0 ? 1.18 : .85, Math.min(1, (e.clientX - r.left) / (r.width - 62))) }}
      onPointerDown={e => { const G = geo.current; if (!G) return; const r = e.currentTarget.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top
        if (tool) { const pt: [number, number] = [bars[Math.max(0, Math.min(N - 1, Math.round(i0 + x / G.pw * (i1 - i0 + 1) - .5)))][0], G.inv(y)]; if (tool === 'LEVEL') { save([...draws, { k: 'LEVEL', a: pt, b: pt }]); setTool('') } else if (pend.current) { save([...draws, { k: tool as any, a: pend.current, b: pt }]); pend.current = null; setTool('') } else pend.current = pt; return }
        drag.current = { x, v: [i0, i1] }; e.currentTarget.setPointerCapture(e.pointerId) }}
      onPointerUp={() => { drag.current = null }}
      onPointerMove={e => { const r = e.currentTarget.getBoundingClientRect(), x = e.clientX - r.left; if (drag.current && geo.current) { const [a, b] = drag.current.v, n = b - a, s = Math.max(0, Math.min(N - 1 - n, a - (x - drag.current.x) / geo.current.pw * (n + 1))); if (n < N - 1) setView([s, s + n]) } setHov({ x, y: e.clientY - r.top }) }}>
      <canvas ref={cv} role="img" aria-label={`Price chart of ${sec}`} />{err && <Gap u={err} />}{!d && !err && <div className="wait">Loading prices</div>}</div>
  </div>
}
const idxAll = (b: number[][], t: number) => { let q = 0, w = b.length - 1; while (q < w) { const m = (q + w) >> 1; b[m][0] < t ? q = m + 1 : w = m } return q }
export function Gap({ u }: { u: { reason: string; remedy: string; kind?: string } }) {
  return <div className="gap"><b>{{ key: 'Key needed', licence: 'Licensed data', outage: 'Source not answering', missing: 'No data', empty: 'Nothing here yet', quota: 'Quota reached' }[u.kind || ''] || 'Not available'}</b><p>{u.reason}</p>{u.remedy && <p className="fix">{u.remedy}</p>}</div>
}
