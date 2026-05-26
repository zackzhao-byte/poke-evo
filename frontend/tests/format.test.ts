import { describe, it, expect } from 'vitest'
import { shortHash, pct, isoToLocal } from '../src/lib/format'

describe('format', () => {
  it('shortHash truncates to 8 hex', () => {
    expect(shortHash('a3f9b21c0d445566')).toBe('a3f9b21c')
    expect(shortHash('abc')).toBe('abc')
  })

  it('pct formats fraction to percent with 0/1 decimals', () => {
    expect(pct(0.756)).toBe('76%')
    expect(pct(0.756, 1)).toBe('75.6%')
    expect(pct(0)).toBe('0%')
    expect(pct(1)).toBe('100%')
  })

  it('isoToLocal returns YYYY-MM-DD HH:MM-style string', () => {
    const out = isoToLocal('2026-05-20T12:34:56+00:00')
    expect(out).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/)
  })
})
