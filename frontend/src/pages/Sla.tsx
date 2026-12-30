import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { Any } from '../api'
import { dayTime, dur, month, nf, pct, useApi } from '../api'
import { TimeChart } from '../charts'
import { Bars, Card, Empty, ErrorBox, Loading, Page, Period, Priority, Sla, Stats, Table } from '../ui'

export function SlaPage() {
  const [days, setDays] = useState('365')
  const { data: d, error, reload } = useApi(`/sla${days ? `?days=${days}` : ''}`)
  const [only, setOnly] = useState('')
  const q = d?.queue?.filter((x: Any) => !only || x.sla_state === only) ?? []
  return (
    <Page title="SLA monitoring" sub="Deadlines here are configurable internal targets, not regulatory deadlines." actions={<Period value={days} onChange={setDays} />}>
      {error ? <ErrorBox error={error} retry={reload} /> : !d ? <Loading h={500} /> : d.empty ? <Card><Empty>No complaints in this period.</Empty></Card> : <>
        <Stats items={[{ label: 'Pending', value: nf(d.kpis.pending) }, { label: 'Overdue', value: nf(d.kpis.overdue), tone: d.kpis.overdue ? 'crit' : undefined, hint: pct(d.kpis.overdue / Math.max(d.kpis.pending, 1), 0) + ' of pending' }, { label: 'At risk', value: nf(d.kpis.at_risk), hint: 'Over 75% of target used' },
          { label: 'Likely to breach', value: nf(d.kpis.high_breach_risk), hint: 'Predicted, not yet overdue' }, { label: 'Average resolution time', value: dur(d.kpis.avg_resolution_hours) }, { label: 'Escalation rate', value: pct(d.kpis.escalation_rate) }]} />
        <Card title="Work queue" note="Longest overdue first, then highest predicted breach risk" pad={false} right={<div className="flex gap-1" role="group" aria-label="Filter queue">{[['', 'All'], ['overdue', 'Overdue'], ['at_risk', 'At risk'], ['on_track', 'On track']].map(([v, l]) => <button key={v} aria-pressed={only === v} className={`rounded px-2.5 py-1 text-[13px] ${only === v ? 'bg-accent-soft font-medium text-accent' : 'text-ink2 hover:bg-sunken'}`} onClick={() => setOnly(v)}>{l}</button>)}</div>}>
          {q.length === 0 ? <Empty>No cases here.</Empty> : <div className="max-h-[420px] overflow-y-auto"><Table label="SLA work queue" head={['Complaint', 'Issue', 'Priority', 'Due', 'State', ['Breach risk', 'r']]}>{q.map((c: Any) => <tr key={c.id}><td className="td"><Link className="font-medium text-accent hover:underline" to={`/complaints?id=${c.id}`}>{c.id}</Link><p className="text-ink3">{c.status}</p></td><td className="td">{c.issue}<p className="text-ink3">{c.category}</p></td><td className="td"><Priority v={c.priority} /></td><td className="td whitespace-nowrap">{dayTime(c.due_at)}</td><td className="td"><Sla v={c.sla_state} /></td><td className="td num text-right">{c.sla_state === 'overdue' ? 'Breached' : pct(c.risk, 0)}</td></tr>)}</Table></div>}
          {d.kpis.pending > 60 && <p className="border-t border-line px-4 py-2 text-[13px] text-ink2">Showing the 60 most urgent of {nf(d.kpis.pending)} pending cases.</p>}
        </Card>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Average resolution time" note="Hours, by month received. Recent months look faster because slow cases are still open."><TimeChart label="Average resolution time by month" data={d.trend} x="month" fmtX={month} fmtY={(n) => `${Math.round(n)}`} series={[{ key: 'avg_hours', name: 'Average hours', color: 'var(--s1)' }]} height={220} /></Card>
          <Card title="Breach and escalation rate" note="Share of complaints, by month received"><TimeChart label="Breach and escalation rate by month" data={d.trend} x="month" fmtX={month} fmtY={(n) => `${Math.round(n * 100)}%`} series={[{ key: 'breach_rate', name: 'SLA breach rate', color: 'var(--s1)' }, { key: 'escalation_rate', name: 'Escalation rate', color: 'var(--s2)' }]} height={220} /></Card>
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Priority distribution" pad={false}><Table label="Priority distribution" head={['Priority', ['Total', 'r'], ['Pending', 'r'], ['Overdue', 'r'], ['Breach rate', 'r'], ['Target', 'r']]}>{d.by_priority.map((p: Any) => <tr key={p.priority}><td className="td"><Priority v={p.priority} /></td><td className="td num text-right">{nf(p.total)}</td><td className="td num text-right">{nf(p.pending)}</td><td className="td num text-right">{nf(p.overdue)}</td><td className="td num text-right">{pct(p.breach_rate)}</td><td className="td num text-right">{dur(d.policy.targets_hours[p.priority])}</td></tr>)}</Table><p className="border-t border-line px-4 py-2 text-[13px] text-ink2">Policy: {d.policy.source}</p></Card>
          <Card title="Escalation rate by category"><Bars data={[...d.by_category].sort((a: Any, b: Any) => b.escalation_rate - a.escalation_rate).map((c: Any) => ({ label: c.category, value: c.escalation_rate, hint: `${c.escalated} escalated, average ${dur(c.avg_hours)}` }))} fmt={(n) => pct(n)} /></Card>
        </div>
      </>}
    </Page>
  )
}
