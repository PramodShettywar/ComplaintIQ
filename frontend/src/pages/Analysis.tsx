import { AlertTriangle, CheckCircle2, ExternalLink, FileDown, Loader2, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Any } from '../api'
import { api, dayTime, download, inr, pct, useApi } from '../api'
import { useMeta } from '../main'
import { Badge, Card, ErrorBox, Page, Priority, Rca, Sentiment } from '../ui'
import { Factors } from './Explorer'

const SAMPLES: [string, string][] = [
  ['Fraud', 'I got a call from someone saying he is from the bank and asked me to share the OTP. Within minutes Rs 48,500 was debited from my account by UPI. Please block my account immediately, this is all my savings.'],
  ['UPI failure', 'Paid Rs 2,499 to a shop using GPay on 21 Dec. Money is deducted but the shopkeeper says he has not received it. UTR 512345678901. This is my second complaint.'],
  ['Loan papers', 'My home loan was fully repaid two months ago but the branch has not returned my property documents. I am tired of visiting them.'],
  ['Too vague', 'very bad service please help'],
]
const AGENTS: Record<string, string> = { understand: 'Complaint understanding', classify: 'Classification', analyse_sentiment: 'Sentiment', find_root_cause: 'Root cause', prioritise: 'Priority', recommend_resolution: 'Resolution', needs_information: 'Information request', write_report: 'Report' }

export function Analysis() {
  const meta = useMeta()
  const [sp, setSp] = useSearchParams()
  const id = sp.get('id')
  const existing = useApi(id ? `/complaints/${encodeURIComponent(id)}` : null)
  const [text, setText] = useState('')
  const [r, setR] = useState<Any>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<Error | null>(null)
  const [saved, setSaved] = useState('')
  useEffect(() => { if (id && existing.data) setText(existing.data.text) }, [id, existing.data])
  useEffect(() => { if (id) run('analyse') }, [id]) // eslint-disable-line
  async function run(mode: 'analyse' | 'register') {
    setBusy(mode); setErr(null); setSaved('')
    try {
      if (mode === 'register') { const x = await api('/complaints', { method: 'POST', json: { text } }); setR(x.analysis); setSaved(x.id) }
      else setR(id ? await api(`/complaints/${id}/analyze`, { method: 'POST' }) : await api('/analyze', { method: 'POST', json: { text } }))
    } catch (e) { setErr(e as Error) }
    setBusy('')
  }
  const reset = (t: string) => { setText(t); setR(null); setSaved(''); setErr(null); if (id) setSp({}) }
  return (
    <Page title="AI complaint analysis" sub="Seven agents read the complaint and suggest what to do. Nothing is sent to the customer.">
      <Card>
        <label htmlFor="ct" className="mb-1.5 block font-medium">Complaint text{id && ` for ${id}`}</label>
        <textarea id="ct" rows={4} maxLength={5000} readOnly={!!id} className="w-full rounded-md border border-line bg-surface p-3 leading-relaxed" placeholder="Paste or type what the customer wrote" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button className="btn btn-primary" disabled={text.trim().length < 5 || !!busy} onClick={() => run('analyse')}>{busy === 'analyse' ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />}Analyse complaint</button>
          {!id && <button className="btn" disabled={text.trim().length < 5 || !!busy || !!saved} onClick={() => run('register')}>{busy === 'register' && <Loader2 size={15} className="animate-spin" />}Analyse and register</button>}
          <span className="ml-auto flex flex-wrap items-center gap-1.5 text-[13px] text-ink2">Examples: {SAMPLES.map(([l, t]) => <button key={l} className="rounded border border-line px-2 py-1 hover:bg-sunken" onClick={() => reset(t)}>{l}</button>)}</span>
        </div>
        {saved && <p role="status" className="mt-3 text-good">Registered as <Link className="font-medium underline" to={`/complaints?id=${saved}`}>{saved}</Link>.</p>}
      </Card>
      {err && <ErrorBox error={err} />}
      {r && <Result r={r} threshold={meta.policy.priority.thresholds} />}
    </Page>
  )
}

function Cite({ n }: { n: number }) { return <a href={`#src-${n}`} className="ml-1 rounded bg-accent-soft px-1 text-xs font-medium text-accent">{n}</a> }

function Result({ r, threshold }: { r: Any; threshold: Record<string, number> }) {
  const c = r.classification, p = r.priority, s = r.sentiment, rc = r.root_cause, re = r.resolution
  const [dl, setDl] = useState('')
  return (
    <div className="space-y-4" data-testid="analysis-result">
      {r.human_review.required ? (
        <div className="flex gap-3 rounded-lg border border-line bg-warn-soft p-4 text-warn"><AlertTriangle size={18} className="mt-0.5 shrink-0" /><div><p className="font-semibold">Human review required</p><ul>{r.human_review.reasons.map((x: string) => <li key={x}>{x}</li>)}</ul></div></div>
      ) : <div className="flex items-center gap-2 rounded-lg border border-line bg-good-soft px-4 py-3 text-good"><CheckCircle2 size={18} />Confident result. An employee still makes the final decision.</div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Classification">
          <p className="text-lg font-semibold leading-snug">{c.issue}</p><p className="text-ink2">{c.category}</p>
          <dl className="mt-3 space-y-2 text-[13px]"><Meter label="Category confidence" v={c.category_confidence} /><Meter label="Issue confidence" v={c.issue_confidence} /></dl>
          {c.alternatives.length > 0 && <p className="mt-3 text-[13px] text-ink2">Also possible: {c.alternatives.slice(0, 2).map((a: Any) => `${a.issue} (${pct(a.confidence, 0)})`).join(', ')}</p>}
          {c.explanation.length > 0 && <div className="mt-3"><p className="mb-1 text-[13px] text-ink2">Words that mattered most</p><div className="flex flex-wrap gap-1">{c.explanation.slice(0, 7).map((e: Any) => <span key={e.word} className="rounded bg-accent-soft px-1.5 py-0.5 text-xs text-accent" title={`Removing this word lowers the score by ${pct(e.impact)}`}>{e.word}</span>)}</div></div>}
        </Card>
        <Card title="Sentiment and urgency">
          <div className="flex flex-wrap gap-1.5"><Sentiment v={s.sentiment} /><Badge tone={s.urgency === 'High' ? 'serious' : 'mute'}>{s.urgency} urgency</Badge>{s.repeat_language && <Badge tone="warn">Mentions earlier complaint</Badge>}{s.escalation_language && <Badge tone="serious">Mentions escalation</Badge>}</div>
          <dl className="mt-3 space-y-2 text-[13px]"><Meter label="Anger" v={s.anger} /><Meter label="Frustration" v={s.frustration} /><Meter label="Worry" v={s.worry} /><Meter label="Dissatisfaction" v={s.dissatisfaction} /></dl>
          <p className="mt-3 text-[13px] text-ink2">Tone adds at most 5 points to priority, so it can't set severity alone.</p>
        </Card>
        <Card title="Priority" right={<Priority v={p.priority} />}>
          <Factors items={p.factors} total={p.score} />
          <p className="mt-2 text-[13px] text-ink2">Critical starts at {threshold.Critical} points. Internal target {p.sla_hours} h, due {dayTime(p.due_at)}. Owner: {p.queue}.</p>
          <p className="mt-1 text-[13px]">{p.escalation.recommended ? 'Escalate: ' : 'No escalation: '}{p.escalation.reason}.</p>
        </Card>
      </div>
      <Card title="Recommended resolution" note={re.disclaimer}>
        <p className="mb-3">{re.summary.replace(/\s*\[\d+\]$/, '')}</p>
        <div className="grid gap-6 lg:grid-cols-2">
          <div>{re.steps.length > 0 && <><h3 className="mb-1.5 font-semibold">Next steps</h3><ol className="list-decimal space-y-1.5 pl-5">{re.steps.map((x: Any, i: number) => <li key={i}>{x.text}<Cite n={x.citation} /></li>)}</ol></>}</div>
          <div className="space-y-5">
            <div><h3 className="mb-1.5 font-semibold">RBI guidance</h3>{re.regulatory_guidance.length ? <ul className="space-y-1.5">{re.regulatory_guidance.map((x: Any, i: number) => <li key={i} className="border-l-2 border-accent pl-3">{x.text}<Cite n={x.citation} /></li>)}</ul> : <p className="text-ink2">No matching regulatory passage was found.</p>}</div>
            {re.uncertainties.length > 0 && <div><h3 className="mb-1.5 font-semibold">Uncertain or missing</h3><ul className="list-disc space-y-1 pl-5 text-ink2">{re.uncertainties.map((u: string) => <li key={u}>{u}</li>)}</ul></div>}
          </div>
        </div>
        {re.sources.length > 0 && <div className="mt-5 border-t border-line pt-3"><h3 className="mb-1.5 font-semibold">Sources</h3><ol className="space-y-1.5 text-[13px]">{re.sources.map((x: Any) => <li key={x.n} id={`src-${x.n}`} className="flex flex-wrap items-center gap-x-2"><span className="num text-ink3">[{x.n}]</span><span>{x.title}, {x.section}</span><Badge tone={x.authority === 'RBI' ? 'info' : 'mute'}>{x.authority === 'RBI' ? 'RBI' : 'Synthetic SOP'}</Badge>{x.verification === 'search_extract' && <Badge tone="warn">Confirm at source</Badge>}{x.source_url.startsWith('http') && <a className="inline-flex items-center gap-1 text-accent hover:underline" href={x.source_url} target="_blank" rel="noreferrer">Open source <ExternalLink size={12} /></a>}</li>)}</ol></div>}
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Root cause indicators" right={<Rca v={rc.cluster?.rca_status ?? 'detected_pattern'} />}>
          <p>{rc.similar_count} close matches in past complaints{rc.cluster && <>. Nearest pattern: <Link className="text-accent hover:underline" to={`/complaints?cluster_id=${rc.cluster.id}`}>{rc.cluster.label}</Link> ({rc.cluster.size.toLocaleString('en-IN')} complaints)</>}.</p>
          {rc.emerging_trend && <p className="mt-2 text-serious">This issue is rising: {rc.emerging_trend.recent_count} in 28 days, about {Math.round(rc.emerging_trend.expected_count)} expected.</p>}
          {rc.previous_complaint && <p className="mt-2">Same customer raised a similar complaint: <Link className="text-accent hover:underline" to={`/complaints?id=${rc.previous_complaint.id}`}>{rc.previous_complaint.id}</Link></p>}
          {rc.cluster?.confirmed_cause ? <p className="mt-3"><strong>Confirmed cause:</strong> {rc.cluster.confirmed_cause}</p> : <><h3 className="mb-1 mt-3 font-semibold">Hypotheses to check</h3><ul className="list-disc space-y-0.5 pl-5">{rc.hypotheses.map((h: string) => <li key={h}>{h}</li>)}</ul></>}
          {rc.similar.length > 0 && <><h3 className="mb-1 mt-3 font-semibold">Most similar complaints</h3><ul className="space-y-2 text-[13px]">{rc.similar.slice(0, 3).map((x: Any) => <li key={x.id}><Link className="font-medium text-accent hover:underline" to={`/complaints?id=${x.id}`}>{x.id}</Link> <span className="text-ink3">{pct(x.similarity, 0)} similar, {x.status.toLowerCase()}</span><p className="line-clamp-2 text-ink2">{x.text}</p></li>)}</ul></>}
        </Card>
        <Card title="Agent trace" right={<button className="btn" disabled={dl === 'busy'} onClick={async () => { setDl('busy'); try { await download(`/runs/${r.run_id}/report.pdf`, `investigation-${r.run_id.slice(0, 8)}.pdf`); setDl('') } catch (e) { setDl((e as Error).message) } }}><FileDown size={15} />Investigation report (PDF)</button>}>
          {dl && dl !== 'busy' && <p role="alert" className="mb-2 text-crit">{dl}</p>}
          <ol className="divide-y divide-line text-[13px]">{r.trace.map((t: Any) => <li key={t.agent} className="grid grid-cols-[1fr_auto] gap-x-3 py-2"><span className="font-medium">{AGENTS[t.agent] ?? t.agent}</span><span className="num text-ink3">{t.ms < 1 ? '<1' : Math.round(t.ms)} ms</span><span className="text-ink2">{t.note}</span>{t.status !== 'ok' ? <Badge tone="warn">Fallback</Badge> : <span className="num text-right text-ink3">{pct(t.confidence, 0)}</span>}</li>)}</ol>
          <p className="mt-3 text-[13px] text-ink2">{r.facts.amount ? `Amount found: ${inr(r.facts.amount)}. ` : ''}{Object.keys(r.pii_masked).length ? `Masked before processing: ${Object.keys(r.pii_masked).join(', ').toLowerCase().replaceAll('_', ' ')}.` : 'No personal data needed masking.'}</p>
        </Card>
      </div>
    </div>
  )
}

function Meter({ label, v }: { label: string; v: number }) {
  return <div className="grid grid-cols-[8.5rem_1fr_2.6rem] items-center gap-2"><dt className="text-ink2">{label}</dt><dd className="h-1.5 rounded-full bg-sunken"><span className="block h-full rounded-full" style={{ width: `${Math.round(v * 100)}%`, background: 'var(--s1)' }} /></dd><dd className="num text-right">{pct(v, 0)}</dd></div>
}
