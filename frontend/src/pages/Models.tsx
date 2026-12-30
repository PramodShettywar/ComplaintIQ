import { useState } from 'react'
import type { Any } from '../api'
import { nf, pct, useApi } from '../api'
import { Card, Empty, ErrorBox, Loading, Page, Select, Table } from '../ui'

const N: Record<string, string> = { tfidf_lr: 'TF-IDF + logistic regression', tfidf_svm: 'TF-IDF + linear SVM', zero_shot_embed: 'MiniLM, no training (nearest label)', minilm_frozen_lr: 'MiniLM embeddings + logistic regression', minilm_finetuned: 'MiniLM transformer, fine-tuned', vader_raw: 'VADER', hybrid_lexicon: 'VADER + banking lexicon', tfidf_lr_supervised: 'TF-IDF + logistic regression', global_median: 'Overall median', priority_median: 'Median by priority', ridge: 'Ridge regression', hist_gradient_boosting: 'Gradient boosting', seasonal_naive: 'Seasonal naive', holt_winters: 'Holt-Winters', ridge_calendar: 'Ridge with calendar features' }
const f = (v?: number | null) => (v == null ? '–' : v.toFixed(3))

export function Models() {
  const { data: m, error, reload } = useApi('/models')
  const [ds, setDs] = useState('classification_synthetic')
  const [pick, setPick] = useState('')
  if (error) return <Page title="Model evaluation"><ErrorBox error={error} retry={reload} /></Page>
  if (!m) return <Page title="Model evaluation"><Loading h={500} /></Page>
  const c = m[ds], syn = ds === 'classification_synthetic'
  const sel = c && (c.models[pick] ? pick : c.selected ?? Object.entries(c.models as Record<string, Any>).sort((a, b) => b[1].test.category.macro_f1 - a[1].test.category.macro_f1)[0][0])
  const mm = c?.models[sel]
  const max = mm ? Math.max(...mm.confusion.matrix.flat()) : 1
  return (
    <Page title="Model evaluation" sub="Measured by the training scripts on held-out data. Synthetic results show how the method works, not how it would do on real Indian complaints." actions={<Select label="Dataset" value={ds} onChange={(v) => { setDs(v); setPick('') }} options={[['classification_synthetic', 'Synthetic Indian complaints'], ['classification_cfpb', 'Real CFPB complaints']]} />}>
      {!c ? <Card><Empty>Not evaluated yet.</Empty></Card> : <>
        <Card title="Classification approaches" note={`${c.split}. Test rows: ${nf(c.rows.test)}.`} pad={false}>
          <Table label="Classifier comparison" head={['Approach', ['Category macro F1', 'r'], ...(syn ? [['Issue macro F1', 'r'] as [string, 'r']] : []), ['Precision', 'r'], ['Recall', 'r'], ['Accuracy', 'r'], ...(syn ? [['Gold set accuracy', 'r'] as [string, 'r']] : []), ['ms per text', 'r']]}>
            {Object.entries(c.models as Record<string, Any>).map(([k, v]) => <tr key={k} className={k === sel ? 'bg-accent-soft' : ''}><td className="td"><button className="text-left text-accent hover:underline" onClick={() => setPick(k)}>{N[k]}</button>{k === c.selected && <span className="ml-1 text-ink2">(in use)</span>}</td><td className="td num text-right font-medium">{f(v.test.category.macro_f1)}</td>{syn && <td className="td num text-right">{f(v.test.issue.macro_f1)}</td>}<td className="td num text-right">{f(v.test.category.macro_precision)}</td><td className="td num text-right">{f(v.test.category.macro_recall)}</td><td className="td num text-right">{f(v.test.category.accuracy)}</td>{syn && <td className="td num text-right">{pct(v.gold?.category_accuracy, 0)}</td>}<td className="td num text-right">{v.inference_ms_per_text.toFixed(1)}</td></tr>)}
          </Table>
          <p className="border-t border-line px-4 py-2 text-[13px] text-ink2">LLM: {c.llm}{c.production_refit_gold && ` The production model, refitted on all wording, gets ${pct(c.production_refit_gold.category_accuracy, 0)} of categories and ${pct(c.production_refit_gold.issue_accuracy, 0)} of issues right on ${c.production_refit_gold.n} hand-written complaints.`}</p>
        </Card>
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="Results by category" note={N[sel]} pad={false}><Table label="Per-category results" head={['Category', ['Precision', 'r'], ['Recall', 'r'], ['F1', 'r'], ['Rows', 'r']]}>{Object.entries(mm.per_category as Record<string, Any>).map(([k, v]) => <tr key={k}><td className="td">{k}</td><td className="td num text-right">{f(v.precision)}</td><td className="td num text-right">{f(v.recall)}</td><td className="td num text-right font-medium">{f(v['f1-score'])}</td><td className="td num text-right">{nf(v.support)}</td></tr>)}</Table></Card>
          <Card title="Confusion matrix" note="Rows are true categories, columns are predictions"><div className="overflow-x-auto"><table className="text-xs"><thead><tr><th />{mm.confusion.labels.map((l: string, i: number) => <th key={l} title={l} className="num p-1 font-medium text-ink3">{i + 1}</th>)}</tr></thead><tbody>{mm.confusion.matrix.map((row: number[], i: number) => <tr key={i}><th scope="row" className="max-w-44 truncate pr-2 text-left font-normal text-ink2">{i + 1}. {mm.confusion.labels[i]}</th>{row.map((v, j) => { const t = Math.sqrt(v / max); return <td key={j} title={`${mm.confusion.labels[i]} predicted as ${mm.confusion.labels[j]}: ${v}`} className="num h-8 min-w-10 border-2 border-surface text-center" style={{ background: `color-mix(in srgb, #1757ac ${Math.round(t * 100)}%, var(--sunken))`, color: t > 0.5 ? '#fff' : 'var(--ink)' }}>{v || ''}</td> })}</tr>)}</tbody></table></div></Card>
        </div>
        <Card title="Confidence threshold" note="Raising the threshold sends more cases to people and makes the automatic ones more accurate" pad={false}><Table label="Confidence threshold trade-off" head={['Minimum confidence', ['Handled automatically', 'r'], ['Accuracy of those', 'r'], ['Sent to people', 'r']]}>{mm.review_curve.map((r: Any) => <tr key={r.threshold}><td className="td num">{pct(r.threshold, 0)}</td><td className="td num text-right">{pct(r.auto_share)}</td><td className="td num text-right">{pct(r.auto_accuracy)}</td><td className="td num text-right">{pct(1 - r.auto_share)}</td></tr>)}</Table></Card>
      </>}
      <div className="grid gap-4 lg:grid-cols-2">
        {m.sentiment && <Card title="Sentiment" note="Synthetic tone labels, unseen tone phrases" pad={false}><Table label="Sentiment models" head={['Approach', ['Macro F1', 'r'], ['Accuracy', 'r'], ['Gold set accuracy', 'r']]}>{Object.entries(m.sentiment.models as Record<string, Any>).map(([k, v]) => <tr key={k}><td className="td">{N[k]}</td><td className="td num text-right font-medium">{f(v.macro_f1)}</td><td className="td num text-right">{f(v.accuracy)}</td><td className="td num text-right">{pct(v.gold.accuracy, 0)}</td></tr>)}</Table></Card>}
        {m.resolution_time && <Card title="Resolution time" note="Newest 20% of closed cases" pad={false}><Table label="Resolution time models" head={['Approach', ['Mean error (h)', 'r'], ['Breach AUC', 'r']]}>{Object.entries(m.resolution_time.scores as Record<string, Any>).map(([k, v]) => <tr key={k}><td className="td">{N[k]}</td><td className="td num text-right">{v.mae_hours.toFixed(1)}</td><td className="td num text-right">{f(v.sla_breach_auc)}</td></tr>)}</Table></Card>}
        {m.forecast && <Card title="Volume forecast" note={`${m.forecast.backtest.folds} rolling 30-day backtests`} pad={false}><Table label="Forecast models" head={['Approach', ['Mean error per day', 'r'], ['Error share', 'r']]}>{Object.entries(m.forecast.backtest.scores as Record<string, Any>).map(([k, v]) => <tr key={k}><td className="td">{N[k]}{k === m.forecast.model && <span className="text-ink2"> (in use)</span>}</td><td className="td num text-right">{v.mae.toFixed(1)}</td><td className="td num text-right">{pct(v.wape)}</td></tr>)}</Table></Card>}
        <Card title="Pattern detection" note="Compared with the generator's known answers" pad={false}><Table label="Pattern detection" head={['Task', 'Result']}>
          {m.clustering && <tr><td className="td">Clustering</td><td className="td">{m.clustering.clusters} groups, purity {f(m.clustering.purity)}, NMI {f(m.clustering.normalised_mutual_info)}</td></tr>}
          {m.duplicates && <tr><td className="td">Repeat complaints</td><td className="td">Precision {f(m.duplicates.test.precision)}, recall {f(m.duplicates.test.recall)}</td></tr>}
          {m.anomalies && <tr><td className="td">Unusual spikes</td><td className="td">{m.anomalies.incidents_detected} of {m.anomalies.incidents_total} incidents found, day precision {f(m.anomalies.precision)}</td></tr>}
          {m.rag_eval && <tr><td className="td">Policy retrieval</td><td className="td">Right document in top 3 for {pct(m.rag_eval.hit_rate_at_3, 0)} of {m.rag_eval.n} questions</td></tr>}
        </Table></Card>
      </div>
    </Page>
  )
}
