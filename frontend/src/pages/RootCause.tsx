import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { Any } from '../api'
import { api, month, nf, pct, shortDay, useApi } from '../api'
import { TimeChart } from '../charts'
import { useMeta } from '../main'
import { Badge, Bars, Card, Empty, ErrorBox, Loading, Page, Rca, Select, Table } from '../ui'

export function RootCause() {
  const meta = useMeta()
  const [cat, setCat] = useState('')
  const { data: d, error, reload } = useApi(`/root-causes${cat ? `?category=${encodeURIComponent(cat)}` : ''}`)
  const an = useApi('/analytics/anomalies'), tp = useApi('/analytics/topics'), fc = useApi('/analytics/forecast')
  const [all, setAll] = useState(false)
  const f = fc.data && [...fc.data.history.slice(-60).map((h: Any) => ({ date: h.date, actual: h.actual })), ...fc.data.forecast]
  const spikes = an.data?.items.filter((a: Any) => !cat || a.category === cat) ?? []
  const b = d?.breakdown.find((x: Any) => x.category === cat)
  return (
    <Page title="Root cause analytics" sub="Groups of similar complaints, rising issues and unusual spikes. A cause counts as confirmed only when an analyst records it." actions={<Select label="Category" all="All categories" value={cat} onChange={(v) => { setCat(v); setAll(false) }} options={meta.categories} />}>
      {error ? <ErrorBox error={error} retry={reload} /> : !d ? <Loading h={500} /> : <>
        <Card title="Emerging issues" note="Issues well above their usual share of complaints in the last 28 days" pad={false}>
          {d.emerging.length === 0 ? <Empty>No issue is significantly above its usual level{cat && ' in this category'}.</Empty> : <Table label="Emerging issues" head={['Issue', ['Last 28 days', 'r'], ['Expected', 'r'], ['Growth', 'r'], 'Hypotheses to check']}>
            {d.emerging.map((e: Any) => <tr key={e.issue}><td className="td font-medium"><Link className="text-accent hover:underline" to={`/complaints?issue=${encodeURIComponent(e.issue)}`}>{e.issue}</Link><p className="font-normal text-ink3">{e.category}</p></td><td className="td num text-right">{e.recent_count}</td><td className="td num text-right">{Math.round(e.expected_count)}</td><td className="td num text-right font-medium text-serious">+{pct(e.growth, 0)}</td><td className="td text-ink2">{e.hypotheses.join('; ')}</td></tr>)}</Table>}
        </Card>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title={cat ? `Monthly complaints: ${cat}` : 'Monthly complaints'} note="The latest month may be partial"><TimeChart label="Monthly complaints" x="month" fmtX={month} data={d.monthly.map((m: Any) => ({ month: m.month, n: cat ? m[cat] : Object.entries(m).reduce((s, [k, v]) => (k === 'month' ? s : s + Number(v)), 0) }))} series={[{ key: 'n', name: 'Complaints', color: 'var(--s1)', kind: 'bar' }]} /></Card>
          <Card title={cat ? 'Issues in this category' : 'Category breakdown'}><Bars data={b ? b.issues.map((i: Any) => ({ label: i.issue, value: i.count })) : d.breakdown.map((x: Any) => ({ label: x.category, value: x.count }))} onPick={b ? undefined : setCat} /></Card>
        </div>
        <Card title="Complaint patterns" note="Found by grouping complaints with similar meaning. Labels come from the most common issue in each group." pad={false}>
          <div className="divide-y divide-line border-t border-line">{(all ? d.clusters : d.clusters.slice(0, 8)).map((c: Any) => <Pattern key={c.id} c={c} onChange={reload} canEdit={['supervisor', 'admin'].includes(meta.role)} />)}</div>
          {d.clusters.length > 8 && <div className="border-t border-line p-3 text-center"><button className="btn" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${d.clusters.length} patterns`}</button></div>}
        </Card>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Unusual spikes" note="Days when one issue was far above its trailing 28-day level" pad={false}>
            {an.error ? <div className="p-4"><ErrorBox error={an.error} /></div> : !an.data ? <Loading /> : spikes.length === 0 ? <Empty>No unusual spikes.</Empty> : <div className="max-h-80 overflow-y-auto"><Table label="Unusual spikes" head={['Date', 'Issue', ['Complaints', 'r'], ['Expected', 'r']]}>{spikes.slice(0, 40).map((a: Any) => <tr key={a.date + a.issue}><td className="td whitespace-nowrap">{shortDay(a.date)} {a.date.slice(0, 4)}</td><td className="td">{a.issue}</td><td className="td num text-right font-medium">{a.count}</td><td className="td num text-right">{Math.round(a.expected)}</td></tr>)}</Table></div>}
          </Card>
          <Card title="Topics" note={tp.data && `Found without labels in ${nf(tp.data.documents)} complaints (coherence ${tp.data.coherence_npmi.toFixed(2)})`} pad={false}>
            {tp.error ? <div className="p-4"><ErrorBox error={tp.error} /></div> : !tp.data ? <Loading /> : <div className="max-h-80 overflow-y-auto"><Table label="Topics" head={['Typical words', 'Mostly in', ['Share', 'r']]}>{tp.data.topics.filter((t: Any) => !cat || t.top_category === cat).map((t: Any) => <tr key={t.topic}><td className="td">{t.words.slice(0, 5).join(', ')}</td><td className="td text-ink2">{t.top_category}</td><td className="td num text-right">{pct(t.share)}</td></tr>)}</Table></div>}
          </Card>
        </div>
        <Card title="Volume forecast, all categories" note={fc.data && `Next 30 days. In backtests the daily error averaged ${pct(fc.data.backtest.scores[fc.data.model].wape)} of volume.`}>
          {fc.error ? <ErrorBox error={fc.error} /> : !f ? <Loading h={250} /> : <TimeChart label="Daily complaint volume and forecast" data={f} x="date" fmtX={shortDay} band={{ low: 'low', high: 'high', name: '80% range' }} series={[{ key: 'actual', name: 'Actual', color: 'var(--s1)' }, { key: 'forecast', name: 'Forecast', color: 'var(--s2)', dash: true }]} />}
        </Card>
      </>}
    </Page>
  )
}

function Pattern({ c, onChange, canEdit }: { c: Any; onChange: () => void; canEdit: boolean }) {
  const [open, setOpen] = useState(false)
  const [cause, setCause] = useState('')
  const [err, setErr] = useState('')
  const up = c.last_28_days > 1.4 * c.previous_84_days_per_28 && c.last_28_days > 15
  async function save(rca_status: string) {
    setErr('')
    try { await api(`/clusters/${c.id}`, { method: 'PATCH', json: { rca_status, cause: cause || null } }); setCause(''); onChange() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div>
      <button className="grid w-full grid-cols-[1fr_auto] items-center gap-3 px-4 py-2.5 text-left hover:bg-sunken" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="min-w-0"><span className="font-medium">{c.label}</span><span className="block truncate text-[13px] text-ink2">{c.category}. Words: {c.top_terms.slice(0, 5).join(', ')}</span></span>
        <span className="flex flex-wrap items-center justify-end gap-2">{up && <Badge tone="serious">Rising</Badge>}<Rca v={c.rca_status} /><span className="num w-16 text-right">{nf(c.size)}</span></span>
      </button>
      {open && <div className="space-y-3 bg-sunken px-4 py-3 text-[13px]">
        <p>{c.last_28_days} in the last 28 days against {c.previous_84_days_per_28} usually. {pct(c.dominant_issue_share, 0)} of this group is labelled "{c.dominant_issue}".</p>
        {c.confirmed_cause ? <p><strong>Confirmed cause:</strong> {c.confirmed_cause} (recorded by {c.confirmed_by})</p> : <div><p className="font-medium">Hypotheses to check (unconfirmed)</p><ul className="list-disc pl-5">{c.hypotheses.map((h: string) => <li key={h}>{h}</li>)}</ul></div>}
        <div><p className="font-medium">Typical complaints</p><ul className="space-y-1">{c.representatives.map((r: Any) => <li key={r.id}><Link className="text-accent hover:underline" to={`/complaints?id=${r.id}`}>{r.id}</Link> <span className="text-ink2">{r.text}</span></li>)}</ul></div>
        <div className="flex flex-wrap items-center gap-2"><Link className="btn" to={`/complaints?cluster_id=${c.id}`}>View complaints</Link>
          {canEdit && c.rca_status === 'detected_pattern' && <><input className="field min-w-56 flex-1" aria-label="Confirmed cause" placeholder="Cause found by your investigation" value={cause} onChange={(e) => setCause(e.target.value)} /><button className="btn" disabled={cause.trim().length < 5} onClick={() => save('confirmed')}>Confirm cause</button><button className="btn" onClick={() => save('rejected')}>Reject pattern</button></>}
          {canEdit && c.rca_status !== 'detected_pattern' && <button className="btn" onClick={() => save('detected_pattern')}>Reopen</button>}</div>
        {err && <p role="alert" className="text-crit">{err}</p>}
      </div>}
    </div>
  )
}
