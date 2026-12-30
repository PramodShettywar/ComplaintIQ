import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { Any } from '../api'
import { api, dayTime, nf, pct, useApi } from '../api'
import { useMeta } from '../main'
import { Card, Empty, ErrorBox, Loading, Page, Priority, Select } from '../ui'

export function Reviews() {
  const [status, setStatus] = useState('pending')
  const { data: d, error, reload } = useApi(`/reviews?status=${status}`)
  return (
    <Page title="Human review" sub="Uncertain and critical AI results wait here until a person decides." actions={<Select label="Review status" value={status} onChange={setStatus} options={[['pending', 'Waiting'], ['approved', 'Approved'], ['corrected', 'Corrected']]} />}>
      {error ? <ErrorBox error={error} retry={reload} /> : !d ? <Loading h={300} /> : d.items.length === 0 ? <Card><Empty>{status === 'pending' ? <>Nothing is waiting for review. New complaints from <Link className="text-accent hover:underline" to="/analyse">AI complaint analysis</Link> appear here when the AI is unsure or the case is critical.</> : 'No items yet.'}</Empty></Card> : <><p className="text-ink2">{nf(d.total)} item{d.total === 1 ? '' : 's'}</p>{d.items.map((r: Any) => <Item key={r.id} r={r} done={reload} />)}</>}
    </Page>
  )
}

function Item({ r, done }: { r: Any; done: () => void }) {
  const meta = useMeta()
  const [issue, setIssue] = useState('')
  const [pr, setPr] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  async function send(decision: string) {
    setBusy(true); setErr('')
    try { await api(`/reviews/${r.id}`, { method: 'POST', json: { decision, note, ...(decision === 'correct' ? { issue: issue || null, priority: pr || null } : {}) } }); done() } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  return (
    <Card title={<Link className="text-accent hover:underline" to={`/complaints?id=${r.complaint_id}`}>{r.complaint_id}</Link>} note={r.reasons.join('. ')} right={<Priority v={r.suggestion.priority} />}>
      <p className="mb-3 rounded-md bg-sunken p-3">{r.text}</p>
      <p className="mb-3">AI suggestion: <strong>{r.suggestion.issue}</strong> ({r.suggestion.category}, {pct(r.suggestion.confidence, 0)} confidence)</p>
      {r.status === 'pending' ? <div className="flex flex-wrap items-center gap-2">
        <button className="btn btn-primary" disabled={busy || !!issue || !!pr} onClick={() => send('approve')}>Approve suggestion</button><span className="text-ink3">or correct it:</span>
        <select aria-label="Correct issue" className="field max-w-64" value={issue} onChange={(e) => setIssue(e.target.value)}><option value="">Same issue</option>{meta.categories.map((c: string) => <optgroup key={c} label={c}>{meta.issues[c].map((i: string) => <option key={i}>{i}</option>)}</optgroup>)}</select>
        <Select label="Correct priority" all="Same priority" value={pr} onChange={setPr} options={meta.priorities} /><input className="field min-w-40 flex-1" aria-label="Note" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} /><button className="btn" disabled={busy || !(issue || pr)} onClick={() => send('correct')}>Save correction</button>
      </div> : <p className="text-ink2">Final: {r.decision.issue}, {r.decision.priority} priority. {r.decision.note} Decided by {r.reviewer}, received {dayTime(r.created_at)}.</p>}
      {err && <p role="alert" className="mt-2 text-crit">{err}</p>}
    </Card>
  )
}
