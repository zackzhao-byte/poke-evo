import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseReplay } from '../src/lib/replay-parser'

const __dirname = dirname(fileURLToPath(import.meta.url))
const fixture = readFileSync(
  join(__dirname, 'fixtures/sample-battle.log'),
  'utf-8',
)

describe('replay-parser', () => {
  it('parses sample log without throwing', () => {
    const parsed = parseReplay(fixture)
    expect(parsed.error).toBeUndefined()
    expect(parsed.turns.length).toBeGreaterThan(0)
  })

  it('exposes winner', () => {
    const { winner } = parseReplay(fixture)
    expect(winner).toBe('TestA')
  })

  it('records turn count and starts at turn 1', () => {
    const { turns } = parseReplay(fixture)
    expect(turns[0].turn).toBe(1)
    expect(turns[turns.length - 1].turn).toBe(3)
  })

  it('captures move events', () => {
    const { turns } = parseReplay(fixture)
    const turn1Moves = turns[0].events.filter((e) => e.type === 'move')
    expect(turn1Moves.length).toBe(2)
    expect(turn1Moves[0]).toMatchObject({
      type: 'move', actor: 'p1a: Salamence', move: 'Earthquake',
    })
  })

  it('captures damage as percentage of max HP', () => {
    const { turns } = parseReplay(fixture)
    const dmg = turns[0].events.find((e) => e.type === 'damage')!
    expect(dmg).toMatchObject({ type: 'damage' })
    expect((dmg as { type: 'damage'; target: string; hpPct: number }).target).toBe('p2a: Metagross')
    expect((dmg as { type: 'damage'; target: string; hpPct: number }).hpPct).toBeCloseTo(180 / 320, 2)
  })

  it('handles faint tag', () => {
    const { turns } = parseReplay(fixture)
    const last = turns[turns.length - 1]
    expect(last.events.some((e) => e.type === 'faint')).toBe(true)
  })

  it('skips unknown tags as forward-compat', () => {
    const log = '|init|battle\n|turn|1\n|-some-future-tag|x|y\n|win|A'
    const { error, winner } = parseReplay(log)
    expect(error).toBeUndefined()
    expect(winner).toBe('A')
  })

  it('handles empty replay text', () => {
    const { turns, winner, isTie, error } = parseReplay('')
    expect(error).toBeUndefined()
    expect(turns).toEqual([])
    expect(winner).toBeNull()
    expect(isTie).toBe(false)
  })

  it('handles tie tag', () => {
    const log = '|init|battle\n|turn|1\n|move|p1a: X|Struggle|p2a: Y\n|tie'
    const { winner, isTie, error } = parseReplay(log)
    expect(error).toBeUndefined()
    expect(isTie).toBe(true)
    expect(winner).toBeNull()
  })
})
