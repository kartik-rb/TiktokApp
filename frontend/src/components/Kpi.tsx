interface Props {
  label: string
  value: string
  change: number | null
  compareLabel: string
  compareValue: string
}

export function Kpi({ label, value, change, compareLabel, compareValue }: Props) {
  const up = change != null && change > 0
  const down = change != null && change < 0
  return (
    <div className="card p-4">
      <div className="muted text-sm">{label}</div>
      <div className="mt-1 text-3xl font-semibold tracking-tight">{value}</div>
      <div className="mt-2 text-sm flex items-center gap-2 flex-wrap">
        {change == null ? (
          <span className="muted">– no comparison</span>
        ) : (
          <span style={{ color: up ? 'var(--good)' : down ? 'var(--critical)' : 'var(--text-secondary)' }} className="font-medium">
            {up ? '▲' : down ? '▼' : '■'} {Math.abs(change).toFixed(1)}%
          </span>
        )}
        <span className="muted">
          vs {compareLabel} ({compareValue})
        </span>
      </div>
    </div>
  )
}
