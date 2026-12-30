import { useCallback, useEffect, useState } from 'react'

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Any = any

const KEY = 'ciq-key'
export const getKey = () => sessionStorage.getItem(KEY) ?? ''
export const setKey = (k: string) => sessionStorage.setItem(KEY, k)

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

/** Fetch JSON from the backend and turn failures into readable messages. */
export async function api<T = Any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init
  const headers: Record<string, string> = {}
  if (getKey()) headers['X-API-Key'] = getKey()
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  let r: Response
  try {
    r = await fetch(`/api${path}`, { ...rest, headers, body: json !== undefined ? JSON.stringify(json) : rest.body })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'Cannot reach the server. Check that the API is running, then try again.')
  }
  if (!r.ok) {
    const b = await r.json().catch(() => null)
    const d = b?.detail
    throw new ApiError(r.status, typeof d === 'string' ? d : Array.isArray(d) ? d.map((x: Any) => String(x.msg).replace('Value error, ', '')).join('. ') : `Request failed (${r.status})`)
  }
  return r.json()
}

/** Load data for a page. Stale responses are dropped when the path changes. */
export function useApi<T = Any>(path: string | null) {
  const [s, set] = useState<{ data?: T; error?: ApiError; loading: boolean }>({ loading: true })
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!path) { set({ loading: false }); return }
    const c = new AbortController()
    set((p) => ({ data: p.data, loading: true }))
    api<T>(path, { signal: c.signal }).then((data) => set({ data, loading: false })).catch((e) => { if (e.name !== 'AbortError') set({ error: e, loading: false }) })
    return () => c.abort()
  }, [path, n])
  return { ...s, reload: useCallback(() => setN((x) => x + 1), []) }
}

/** Download a file through fetch so the API key header is sent. */
export async function download(path: string, name: string) {
  const r = await fetch(`/api${path}`, { headers: getKey() ? { 'X-API-Key': getKey() } : {} })
  if (!r.ok) throw new ApiError(r.status, (await r.json().catch(() => null))?.detail ?? 'Download failed')
  const u = URL.createObjectURL(await r.blob())
  const a = Object.assign(document.createElement('a'), { href: u, download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(u), 5000)
}

export const nf = (n: number | null | undefined) => (n == null ? '–' : Math.round(n).toLocaleString('en-IN'))
export const pct = (n: number | null | undefined, d = 1) => (n == null ? '–' : `${(n * 100).toFixed(d)}%`)
export const dur = (h: number | null | undefined) => (h == null ? '–' : h < 48 ? `${h.toFixed(0)} h` : `${(h / 24).toFixed(1)} days`)
export const inr = (n: number | null | undefined) => (n == null ? '–' : `₹${Math.round(n).toLocaleString('en-IN')}`)
export const day = (s?: string | null) => (s ? new Date(s).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '–')
export const dayTime = (s?: string | null) => (s ? new Date(s).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '–')
export const shortDay = (s: string) => new Date(s).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
export const month = (s: string) => new Date(`${s}-01`).toLocaleDateString('en-IN', { month: 'short', year: '2-digit' })
