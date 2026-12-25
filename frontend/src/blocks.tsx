import { useEffect, useMemo, useRef, useState } from 'react'
import { fmt, type Block, type Col, type Field, type Row } from './api'
import { Chart, scale, useSize } from './chart'

type Ctx = { go: (cmd: string) => void; act: (post: string, body: object) => Promise<any>; rerun: (p: Record<string, any>) => void; fn: string }
export const fill = (t: string, r: Row) => t.replace(/\{(\w+)\}/g, (_, k) => String(r[k] ?? ''))
const safeUrl = (u: any) => typeof u === 'string' && (/^https?:\/\//.test(u) || u.startsWith('/api/')) ? u : undefined

function Cell({ c, r }: { c: Col; r: Row }) {
  const v = r[c.k]
  if (c.f === 'link') { const u = safeUrl(v); return u ? <a href={u} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()}>open</a> : null }
  if (c.f === 'dir') return <span className={v === 'UP' ? 'up' : v === 'DOWN' ? 'dn' : 'dim'}>{v === 'UP' ? '▲ UP' : v === 'DOWN' ? '▼ DOWN' : 'UNCLEAR'}</span>
  if (c.f === 'state') return <span className={v === 'OK' ? 'up' : v === 'DOWN' ? 'dn' : v === 'DEGRADED' ? 'warnc' : 'dim'}>{v}</span>
  const s = fmt(v, c.f === 'row' ? r._f || 'n2' : c.f)
  return c.tone && typeof v === 'number' && v !== 0 ? <span className={v > 0 ? 'up' : 'dn'}>{v > 0 ? '+' + s : s}</span> : <>{s}</>
}
const isNum = (c: Col) => !['s', 'link', 'dir', 'state'].includes(c.f)

export function Table({ b, x }: { b: Block; x: Ctx }) {
  const cols = b.cols as Col[], [sort, setSort] = useState<[string, number] | null>(null), [sel, setSel] = useState(-1), [top, setTop] = useState(0), [vh, setVh] = useState(600)
  const ref = useRef<HTMLDivElement>(null), num = useRef('')
  const rows = useMemo(() => { const r = b.rows as Row[]; if (!sort) return r; const [k, d] = sort; return [...r].sort((p, q) => { const a = p[k], c = q[k]; if (a == null) return 1; if (c == null) return -1; return (a < c ? -1 : a > c ? 1 : 0) * d }) }, [b, sort])
  const rh = Math.round(17 * scale()), virt = rows.length > 150 && !b.wrap, a = virt ? Math.max(0, Math.floor(top / rh) - 10) : 0, z = virt ? Math.min(rows.length, a + Math.ceil(vh / rh) + 24) : rows.length
  useEffect(() => { setSel(-1); setTop(0); if (ref.current) ref.current.scrollTop = 0 }, [b.title])
  const open = (r?: Row) => { const c = r && cols.find(c => c.cmd); if (c && r) x.go(fill(c.cmd, r)); else { const l = r && cols.find(c => c.f === 'link'), u = l && safeUrl(r![l.k]); if (u) window.open(u, '_blank', 'noopener') } }
  const move = (i: number) => { i = Math.max(0, Math.min(rows.length - 1, i)); setSel(i); const el = ref.current!; const y = i * rh; if (y < el.scrollTop + rh) el.scrollTop = Math.max(0, y - rh); else if (y > el.scrollTop + el.clientHeight - rh * 3) el.scrollTop = y - el.clientHeight + rh * 3 }
  const key = (e: React.KeyboardEvent) => {
    if ((e.target as HTMLElement).tagName === 'BUTTON' && e.key === 'Enter') return
    const pg = Math.floor(ref.current!.clientHeight / rh) - 2, m: Record<string, number> = { ArrowDown: sel + 1, ArrowUp: sel - 1, PageDown: sel + pg, PageUp: sel - pg, Home: 0, End: rows.length - 1 }
    if (e.ctrlKey || e.altKey) return
    if (e.key in m) { e.preventDefault(); move(m[e.key]) }
    else if (b.numbered && /^\d$/.test(e.key)) { num.current += e.key; move(+num.current - 1) }
    else if (e.key === 'Enter') { e.preventDefault(); num.current = ''; open(rows[sel]) }
  }
  const has = rows.some(r => r._act), first = cols.findIndex(isNum)
  return <div className={'tbl' + (b.wrap ? ' wrap' : '')} ref={ref} tabIndex={0} role="grid" aria-label={b.title} aria-rowcount={rows.length} onKeyDown={key} onBlur={() => { num.current = '' }} onScroll={e => { setTop(e.currentTarget.scrollTop); setVh(e.currentTarget.clientHeight) }}>
    <table><thead><tr>{b.numbered && <th className="no">#</th>}{cols.map((c, i) => <th key={c.k + i} className={(isNum(c) ? 'n' : '') + (b.mid === c.k ? ' mid' : '')} onClick={() => setSort(sort?.[0] === c.k ? (sort[1] === -1 ? [c.k, 1] : null) : [c.k, -1])} title="Sort">{c.t}{sort?.[0] === c.k ? (sort[1] < 0 ? ' ▾' : ' ▴') : ''}</th>)}{has && <th />}</tr></thead>
      <tbody>{a > 0 && <tr style={{ height: a * rh }}><td /></tr>}
        {rows.slice(a, z).map((r, j) => { const i = a + j, link = cols.some(c => c.cmd); return <tr key={i} aria-selected={i === sel} className={(i === sel ? 'sel ' : '') + (r._b ? 'hot ' : '') + (link ? 'lnk' : '')} onClick={() => { setSel(i) }} onDoubleClick={() => open(r)}>{b.numbered && <td className="no">{i + 1}</td>}{cols.map((c, q) => <td key={c.k + q} title={typeof r[c.k] === 'string' && r[c.k].length > 24 ? r[c.k] : undefined} className={(isNum(c) ? 'n' : 's') + (b.mid === c.k ? ' mid' : '') + (first > 0 && q === 0 ? ' k' : '')} style={!isNum(c) && !b.wrap && c.w ? { maxWidth: `calc(${c.w}ch + 14px)` } : undefined}>{c.cmd ? <button className="cmd" tabIndex={-1} onClick={() => x.go(fill(c.cmd, r))}><Cell c={c} r={r} /></button> : <Cell c={c} r={r} />}</td>)}{has && <td>{r._act && <button className="mini" onClick={() => x.act(r._act.post, r._act.body)}>{r._act.label}</button>}</td>}</tr> })}
        {virt && z < rows.length && <tr style={{ height: (rows.length - z) * rh }}><td /></tr>}</tbody></table>
    {!rows.length && <p className="none">No rows</p>}
  </div>
}

function KV({ b }: { b: Block }) {
  return <div className="kv" style={{ gridTemplateColumns: `repeat(${b.cols || 1},minmax(0,1fr))` }}>{(b.rows as any[][]).map((r, i) => <div key={i}><span>{r[0]}</span><b className={r[3] === 't' && typeof r[1] === 'number' && r[1] ? (r[1] > 0 ? 'up' : 'dn') : ''}>{r[1] === null || r[1] === undefined ? <em>n/a</em> : (r[3] === 't' && r[1] > 0 ? '+' : '') + fmt(r[1], r[2])}</b></div>)}</div>
}

function Heat({ b }: { b: Block }) {
  const V = b.vals as (number | null)[][], fl = V.flat().filter(v => v !== null) as number[]
  const neg = fl.some(v => v < 0), srt = [...fl.map(Math.abs)].sort((p, q) => p - q), m = b.scale || srt[Math.floor(srt.length * .95)] || 1, lo = Math.min(...fl), hi = Math.max(...fl)
  const bg = (v: number | null) => { if (v === null || b.plain) return 'transparent'; if (neg) { const t = Math.min(1, Math.abs(v) / m); const up = b.invert ? v < 0 : v > 0; return up ? `rgba(47,174,98,${.62 * t})` : `rgba(229,84,79,${.62 * t})` } const t = b.scale ? Math.min(1, v / m) : (v - lo) / ((hi - lo) || 1); return b.invert ? `rgba(229,84,79,${.7 * t})` : `rgba(201,133,0,${.6 * t})` }
  return <div className="tbl heat" tabIndex={0}><table><thead><tr><th />{b.cols.map((c: string, i: number) => <th key={i} className="n">{c}</th>)}</tr></thead><tbody>{V.map((r, i) => <tr key={i}><td className="k s">{b.rows[i]}</td>{r.map((v, j) => <td key={j} className="n" title={`${b.rows[i]} / ${b.cols[j]}`} style={{ background: bg(v) }}>{fmt(v, b.f)}</td>)}</tr>)}</tbody></table></div>
}

export function Form({ b, x, onSave }: { b: Block; x: Ctx; onSave: (v: any) => void }) {
  const F = b.fields as Field[], init = () => Object.fromEntries(F.map(f => [f.k, f.v ?? '']))
  const [v, setV] = useState<Record<string, any>>(init), [msg, setMsg] = useState<{ t: string; bad?: boolean } | null>(null), [busy, setBusy] = useState(false), sig = JSON.stringify(F.map(f => [f.k, f.v, f.opts]))
  useEffect(() => { setV(init()) }, [sig])
  const run = async (n = v) => { if (!b.post) return x.rerun(n); setBusy(true); try { const r = await x.act(b.post, n); setMsg({ t: r?.msg || 'Done' }); if (r?.msg && b.post !== 'secret.set') setV(init()) ; if (b.post === 'secret.set') setV(q => ({ ...q, v: '' })) } catch (e) { setMsg({ t: (e as Error).message, bad: true }) } finally { setBusy(false) } }
  const inst = (k: string, val: any) => { const n = { ...v, [k]: val }; setV(n); if (!b.post) run(n) }
  const vis = F.filter(f => f.t !== 'hidden')
  return <form className={'form' + (b.cols ? ' c' + b.cols : '')} onSubmit={e => { e.preventDefault(); run() }}>
    {vis.map(f => f.t === 'tabs' ? <div className="tabs" role="group" aria-label={f.label} key={f.k}>{f.opts.map(o => <button type="button" key={o} aria-pressed={v[f.k] === o} className={v[f.k] === o ? 'on' : ''} onClick={() => inst(f.k, o)}>{o || 'ALL'}</button>)}</div>
      : f.t === 'check' ? <label key={f.k}><input type="checkbox" checked={v[f.k] === true || v[f.k] === 'true'} onChange={e => inst(f.k, e.target.checked)} />{f.label}</label>
      : f.t === 'select' ? <label key={f.k}><span>{f.label}</span><select value={v[f.k]} onChange={e => inst(f.k, e.target.value)}>{f.opts.map(o => <option key={o}>{o}</option>)}</select></label>
      : f.t === 'area' ? <label key={f.k} className="area"><span>{f.label}</span><textarea rows={4} value={v[f.k]} onChange={e => setV({ ...v, [f.k]: e.target.value })} aria-label={f.label || b.title} /></label>
      : <label key={f.k}><span>{f.label}</span><input type={f.t === 'password' ? 'password' : 'text'} autoComplete="off" spellCheck={false} style={{ width: `${Math.max(f.w, 3) + 1.5}ch` }} value={v[f.k]} onChange={e => setV({ ...v, [f.k]: e.target.value })} /></label>)}
    {(b.post || vis.some(f => f.t === 'text' || f.t === 'area')) && <button className={'go' + (b.danger ? ' danger' : '')} disabled={busy}>{b.submit}</button>}
    {b.save === 'screen' && <button type="button" onClick={() => onSave(v)}>Save screen</button>}
    {msg && <span className={msg.bad ? 'dn' : 'up'} role="status">{msg.t}</span>}
  </form>
}

export function Embed({ kind, symbol, iv = 'D' }: { kind: 'advanced-chart' | 'timeline'; symbol: string; iv?: string }) {
  const cfg = kind === 'timeline' ? { feedMode: symbol ? 'symbol' : 'market', ...(symbol ? { symbol } : { market: 'stock' }), colorTheme: 'dark', isTransparent: false, displayMode: 'adaptive', width: '100%', height: '100%', locale: 'en' }
    : { symbol, interval: iv, range: iv === 'D' ? '12M' : '5D', timezone: 'America/New_York', theme: 'dark', style: '1', autosize: true, allow_symbol_change: false, backgroundColor: '#060708', gridColor: '#1b1e20', width: '100%', height: '100%', hide_side_toolbar: false }
  return <div className="embed"><iframe title={`TradingView ${kind === 'timeline' ? 'headlines' : 'chart'} for ${symbol || 'the stock market'}`} src={`https://www.tradingview-widget.com/embed-widget/${kind}/?${kind === 'timeline' ? symbol ? `symbol=${encodeURIComponent(symbol)}&` : 'market=stock&' : ''}locale=en#${encodeURIComponent(JSON.stringify(cfg))}`} sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox" />
    <a href={symbol ? `https://www.tradingview.com/symbols/${symbol.replace(':', '-')}/` : 'https://www.tradingview.com/news/'} target="_blank" rel="noopener noreferrer">{symbol ? symbol.split(':').pop() : 'Market'} {kind === 'timeline' ? 'news' : 'chart'} by TradingView</a></div>
}

type Node = { name: string; sym: string; share: number | null; quote: string; by: string; filed: string; form: string; cmd: string; url: string }
function Graph({ b, x }: { b: Block; x: Ctx }) {
  const [box, sz] = useSize<HTMLDivElement>(), [on, setOn] = useState<string>(''), k = scale()
  const rh = 25 * k, top = 26 * k, room = Math.max(3, Math.floor((sz.h - top - 6) / rh)), nw = Math.min(230 * k, sz.w * .31), cw = Math.min(170 * k, sz.w * .24), cy = top + (sz.h - top) / 2
  const lay = (l: Node[], s: 'L' | 'R') => { const v = l.slice(0, room), gap = Math.min(rh * 1.7, (sz.h - top - 6) / Math.max(1, v.length)); return v.map((n, i) => ({ n, s, id: s + i, y: cy + (i - (v.length - 1) / 2) * gap })) }
  const all = [...lay(b.left, 'L'), ...lay(b.right, 'R')], cur = all.find(a => a.id === on), cl = (sz.w - cw) / 2, cr = cl + cw
  const cut = (t: string, w: number) => { const m = Math.max(3, Math.floor(w / (7 * k))); return t.length > m ? t.slice(0, m - 1) + '…' : t }
  const head = (t: string, l: Node[], shown: number) => l.length ? `${t} ${l.length > shown ? `(${shown} of ${l.length}, rest below)` : `(${l.length})`}` : `${t}: none named`
  return <div className="graph"><div className="map" ref={box}>{sz.w > 0 && <svg width={sz.w} height={sz.h} role="group" aria-label={b.title}>
    <text className="gh l" x={6} y={15 * k}>{head('SUPPLIERS', b.left, all.filter(a => a.s === 'L').length)}</text><text className="gh r" x={sz.w - 6} y={15 * k} textAnchor="end">{head('CUSTOMERS', b.right, all.filter(a => a.s === 'R').length)}</text>
    {all.map(({ n, s, id, y }) => { const x0 = s === 'L' ? nw + 6 : cr, x1 = s === 'L' ? cl : sz.w - nw - 6, m = (x0 + x1) / 2; return <path key={id} className={'ln ' + s.toLowerCase() + (on === id ? ' on' : on ? ' off' : '')} strokeWidth={1.2 + 7 * (n.share || 0)} d={s === 'L' ? `M${x0},${y} C${m},${y} ${m},${cy} ${x1},${cy}` : `M${x0},${cy} C${m},${cy} ${m},${y} ${x1},${y}`} /> })}
    <rect className="ctr" x={cl} y={cy - 24 * k} width={cw} height={48 * k} /><text className="cs" x={sz.w / 2} y={cy - 3 * k} textAnchor="middle">{b.centre.sym}</text><text className="cn" x={sz.w / 2} y={cy + 14 * k} textAnchor="middle">{cut(b.centre.name, cw - 10)}</text>
    {all.map(({ n, s, id, y }) => { const nx = s === 'L' ? 6 : sz.w - nw - 6, go = () => n.cmd ? x.go(n.cmd) : setOn(id), sh = n.share ? fmt(n.share, 'pct1') : ''
      return <g key={id} className={'nd ' + s.toLowerCase() + (on === id ? ' on' : '') + (n.cmd ? '' : ' na')} tabIndex={0} role="button" aria-label={`${n.name}, ${s === 'L' ? 'supplier' : 'customer'}${sh ? ', ' + sh + ' of the seller’s sales' : ''}. ${n.cmd ? 'Open its map' : ''}`} onPointerEnter={() => setOn(id)} onFocus={() => setOn(id)} onClick={go} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); go() } }}>
        <rect x={nx} y={y - 10.5 * k} width={nw} height={21 * k} /><text x={nx + 6} y={y + 4 * k}><tspan className="ns">{n.sym || '–'}</tspan><tspan dx={6}>{cut(n.name, nw - 24 - (n.sym.length + sh.length + 2) * 7 * k)}</tspan></text>{sh && <text className="sh" x={nx + nw - 6} y={y + 4 * k} textAnchor="end">{sh}</text>}</g> })}
  </svg>}</div>
    <div className="why" aria-live="polite">{cur ? <><b>{cur.n.by}</b> wrote in its annual report ({cur.n.filed}): “{cur.n.quote}” {safeUrl(cur.n.url) && <a href={cur.n.url} target="_blank" rel="noopener noreferrer">open filing</a>}</> : <span className="dim">Point at a company to see the sentence behind its line. Click it to open its own map; ◂ goes back. Thicker lines are a larger stated share of the seller’s sales.</span>}</div></div>
}

export function BlockView({ b, x, onSave }: { b: Block; x: Ctx; onSave: (v: any) => void }) {
  return <section className={'blk t-' + b.type} style={{ gridArea: b.area }}>{b.title && <h3>{b.title}</h3>}
    {b.type === 'table' ? <Table b={b} x={x} /> : b.type === 'kv' ? <KV b={b} /> : b.type === 'chart' ? <Chart b={b} /> : b.type === 'graph' ? <Graph b={b} x={x} /> : b.type === 'embed' ? <Embed kind={b.kind} symbol={b.symbol} /> : b.type === 'heat' ? <Heat b={b} /> : b.type === 'form' ? <Form b={b} x={x} onSave={onSave} /> : <pre className="text" tabIndex={0}>{b.body}</pre>}</section>
}
