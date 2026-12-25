export type Col = { k: string; t: string; f: string; w: number; tone: boolean; cmd: string }
export type Row = Record<string, any>
export type Series = { name: string; data: any[][]; color: string; line?: boolean }
export type Field = { k: string; label: string; v: any; t: string; opts: (string | number)[]; w: number }
export type Block = { type: string; area: string; title: string; [k: string]: any }
export type Source = { source: string; status: string; asof: string; ingested: string; url: string; note: string; stale: boolean }
export type Doc = { grid: string; blocks: Block[]; sources: Source[]; warnings: string[]; ms?: number; native?: string; iv?: string; refresh?: number; unavailable?: { reason: string; remedy: string; kind: string } }

export class ApiError extends Error { login = false }

export async function api<T = any>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let r: Response
  try {
    r = await fetch(path, body === undefined ? { signal } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError('The terminal server is not answering. Restart it, then press Enter again.')
  }
  const j = await r.json().catch(() => ({ error: `Unexpected reply (${r.status})` }))
  if (!r.ok) { const e = new ApiError(j.error || j.unavailable?.reason || `Error ${r.status}`); e.login = !!j.login; throw e }
  return j
}

export async function exportXlsx(fn: string, sec: string, params: object) {
  const r = await fetch('/api/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fn, sec, params }) })
  if (!r.ok || !r.headers.get('content-type')?.includes('sheet')) throw new ApiError((await r.json().catch(() => ({}))).error || 'Nothing to export on this screen')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await r.blob())
  a.download = r.headers.get('content-disposition')?.match(/"(.+)"/)?.[1] || 'izzat.xlsx'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

const nf = (d: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
const NF = [0, 1, 2, 3, 4, 5, 6].map(nf)
export function fmt(v: any, f: string): string {
  if (v === null || v === undefined || v === '') return ''
  if (typeof v !== 'number') return String(v)
  switch (f) {
    case 'n0': return NF[0].format(v)
    case 'n2': return NF[2].format(v)
    case 'n4': return NF[Math.abs(v) >= 1000 ? 2 : 4].format(v)
    case 'n6': return NF[6].format(v)
    case 'pct': return NF[2].format(v * 100) + '%'
    case 'pct1': return NF[1].format(v * 100) + '%'
    case 'pct4': return NF[4].format(v * 100) + '%'
    case 'y': case 's': return String(v)
    case 'big': { const a = Math.abs(v); for (const [n, s] of [[1e12, 'T'], [1e9, 'B'], [1e6, 'M'], [1e3, 'K']] as const) if (a >= n) return NF[2].format(v / n) + s; return NF[a < 10 ? 2 : 0].format(v) }
  }
  return String(v)
}
