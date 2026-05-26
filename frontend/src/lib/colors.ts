// Tailwind tokens in JS form (for Recharts which needs hex strings)
export const PALETTE = {
  baseBg: '#0f172a',
  baseDeep: '#0b1220',
  baseLine: '#1e293b',
  primary: '#ee1515',  // 精灵球红
  accent: '#ffcb05',   // 皮卡黄
  data: ['#3b82f6', '#10b981', '#a855f7', '#f97316', '#06b6d4', '#facc15', '#fb7185', '#84cc16'] as const,
} as const

export const ISLAND_COLORS = PALETTE.data
export const ARCHETYPE_COLORS = PALETTE.data

export function islandColor(islandId: number): string {
  return ISLAND_COLORS[islandId % ISLAND_COLORS.length]
}

export function archetypeColor(label: string): string {
  // labels are A0..A7; tail digit picks index
  const idx = parseInt(label.replace(/^A/, ''), 10)
  if (Number.isFinite(idx)) return ARCHETYPE_COLORS[idx % ARCHETYPE_COLORS.length]
  // fallback: hash the label
  let h = 0
  for (const c of label) h = (h * 31 + c.charCodeAt(0)) % ARCHETYPE_COLORS.length
  return ARCHETYPE_COLORS[h]
}
