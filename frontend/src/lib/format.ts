export function shortHash(h: string): string {
  return h.length > 8 ? h.slice(0, 8) : h
}

export function pct(fraction: number, decimals: number = 0): string {
  const v = fraction * 100
  return decimals === 0 ? `${Math.round(v)}%` : `${v.toFixed(decimals)}%`
}

export function isoToLocal(iso: string): string {
  const d = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
