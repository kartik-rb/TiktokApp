import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import type { Account, AuthStatus, AuthUser, Shop } from './api'
import {
  UnauthorizedError,
  api,
  clearAuthToken,
  clearToken,
  getAuthToken,
  getToken,
  jsonBody,
} from './api'
import { AuthWindow } from './components/AuthWindow'
import { flag } from './format'
import { Accounts } from './pages/Accounts'
import { Dashboard } from './pages/Dashboard'

export default function App() {
  const qc = useQueryClient()
  const [page, setPage] = useState<'dashboard' | 'accounts'>('dashboard')
  const [shopId, setShopId] = useState<number | null>(null)
  const [user, setUser] = useState<AuthUser | null>(null)
  const [authChecked, setAuthChecked] = useState(false)
  const [usingAdminToken, setUsingAdminToken] = useState(Boolean(!getAuthToken() && getToken()))

  const authStatus = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api<AuthStatus>('/api/auth/status'),
    retry: false,
  })

  useEffect(() => {
    let cancelled = false
    const authToken = getAuthToken()
    const adminToken = getToken()
    if (!authToken) {
      setUsingAdminToken(Boolean(adminToken))
      setUser(null)
      setAuthChecked(true)
      return
    }
    api<{ user: AuthUser }>('/api/auth/me')
      .then((res) => {
        if (!cancelled) {
          setUser(res.user)
          setUsingAdminToken(false)
          setAuthChecked(true)
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearAuthToken()
          setUser(null)
          setAuthChecked(true)
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const isAuthenticated = Boolean(user) || usingAdminToken

  const shops = useQuery({
    queryKey: ['shops'],
    queryFn: () => api<Shop[]>('/api/shops'),
    refetchInterval: 60_000,
    enabled: authChecked && isAuthenticated,
  })

  const accounts = useQuery({
    queryKey: ['accounts'],
    queryFn: () => api<Account[]>('/api/accounts'),
    refetchInterval: 60_000,
    enabled: authChecked && isAuthenticated,
  })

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

  const handleLogout = async () => {
    try {
      if (getAuthToken()) {
        await api('/api/auth/logout', jsonBody('POST'))
      }
    } catch {
      // ignore logout network errors and clear local session anyway
    }
    clearAuthToken()
    clearToken()
    setUser(null)
    setUsingAdminToken(false)
    setShopId(null)
    qc.clear()
  }

  if (!authChecked) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 muted text-sm">
        Checking session…
      </div>
    )
  }

  if (!isAuthenticated || shops.error instanceof UnauthorizedError) {
    return (
      <AuthWindow
        registrationOpen={authStatus.data?.registration_open ?? false}
        adminTokenConfigured={authStatus.data?.admin_token_configured ?? false}
        onAuthenticated={(authedUser) => {
          if (authedUser) {
            setUser(authedUser)
            setUsingAdminToken(false)
          } else {
            setUser(null)
            setUsingAdminToken(true)
          }
          qc.invalidateQueries()
        }}
      />
    )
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
        <nav className="flex items-center gap-2 flex-wrap">
          <button className={`btn ${page === 'dashboard' ? 'btn-active' : ''}`} onClick={() => setPage('dashboard')}>Dashboard</button>
          <button className={`btn ${page === 'accounts' ? 'btn-active' : ''}`} onClick={() => setPage('accounts')}>Accounts & sync</button>
          <span className="text-xs muted px-1">
            {user ? (user.name ?? user.email) : 'Admin token'}
          </span>
          <button className="btn" onClick={handleLogout}>Sign out</button>
        </nav>
      </header>

      {shops.error && !(shops.error instanceof UnauthorizedError) && (
        <div className="card p-4" style={{ color: 'var(--critical)' }}>
          Cannot reach the API: {shops.error.message}. Is the backend running on :8000?
        </div>
      )}

      {page === 'accounts' ? (
        <Accounts shop={shop} />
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
