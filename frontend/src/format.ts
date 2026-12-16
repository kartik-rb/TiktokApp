const NO_DECIMALS = new Set(['IDR', 'VND', 'JPY', 'KRW'])

export function money(v: number | null | undefined, currency: string, compact = false): string {
  if (v == null) return '–'
  return new Intl.NumberFormat(undefined, {
    style: 'currency',
    currency,
    notation: compact ? 'compact' : 'standard',
    maximumFractionDigits: compact ? 1 : NO_DECIMALS.has(currency) ? 0 : 2,
    minimumFractionDigits: 0,
  }).format(v)
}

export const num = (v: number | null | undefined) => (v == null ? '–' : new Intl.NumberFormat().format(v))

export function ago(iso: string | null, now: number = Date.now()): string {
  if (!iso) return 'never'
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000))
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.round(s / 60)}m ago`
  if (s < 86400) return `${Math.round(s / 3600)}h ago`
  return `${Math.round(s / 86400)}d ago`
}

export function dateTime(iso: string, timeZone?: string): string {
  return new Date(iso).toLocaleString(undefined, { timeZone, month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

const FLAGS: Record<string, string> = { ID: '🇮🇩', MY: '🇲🇾', SG: '🇸🇬', PH: '🇵🇭', TH: '🇹🇭', VN: '🇻🇳', US: '🇺🇸', GB: '🇬🇧', UK: '🇬🇧' }
export const flag = (region: string | null) => (region && FLAGS[region.toUpperCase()]) || '🏳️'
