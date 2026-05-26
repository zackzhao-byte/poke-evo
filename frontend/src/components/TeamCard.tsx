import { useMemo } from 'react'
import type { IndividualRecord } from '../lib/types'
import { decodeGenome } from '../lib/data'
import { shortHash, pct } from '../lib/format'
import { archetypeColor } from '../lib/colors'

interface Props {
  rank: number
  record: IndividualRecord
  archetypeLabel?: string
  selected?: boolean
  onSelect?: () => void
}

export function TeamCard({ rank, record, archetypeLabel, selected, onSelect }: Props) {
  const decoded = useMemo(() => {
    try { return decodeGenome(record.genome.encoded) } catch { return null }
  }, [record.genome.encoded])
  const color = archetypeLabel ? archetypeColor(archetypeLabel) : '#94a3b8'
  return (
    <button
      onClick={onSelect}
      className={`w-full text-left bg-base-700 rounded px-3 py-2 flex items-center justify-between font-mono text-xs border-l-4 ${
        selected ? 'ring-2 ring-accent-red bg-base-700/70' : ''
      }`}
      style={{ borderLeftColor: color }}
    >
      <div className="flex flex-col gap-0.5 min-w-0">
        <div className="flex items-center gap-2">
          <span className="text-accent-yellow font-bold">#{rank}</span>
          <span className="text-slate-400">{shortHash(record.genome.genome_hash)}</span>
          {archetypeLabel && <span className="text-[10px] text-slate-500">· {archetypeLabel}</span>}
        </div>
        <div className="text-[10px] text-slate-500 truncate">
          {decoded ? decoded.map((g) => g.species).join(' · ') : 'decode error'}
        </div>
      </div>
      <span className="text-accent-yellow text-sm">{pct(record.fitness, 2)}</span>
    </button>
  )
}
