import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/latin-600.css'
import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError, exportXlsx, fmt, type Doc, type Source } from './api'
import { BlockView } from './blocks'
import { Gap, PriceChart } from './price'
import './style.css'

type View = { fn: string; sec: string; params: Record<string, any> }
type Win = { id: number; hist: View[]; at: number; link: '' | 'A' | 'B' }
type WS = { wins: Win[]; n: number; max: boolean; cx: number; cy: number; fs: number }
const v = (fn: string, sec = '', params = {}): View => ({ fn, sec, params })
const DEF: WS = { n: 4, max: false, cx: .5, cy: .5, fs: 12, wins: [v('W'), v('GP', 'BTCUSDT CRYPTO'), v('CMDY'), v('EQS')].map((x, i) => ({ id: i, hist: [x], at: 0, link: i < 2 ? 'A' : '' })) }
const solo = new URLSearchParams(location.search).get('solo')
const bus = new BroadcastChannel('izzat')
const KEYCLS: Record<string, string> = { F1: 'GOVT', F2: 'CORP', F3: 'MTGE', F4: 'M-MKT', F5: 'MUNI', F6: 'PFD', F7: 'EQUITY', F8: 'COMDTY', F9: 'INDEX', F10: 'CURNCY', F11: 'CRYPTO' }

class Guard extends Component<{ children: ReactNode; k: string }, { e: Error | null }> {
  state = { e: null as Error | null }
  static getDerivedStateFromError(e: Error) { return { e } }
  componentDidUpdate(p: { k: string }) { if (p.k !== this.props.k && this.state.e) this.setState({ e: null }) }
  render() { return this.state.e ? <Gap u={{ reason: 'This window failed to draw: ' + this.state.e.message, remedy: 'Other windows are unaffected. Run another function here.' }} /> : this.props.children }
}

function Panel({ w, focus, onFocus, go, setParams, step, setLink, detach, names, live, toast, tick }: { w: Win; focus: boolean; onFocus: () => void; go: (c: string) => void; setParams: (p: any) => void; step: (d: number) => void; setLink: () => void; detach?: () => void; names: any; live: any; toast: (s: string, sticky?: boolean) => void; tick: number }) {
  const cur = w.hist[w.at], [doc, setDoc] = useState<Doc | null>(null), [err, setErr] = useState(''), [busy, setBusy] = useState(false), [src, setSrc] = useState<Source[]>([]), [n, setN] = useState(0)
  const seq = useRef(0), key = JSON.stringify(cur), shown = useRef('')
  useEffect(() => {
    const id = ++seq.current, ac = new AbortController(); setBusy(true); setErr('')
    if (shown.current !== cur.fn + cur.sec) setDoc(null)
    api<Doc>('/api/screen', cur, ac.signal).then(d => { if (id !== seq.current) return; shown.current = cur.fn + cur.sec; setDoc(d); setSrc(d.sources || []); setBusy(false) }).catch(e => { if (id !== seq.current || e.name === 'AbortError') return; if ((e as ApiError).login) location.reload(); setErr(e.message); setBusy(false) })
    return () => ac.abort()
  }, [key, n, tick])
  useEffect(() => { if (!doc?.refresh) return; const t = setInterval(() => { if (!document.hidden && !(document.activeElement?.closest('.form') && document.activeElement?.closest(`#w${w.id}`))) setN(q => q + 1) }, doc.refresh * 1000); return () => clearInterval(t) }, [doc?.refresh])
  const act = async (post: string, body: object) => { try { const r = await api('/api/action/' + post, body); if (r.open) window.open(r.open, '_blank', 'noopener'); if (r.sticky) toast(r.msg, true); if (r.params) setParams({ ...cur.params, ...r.params }); if (r.reload) setTimeout(() => location.reload(), 900); setN(q => q + 1); return r } catch (e) { if (!document.activeElement?.closest('.form')) toast((e as Error).message); throw e } }
  const onSrc = useCallback((s: Source[]) => setSrc(s), [])
  const save = async (q: any) => { const name = window.prompt('Name this screen'); if (name) { await act('screen.save', { ...q, name }).then(r => toast(r.msg)).catch(e => toast(e.message)) } }
  const f = names[cur.fn]
  const native = doc?.native === 'chart'
  return <article id={'w' + w.id} data-win={w.id} className={'win' + (focus ? ' focus' : '')} onPointerDownCapture={onFocus} onFocusCapture={onFocus} aria-label={`Window ${w.id + 1}: ${f?.name}`}>
    <header><span className="code">{cur.fn}</span><span className="sec">{cur.sec}</span><span className="fnm">{f?.name}</span><span className="sp" />{busy && <span className="dim">working</span>}
      <button title="Previous screen (F3)" disabled={w.at === 0} onClick={() => step(-1)}>◂</button><button title="Next screen (F4)" disabled={w.at >= w.hist.length - 1} onClick={() => step(1)}>▸</button>
      <button title="Link group (F9): linked windows follow the same security" className={'lk l' + (w.link || '0')} onClick={setLink}>{w.link || '–'}</button><button title="Export to Excel (Ctrl+E)" onClick={() => exportXlsx(cur.fn, cur.sec, cur.params).catch(e => toast(e.message))}>XLS</button><button title="Help (F1)" onClick={() => go('HELP ' + cur.fn)}>?</button>{detach && <button title="Detach to its own window (F10)" onClick={detach}>⧉</button>}</header>
    <div className={'body' + (busy && doc ? ' busy' : '')}><Guard k={key}>
      {err ? <div className="gap"><b>Check the input</b><p>{err}</p></div> : !doc ? <div className="wait">{cur.fn === 'SPLC' ? 'Reading annual reports. The first time for a company takes up to half a minute.' : `Loading ${f?.name.toLowerCase()}`}</div> : doc.unavailable ? <Gap u={doc.unavailable} />
        : native ? <PriceChart key={cur.fn + cur.sec} sec={cur.sec} intraday={cur.fn === 'GIP'} params={cur.params} setParams={setParams} onSource={onSrc} live={live[cur.sec]} />
          : <div className="grid" style={{ gridTemplate: doc.grid }}>{doc.blocks.map((b, i) => <BlockView key={cur.fn + b.type + b.area + i} b={b} onSave={save} x={{ go, act, fn: cur.fn, rerun: p => { setParams({ ...cur.params, ...p }); setN(q => q + 1) } }} />)}</div>}
    </Guard></div>
    {!!doc?.warnings?.length && !err && <div className="warns" tabIndex={0}>{doc.warnings.map((x, i) => <div key={i} className={/EXAMPLE/.test(x) ? 'loud' : ''}>{x}</div>)}</div>}
    <footer>{!err && !doc?.unavailable && src.map((s, i) => <span key={i} title={[s.note, s.ingested && 'fetched ' + s.ingested].filter(Boolean).join('\n')}><i className={'st ' + s.status}>{s.status}</i>{/^https:/.test(s.url) ? <a href={s.url} target="_blank" rel="noopener noreferrer">{s.source}</a> : s.source}{s.asof && ' ' + s.asof.slice(0, 16).replace('T', ' ')}{s.stale && <b className="warnc"> STALE COPY</b>}</span>)}<span className="sp" />{doc?.ms !== undefined && <span className="dim">{doc.ms} ms</span>}</footer>
  </article>
}

function CommandLine({ cur, go, err, inputRef }: { cur: View; go: (t: string) => void; err: string; inputRef: React.RefObject<HTMLInputElement | null> }) {
  const [t, setT] = useState(''), [sug, setSug] = useState<any[]>([]), [i, setI] = useState(-1), hist = useRef<string[]>(JSON.parse(localStorage.getItem('hist') || '[]')), [open, setOpen] = useState(false)
  useEffect(() => { if (!t.trim()) { setSug([]); return } const ac = new AbortController(), h = setTimeout(() => api('/api/suggest?q=' + encodeURIComponent(t), undefined, ac.signal).then(r => { setSug(r); setI(-1) }).catch(() => { }), 70); return () => { clearTimeout(h); ac.abort() } }, [t])
  const run = (s: string) => { if (!s.trim()) return; hist.current = [s, ...hist.current.filter(h => h !== s)].slice(0, 60); localStorage.setItem('hist', JSON.stringify(hist.current)); setT(''); setSug([]); setOpen(false); go(s) }
  const list = t.trim() ? sug : hist.current.slice(0, 10).map(h => ({ cmd: h, label: '', kind: 'RECENT' }))
  return <div className="cl"><span className="pr">{cur.sec || 'NO SECURITY'}</span>
    <input ref={inputRef} id="cmd" value={t} placeholder="security, function or question" aria-label="Command line" autoComplete="off" spellCheck={false} role="combobox" aria-expanded={open && !!list.length} aria-controls="sug"
      onChange={e => { setT(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
      onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); run(i >= 0 && list[i] ? list[i].cmd : t) } else if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setI(Math.min(list.length - 1, i + 1)) } else if (e.key === 'ArrowUp') { e.preventDefault(); setI(Math.max(-1, i - 1)) } else if (e.key === 'Escape') { setT(''); setOpen(false); e.currentTarget.blur() } else if (e.shiftKey && KEYCLS[e.key]) { e.preventDefault(); e.stopPropagation(); setT(q => q.trim() + (KEYCLS[e.key] === 'EQUITY' ? ' US EQUITY ' : ` ${KEYCLS[e.key]} `)) } }} />
    <button className="go" onMouseDown={e => { e.preventDefault(); run(t) }}>GO</button>
    {err && <span className="err" role="alert">{err}</span>}
    {open && !!list.length && <ul id="sug" role="listbox">{list.map((s, k) => <li key={k} role="option" aria-selected={k === i} className={k === i ? 'on' : ''} onMouseDown={() => run(s.cmd)}><b>{s.cmd}</b><span>{s.label}</span><em>{s.kind}</em></li>)}</ul>}</div>
}

function Login() {
  const [e, setE] = useState('')
  return <form className="login" onSubmit={async ev => { ev.preventDefault(); const d = new FormData(ev.currentTarget); try { await api('/api/login', { name: d.get('name'), pw: d.get('pw') }); location.reload() } catch (x) { setE((x as Error).message) } }}><h1>IZZAT<span>TERMINAL</span></h1><label>User<input name="name" autoFocus autoComplete="username" /></label><label>Password<input name="pw" type="password" autoComplete="current-password" /></label><button className="go">Sign in</button><p className="dn" role="alert">{e}</p></form>
}

function App() {
  const [me, setMe] = useState<any>(null), [need, setNeed] = useState(''), [ws, setWs] = useState<WS>(DEF), [focus, setFocus] = useState(0), [err, setErr] = useState(''), [toasts, setToasts] = useState<{ id: number; t: string; k?: boolean }[]>([]), [live, setLive] = useState<Record<string, any>>({}), [clock, setClock] = useState(new Date()), [conn, setConn] = useState(false)
  const inp = useRef<HTMLInputElement>(null), wref = useRef(ws), fref = useRef(focus), sock = useRef<WebSocket | null>(null), ready = useRef(false); wref.current = ws; fref.current = focus
  const toast = useCallback((t: string, k?: boolean) => { const id = Date.now() + Math.random(); setToasts(q => [...q.slice(-4), { id, t, k }]); if (!k) setTimeout(() => setToasts(q => q.filter(x => x.id !== id)), 7000) }, [])
  useEffect(() => { api('/api/me').then(r => { setMe(r); if (solo) { try { const w = JSON.parse(solo); setWs({ ...DEF, n: 1, fs: r.workspace?.fs || 12, wins: [{ ...w, id: 0 }] }) } catch { /* fall back to default */ } } else if (r.workspace?.wins?.length === 4) setWs({ ...DEF, ...r.workspace }); setTimeout(() => { ready.current = true }, 0) }).catch(e => setNeed((e as ApiError).login ? 'login' : e.message)) }, [])
  useEffect(() => { document.documentElement.style.setProperty('--fs', ws.fs + 'px'); if (!ready.current || solo) return; const t = setTimeout(() => api('/api/workspace', { ...ws, wins: ws.wins.map(w => ({ ...w, hist: w.hist.slice(-12), at: Math.max(0, w.at - Math.max(0, w.hist.length - 12)) })) }).catch(() => { }), 500); return () => clearTimeout(t) }, [ws])
  useEffect(() => { const t = setInterval(() => setClock(new Date()), 1000); return () => clearInterval(t) }, [])
  const push = useCallback((id: number, x: View, share = true) => { const cur = wref.current.wins[id], old = cur.hist[cur.at]; setWs(s => ({ ...s, wins: s.wins.map(w => { if (w.id === id) { const h = [...w.hist.slice(0, w.at + 1), x].slice(-30); return { ...w, hist: h, at: h.length - 1 } } const c = w.hist[w.at]; if (share && cur.link && w.link === cur.link && x.sec && x.sec !== old.sec && c.sec && c.sec !== x.sec) { const h = [...w.hist.slice(0, w.at + 1), { ...c, sec: x.sec, params: {} }].slice(-30); return { ...w, hist: h, at: h.length - 1 } } return w }) })); if (share && cur.link && x.sec && x.sec !== old.sec) bus.postMessage({ link: cur.link, sec: x.sec }) }, [])
  useEffect(() => { bus.onmessage = e => { const { link, sec } = e.data; wref.current.wins.forEach(w => { const c = w.hist[w.at]; if (w.link === link && c.sec && c.sec !== sec) push(w.id, { ...c, sec, params: {} }, false) }) } }, [])
  const go = useCallback(async (text: string, id = fref.current) => { const c = wref.current.wins[id], cur = c.hist[c.at]; let sec = cur.sec; if (!sec) sec = [...c.hist].reverse().find(h => h.sec)?.sec || ''; try { setErr(''); const r = await api('/api/command', { text, sec }); push(id, v(r.fn, r.sec, r.params)); if (r.nl) toast(r.nl); if (fref.current === id && !inp.current?.value && !(document.activeElement !== inp.current && /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || ''))) document.getElementById('w' + id)?.querySelector<HTMLElement>('.tbl')?.focus() } catch (e) { setErr((e as Error).message) } }, [])
  const setWin = (id: number, f: (w: Win) => Win) => setWs(s => ({ ...s, wins: s.wins.map(w => w.id === id ? f(w) : w) }))
  const step = (id: number, d: number) => setWin(id, w => ({ ...w, at: Math.max(0, Math.min(w.hist.length - 1, w.at + d)) }))
  const link = (id: number) => setWin(id, w => ({ ...w, link: w.link === 'A' ? 'B' : w.link === 'B' ? '' : 'A' }))
  const detach = (id: number) => { const w = wref.current.wins[id]; if (!window.open('/?solo=' + encodeURIComponent(JSON.stringify({ hist: [w.hist[w.at]], at: 0, link: w.link })), '_blank', 'popup,width=1100,height=760')) toast('The browser blocked the new window: allow pop-ups for this address') }
  useEffect(() => {
    let stop = false, wait = 1000
    const open = () => { if (stop) return; const s = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`); sock.current = s; s.onopen = () => { wait = 1000; setConn(true); sub() }; s.onmessage = e => { const m = JSON.parse(e.data); if (m.type === 'quote') setLive(q => ({ ...q, [m.id]: m })); if (m.type === 'alert') { toast(m.text, true); if (Notification?.permission === 'granted') new Notification('IZZAT alert', { body: m.text }) } }; s.onclose = () => { setConn(false); setTimeout(open, wait); wait = Math.min(wait * 2, 30000) } }
    if (me) open(); return () => { stop = true; sock.current?.close() }
  }, [!!me])
  const secs = [...new Set(ws.wins.slice(0, ws.n).map(w => w.hist[w.at].sec).filter(Boolean))].join('|')
  const sub = () => { if (sock.current?.readyState === 1) sock.current.send(JSON.stringify({ sub: [...new Set(wref.current.wins.slice(0, wref.current.n).map(w => w.hist[w.at].sec).filter(Boolean))] })) }
  useEffect(sub, [secs])
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement, typing = /INPUT|TEXTAREA|SELECT/.test(t.tagName), id = fref.current, S = wref.current
      const hit = (f: () => void) => { e.preventDefault(); f() }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' || (e.key === '/' && !typing)) return hit(() => { const q = inp.current; if (!q) return; q.dataset.k = '1'; q.focus(); q.select(); setTimeout(() => { q.dataset.k = '' }, 50) })
      if (e.ctrlKey && /^[1-4]$/.test(e.key) && +e.key <= S.n) return hit(() => foc(+e.key - 1))
      if (e.ctrlKey && e.key.toLowerCase() === 'e') return hit(() => { const c = S.wins[id], x = c.hist[c.at]; exportXlsx(x.fn, x.sec, x.params).catch(er => toast(er.message)) })
      if (e.ctrlKey && (e.key === '=' || e.key === '+')) return hit(() => setWs(s => ({ ...s, fs: Math.min(20, s.fs + 1) })))
      if (e.ctrlKey && e.key === '-') return hit(() => setWs(s => ({ ...s, fs: Math.max(9, s.fs - 1) })))
      if (e.shiftKey && KEYCLS[e.key]) return hit(() => { inp.current?.focus() })
      if (e.key === 'Escape') { if (typing) t.blur(); else if (S.max) setWs(s => ({ ...s, max: false })); return }
      const F: Record<string, () => void> = { F1: () => { const c = S.wins[id]; go('HELP ' + c.hist[c.at].fn) }, F2: () => go('MENU'), F3: () => step(id, -1), F4: () => step(id, 1), F6: () => foc((id + 1) % S.n), F7: () => setWs(s => ({ ...s, max: false, n: s.n % 4 + 1 })), F8: () => setWs(s => ({ ...s, max: !s.max })), F9: () => link(id), F10: () => detach(id) }
      if (F[e.key] && !e.ctrlKey && !e.altKey) hit(F[e.key])
    }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [])
  const foc = (i: number) => { setFocus(i); setTimeout(() => { if (document.activeElement === inp.current && inp.current?.dataset.k === '1') return; const w = document.getElementById('w' + i); (w?.querySelector<HTMLElement>('.tbl') || w?.querySelector<HTMLElement>('input,select,button'))?.focus() }, 0) }
  if (need === 'login') return <Login />
  if (need) return <div className="gap"><b>Not connected</b><p>{need}</p></div>
  if (!me) return <div className="wait">Starting</div>
  const n = ws.max ? 1 : ws.n, shown = ws.max ? [ws.wins[focus]] : ws.wins.slice(0, ws.n), fw = ws.wins[focus], cur = fw.hist[fw.at]
  const cols = n === 1 ? '1fr' : `${ws.cx}fr ${1 - ws.cx}fr`, rows = n > 2 ? `${ws.cy}fr ${1 - ws.cy}fr` : '1fr'
  const dragSplit = (ax: 'cx' | 'cy') => (e: React.PointerEvent) => { const el = e.currentTarget.parentElement!, r = el.getBoundingClientRect(); const mv = (m: PointerEvent) => setWs(s => ({ ...s, [ax]: Math.max(.15, Math.min(.85, ax === 'cx' ? (m.clientX - r.left) / r.width : (m.clientY - r.top) / r.height)) })); const up = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up) }; window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up); e.preventDefault() }
  const lq = Object.values(live)
  return <main><div className="deck"><div className="brand">IZZAT<span>TERMINAL</span></div><CommandLine cur={cur} go={t => go(t)} err={err} inputRef={inp} />
    <nav>{[1, 2, 3, 4].map(k => <button key={k} className={!ws.max && ws.n === k ? 'on' : ''} title={`${k} window${k > 1 ? 's' : ''} (F7 cycles)`} onClick={() => { setWs(s => ({ ...s, n: k, max: false })); setFocus(f => Math.min(f, k - 1)) }}>{k}</button>)}<button onClick={() => go('MENU')} title="F2">MENU</button><button onClick={() => go('MSG')}>MSG{me.unread ? ` ${me.unread}` : ''}</button><button onClick={() => { Notification?.requestPermission?.(); go('ALRT') }}>ALRT</button><button title="Full screen" onClick={() => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()}>FULL</button>{me.auth && <button onClick={() => api('/api/logout', {}).then(() => location.reload())}>OUT</button>}</nav></div>
    <div className="desk" style={{ gridTemplateColumns: cols, gridTemplateRows: rows }}>{shown.map((w, i) => <div key={w.id} className="cell" style={n === 3 && i === 0 ? { gridRow: '1 / 3' } : undefined}><Panel w={w} focus={w.id === focus} onFocus={() => setFocus(w.id)} go={t => go(t, w.id)} names={me.functions} live={live} toast={toast} tick={0} step={d => step(w.id, d)} setLink={() => link(w.id)} detach={solo ? undefined : () => detach(w.id)} setParams={p => setWin(w.id, q => ({ ...q, hist: q.hist.map((h, k) => k === q.at ? { ...h, params: p } : h) }))} /></div>)}
      {n > 1 && <div className="split x" style={{ left: `calc(${ws.cx * 100}% - 3px)` }} onPointerDown={dragSplit('cx')} />}{n > 2 && <div className="split y" style={{ top: `calc(${ws.cy * 100}% - 3px)`, left: n === 3 ? `${ws.cx * 100}%` : 0 }} onPointerDown={dragSplit('cy')} />}</div>
    <div className="tape"><span className={conn ? 'up' : 'dn'}>{conn ? '● CONNECTED' : '○ RECONNECTING'}</span>{lq.map((q: any) => <button key={q.id} onClick={() => go(q.id + ' GP')}>{q.id.split(' ')[0]} <b>{fmt(q.px, 'n4')}</b> <span className={q.chg >= 0 ? 'up' : 'dn'}>{q.chg >= 0 ? '+' : ''}{fmt(q.pct, 'pct')}</span> <i className={'st ' + q.prov.status}>{q.prov.status}</i></button>)}<span className="sp" />{([['NY', 'America/New_York'], ['LDN', 'Europe/London'], ['TYO', 'Asia/Tokyo'], ['UTC', 'UTC']] as const).map(([a, z]) => <span key={a}>{a} <b>{clock.toLocaleTimeString('en-GB', { timeZone: z, hour: '2-digit', minute: '2-digit', ...(a === 'UTC' ? { second: '2-digit' } : {}) })}</b></span>)}<span className="dim">{me.user}</span></div>
    <div className="toasts" aria-live="polite">{toasts.map(t => <div key={t.id}><span>{t.t}</span><button aria-label="Dismiss" onClick={() => setToasts(q => q.filter(x => x.id !== t.id))}>×</button></div>)}</div></main>
}
createRoot(document.getElementById('root')!).render(<App />)
