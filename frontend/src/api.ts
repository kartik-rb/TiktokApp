const TOKEN_KEY = 'tts_admin_token'
const AUTH_TOKEN_KEY = 'tts_auth_token'

export const getToken = () => localStorage.getItem(TOKEN_KEY) ?? ''
export const setToken = (t: string) => localStorage.setItem(TOKEN_KEY, t)
export const clearToken = () => localStorage.removeItem(TOKEN_KEY)

export const getAuthToken = () => localStorage.getItem(AUTH_TOKEN_KEY) ?? ''
export const setAuthToken = (t: string) => localStorage.setItem(AUTH_TOKEN_KEY, t)
export const clearAuthToken = () => localStorage.removeItem(AUTH_TOKEN_KEY)

export class UnauthorizedError extends Error {}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAuthToken() || getToken()
  const res = await fetch(path, {
    ...init,
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(init?.headers ?? {}) },
  })
  if (res.status === 401) throw new UnauthorizedError('unauthorized')
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<T>
}

export const withShop = (path: string, shopId: number | null, extra = '') => {
  const qs = [shopId != null ? `shop_id=${shopId}` : '', extra].filter(Boolean).join('&')
  return qs ? `${path}?${qs}` : path
}

// ---- types ----
export interface Shop {
  id: number
  shop_id: string
  name: string | null
  region: string | null
  currency: string
  timezone: string
  is_active: boolean
  account_id: number
  last_order_sync_at: string | null
  last_analytics_sync_at: string | null
}

export const jsonBody = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
})

export interface Account {
  id: number
  open_id: string
  seller_name: string | null
  base_region: string | null
  status: string
  last_error: string | null
  access_expires_at: string | null
  refresh_expires_at: string | null
  granted_scopes: string[]
  shops: Shop[]
}

export interface Summary {
  gmv: number
  orders: number
  units: number
  buyers: number
  aov: number
}

export interface Live {
  currency: string
  timezone: string
  local_date: string
  local_time: string
  today: Summary
  yesterday_same_time: Summary
  yesterday_full: Summary
  change_pct: Record<keyof Summary, number | null>
  last_order_at: string | null
  last_sync_at: string | null
}

export interface HourPoint {
  hour: number
  gmv: number | null
  orders: number | null
  cum_gmv: number | null
  prev_gmv: number
  prev_orders: number
  prev_cum_gmv: number
}

export interface Hourly {
  date: string
  prev_date: string
  currency: string
  hours: HourPoint[]
}

export interface DayPoint {
  date: string
  gmv: number
  orders: number
  units: number
  source: 'analytics_api' | 'computed'
  computed_gmv: number
  computed_orders: number
  computed_units: number
  official_gmv: number | null
}

export interface Daily {
  currency: string
  history_start_date: string | null
  days: DayPoint[]
}

export interface TopProducts {
  currency: string
  products: { product_id: string | null; product_name: string | null; units: number; gmv: number; orders: number }[]
}

export interface RecentOrders {
  currency: string
  orders: {
    order_id: string
    status: string
    create_time: string
    total_amount: number
    currency: string
    units: number
    products: string[]
  }[]
}

export interface OrdersForDate {
  date: string
  count: number
  gmv_total: number
  truncated: boolean
  orders: {
    order_id: string
    status: string
    create_time: string
    gmv: number
    currency: string
    units: number
    line_items: {
      line_item_id: string
      product_id: string | null
      product_name: string | null
      sku_name: string | null
      quantity: number
    }[]
  }[]
}

export interface OrdersForDateResponse extends OrdersForDate {
  currency: string
  timezone: string
  statuses: string[]
  status_filter: string | null
}

export interface SyncRun {
  id: number
  job: string
  shop_id: number | null
  status: string
  items: number
  error: string | null
  started_at: string
  finished_at: string | null
}

export interface SyncApis {
  orders: boolean
  analytics: boolean
  token_refresh: boolean
}

export interface RevisionSummary {
  period: 'week' | 'month' | '3_months' | '6_months'
  available: boolean
  cutoff_at: string
  analytics: {
    revision_count: number
    days_changed: number
    average_revisions_per_changed_day: number
    average_stabilization_hours: number | null
    maximum_stabilization_hours: number | null
  }
  orders: {
    revision_count: number
    status_change_count: number
    cancelled_order_count: number
    cancelled_units: number
    amount_change_count: number
    units_change_count: number
  }
}

export interface SyncSettings {
  order_sync_interval_seconds: number
  min_seconds: number
  max_seconds: number
  next_run_at: string | null
  scheduler_running: boolean
  apis: SyncApis
}

export interface AuthUser {
  id: number
  email: string
  name: string | null
  created_at: string | null
}

export interface AuthStatus {
  has_users: boolean
  registration_open: boolean
  admin_token_configured: boolean
}

export interface AuthResponse {
  token: string
  expires_at: string
  user: AuthUser
}
