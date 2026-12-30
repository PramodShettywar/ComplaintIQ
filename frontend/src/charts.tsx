import type { ReactNode } from 'react'
import { useState } from 'react'
import { Area, Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export interface Series { key: string; name: string; color: string; kind?: 'line' | 'bar' | 'area'; stack?: string; dash?: boolean }
const tick = { fontSize: 12, fill: 'var(--ink3)' }
const compact = (v: number) => (Math.abs(v) >= 10000 ? `${Math.round(v / 1000)}K` : v.toLocaleString('en-IN'))

/** One chart component for every time series: single axis, hover layer, legend for 2+ series, and a table view. */
export function TimeChart({ data, x, series, fmtX = (s) => s, fmtY = compact, height = 250, refLine, label, band }: {
  data: Record<string, unknown>[]; x: string; series: Series[]; fmtX?: (s: string) => string; fmtY?: (n: number) => string; height?: number
  refLine?: { x?: string; y?: number; label: string }; label: string; band?: { low: string; high: string; name: string }
}) {
  const [table, setTable] = useState(false)
  const rows = band ? data.map((d) => ({ ...d, _band: d[band.low] == null ? undefined : [d[band.low], d[band.high]] })) : data
  const val = (v: unknown): ReactNode => (v == null ? '–' : fmtY(Number(v)))
  return (
    <div>
      {table ? (
        <div className="overflow-auto" style={{ height }}>
          <table className="w-full text-[13px]" aria-label={label}><thead><tr><th className="th">Date</th>{series.map((s) => <th key={s.key} className="th !text-right">{s.name}</th>)}</tr></thead>
            <tbody>{data.map((d, i) => <tr key={i} className="border-t border-line"><td className="px-3 py-1">{fmtX(String(d[x]))}</td>{series.map((s) => <td key={s.key} className="num px-3 py-1 text-right">{val(d[s.key])}</td>)}</tr>)}</tbody></table>
        </div>
      ) : (
        <div role="img" aria-label={label} style={{ height }}>
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: -8 }} barCategoryGap="18%">
              <CartesianGrid vertical={false} stroke="var(--grid)" />
              <XAxis dataKey={x} tickFormatter={fmtX} tick={tick} axisLine={{ stroke: 'var(--line)' }} tickLine={false} minTickGap={36} />
              <YAxis tick={tick} axisLine={false} tickLine={false} tickFormatter={fmtY} width={56} />
              <Tooltip cursor={{ stroke: 'var(--ink3)', strokeWidth: 1, fill: 'var(--sunken)', fillOpacity: 0.5 }} contentStyle={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 6, fontSize: 13, color: 'var(--ink)' }} itemStyle={{ color: 'var(--ink)' }}
                labelFormatter={(l) => fmtX(String(l))} formatter={(v: unknown, n: unknown) => [Array.isArray(v) ? `${fmtY(Number(v[0]))} – ${fmtY(Number(v[1]))}` : fmtY(Number(v)), String(n)]} />
              {(series.length > 1 || band) && <Legend iconSize={14} itemSorter={null} wrapperStyle={{ fontSize: 13 }} formatter={(v) => <span style={{ color: 'var(--ink2)' }}>{v}</span>} />}
              {band && <Area dataKey="_band" name={band.name} stroke="none" fill="var(--s1)" fillOpacity={0.14} legendType="square" isAnimationActive={false} />}
              {series.map((s, i) => s.kind === 'bar'
                ? <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} stackId={s.stack} maxBarSize={24} stroke="var(--surface)" strokeWidth={s.stack ? 1 : 0} legendType="square" radius={!s.stack || i === series.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} />
                : <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} strokeDasharray={s.dash ? '6 4' : undefined} dot={false} activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }} type="monotone" legendType="plainline" isAnimationActive={false} />)}
              {refLine && <ReferenceLine x={refLine.x} y={refLine.y} stroke="var(--ref)" strokeWidth={1.5} strokeDasharray="6 4" label={{ value: refLine.label, fontSize: 12, fill: 'var(--ink2)', position: 'insideTopLeft' }} />}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
      <button className="mt-1 text-xs text-accent hover:underline" onClick={() => setTable(!table)}>{table ? 'Show chart' : 'Show as table'}</button>
    </div>
  )
}
