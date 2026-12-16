import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { Account, Shop, SyncApis, SyncRun, SyncSettings } from '../api'
import { api, jsonBody } from '../api'
import { ago, dateTime, flag } from '../format'

function ConnectCard() {
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const [pasted, setPasted] = useState('')
  const [done, setDone] = useState<string | null>(null)
  const exchange = useMutation({
    mutationFn: () => api<{ seller_name: string | null; shops: Shop[] }>('/api/auth/exchange', jsonBody('POST', { code: pasted })),
    onSuccess: (r) => {
      setError(null)
      setPasted('')
      setDone(`Connected ${r.seller_name ?? 'seller'} (${r.shops.length} shop(s)). Backfilling 30 days of orders now.`)
      qc.invalidateQueries({ queryKey: ['accounts'] })
      qc.invalidateQueries({ queryKey: ['shops'] })
    },
    onError: (e: Error) => { setDone(null); setError(e.message) },
  })
  const connect = useMutation({
    mutationFn: () => api<{ authorize_url: string; redirect_uri: string | null }>('/api/auth/connect'),
    onSuccess: (r) => {
      setError(null)
      window.open(r.authorize_url, '_blank', 'noopener')
    },
    onError: (e: Error) => setError(e.message),
  })

  return (
    <div className="card p-4 text-sm space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold mb-1">Connect a seller account</h2>
          <p className="muted max-w-2xl">
            <b>1.</b> Click the button, sign in as the seller and click <b>Authorize</b>.{' '}
            <b>2.</b> TikTok then opens a <code>…/callback?code=…</code> page. If that page doesn't load or doesn't say
            "Authorization complete", copy its full address from the address bar and paste it below within a few minutes.
          </p>
        </div>
        <button className="btn btn-active" onClick={() => connect.mutate()} disabled={connect.isPending}>
          {connect.isPending ? 'Opening…' : '+ Connect account'}
        </button>
      </div>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          exchange.mutate()
        }}
      >
        <input className="btn flex-1" placeholder="Paste the callback URL, e.g. https://…/callback?code=…"
          value={pasted} onChange={(e) => setPasted(e.target.value)} />
        <button className="btn" type="submit" disabled={exchange.isPending || !pasted.trim()}>
          {exchange.isPending ? 'Connecting…' : 'Finish connect'}
        </button>
      </form>
      {done && <p style={{ color: 'var(--good)' }}>{done}</p>}
      {error && <p style={{ color: 'var(--critical)' }}>{error}</p>}
    </div>
  )
}

function AccountCard({ a }: { a: Account }) {
  const qc = useQueryClient()
  const refreshLists = () => {
    qc.invalidateQueries({ queryKey: ['accounts'] })
    qc.invalidateQueries({ queryKey: ['shops'] })
  }
  const [error, setError] = useState<string | null>(null)
  const onError = (e: Error) => setError(e.message)

  const toggle = useMutation({
    mutationFn: (s: Shop) => api<Shop>(`/api/shops/${s.id}`, jsonBody('PATCH', { is_active: !s.is_active })),
    onSuccess: refreshLists,
    onError,
  })
  const discover = useMutation({
    mutationFn: () => api<{ new_shop_ids: number[] }>(`/api/accounts/${a.id}/discover`, jsonBody('POST')),
    onSuccess: () => { setError(null); refreshLists() },
    onError,
  })
  const disconnect = useMutation({
    mutationFn: () => api(`/api/accounts/${a.id}`, { method: 'DELETE' }),
    onSuccess: refreshLists,
    onError,
  })

  const name = a.seller_name ?? a.open_id
  const confirmDisconnect = () => {
    const msg =
      `Disconnect "${name}"?\n\nThis deletes its ${a.shops.length} shop(s) and all their synced orders and metrics ` +
      `from this dashboard. It cannot be undone. (To revoke the app on TikTok's side, the seller does that in Seller Center.)`
    if (window.confirm(msg)) disconnect.mutate()
  }

  return (
    <div className="card p-4">
      <div className="flex justify-between flex-wrap gap-2">
        <div>
          <div className="font-semibold">{flag(a.base_region)} {name}</div>
          <div className="muted text-sm">open_id {a.open_id}</div>
        </div>
        <div className="text-sm text-right">
          <div style={{ color: a.status === 'active' ? 'var(--good)' : 'var(--critical)' }}>
            {a.status === 'active' ? '● active' : `▲ ${a.status.replace('_', ' ')}`}
          </div>
          <div className="muted">access token expires {a.access_expires_at ? dateTime(a.access_expires_at) : '–'}</div>
          <div className="flex gap-2 justify-end mt-2">
            <button className="btn" onClick={() => discover.mutate()} disabled={discover.isPending}
              title="Re-read this seller's shops from TikTok, e.g. after they opened a shop in a new country">
              {discover.isPending ? 'Refreshing…' : 'Refresh shops'}
            </button>
            <button className="btn" onClick={confirmDisconnect} disabled={disconnect.isPending}
              style={{ color: 'var(--critical)' }}>
              {disconnect.isPending ? 'Removing…' : 'Disconnect'}
            </button>
          </div>
        </div>
      </div>
      {(a.last_error || error) && (
        <div className="mt-2 text-sm p-2 rounded" style={{ background: 'var(--warning-bg)' }}>
          {error ?? a.last_error}
        </div>
      )}
      <table className="data mt-3">
        <thead>
          <tr>
            <th>Shop</th>
            <th>Region</th>
            <th>Currency / TZ</th>
            <th>Orders synced</th>
            <th>Analytics synced</th>
            <th>Sync</th>
          </tr>
        </thead>
        <tbody>
          {a.shops.map((s) => (
            <tr key={s.id} style={{ opacity: s.is_active ? 1 : 0.55 }}>
              <td>{s.name} <span className="muted text-xs">#{s.shop_id}</span></td>
              <td>{flag(s.region)} {s.region}</td>
              <td>{s.currency} · {s.timezone}</td>
              <td>{ago(s.last_order_sync_at)}</td>
              <td>{ago(s.last_analytics_sync_at)}</td>
              <td>
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input type="checkbox" checked={s.is_active} disabled={toggle.isPending}
                    onChange={() => toggle.mutate(s)} aria-label={`Sync ${s.name ?? s.shop_id}`} />
                  <span className="text-xs">{s.is_active ? 'on' : 'off'}</span>
                </label>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const API_OPTIONS: { key: keyof SyncApis; label: string; desc: string }[] = [
  {
    key: 'orders',
    label: 'Orders API',
    desc: 'Fetches orders & line items for live GMV, hourly pacing, top products, and recent orders.',
  },
  {
    key: 'analytics',
    label: 'Analytics API',
    desc: 'Fetches official daily shop performance. Uncheck if your app lacks the Analytics scope (error 105005).',
  },
  {
    key: 'token_refresh',
    label: 'Token refresh',
    desc: 'Automatically refreshes expiring seller access tokens in the background.',
  },
]

function SyncApisCard() {
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const settings = useQuery({ queryKey: ['sync-settings'], queryFn: () => api<SyncSettings>('/api/settings/sync') })
  const update = useMutation({
    mutationFn: (patch: Partial<SyncApis>) =>
      api<SyncSettings>('/api/settings/apis', jsonBody('PUT', patch)),
    onSuccess: (next) => {
      setError(null)
      qc.setQueryData(['sync-settings'], next)
    },
    onError: (e: Error) => setError(e.message),
  })

  const apis = settings.data?.apis

  return (
    <div className="card p-4 text-sm space-y-3">
      <div>
        <h2 className="font-semibold mb-1">APIs to fetch</h2>
        <p className="muted">
          Choose which TikTok Shop APIs scheduled syncs and manual refreshes should call. Changes are saved immediately in SQLite.
        </p>
      </div>
      <div className="space-y-2">
        {API_OPTIONS.map((opt) => {
          const checked = apis ? apis[opt.key] : true
          return (
            <label
              key={opt.key}
              className="flex items-start gap-3 p-2.5 rounded-lg border cursor-pointer"
              style={{ borderColor: 'var(--border)', opacity: checked ? 1 : 0.7 }}
            >
              <input
                type="checkbox"
                className="mt-0.5"
                checked={checked}
                disabled={!apis || update.isPending}
                onChange={() => update.mutate({ [opt.key]: !checked })}
              />
              <div>
                <div className="font-medium">{opt.label}</div>
                <div className="muted text-xs">{opt.desc}</div>
              </div>
            </label>
          )
        })}
      </div>
      {error && <p style={{ color: 'var(--critical)' }}>{error}</p>}
    </div>
  )
}

export function Accounts() {
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: () => api<Account[]>('/api/accounts'), refetchInterval: 60_000 })
  const runs = useQuery({ queryKey: ['runs'], queryFn: () => api<SyncRun[]>('/api/sync/status?limit=25'), refetchInterval: 15_000 })

  return (
    <div className="space-y-4">
      <ConnectCard />
      <SyncApisCard />

      {accounts.data?.map((a) => <AccountCard key={a.id} a={a} />)}
      {accounts.data?.length === 0 && <div className="card p-4 muted">No accounts connected yet.</div>}

      <div className="card p-4">
        <h2 className="font-semibold mb-3">Recent sync runs</h2>
        <table className="data">
          <thead>
            <tr>
              <th>Started</th>
              <th>Job</th>
              <th>Shop</th>
              <th>Status</th>
              <th className="num">Items</th>
              <th>Error</th>
            </tr>
          </thead>
          <tbody>
            {runs.data?.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap">{ago(r.started_at)}</td>
                <td>{r.job}</td>
                <td>{r.shop_id ?? '–'}</td>
                <td style={{ color: r.status === 'error' ? 'var(--critical)' : undefined }}>
                  {r.status === 'ok' ? '✓ ok' : r.status === 'error' ? '✕ error' : '… running'}
                </td>
                <td className="num">{r.items}</td>
                <td className="text-xs max-w-96 truncate" title={r.error ?? ''}>{r.error}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
