import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Daily, Hourly } from '../api'
import { money, num } from '../format'

const axisTick = { fill: 'var(--text-secondary)', fontSize: 12 }

interface TipProps {
  active?: boolean
  payload?: ReadonlyArray<{ payload?: unknown }>
}

function ViewToggle({ table, onChange }: { table: boolean; onChange: (t: boolean) => void }) {
  return (
    <div className="flex gap-1">
      <button className={`btn text-xs ${!table ? 'btn-active' : ''}`} onClick={() => onChange(false)}>
        Chart
      </button>
      <button className={`btn text-xs ${table ? 'btn-active' : ''}`} onClick={() => onChange(true)}>
        Table
      </button>
    </div>
  )
}

export function HourlyChart({ data }: { data: Hourly }) {
  const [table, setTable] = useState(false)
  const cur = data.currency
  const rows = data.hours.map((h) => ({ ...h, label: `${String(h.hour).padStart(2, '0')}:00` }))

  return (
    <div className="card p-4">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h2 className="font-semibold">Cumulative GMV by hour</h2>
          <div className="text-sm muted flex gap-4 mt-1">
            <span>
              <span className="swatch" style={{ background: 'var(--series-1)' }} />
              Today ({data.date})
            </span>
            <span>
              <span className="swatch" style={{ background: 'repeating-linear-gradient(90deg, var(--reference) 0 4px, transparent 4px 7px)' }} />
              Yesterday ({data.prev_date})
            </span>
          </div>
        </div>
        <ViewToggle table={table} onChange={setTable} />
      </div>
      {table ? (
        <div className="max-h-72 overflow-auto">
          <table className="data">
            <thead>
              <tr>
                <th>Hour</th>
                <th className="num">GMV today</th>
                <th className="num">Orders today</th>
                <th className="num">GMV yesterday</th>
                <th className="num">Orders yesterday</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.hour}>
                  <td>{r.label}</td>
                  <td className="num">{money(r.gmv, cur)}</td>
                  <td className="num">{num(r.orders)}</td>
                  <td className="num">{money(r.prev_gmv, cur)}</td>
                  <td className="num">{num(r.prev_orders)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={280}>
          <LineChart data={rows} margin={{ top: 8, right: 16, left: 8, bottom: 0 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="label" tick={axisTick} tickLine={false} axisLine={{ stroke: 'var(--border)' }} interval={2} />
            <YAxis tick={axisTick} tickLine={false} axisLine={false} width={72} tickFormatter={(v: number) => money(v, cur, true)} />
            <Tooltip
              cursor={{ stroke: 'var(--text-secondary)', strokeDasharray: '3 3' }}
              content={({ active, payload }: TipProps) => {
                if (!active || !payload?.length) return null
                const p = payload[0].payload as unknown as (typeof rows)[number]
                return (
                  <div className="chart-tooltip">
                    <div className="font-medium mb-1">{p.label}</div>
                    <div>
                      <span className="swatch" style={{ background: 'var(--series-1)' }} />
                      Today: {money(p.cum_gmv, cur)} <span className="muted">(+{money(p.gmv, cur)}, {num(p.orders)} orders)</span>
                    </div>
                    <div>
                      <span className="swatch" style={{ background: 'var(--reference)' }} />
                      Yesterday: {money(p.prev_cum_gmv, cur)} <span className="muted">(+{money(p.prev_gmv, cur)}, {num(p.prev_orders)} orders)</span>
                    </div>
                  </div>
                )
              }}
            />
            <Line type="monotone" dataKey="prev_cum_gmv" stroke="var(--reference)" strokeWidth={2} strokeDasharray="5 4" dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
            <Line type="monotone" dataKey="cum_gmv" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 5, stroke: 'var(--surface-1)', strokeWidth: 2 }} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}

export function DailyChart({ data }: { data: Daily }) {
  const [table, setTable] = useState(false)
  const cur = data.currency
  const rows = data.days.map((d) => ({ ...d, label: d.date.slice(5) }))

  return (
    <div className="card p-4">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h2 className="font-semibold">Daily GMV — last {rows.length} days</h2>
          <div className="text-sm muted flex gap-4 mt-1">
            <span>
              <span className="swatch" style={{ background: 'var(--series-1)', height: 10, width: 10 }} />
              Official (TikTok analytics)
            </span>
            <span>
              <span className="swatch" style={{ background: 'var(--series-1-soft)', height: 10, width: 10 }} />
              Computed from orders
            </span>
          </div>
        </div>
        <ViewToggle table={table} onChange={setTable} />
      </div>
      {table ? (
        <div className="max-h-72 overflow-auto">
          <table className="data">
            <thead>
              <tr>
                <th>Date</th>
                <th className="num">GMV</th>
                <th className="num">Orders</th>
                <th>Source</th>
                <th className="num">Computed</th>
                <th className="num">Official</th>
              </tr>
            </thead>
            <tbody>
              {[...rows].reverse().map((r) => (
                <tr key={r.date}>
                  <td>{r.date}</td>
                  <td className="num">{money(r.gmv, cur)}</td>
                  <td className="num">{num(r.orders)}</td>
                  <td>{r.source === 'analytics_api' ? 'official' : 'computed'}</td>
                  <td className="num">{money(r.computed_gmv, cur)}</td>
                  <td className="num">{money(r.official_gmv, cur)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={rows} margin={{ top: 8, right: 16, left: 8, bottom: 0 }} barCategoryGap={2}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="label" tick={axisTick} tickLine={false} axisLine={{ stroke: 'var(--border)' }} interval="preserveStartEnd" minTickGap={16} />
            <YAxis tick={axisTick} tickLine={false} axisLine={false} width={72} tickFormatter={(v: number) => money(v, cur, true)} />
            <Tooltip
              cursor={{ fill: 'var(--grid)' }}
              content={({ active, payload }: TipProps) => {
                if (!active || !payload?.length) return null
                const p = payload[0].payload as unknown as (typeof rows)[number]
                return (
                  <div className="chart-tooltip">
                    <div className="font-medium mb-1">{p.date}</div>
                    <div>GMV: {money(p.gmv, cur)}</div>
                    <div>Orders: {num(p.orders)}</div>
                    <div className="muted">{p.source === 'analytics_api' ? 'Official TikTok analytics' : 'Computed from orders'}</div>
                    {p.official_gmv != null && p.source === 'analytics_api' && (
                      <div className="muted">Computed: {money(p.computed_gmv, cur)}</div>
                    )}
                  </div>
                )
              }}
            />
            <Bar dataKey="gmv" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false}>
              {rows.map((r) => (
                <Cell key={r.date} fill={r.source === 'analytics_api' ? 'var(--series-1)' : 'var(--series-1-soft)'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
