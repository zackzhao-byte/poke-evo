export type ViewKey = 'drift' | 'winrate' | 'hof' | 'replay'

export interface HashState {
  run?: string
  view?: ViewKey
  island?: number
  gen?: number
  team?: string
  battle?: string
  event_idx?: number
}

const NUMERIC_KEYS = new Set<keyof HashState>(['island', 'gen', 'event_idx'])
const KNOWN_KEYS = new Set<string>([
  'run', 'view', 'island', 'gen', 'team', 'battle', 'event_idx',
])

export function parseHash(hash: string): HashState {
  const out: HashState = {}
  const body = hash.startsWith('#') ? hash.slice(1) : hash
  if (!body) return out
  for (const part of body.split('&')) {
    const eq = part.indexOf('=')
    if (eq < 0) continue
    const k = part.slice(0, eq)
    const v = part.slice(eq + 1)
    if (!KNOWN_KEYS.has(k)) continue
    if (NUMERIC_KEYS.has(k as keyof HashState)) {
      const n = parseInt(v, 10)
      if (Number.isFinite(n)) (out as Record<string, number>)[k] = n
    } else {
      ;(out as Record<string, string>)[k] = decodeURIComponent(v)
    }
  }
  return out
}

export function writeHash(state: HashState): string {
  const order: Array<keyof HashState> = [
    'run', 'view', 'island', 'gen', 'team', 'battle', 'event_idx',
  ]
  const parts: string[] = []
  for (const k of order) {
    const v = state[k]
    if (v === undefined || v === null) continue
    parts.push(`${k}=${typeof v === 'string' ? encodeURIComponent(v) : v}`)
  }
  return '#' + parts.join('&')
}
