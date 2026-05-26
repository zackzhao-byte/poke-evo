export type ReplayEvent =
  | { type: 'move'; actor: string; move: string; target?: string }
  | { type: 'switch'; actor: string; species: string; hpPct?: number }
  | { type: 'damage'; target: string; hpPct: number }
  | { type: 'heal'; target: string; hpPct: number }
  | { type: 'status'; target: string; status: string }
  | { type: 'faint'; target: string }
  | { type: 'weather'; weather: string }
  | { type: 'immune'; target: string; reason?: string }
  | { type: 'win'; winner: string }
  | { type: 'tie' }
  | { type: 'other'; tag: string; raw: string }

export interface Turn {
  turn: number
  events: ReplayEvent[]
}

export interface ParsedReplay {
  turns: Turn[]
  winner: string | null
  isTie: boolean
  error?: string
}

function parseHpToken(token: string | undefined): number | undefined {
  if (!token) return undefined
  if (token.includes('fnt')) return 0
  if (token.includes('%')) {
    const v = parseFloat(token)
    return Number.isFinite(v) ? v / 100 : undefined
  }
  const m = token.match(/^(\d+)\s*\/\s*(\d+)/)
  if (m) {
    const cur = parseInt(m[1], 10)
    const max = parseInt(m[2], 10)
    if (max > 0) return cur / max
  }
  return undefined
}

function parseLine(raw: string): { tag: string; parts: string[] } | null {
  if (!raw.startsWith('|')) return null
  const parts = raw.split('|')
  if (parts.length < 2) return null
  return { tag: parts[1], parts }
}

export function parseReplay(text: string): ParsedReplay {
  const turns: Turn[] = []
  let current: Turn | null = null
  let winner: string | null = null
  let isTie = false

  const ensureTurn = (): Turn => {
    if (current === null) {
      current = { turn: 0, events: [] }
      turns.push(current)
    }
    return current
  }

  try {
    for (const line of text.split('\n')) {
      const parsed = parseLine(line)
      if (parsed === null) continue
      const { tag, parts } = parsed

      switch (tag) {
        case 'turn': {
          const n = parseInt(parts[2] ?? '', 10)
          current = { turn: Number.isFinite(n) ? n : 0, events: [] }
          turns.push(current)
          break
        }
        case 'move': {
          ensureTurn().events.push({
            type: 'move', actor: parts[2], move: parts[3], target: parts[4],
          })
          break
        }
        case 'switch':
        case 'drag': {
          const speciesDetail = parts[3] ?? ''
          const species = speciesDetail.split(',')[0].trim()
          ensureTurn().events.push({
            type: 'switch', actor: parts[2], species,
            hpPct: parseHpToken(parts[4]),
          })
          break
        }
        case '-damage': {
          const hp = parseHpToken(parts[3])
          if (hp !== undefined) {
            ensureTurn().events.push({ type: 'damage', target: parts[2], hpPct: hp })
          }
          break
        }
        case '-heal': {
          const hp = parseHpToken(parts[3])
          if (hp !== undefined) {
            ensureTurn().events.push({ type: 'heal', target: parts[2], hpPct: hp })
          }
          break
        }
        case '-status': {
          ensureTurn().events.push({
            type: 'status', target: parts[2], status: parts[3] ?? '',
          })
          break
        }
        case 'faint': {
          ensureTurn().events.push({ type: 'faint', target: parts[2] })
          break
        }
        case '-weather':
        case 'weather': {
          ensureTurn().events.push({ type: 'weather', weather: parts[2] ?? '' })
          break
        }
        case '-immune': {
          ensureTurn().events.push({
            type: 'immune', target: parts[2], reason: parts[3],
          })
          break
        }
        case 'win': {
          winner = parts[2] ?? null
          ensureTurn().events.push({ type: 'win', winner: parts[2] ?? '' })
          break
        }
        case 'tie': {
          isTie = true
          ensureTurn().events.push({ type: 'tie' })
          break
        }
        default:
          break
      }
    }
    // 只可能存在一个 turn 0 占位(ensureTurn 一次性创建);若有,合并到 turn 1 之前作为 pre-game 事件。
    if (turns.length > 1 && turns[0].turn === 0) {
      const head = turns.shift()!
      if (head.events.length) {
        turns[0].events = [...head.events, ...turns[0].events]
      }
    }
    return { turns, winner, isTie }
  } catch (exc) {
    return { turns, winner, isTie, error: String(exc) }
  }
}
