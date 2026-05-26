interface Props {
  hpPct: number  // 0..1
  label?: string
  width?: number  // 字符宽度,默认 10
}

export function HpBar({ hpPct, label, width = 10 }: Props) {
  const clamped = Math.max(0, Math.min(1, hpPct))
  const filled = Math.round(clamped * width)
  const blocks = '█'.repeat(filled) + '░'.repeat(width - filled)
  const color = clamped > 0.5 ? '#10b981' : clamped > 0.2 ? '#ffcb05' : '#ee1515'
  return (
    <span className="font-mono text-xs">
      {label && <span className="text-slate-400 mr-2">{label}</span>}
      <span style={{ color }}>{blocks}</span>
      <span className="text-slate-500 ml-2">{Math.round(clamped * 100)}%</span>
    </span>
  )
}
