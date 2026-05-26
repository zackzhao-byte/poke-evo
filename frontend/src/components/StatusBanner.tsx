interface Props {
  message: string
  variant?: 'warn' | 'info'
}

export function StatusBanner({ message, variant = 'warn' }: Props) {
  const color = variant === 'warn'
    ? 'bg-accent-yellow/15 text-accent-yellow border-accent-yellow/40'
    : 'bg-data-1/15 text-data-1 border-data-1/40'
  return (
    <div className={`px-3 py-1.5 text-xs font-mono border-b ${color}`}>
      ⚠ {message}
    </div>
  )
}
