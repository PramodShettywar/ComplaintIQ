import { ChevronLeft, ChevronRight, Repeat, Sparkles, Upload, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import type { Any } from '../api'
import { api, day, dayTime, dur, inr, nf, useApi } from '../api'
import { useMeta } from '../main'
import { Badge, Card, Empty, ErrorBox, Loading, Page, Priority, Rca, Select, Sentiment, Sla, Table } from '../ui'

const KEYS = ['q', 'category', 'issue', 'sentiment', 'urgency', 'priority', 'status', 'source', 'cluster_id', 'sort']

export function Explorer() {
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const get = (k: string) => sp.get(k) ?? ''
  const set = (k: string, v: string) => setSp((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); if (k !== 'page' && k !== 'id') n.delete('page'); if (k === 'category') n.delete('issue'); return n }, { replace: k === 'q' })
  const [q, setQ] = useState(get('q'))
  useEffect(() => { const t = setTimeout(() => { if (q !== get('q')) set('q', q) }, 350); return () => clearTimeout(t) }, [q]) // eslint-disable-line
  const page = Number(get('page') || 1)
  const qs = new URLSearchParams({ page: String(page) })
  KEYS.forEach((k) => get(k) && qs.set(k, get(k)))
  const { data, error, loading, reload } = useApi(`/complaints?${qs}`)
  const cfpb = get('source') === 'cfpb_us'
  const active = KEYS.filter((k) => k !== 'sort' && k !== 'source' && get(k))
  const pages = data ? Math.max(1, Math.ceil(data.total / data.size)) : 1
  return (
    <Page title="Complaint explorer" sub="Search and filter every complaint. Personal data is masked before storage." actions={<><Select label="Data source" value={get('source')} onChange={(v) => setSp(v ? { source: v } : {})} options={[['', 'Indian bank (synthetic)'], ['live', 'Added in this app'], ['cfpb_us', 'US CFPB (real public)']]} /><Uploader onDone={reload} /></>}>
      <Card pad={false}>
        <div className="flex flex-wrap items-center gap-2 px-4 pb-3 pt-1">
          <input className="field min-w-52 flex-1" type="search" placeholder="Search text, complaint ID or customer ID" aria-label="Search complaints" value={q} onChange={(e) => setQ(e.target.value)} />
          {!cfpb && <Select label="Category" all="All categories" value={get('category')} onChange={(v) => set('category', v)} options={meta.categories} />}
          {!cfpb && get('category') && <Select label="Issue" all="All issues" value={get('issue')} onChange={(v) => set('issue', v)} options={meta.issues[get('category')] ?? []} />}
          <Select label="Sentiment" all="Any sentiment" value={get('sentiment')} onChange={(v) => set('sentiment', v)} options={[['negative', 'Negative'], ['neutral', 'Neutral'], ['positive', 'Positive']]} />
          <Select label="Urgency" all="Any urgency" value={get('urgency')} onChange={(v) => set('urgency', v)} options={[['High', 'High urgency'], ['Medium', 'Medium urgency'], ['Low', 'Low urgency']]} />
          {!cfpb && <Select label="Priority" all="Any priority" value={get('priority')} onChange={(v) => set('priority', v)} options={meta.priorities} />}
          {!cfpb && <Select label="Status" all="Any status" value={get('status')} onChange={(v) => set('status', v)} options={['Pending', 'Open', 'In Progress', 'Awaiting Customer', 'Escalated', 'Resolved']} />}
          <Select label="Sort" value={get('sort') || 'newest'} onChange={(v) => set('sort', v)} options={[['newest', 'Newest first'], ['oldest', 'Oldest first'], ['priority', 'Highest priority']]} />
          {active.length > 0 && <button className="btn" onClick={() => { setQ(''); setSp(get('source') ? { source: get('source') } : {}) }}>Clear filters</button>}
        </div>
        {(get('issue') && !get('category') || get('cluster_id')) && <p className="px-4 pb-2 text-[13px] text-ink2">Showing {get('issue') ? `issue: ${get('issue')}` : `pattern ${get('cluster_id')}`}</p>}
        {error ? <div className="p-4"><ErrorBox error={error} retry={reload} /></div> : !data ? <Loading h={400} /> : data.items.length === 0 ? <Empty>No complaints match these filters. Clear a filter or change the search.</Empty> : (
          <div className={loading ? 'opacity-60' : ''}>
            <Table label="Complaints" head={['Complaint', 'Issue', 'Received', 'Sentiment', 'Urgency', 'Priority', 'Status', 'SLA']}>
              {data.items.map((c: Any) => (
                <tr key={c.id} className="cursor-pointer hover:bg-sunken" onClick={() => set('id', c.id)}>
                  <td className="td max-w-md"><button className="font-medium text-accent hover:underline" onClick={(e) => { e.stopPropagation(); set('id', c.id) }}>{c.id}</button>{c.is_repeat && <span className="ml-2 inline-flex align-middle"><Badge tone="warn" icon={<Repeat size={12} />}>Repeat</Badge></span>}<p className="line-clamp-2 text-ink2">{c.text}</p></td>
                  <td className="td min-w-44"><p>{c.issue}</p><p className="text-ink3">{c.category}</p></td>
                  <td className="td whitespace-nowrap">{day(c.submitted_at)}</td><td className="td"><Sentiment v={c.sentiment} /></td><td className="td">{c.urgency}</td><td className="td"><Priority v={c.priority} /></td><td className="td whitespace-nowrap">{c.status}</td><td className="td"><Sla v={c.sla_state} /></td>
                </tr>))}
            </Table>
            <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-2.5 text-[13px] text-ink2">
              <span>{nf(data.total)} complaints</span>
              <span className="flex items-center gap-2">Page {nf(page)} of {nf(pages)}<button className="btn !h-8 !px-2" aria-label="Previous page" disabled={page <= 1} onClick={() => set('page', String(page - 1))}><ChevronLeft size={16} /></button><button className="btn !h-8 !px-2" aria-label="Next page" disabled={page >= pages} onClick={() => set('page', String(page + 1))}><ChevronRight size={16} /></button></span>
            </div>
          </div>)}
      </Card>
      {get('id') && <Detail id={get('id')} onClose={() => set('id', '')} onChange={reload} open={(id) => set('id', id)} />}
    </Page>
  )
}

function Uploader({ onDone }: { onDone: () => void }) {
  const ref = useRef<HTMLInputElement>(null)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  async function send(f?: File) {
    if (!f) return
    setBusy(true)
    const b = new FormData()
    b.append('file', f)
    try { const r = await api('/complaints/ingest', { method: 'POST', body: b }); setMsg(`${r.inserted} added, ${r.rejected_invalid + r.rejected_duplicate_id} rejected, ${r.queued_for_review} sent for review`); onDone() } catch (e) { setMsg((e as Error).message) }
    setBusy(false)
    if (ref.current) ref.current.value = ''
  }
  return <><input ref={ref} type="file" accept=".csv" hidden aria-label="CSV file" onChange={(e) => send(e.target.files?.[0])} /><button className="btn" disabled={busy} title="The CSV needs complaint_text and submitted_at columns" onClick={() => ref.current?.click()}><Upload size={15} />{busy ? 'Uploading…' : 'Upload CSV'}</button>{msg && <span role="status" className="text-[13px] text-ink2">{msg}</span>}</>
}

function Detail({ id, onClose, onChange, open }: { id: string; onClose: () => void; onChange: () => void; open: (id: string) => void }) {
  const { data: c, error, reload } = useApi(`/complaints/${encodeURIComponent(id)}`)
  const go = useNavigate()
  const ref = useRef<HTMLDivElement>(null)
  const [st, setSt] = useState('')
  const [why, setWhy] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { const prev = document.activeElement as HTMLElement | null; ref.current?.focus(); const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose(); addEventListener('keydown', k); return () => { removeEventListener('keydown', k); prev?.focus?.() } }, []) // eslint-disable-line
  async function save() {
    setErr('')
    try { await api(`/complaints/${id}/status`, { method: 'PATCH', json: { status: st, reason: why } }); setSt(''); setWhy(''); reload(); onChange() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40" onClick={onClose}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={`Complaint ${id}`} className="h-full w-full max-w-xl overflow-y-auto bg-surface p-5 outline-none" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-semibold">{id}</h2><button className="rounded p-1 hover:bg-sunken" aria-label="Close" onClick={onClose}><X size={18} /></button></div>
        {error ? <ErrorBox error={error} retry={reload} /> : !c ? <Loading h={300} /> : <div className="space-y-5">
          <div className="flex flex-wrap gap-1.5"><Priority v={c.priority} /><Sentiment v={c.sentiment} /><Badge>{c.urgency} urgency</Badge><Sla v={c.sla_state} />{c.escalated && <Badge tone="serious">Escalated</Badge>}{c.is_repeat && <Badge tone="warn">Repeat complaint</Badge>}</div>
          <blockquote className="whitespace-pre-wrap rounded-md bg-sunken p-3 leading-relaxed">{c.text}</blockquote>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-[13px]">
            {([['Category', c.category], ['Issue', c.issue], ['Received', dayTime(c.submitted_at)], ['Channel', c.channel], ['Status', c.status], ['Internal due date', c.due_at ? dayTime(c.due_at) : null], ['Resolution time', c.resolution_hours ? dur(c.resolution_hours) : null], ['Amount', c.amount ? inr(c.amount) : null], ['Customer', c.customer_id],
              ['Label set by', { dataset: 'Dataset', model: `AI model (${Math.round((c.category_confidence ?? 0) * 100)}% confidence)`, human: 'Human reviewer' }[c.label_source as string]], ['Pattern', c.cluster?.label], ['Source', { synthetic_in: 'Synthetic', live: 'Added in app', cfpb_us: 'CFPB (real, public)' }[c.source as string]]] as [string, string | null][]).filter(([, v]) => v).map(([l, v]) => <div key={l}><dt className="text-ink3">{l}</dt><dd>{v}</dd></div>)}
          </dl>
          {c.cluster && <Rca v={c.cluster.rca_status} />}
          {c.duplicate_of && <p>Looks like a repeat of <button className="text-accent hover:underline" onClick={() => open(c.duplicate_of)}>{c.duplicate_of}</button>.</p>}
          {c.repeated_by?.length > 0 && <p>Raised again as {c.repeated_by.map((r: string) => <button key={r} className="mr-1 text-accent hover:underline" onClick={() => open(r)}>{r}</button>)}</p>}
          {c.priority_factors && <div><h3 className="mb-1.5 font-semibold">Why this priority</h3><Factors items={c.priority_factors} total={c.priority_score} /></div>}
          {c.source !== 'cfpb_us' && <>
            <button className="btn btn-primary" onClick={() => go(`/analyse?id=${c.id}`)}><Sparkles size={15} />Run AI analysis</button>
            <div className="border-t border-line pt-4"><h3 className="mb-2 font-semibold">Change status</h3>
              <div className="flex flex-wrap gap-2"><Select label="New status" all="Choose status" value={st} onChange={setSt} options={['Open', 'In Progress', 'Awaiting Customer', 'Escalated', 'Resolved'].filter((x) => x !== c.status)} /><input className="field min-w-40 flex-1" aria-label="Reason" placeholder="Reason (required, at least 5 characters)" value={why} onChange={(e) => setWhy(e.target.value)} /><button className="btn" disabled={!st || why.trim().length < 5} onClick={save}>Save status</button></div>
              {err && <p role="alert" className="mt-2 text-crit">{err}</p>}</div></>}
          {c.history.length > 0 && <div><h3 className="mb-1.5 font-semibold">History</h3><ul className="space-y-1 text-[13px] text-ink2">{c.history.map((h: Any, i: number) => <li key={i}>{dayTime(h.at)}: {h.action.replace('.', ' ')} by {h.actor}{h.detail?.new && `, ${h.detail.old} to ${h.detail.new}. ${h.detail.reason}`}</li>)}</ul></div>}
        </div>}
      </div>
    </div>
  )
}

export function Factors({ items, total }: { items: Any[]; total: number }) {
  return <table className="w-full text-[13px]"><tbody>{items.map((f) => <tr key={f.factor} className="border-b border-line"><td className="py-1.5 pr-3 font-medium">{f.factor}</td><td className="py-1.5 pr-3 text-ink2">{f.reason}</td><td className="num py-1.5 text-right">+{f.points}</td></tr>)}<tr><td className="py-1.5 font-semibold" colSpan={2}>Total score</td><td className="num py-1.5 text-right font-semibold">{total}</td></tr></tbody></table>
}
