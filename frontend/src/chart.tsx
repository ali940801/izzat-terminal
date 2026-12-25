import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { fmt, type Block, type Series } from './api'

// Fixed-order categorical slots, checked for colour-vision separation on this surface; see docs/DESIGN_SYSTEM.md
export const PAL: Record<string, string> = { a: '#c98500', b: '#3987e5', c: '#199e70', d: '#d95926', e: '#9085e9', f: '#d55181', g: '#8a8f2a', h: '#1899b0', up: '#2fae62', dn: '#e5544f', m: '#6d6a62' }
export const INK = { text: '#e9e4d8', dim: '#8d887c', grid: '#1b1d1f', axis: '#33373a', bg: '#060708' }
const order = 'abcdefgh'
export const colorOf = (s: Series, i: number) => PAL[s.color] || PAL[order[i % 8]]

export function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [s, set] = useState({ w: 0, h: 0 })
  useLayoutEffect(() => {
    const el = ref.current; if (!el) return
    const o = new ResizeObserver(() => set({ w: el.clientWidth, h: el.clientHeight }))
    o.observe(el); set({ w: el.clientWidth, h: el.clientHeight })
    return () => o.disconnect()
  }, [])
  return [ref, s] as const
}

export function setup(c: HTMLCanvasElement, w: number, h: number) {
  const r = window.devicePixelRatio || 1
  c.width = Math.round(w * r); c.height = Math.round(h * r)
  const g = c.getContext('2d')!
  g.setTransform(r, 0, 0, r, 0, 0)
  g.clearRect(0, 0, w, h)
  g.font = `${Math.round(10 * scale())}px "IBM Plex Mono",monospace`
  g.textBaseline = 'middle'
  return g
}
export const scale = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--fs')) / 12 || 1

export function ticks(lo: number, hi: number, n: number) {
  const raw = (hi - lo) / Math.max(n, 1); if (!(raw > 0)) return [lo]
  const p = 10 ** Math.floor(Math.log10(raw)), m = raw / p
  const st = (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10) * p, out = []
  for (let v = Math.ceil(lo / st - 1e-9) * st; v <= hi + st * 1e-9; v += st) out.push(Math.abs(v) < st * 1e-9 ? 0 : v)
  return out
}
export function axisFmt(v: number, f: string, step: number) {
  if (f.startsWith('pct')) return (v * 100).toFixed(step * 100 < .1 ? 2 : step * 100 < 1 ? 1 : 0) + '%'
  if (Math.abs(v) >= 1e6 || f === 'big') return fmt(v, 'big')
  return v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: Math.max(0, Math.min(6, -Math.floor(Math.log10(step)))) })
}
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export function timeTicks(a: number, b: number, n: number): [number, string][] {
  const D = 864e5, span = (b - a) / D, out: [number, string][] = []
  if (span > 60) {
    const m = span / 30.4 / n, st = m <= 1 ? 1 : m <= 3 ? 3 : m <= 6 ? 6 : m <= 12 ? 12 : Math.ceil(m / 12 / 5) * 60 === 60 && m <= 24 ? 24 : Math.ceil(m / 60) * 60
    const d = new Date(a); let y = d.getUTCFullYear(), k = st >= 12 ? 0 : Math.floor(d.getUTCMonth() / st) * st
    if (st >= 12) y = Math.floor(y / (st / 12)) * (st / 12)
    for (let i = 0; i < 400; i++) { const t = Date.UTC(y, k, 1); if (t > b) break; const e = new Date(t); if (t >= a) out.push([t, e.getUTCMonth() ? MON[e.getUTCMonth()] : String(e.getUTCFullYear())]); k += st }
  } else {
    const st = [1 / 288, 1 / 96, 1 / 24, 1 / 8, .25, 1, 2, 7, 14].find(s => span / s <= n) || 14
    for (let t = Math.ceil(a / (st * D)) * st * D; t <= b; t += st * D) { const e = new Date(t); out.push([t, st < 1 && e.getUTCHours() + e.getUTCMinutes() ? e.toISOString().slice(11, 16) : `${e.getUTCDate()} ${MON[e.getUTCMonth()]}`]) }
  }
  return out
}
export const dlab = (t: number) => { const s = new Date(t).toISOString(); return s.slice(11, 16) === '00:00' ? s.slice(0, 10) : s.slice(0, 16).replace('T', ' ') }

export function Chart({ b }: { b: Block }) {
  const [box, sz] = useSize<HTMLDivElement>(), cv = useRef<HTMLCanvasElement>(null)
  const [hov, setHov] = useState<{ x: number; y: number } | null>(null)
  const S = (b.series as Series[]).filter(s => s.data.length), f = b.f || 'n2', xf = b.xf || 'n2', cat = b.x === 'cat', bar = b.kind === 'bar', sc = b.kind === 'scatter'
  const [tip, setTip] = useState<{ head: string; rows: [string, string, string][] } | null>(null)
  useEffect(() => {
    const c = cv.current; if (!c || !sz.w || !sz.h) return
    const g = setup(c, sz.w, sz.h), k = scale(), W = sz.w, H = sz.h
    if (!S.length) { g.fillStyle = INK.dim; g.fillText('No observations', 10, 16); return }
    const cats = cat ? [...new Set(S.flatMap(s => s.data.map(d => String(d[0]))))] : []
    const xs = cat ? [] : S.flatMap(s => s.data.map(d => d[0])), ys = S.flatMap(s => s.data.map(d => d[1])).filter(v => v !== null && isFinite(v))
    let x0 = Math.min(...minmax(xs)), x1 = Math.max(...minmax(xs)), [y0, y1] = minmax(ys)
    if (b.vline != null && !cat) { x0 = Math.min(x0, b.vline); x1 = Math.max(x1, b.vline) }
    if (bar || b.zero) { y0 = Math.min(0, y0); y1 = Math.max(0, y1) }
    if (y0 === y1) { const d = Math.abs(y0) * .01 || 1; y0 -= d; y1 += d }
    const pad = (y1 - y0) * .06; if (!(bar && y0 === 0)) y0 -= pad; if (!(bar && y1 === 0)) y1 += pad
    const isT = b.x === 'time', nbar = cat ? cats.length : Math.max(...S.map(s => s.data.length))
    if (!cat) { if (x0 === x1) { x0 -= 1; x1 += 1 } const e = bar ? (x1 - x0) / Math.max(nbar - 1, 1) / 2 : sc ? (x1 - x0) * .04 : 0; x0 -= e; x1 += e }
    const yt = ticks(y0, y1, Math.max(2, Math.floor(H / (30 * k)))), step = yt.length > 1 ? yt[1] - yt[0] : 1
    const yl = yt.map(v => axisFmt(v, f, step)), R = Math.max(...yl.map(s => g.measureText(s).width)) + 10, B = 16 * k, pw = W - R - 4, ph = H - B - 4
    const X = (v: any) => cat ? 4 + (cats.indexOf(String(v)) + .5) / cats.length * pw : 4 + (v - x0) / (x1 - x0) * pw, Y = (v: number) => 4 + (y1 - v) / (y1 - y0) * ph
    g.lineWidth = 1; g.strokeStyle = INK.grid
    yt.forEach((v, i) => { const y = Math.round(Y(v)) + .5; g.strokeStyle = v === 0 && (b.zero || bar) ? '#4a4e50' : INK.grid; g.beginPath(); g.moveTo(4, y); g.lineTo(4 + pw, y); g.stroke(); g.fillStyle = INK.dim; g.fillText(yl[i], pw + 9, Math.max(6, Math.min(y, H - B - 4))) })
    g.textAlign = 'center'; g.fillStyle = INK.dim
    const ly = H - B / 2
    if (cat) { const w = Math.max(...cats.map(s => g.measureText(s).width)) + 8, ev = Math.ceil(w / (pw / cats.length)); cats.forEach((s, i) => { if (i % ev === 0) g.fillText(s, Math.max(g.measureText(s).width / 2 + 2, Math.min(X(s), W - R)), ly) }) }
    else if (isT) for (const [t, s] of timeTicks(x0, x1, Math.max(2, pw / (62 * k)))) { if (X(t) > 14 && X(t) < pw - 8) g.fillText(s, X(t), ly) }
    else { const xt = ticks(x0, x1, Math.max(2, pw / (70 * k))), st = xt.length > 1 ? xt[1] - xt[0] : 1; for (const v of xt) if (X(v) > 14 && X(v) < pw - 8) g.fillText(axisFmt(v, xf, st), X(v), ly) }
    g.textAlign = 'left'
    g.save(); g.beginPath(); g.rect(4, 2, pw, ph + 4); g.clip()
    const bars = bar ? S.length : 0, slot = pw / nbar, bw = Math.max(1, Math.min(28, (slot - 2) / Math.max(bars, 1) - (bars > 1 ? 1 : 0)))
    const used: number[][] = []
    S.forEach((s, i) => {
      const col = colorOf(s, i); g.strokeStyle = g.fillStyle = col
      if (bar) for (const d of s.data) { if (d[1] == null) continue; const x = X(d[0]) - (bars * bw + (bars - 1)) / 2 + i * (bw + 1), a = Y(0), z = Y(d[1]); g.fillStyle = S.length === 1 && b.zero ? (d[1] >= 0 ? PAL.a : '#7b5a1f') : col; g.fillRect(x, Math.min(a, z), bw, Math.max(1, Math.abs(a - z))) }
      else if (sc && !s.line) for (const d of s.data) { if (d[1] == null) continue; const r = s.data.length > 60 ? 1.7 : 4; g.beginPath(); g.arc(X(d[0]), Y(d[1]), r * k, 0, 7); g.globalAlpha = s.data.length > 60 ? .65 : 1; g.fill(); g.globalAlpha = 1; if (d[2] && s.data.length <= 12) { g.fillStyle = INK.text; const w = g.measureText(d[2]).width, lx = X(d[0]) + 7 + w > pw ? X(d[0]) - 7 - w : X(d[0]) + 7, yy = Y(d[1]); if (!used.some(u => lx < u[0] + u[2] && lx + w > u[0] && Math.abs(yy - u[1]) < 11 * k)) { used.push([lx, yy, w]); g.fillText(d[2], lx, yy) } g.fillStyle = col } }
      else { g.lineWidth = 1.5; g.lineJoin = 'round'; g.beginPath(); let on = false; for (const d of s.data) { if (d[1] == null) { on = false; continue } const x = X(d[0]), y = Y(d[1]); on ? g.lineTo(x, y) : g.moveTo(x, y); on = true } g.stroke(); if (s.data.length === 1) g.fillRect(X(s.data[0][0]) - 2, Y(s.data[0][1]) - 2, 4, 4) }
    })
    if (b.vline != null) { g.strokeStyle = INK.text; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(b.vline), 2); g.lineTo(X(b.vline), ph + 4); g.stroke(); g.setLineDash([]) }
    g.restore()
    if (hov && hov.x < pw + 4) {
      const rows: [string, string, string][] = []; let hx = 0, head = ''
      if (sc) { let best = 1e9, bd: any = null, bi = 0; S.forEach((s, i) => s.line || s.data.forEach(d => { const q = (X(d[0]) - hov.x) ** 2 + (Y(d[1]) - hov.y) ** 2; if (q < best) { best = q; bd = d; bi = i } })); if (bd && best < 900) { head = bd[2] || S[bi].name; rows.push([colorOf(S[bi], bi), 'x', fmt(bd[0], xf)], [colorOf(S[bi], bi), 'y', fmt(bd[1], f)]); g.strokeStyle = INK.text; g.beginPath(); g.arc(X(bd[0]), Y(bd[1]), 6, 0, 7); g.stroke() } }
      else {
        let near: any = null, nd = 1e9; for (const s of S) for (const d of s.data) { const q = Math.abs(X(d[0]) - hov.x); if (q < nd) { nd = q; near = d[0] } }
        hx = X(near); head = cat ? String(near) : isT ? dlab(near) : fmt(near, xf)
        S.forEach((s, i) => { const d = nearest(s.data, near, cat); if (d) rows.push([colorOf(s, i), s.name, fmt(d[1], f)]) })
        g.strokeStyle = '#6b675d'; g.beginPath(); g.moveTo(Math.round(hx) + .5, 2); g.lineTo(Math.round(hx) + .5, ph + 4); g.stroke()
      }
      setTip(rows.length ? { head, rows } : null)
    } else if (tip) setTip(null)
  }, [b, sz, hov]) // eslint-disable-line
  return <div className="chart"><Legend S={S} bar={bar} sc={sc} />
    <div className="plot" ref={box} onPointerMove={e => { const r = e.currentTarget.getBoundingClientRect(); setHov({ x: e.clientX - r.left, y: e.clientY - r.top }) }} onPointerLeave={() => setHov(null)}>
      <canvas ref={cv} role="img" aria-label={b.title} />
      {hov && tip && <div className="tip" style={hov.x > sz.w / 2 ? { right: sz.w - hov.x + 14, top: 6 } : { left: hov.x + 14, top: 6 }}><b>{tip.head}</b>{tip.rows.map((r, i) => <div key={i}><i style={{ background: r[0] }} /><strong>{r[2]}</strong> {r[1]}</div>)}</div>}
    </div></div>
}
function Legend({ S, bar, sc }: { S: Series[]; bar: boolean; sc: boolean }) {
  return S.length > 1 ? <div className="legend">{S.map((s, i) => <span key={s.name}><i className={bar ? 'sq' : sc && !s.line ? 'dot' : ''} style={{ background: colorOf(s, i) }} />{s.name}</span>)}</div> : null
}
export function minmax(a: number[]): [number, number] { let lo = Infinity, hi = -Infinity; for (const v of a) { if (v < lo) lo = v; if (v > hi) hi = v } return isFinite(lo) ? [lo, hi] : [0, 1] }
function nearest(d: any[][], x: any, cat: boolean) { if (cat) return d.find(q => String(q[0]) === String(x)); let lo = 0, hi = d.length - 1; if (!d.length || (d[0][0] > d[hi][0])) return d.reduce((p, q) => Math.abs(q[0] - x) < Math.abs(p[0] - x) ? q : p, d[0]); while (hi - lo > 1) { const m = (lo + hi) >> 1; d[m][0] <= x ? lo = m : hi = m } return Math.abs(d[lo][0] - x) <= Math.abs(d[hi][0] - x) ? d[lo] : d[hi] }
