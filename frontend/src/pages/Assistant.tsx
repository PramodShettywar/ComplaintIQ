import { Loader2, SendHorizontal } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Any } from '../api'
import { api, day } from '../api'
import { Badge, Card, Page, Table } from '../ui'

const START = ['Which issues are rising right now?', 'How many complaints are overdue?', 'Summarise UPI complaints in the last 30 days', 'What are the top issues in loans?', 'Were there any unusual spikes?', 'What does the RBI Ombudsman scheme cover?']

export function Assistant() {
  const [log, setLog] = useState<{ q: string; a?: Any; err?: string }[]>([])
  const [q, setQ] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const busy = log.length > 0 && !log[log.length - 1].a && !log[log.length - 1].err
  useEffect(() => { if (log.length) end.current?.scrollIntoView({ block: 'end' }) }, [log])
  async function ask(text: string) {
    if (text.trim().length < 3 || busy) return
    setQ(''); setLog((l) => [...l, { q: text }])
    const done = (x: object) => setLog((l) => l.map((m, i) => (i === l.length - 1 ? { ...m, ...x } : m)))
    try { done({ a: await api('/assistant', { method: 'POST', json: { question: text } }) }) } catch (e) { done({ err: (e as Error).message }) }
  }
  return (
    <Page title="Operations assistant" sub="Ask about complaints, trends or policy. Figures come from the database, and policy answers cite their source.">
      {log.length === 0 && <Card title="Try asking"><div className="flex flex-wrap gap-2">{START.map((s) => <button key={s} className="btn" onClick={() => ask(s)}>{s}</button>)}</div></Card>}
      <div className="space-y-4" aria-live="polite">
        {log.map((m, i) => <div key={i} className="space-y-2">
          <p className="ml-auto w-fit max-w-[80%] rounded-lg bg-accent-soft px-3.5 py-2">{m.q}</p>
          {m.err ? <p role="alert" className="text-crit">{m.err}</p> : !m.a ? <p className="flex items-center gap-2 text-ink2"><Loader2 size={15} className="animate-spin" />Checking the data</p> : (
            <Card className="max-w-3xl">
              <p className="whitespace-pre-line leading-relaxed" data-testid="answer">{m.a.answer}</p>
              {m.a.table?.rows.length > 0 && <div className="mt-3 rounded-md border border-line"><Table label="Supporting data" head={m.a.table.columns.map((c: string, j: number) => (j && typeof m.a.table.rows[0][j] === 'number' ? [c, 'r'] : c))}>{m.a.table.rows.map((r: Any[], k: number) => <tr key={k}>{r.map((v, j) => <td key={j} className={`px-3 py-1.5 ${typeof v === 'number' ? 'num text-right' : ''}`}>{typeof v === 'number' ? v.toLocaleString('en-IN') : v}</td>)}</tr>)}</Table></div>}
              {m.a.sources?.length > 0 && <ol className="mt-3 space-y-1 border-t border-line pt-2 text-[13px]">{m.a.sources.map((s: Any) => <li key={s.n}>[{s.n}] {s.source_url.startsWith('http') ? <a className="text-accent hover:underline" href={s.source_url} target="_blank" rel="noreferrer">{s.title}, {s.section}</a> : `${s.title}, ${s.section}`} {s.verification === 'search_extract' && <Badge tone="warn">Confirm at source</Badge>}</li>)}</ol>}
              {m.a.complaint_id && <Link className="mt-2 inline-block text-accent hover:underline" to={`/complaints?id=${m.a.complaint_id}`}>Open complaint</Link>}
              {m.a.intent === 'unknown' && <div className="mt-3 flex flex-wrap gap-2">{m.a.suggestions.map((s: string) => <button key={s} className="btn" onClick={() => ask(s)}>{s}</button>)}</div>}
              <p className="mt-3 text-xs text-ink3">Data as of {day(m.a.as_of)}</p>
            </Card>)}
        </div>)}
      </div>
      <form className="sticky bottom-0 flex gap-2 bg-bg py-3" onSubmit={(e) => { e.preventDefault(); ask(q) }}><input className="field !h-11 flex-1" aria-label="Your question" maxLength={500} placeholder="Ask about complaints, trends or policy" value={q} onChange={(e) => setQ(e.target.value)} /><button className="btn btn-primary !h-11" disabled={q.trim().length < 3 || busy}><SendHorizontal size={16} />Ask</button></form>
      <div ref={end} />
    </Page>
  )
}
