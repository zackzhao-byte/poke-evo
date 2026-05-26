import { describe, it, expect } from 'vitest'
import { parseHash, writeHash, type HashState } from '../src/lib/url-state'

describe('url-state', () => {
  it('parses empty hash to empty state', () => {
    expect(parseHash('')).toEqual({})
    expect(parseHash('#')).toEqual({})
  })

  it('parses simple key/value', () => {
    expect(parseHash('#run=abc123&view=drift')).toEqual({
      run: 'abc123', view: 'drift',
    })
  })

  it('parses numeric fields', () => {
    expect(parseHash('#run=x&island=2&gen=15')).toEqual({
      run: 'x', island: 2, gen: 15,
    })
  })

  it('ignores unknown keys', () => {
    expect(parseHash('#run=x&unknown=1')).toEqual({ run: 'x' })
  })

  it('writes state to hash string', () => {
    const s: HashState = { run: 'r1', view: 'winrate', island: 0, gen: 12 }
    expect(writeHash(s)).toBe('#run=r1&view=winrate&island=0&gen=12')
  })

  it('skips undefined fields in writeHash', () => {
    expect(writeHash({ run: 'r1', view: 'drift' })).toBe('#run=r1&view=drift')
  })

  it('round-trips', () => {
    const s: HashState = { run: 'r1', view: 'replay', battle: 'b42' }
    expect(parseHash(writeHash(s))).toEqual(s)
  })
})
