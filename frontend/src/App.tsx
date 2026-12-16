import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import type { Account, Shop } from './api'
import { UnauthorizedError, api, getToken, setToken } from './api'
import { flag } from './format'
import { Accounts } from './pages/Accounts'
import { Dashboard } from './pages/Dashboard'

function TokenGate({ onSaved }: { onSaved: () => void }) {
  const [value, setValue] = useState(getToken())
  return (
    <div className="card p-6 max-w-md mx-auto mt-24">
      <h1 className="text-lg font-semibold mb-2">Admin token required</h1>
      <p className="muted text-sm mb-4">Enter the ADMIN_TOKEN from the backend's .env file.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          setToken(value.trim())
          onSaved()
        }}
        className="flex gap-2"
      >
        <input type="password" value={value} onChange={(e) => setValue(e.target.value)} className="btn flex-1" autoFocus />
        <button className="btn btn-active" type="submit">Save</button>
      </form>
    </div>
  )
}

export default function App() {
  const qc = useQueryClient()
  const [page, setPage] = useState<'dashboard' | 'accounts'>('dashboard')
  const [shopId, setShopId] = useState<number | null>(null)
  const shops = useQuery({ queryKey: ['shops'], queryFn: () => api<Shop[]>('/api/shops'), refetchInterval: 60_000 })

  const accounts = useQuery({ queryKey: ['accounts'], queryFn: () => api<Account[]>('/api/accounts'), refetchInterval: 60_000 })

  const active = shops.data?.filter((s) => s.is_active) ?? []
  const shop = active.find((s) => s.id === shopId) ?? active[0]
  // Group the shop picker by seller account once more than one account is connected.
  const groups = [...new Set(active.map((s) => s.account_id))].map((accountId) => {
    const acc = accounts.data?.find((a) => a.id === accountId)
    return {
      accountId,
      label: acc?.seller_name ?? acc?.open_id ?? `Account ${accountId}`,
      shops: active.filter((s) => s.account_id === accountId),
    }
  })
  const shopOption = (s: Shop) => (
    <option key={s.id} value={s.id}>
      {flag(s.region)} {s.name ?? s.shop_id} ({s.currency})
    </option>
  )
  useEffect(() => {
    if (shop && shopId == null) setShopId(shop.id)
  }, [shop, shopId])

  if (shops.error instanceof UnauthorizedError) {
    return <TokenGate onSaved={() => qc.invalidateQueries()} />
  }

  return (
    <div className="max-w-7xl mx-auto p-4 sm:p-6 space-y-4">
      <header className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-semibold">TikTok Shop · Live GMV</h1>
          {active.length > 0 && (
            <select className="btn" value={shop?.id ?? ''} onChange={(e) => setShopId(Number(e.target.value))} aria-label="Shop">
              {groups.length > 1
                ? groups.map((g) => (
                    <optgroup key={g.accountId} label={g.label}>
                      {g.shops.map(shopOption)}
                    </optgroup>
                  ))
                : active.map(shopOption)}
            </select>
          )}
        </div>
        <nav className="flex gap-2">
          <button className={`btn ${page === 'dashboard' ? 'btn-active' : ''}`} onClick={() => setPage('dashboard')}>Dashboard</button>
          <button className={`btn ${page === 'accounts' ? 'btn-active' : ''}`} onClick={() => setPage('accounts')}>Accounts & sync</button>
        </nav>
      </header>

      {shops.error && !(shops.error instanceof UnauthorizedError) && (
        <div className="card p-4" style={{ color: 'var(--critical)' }}>
          Cannot reach the API: {shops.error.message}. Is the backend running on :8000?
        </div>
      )}

      {page === 'accounts' ? (
        <Accounts />
      ) : shop ? (
        <Dashboard key={shop.id} shop={shop} />
      ) : (
        shops.isSuccess && (
          <div className="card p-6">
            <h2 className="font-semibold mb-1">No shop connected yet</h2>
            <p className="muted text-sm">
              Go to{' '}
              <button className="underline" onClick={() => setPage('accounts')}>Accounts &amp; sync</button> and click{' '}
              <b>Connect account</b>. If you have turned off every shop, turn one back on there.
            </p>
          </div>
        )
      )}
    </div>
  )
}
