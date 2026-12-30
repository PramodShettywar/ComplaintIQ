import { AlertCircle, AlertOctagon, AlertTriangle, CheckCircle2, ChevronsUp, Clock, Frown, Meh, Minus, Smile } from 'lucide-react'
import type { ReactNode } from 'react'
import type { ApiError } from './api'

export function Page({ title, sub, actions, children }: { title: string; sub?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-[1400px] px-4 py-5 lg:px-7">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {sub && <p className="mt-0.5 text-ink2">{sub}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      <div className="space-y-4">{children}</div>
    </div>
  )
}

export function Card({ title, note, right, children, className = '', pad = true }: { title?: ReactNode; note?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`min-w-0 rounded-lg border border-line bg-surface ${className}`}>
      {title && (
        <div className="flex flex-wrap items-start justify-between gap-2 px-4 pt-3.5">
          <div className="min-w-0"><h2 className="font-semibold">{title}</h2>{note && <p className="text-[13px] text-ink2">{note}</p>}</div>
          {right}
        </div>
      )}
      <div className={pad ? 'p-4' : 'pt-3'}>{children}</div>
    </section>
  )
}

export function Stats({ items }: { items: { label: string; value: ReactNode; hint?: ReactNode; tone?: 'crit' | 'warn' }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
      {items.map((i) => (
        <div key={i.label} className="bg-surface px-4 py-3">
          <dt className="text-[13px] text-ink2">{i.label}</dt>
          <dd className={`mt-0.5 text-2xl font-semibold tracking-tight ${i.tone === 'crit' ? 'text-crit' : i.tone === 'warn' ? 'text-warn' : ''}`}>{i.value}</dd>
          {i.hint && <dd className="mt-0.5 text-xs text-ink3">{i.hint}</dd>}
        </div>
      ))}
    </dl>
  )
}

const TONE: Record<string, string> = { good: 'bg-good-soft text-good', warn: 'bg-warn-soft text-warn', serious: 'bg-serious-soft text-serious', crit: 'bg-crit-soft text-crit', info: 'bg-accent-soft text-accent', mute: 'bg-sunken text-ink2' }
export function Badge({ tone = 'mute', icon, children }: { tone?: keyof typeof TONE | string; icon?: ReactNode; children: ReactNode }) {
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium ${TONE[tone]}`}>{icon}{children}</span>
}
const I = 12
export function Priority({ v }: { v?: string | null }) {
  if (!v) return <span className="text-ink3">–</span>
  const m = { Critical: ['crit', <AlertOctagon size={I} key="i" />], High: ['serious', <ChevronsUp size={I} key="i" />], Medium: ['warn', <AlertTriangle size={I} key="i" />], Low: ['mute', <Minus size={I} key="i" />] }[v] as [string, ReactNode]
  return <Badge tone={m[0]} icon={m[1]}>{v}</Badge>
}
export function Sentiment({ v }: { v: string }) {
  const m = { negative: ['crit', <Frown size={I} key="i" />], neutral: ['mute', <Meh size={I} key="i" />], positive: ['good', <Smile size={I} key="i" />] }[v] as [string, ReactNode]
  return <Badge tone={m[0]} icon={m[1]}>{v[0].toUpperCase() + v.slice(1)}</Badge>
}
export function Sla({ v }: { v: string }) {
  const m = ({ overdue: ['crit', 'Overdue', <AlertCircle size={I} key="i" />], breached: ['serious', 'Met late', <AlertCircle size={I} key="i" />], at_risk: ['warn', 'At risk', <Clock size={I} key="i" />], on_track: ['good', 'On track', <CheckCircle2 size={I} key="i" />], met: ['good', 'Met', <CheckCircle2 size={I} key="i" />] } as Record<string, [string, string, ReactNode]>)[v]
  return m ? <Badge tone={m[0]} icon={m[2]}>{m[1]}</Badge> : <span className="text-ink3">–</span>
}
export const Rca = ({ v }: { v: string }) => (v === 'confirmed' ? <Badge tone="good" icon={<CheckCircle2 size={I} />}>Confirmed cause</Badge> : v === 'rejected' ? <Badge>Rejected</Badge> : <Badge tone="info">Detected pattern</Badge>)

export function Loading({ h = 160 }: { h?: number }) {
  return <div role="status" aria-label="Loading" className="animate-pulse rounded-lg border border-line bg-surface p-4" style={{ height: h }}><div className="mb-3 h-3 w-1/4 rounded bg-sunken" /><div className="h-3 w-2/3 rounded bg-sunken" /></div>
}
export function ErrorBox({ error, retry }: { error: ApiError | Error; retry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-line bg-crit-soft px-4 py-3 text-crit">
      <AlertCircle size={16} /><span className="flex-1">{error.message}</span>{retry && <button className="btn" onClick={retry}>Try again</button>}
    </div>
  )
}
export const Empty = ({ children }: { children: ReactNode }) => <p className="px-4 py-8 text-center text-ink2">{children}</p>

export function Select({ label, value, onChange, options, all }: { label: string; value: string; onChange: (v: string) => void; options: (string | [string, string])[]; all?: string }) {
  return (
    <select aria-label={label} className="field max-w-56" value={value} onChange={(e) => onChange(e.target.value)}>
      {all !== undefined && <option value="">{all}</option>}
      {options.map((o) => { const [v, l] = Array.isArray(o) ? o : [o, o]; return <option key={v} value={v}>{l}</option> })}
    </select>
  )
}
export const PERIODS: [string, string][] = [['30', 'Last 30 days'], ['90', 'Last 90 days'], ['365', 'Last 12 months'], ['', 'All data']]
export const Period = ({ value, onChange }: { value: string; onChange: (v: string) => void }) => <Select label="Period" value={value} onChange={onChange} options={PERIODS} />

export function Table({ head, children, label }: { head: (string | [string, 'r'])[]; children: ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[13px]" aria-label={label}>
        <thead className="border-b border-line"><tr>{head.map((h, i) => <th key={i} scope="col" className={`th ${Array.isArray(h) ? '!text-right' : ''}`}>{Array.isArray(h) ? h[0] : h}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  )
}

/** Horizontal bars as plain HTML: readable labels, values at the tip, no legend needed. */
export function Bars({ data, onPick, fmt = (n) => n.toLocaleString('en-IN'), color = 'var(--s1)' }: { data: { label: string; value: number; hint?: string }[]; onPick?: (l: string) => void; fmt?: (n: number) => string; color?: string }) {
  const max = Math.max(...data.map((d) => d.value), 1e-9)
  return (
    <ul className="space-y-1.5">
      {data.map((d) => {
        const body = (
          <>
            <span className="truncate text-left" title={d.label}>{d.label}</span>
            <span className="flex min-w-0 items-center gap-2"><span className="h-3.5 rounded-r" style={{ width: `calc(${(d.value / max) * 100}% - 64px * ${d.value / max})`, minWidth: 2, background: color }} /><span className="num whitespace-nowrap text-ink2">{fmt(d.value)}</span></span>
          </>
        )
        const cls = 'grid w-full grid-cols-[minmax(110px,42%)_1fr] items-center gap-3 text-[13px]'
        return <li key={d.label} title={d.hint ?? `${d.label}: ${fmt(d.value)}`}>{onPick ? <button className={`${cls} rounded hover:bg-sunken`} onClick={() => onPick(d.label)}>{body}</button> : <div className={cls}>{body}</div>}</li>
      })}
    </ul>
  )
}
