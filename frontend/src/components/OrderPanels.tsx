import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { OrdersForDateResponse, Shop } from '../api'
import { api, withShop } from '../api'
import { dateTime, money, num } from '../format'

function shopLocalDate(timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const value = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  return `${value('year')}-${value('month')}-${value('day')}`
}

export function OrderPanels({ shop }: { shop: Shop }) {
  const [date, setDate] = useState(() => shopLocalDate(shop.timezone))
  const [status, setStatus] = useState('')
  const orders = useQuery({
    queryKey: ['orders-by-date', shop.id, date, status],
    queryFn: () => api<OrdersForDateResponse>(
      withShop(
        '/api/orders/by-date',
        shop.id,
        `date=${date}${status ? `&status=${encodeURIComponent(status)}` : ''}`,
      ),
    ),
    refetchInterval: 60_000,
  })

  return (
    <div className="card p-4">
      <div className="flex items-start justify-between gap-3 flex-wrap mb-3">
        <div>
          <h2 className="font-semibold">Orders</h2>
          <p className="text-sm muted">Filter by shop-local date and order status</p>
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          <label className="text-sm flex items-center gap-2">
            <span className="muted">Day</span>
            <input
              className="btn"
              type="date"
              aria-label="Filter orders by day"
              value={date}
              onChange={(event) => setDate(event.target.value)}
              max={shopLocalDate(shop.timezone)}
            />
          </label>
          <label className="text-sm flex items-center gap-2">
            <span className="muted">Status</span>
            <select
              className="btn"
              aria-label="Filter orders by status"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
              disabled={!orders.data}
            >
              <option value="">All statuses</option>
              {orders.data?.statuses.map((value) => (
                <option key={value} value={value}>{value.replaceAll('_', ' ').toLowerCase()}</option>
              ))}
            </select>
          </label>
        </div>
      </div>
      {orders.isLoading && <p className="muted text-sm">Loading orders…</p>}
      {orders.error && <p className="text-sm mb-3" style={{ color: 'var(--critical)' }}>Could not load orders: {orders.error.message}</p>}
      {orders.data && (
        <>
          <div className="flex gap-4 flex-wrap text-sm mb-3">
            <span><span className="muted">Frequency:</span> <b>{num(orders.data.count)} orders</b></span>
            <span><span className="muted">Order GMV:</span> <b>{money(orders.data.gmv_total, orders.data.currency)}</b></span>
          </div>
          {orders.data.truncated && (
            <p className="muted text-xs mb-2">Showing the latest 1,000 orders of {num(orders.data.count)} matching orders.</p>
          )}
          <div className="max-h-[34rem] overflow-auto">
            <table className="data">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Product / SKU</th>
                  <th>Time</th>
                  <th>Status</th>
                  <th className="num">Units</th>
                  <th className="num">Order GMV</th>
                </tr>
              </thead>
              <tbody>
                {orders.data.orders.map((order) => (
                  <tr key={order.order_id} title={order.order_id}>
                    <td className="max-w-48 truncate font-mono text-xs">{order.order_id}</td>
                    <td className="max-w-80">
                      {order.line_items.length ? (
                        <div className="space-y-1">
                          {order.line_items.map((item) => (
                            <div key={item.line_item_id} className="truncate" title={[item.product_name, item.sku_name].filter(Boolean).join(' · ')}>
                              {item.product_name ?? item.product_id ?? 'Product'}
                              {item.sku_name ? ` · ${item.sku_name}` : ''}
                              {item.quantity > 1 ? ` × ${item.quantity}` : ''}
                            </div>
                          ))}
                        </div>
                      ) : (
                        <span className="muted">Product details unavailable</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap">{dateTime(order.create_time, orders.data!.timezone)}</td>
                    <td className="text-xs">{order.status.replaceAll('_', ' ').toLowerCase()}</td>
                    <td className="num">{num(order.units)}</td>
                    <td className="num">{money(order.gmv, order.currency)}</td>
                  </tr>
                ))}
                {orders.data.orders.length === 0 && (
                  <tr><td colSpan={6} className="muted">No matching orders for this date.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
