import { FileSpreadsheet, FileText, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { download } from '../api'
import { Card, ErrorBox, Page, Period } from '../ui'

const R = [['complaints', 'Complaint analytics', 'Volumes, categories, top issues, sentiment and resolution time.'], ['root-cause', 'Root cause', 'Complaint patterns, rising issues, and causes with their confirmation status. Always covers all data.'], ['escalations', 'Escalations', 'Escalated, overdue and at-risk cases, longest overdue first.']]

export function Reports() {
  const [days, setDays] = useState('90')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<Error | null>(null)
  async function get(kind: string, fmt: string) {
    setBusy(kind + fmt); setErr(null)
    try { await download(`/reports/${kind}.${fmt}${days ? `?days=${days}` : ''}`, `complaintiq-${kind}.${fmt}`) } catch (e) { setErr(e as Error) }
    setBusy('')
  }
  return (
    <Page title="Reports" sub="Files leave out customer IDs and complaint text." actions={<Period value={days} onChange={setDays} />}>
      {err && <ErrorBox error={err} />}
      <Card pad={false}><ul className="divide-y divide-line">{R.map(([k, t, s]) => <li key={k} className="flex flex-wrap items-center gap-3 px-4 py-4 first:pt-1"><div className="min-w-60 flex-1"><h2 className="font-semibold">{t}</h2><p className="text-ink2">{s}</p></div>
        {[['pdf', 'PDF', FileText], ['csv', 'CSV', FileSpreadsheet]].map(([f, l, Icon]: any) => <button key={f} className="btn" aria-label={`Download ${t} as ${l}`} disabled={!!busy} onClick={() => get(k, f)}>{busy === k + f ? <Loader2 size={15} className="animate-spin" /> : <Icon size={15} />}{l}</button>)}</li>)}</ul></Card>
      <p className="text-ink2">To get a report on one complaint, run it through AI complaint analysis and download the investigation report.</p>
    </Page>
  )
}
