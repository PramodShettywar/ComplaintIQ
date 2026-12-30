import { ArrowRight, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { Any } from '../api'
import { dur, nf, pct, shortDay, useApi } from '../api'
import { TimeChart } from '../charts'
import { Bars, Card, Empty, ErrorBox, Loading, Page, Period, Select, Stats } from '../ui'

function delta(now: number, prev?: number | null, f: (n: number) => string = nf) {
  if (!prev) return undefined
  const d = (now - prev) / prev
  return `${d >= 0 ? '+' : '−'}${Math.abs(d * 100).toFixed(0)}% vs previous period (${f(prev)})`
}

export function Overview() {
  const [days, setDays] = useState('90')
  const [source, setSource] = useState('ops')
  const go = useNavigate()
  const { data: d, error, reload } = useApi(`/overview?source=${source}${days ? `&days=${days}` : ''}`)
  const k = d?.kpis
  const pick = (key: string) => (v: string) => go(`/complaints?${key}=${encodeURIComponent(v)}${source === 'cfpb_us' ? '&source=cfpb_us' : ''}`)
  return (
    <Page title="Executive overview" sub={source === 'ops' ? 'Synthetic Indian banking complaints' : 'Real US complaints from the public CFPB database. No priority or SLA data exists for these.'}
      actions={<><Select label="Data source" value={source} onChange={setSource} options={[['ops', 'Indian bank (synthetic)'], ['cfpb_us', 'US CFPB (real public)']]} /><Period value={days} onChange={setDays} /></>}>
      {error ? <ErrorBox error={error} retry={reload} /> : !d ? <Loading h={500} /> : d.empty ? <Card><Empty>No complaints in this period.</Empty></Card> : <>
        <Stats items={[
          { label: 'Total complaints', value: nf(k.total), hint: delta(k.total, d.previous?.total) }, { label: 'Pending', value: nf(k.pending), hint: k.overdue != null ? `${nf(k.overdue)} overdue` : undefined },
          { label: 'Resolved', value: nf(k.resolved), hint: pct(k.resolved / k.total) + ' of total' }, { label: 'Critical', value: nf(k.critical), hint: k.critical_pending != null ? `${nf(k.critical_pending)} still pending` : undefined, tone: k.critical_pending ? 'crit' : undefined },
          { label: 'Average resolution time', value: dur(k.avg_resolution_hours), hint: d.previous ? `${dur(d.previous.avg_resolution_hours)} in previous period` : undefined }, { label: 'SLA breach rate', value: pct(k.sla_breach_rate), hint: k.sla_breach_rate != null ? 'Internal targets, resolved cases' : undefined }]} />
        {source === 'ops' && (d.alerts.emerging.length > 0 || d.alerts.reviews_pending > 0) && (
          <Card title="Needs attention">
            <ul className="divide-y divide-line">
              {d.alerts.emerging.map((e: Any) => <li key={e.issue} className="flex flex-wrap items-center gap-2 py-2 first:pt-0"><TrendingUp size={16} className="text-serious" /><span className="font-medium">{e.issue}</span><span className="text-ink2">{e.recent_count} complaints in 28 days, about {Math.round(e.expected_count)} expected</span><Link to="/root-causes" className="ml-auto inline-flex items-center gap-1 text-accent hover:underline">See pattern <ArrowRight size={14} /></Link></li>)}
              {d.alerts.reviews_pending > 0 && <li className="flex items-center py-2 last:pb-0"><span>{nf(d.alerts.reviews_pending)} AI results are waiting for human review</span><Link to="/reviews" className="ml-auto inline-flex items-center gap-1 text-accent hover:underline">Review <ArrowRight size={14} /></Link></li>}
            </ul>
          </Card>)}
        <Card title="Complaint volume by sentiment" note={`Complaints per ${d.volume.interval}. The first and last ${d.volume.interval}s may be partial.`}>
          <TimeChart label="Complaint volume by sentiment" data={d.volume.points} x="date" fmtX={shortDay} height={270} series={[{ key: 'negative', name: 'Negative', color: 'var(--s2)', kind: 'bar', stack: 'a' }, { key: 'neutral', name: 'Neutral', color: 'var(--s1)', kind: 'bar', stack: 'a' }, { key: 'positive', name: 'Positive', color: 'var(--s3)', kind: 'bar', stack: 'a' }]} />
        </Card>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Complaints by category" note="Select a category to open its complaints"><Bars data={d.by_category.map((c: Any) => ({ label: c.category, value: c.count }))} onPick={pick('category')} /></Card>
          <div className="space-y-4">
            <Card title="Most frequent issues"><Bars data={d.top_issues.map((c: Any) => ({ label: c.issue, value: c.count }))} onPick={pick('issue')} /></Card>
            {source === 'ops' && <Card title="Priority"><Bars data={d.by_priority.map((c: Any) => ({ label: c.priority, value: c.count }))} onPick={pick('priority')} /></Card>}
          </div>
        </div>
      </>}
    </Page>
  )
}
