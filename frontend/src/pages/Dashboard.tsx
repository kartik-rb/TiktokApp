import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import type { Daily, Hourly, Live, RecentOrders, Shop, SyncSettings, TopProducts } from '../api'
import { api, withShop } from '../api'
import { DailyChart, HourlyChart } from '../components/Charts'
import { Kpi } from '../components/Kpi'
import { ago, dateTime, money, num } from '../format'

const DEFAULT_REFRESH_MS = Number(import.meta.env.VITE_REFRESH_MS) || 10_000
const SYNC_OPTIONS = [5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600]
const fmtInterval = (s: number) => (s < 60 ? `${s} sec` : s < 3600 ? `${s / 60} min` : `${s / 3600} h`)

function SyncIntervalControl() {
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['sync-settings'], queryFn: () => api<SyncSettings>('/api/settings/sync') })
  const save = useMutation({
    mutationFn: (secs: number) =>
      api<SyncSettings>('/api/settings/sync', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ order_sync_interval_seconds: secs }),
      }),
    onSuccess: (data) => qc.setQueryData(['sync-settings'], data),
  })
  const current = cfg.data?.order_sync_interval_seconds
  const options = current && !SYNC_OPTIONS.includes(current) ? [...SYNC_OPTIONS, current].sort((a, b) => a - b) : SYNC_OPTIONS
  return (
    <label className="text-sm flex items-center gap-2">
      <span className="muted">Sync TikTok every</span>
      <select
        className="btn"
        value={current ?? ''}
        disabled={!cfg.data || save.isPending}
        onChange={(e) => save.mutate(Number(e.target.value))}
        title={cfg.data && !cfg.data.scheduler_running ? 'Scheduler is not running on the backend' : undefined}
      >
        {options.map((s) => (
          <option key={s} value={s}>{fmtInterval(s)}</option>
        ))}
      </select>
      {save.isError && <span style={{ color: 'var(--critical)' }}>✕ {save.error.message}</span>}
      {save.isSuccess && !save.isPending && <span style={{ color: 'var(--good)' }}>✓ saved</span>}
    </label>
  )
}

/** Re-render every `ms` so relative times ("5s ago") and the clock keep ticking between data refreshes. */
function useNow(ms: number) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(t)
  }, [ms])
  return now
}

function LiveBadge({ fresh }: { fresh: boolean }) {
  return fresh ? (
    <span className="font-medium" style={{ color: 'var(--good)' }}>
      <span className="live-dot" /> LIVE
    </span>
  ) : (
    <span className="font-medium" style={{ color: 'var(--critical)' }}>▲ STALE</span>
  )
}

export function Dashboard({ shop }: { shop: Shop }) {
  const qc = useQueryClient()
  const id = shop.id
  const syncCfg = useQuery({ queryKey: ['sync-settings'], queryFn: () => api<SyncSettings>('/api/settings/sync') })
  const syncSecs = syncCfg.data?.order_sync_interval_seconds
  // Refresh the screen as often as the backend syncs, between 5 s and 30 s.
  const LIVE_MS = syncSecs ? Math.min(30_000, Math.max(5_000, syncSecs * 1000)) : DEFAULT_REFRESH_MS
  const live = useQuery({ queryKey: ['live', id], queryFn: () => api<Live>(withShop('/api/metrics/live', id)), refetchInterval: LIVE_MS })
  const hourly = useQuery({ queryKey: ['hourly', id], queryFn: () => api<Hourly>(withShop('/api/metrics/hourly', id)), refetchInterval: LIVE_MS })
  const daily = useQuery({ queryKey: ['daily', id], queryFn: () => api<Daily>(withShop('/api/metrics/daily', id, 'days=30')), refetchInterval: 5 * 60_000 })
  const top = useQuery({ queryKey: ['top', id], queryFn: () => api<TopProducts>(withShop('/api/products/top', id, 'limit=10')), refetchInterval: LIVE_MS })
  const recent = useQuery({ queryKey: ['recent', id], queryFn: () => api<RecentOrders>(withShop('/api/orders/recent', id, 'limit=15')), refetchInterval: LIVE_MS })
  const syncNow = useMutation({
    mutationFn: () => api(withShop('/api/sync/run', id), { method: 'POST' }),
    onSuccess: () => setTimeout(() => qc.invalidateQueries(), 4000),
  })

  const l = live.data
  const cur = shop.currency
  const now = useNow(1000)
  // "Live" while the backend synced with TikTok recently and the screen refreshed recently.
  const syncAge = l?.last_sync_at ? (now - new Date(l.last_sync_at).getTime()) / 1000 : Infinity
  const screenAge = (now - live.dataUpdatedAt) / 1000
  const fresh = !live.error && syncAge < Math.max(60, (syncSecs ?? 10) * 3) && screenAge < (LIVE_MS / 1000) * 3

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="text-sm flex items-center gap-3 flex-wrap">
          {l ? (
            <>
              <LiveBadge fresh={fresh} />
              <span className="font-medium">
                {new Date(now).toLocaleTimeString(undefined, { timeZone: shop.timezone, hour: '2-digit', minute: '2-digit', second: '2-digit' })}
              </span>
              <span className="muted">
                {l.local_date} {shop.timezone} · TikTok synced {ago(l.last_sync_at, now)} · screen updated {ago(new Date(live.dataUpdatedAt).toISOString(), now)} · last order {ago(l.last_order_at, now)}
              </span>
            </>
          ) : (
            <span className="muted">Loading…</span>
          )}
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          <SyncIntervalControl />
          <button className="btn" onClick={() => syncNow.mutate()} disabled={syncNow.isPending}>
            {syncNow.isPending ? 'Syncing…' : 'Sync now'}
          </button>
        </div>
      </div>

      {live.error && <div className="card p-4" style={{ color: 'var(--critical)' }}>Error: {String(live.error.message)}</div>}

      {l && (
        <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label="GMV today" value={money(l.today.gmv, cur)} change={l.change_pct.gmv} compareLabel="yesterday same time" compareValue={money(l.yesterday_same_time.gmv, cur, true)} />
          <Kpi label="Orders" value={num(l.today.orders)} change={l.change_pct.orders} compareLabel="yesterday same time" compareValue={num(l.yesterday_same_time.orders)} />
          <Kpi label="Avg order value" value={money(l.today.aov, cur)} change={l.change_pct.aov} compareLabel="yesterday same time" compareValue={money(l.yesterday_same_time.aov, cur, true)} />
          <Kpi label="Units sold" value={num(l.today.units)} change={l.change_pct.units} compareLabel="yesterday same time" compareValue={num(l.yesterday_same_time.units)} />
        </div>
      )}

      {hourly.data && <HourlyChart data={hourly.data} />}
      {daily.data && <DailyChart data={daily.data} />}

      <div className="grid gap-4 grid-cols-1 lg:grid-cols-2">
        <div className="card p-4">
          <h2 className="font-semibold mb-3">Top products today</h2>
          {top.data && top.data.products.length === 0 && <div className="muted text-sm">No sales yet today.</div>}
          {top.data && top.data.products.length > 0 && (
            <table className="data">
              <thead>
                <tr>
                  <th>Product</th>
                  <th className="num">Units</th>
                  <th className="num">Orders</th>
                  <th className="num">GMV</th>
                </tr>
              </thead>
              <tbody>
                {top.data.products.map((p) => (
                  <tr key={p.product_id ?? p.product_name}>
                    <td className="max-w-72 truncate" title={p.product_name ?? ''}>{p.product_name ?? p.product_id}</td>
                    <td className="num">{num(p.units)}</td>
                    <td className="num">{num(p.orders)}</td>
                    <td className="num">{money(p.gmv, cur)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card p-4">
          <h2 className="font-semibold mb-3">Recent orders</h2>
          {recent.data && recent.data.orders.length === 0 && <div className="muted text-sm">No orders synced yet.</div>}
          {recent.data && recent.data.orders.length > 0 && (
            <table className="data">
              <thead>
                <tr>
                  <th>Placed</th>
                  <th>Status</th>
                  <th>Items</th>
                  <th className="num">Total</th>
                </tr>
              </thead>
              <tbody>
                {recent.data.orders.map((o) => (
                  <tr key={o.order_id} title={o.order_id}>
                    <td className="whitespace-nowrap">{dateTime(o.create_time, shop.timezone)}</td>
                    <td className="text-xs">{o.status.replaceAll('_', ' ').toLowerCase()}</td>
                    <td className="max-w-56 truncate" title={o.products.join(', ')}>{o.units} · {o.products[0] ?? '—'}</td>
                    <td className="num">{money(o.total_amount, o.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  )
}
