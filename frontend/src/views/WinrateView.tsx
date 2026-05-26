import { useEffect, useMemo, useState } from 'react'
import { PixelLabel } from '../components/PixelLabel'
import { TeamCard } from '../components/TeamCard'
import { MonSlot } from '../components/MonSlot'
import { fetchGeneration, fetchRunMeta, fetchTimeline, decodeGenome } from '../lib/data'
import type { GenerationDetail, GenerationSummary, RunMeta, IndividualRecord } from '../lib/types'
import type { HashState } from '../lib/url-state'

interface Props {
  runId: string
  hash: HashState
  updateHash: (patch: Partial<HashState>) => void
}

export function WinrateView({ runId, hash, updateHash }: Props) {
  const [meta, setMeta] = useState<RunMeta | null>(null)
  const [timeline, setTimeline] = useState<GenerationSummary[] | null>(null)
  const [detail, setDetail] = useState<GenerationDetail | null>(null)
  const [detailMissing, setDetailMissing] = useState(false)

  const island = hash.island ?? 0
  const gen = hash.gen ?? 0

  useEffect(() => {
    fetchRunMeta(runId).then(setMeta)
    fetchTimeline(runId).then(setTimeline)
  }, [runId])

  useEffect(() => {
    setDetailMissing(false)
    setDetail(null)
    fetchGeneration(runId, island, gen).then((d) => {
      if (d === null) setDetailMissing(true)
      setDetail(d)
    })
  }, [runId, island, gen])

  const top10 = useMemo<IndividualRecord[]>(() => {
    if (!detail) return []
    return [...detail.individuals].sort((a, b) => b.fitness - a.fitness).slice(0, 10)
  }, [detail])

  const selectedHash = hash.team ?? top10[0]?.genome.genome_hash
  const selected = top10.find((r) => r.genome.genome_hash === selectedHash) ?? top10[0]
  const selectedDecoded = useMemo(() => {
    if (!selected) return null
    try { return decodeGenome(selected.genome.encoded) } catch { return null }
  }, [selected])

  const maxGen = timeline && timeline.length > 0 ? Math.max(...timeline.map((t) => t.generation)) : 0

  if (!meta) return <div className="text-slate-500 font-mono text-sm">loading...</div>

  return (
    <div className="flex flex-col gap-4 max-w-6xl">
      <header className="flex items-baseline justify-between">
        <PixelLabel className="text-accent-yellow" level="h2">▶ Per-Generation Winrate</PixelLabel>
        <div className="flex items-center gap-3 text-xs font-mono text-slate-400">
          <label className="flex items-center gap-2">
            island
            <select
              className="bg-base-700 text-slate-200 px-2 py-1 rounded"
              value={island}
              onChange={(e) => updateHash({ island: parseInt(e.target.value, 10), team: undefined })}
            >
              {Array.from({ length: meta.island_count }, (_, i) => i).map((i) => (
                <option key={i} value={i}>{i}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            gen
            <input
              type="range"
              min={0} max={maxGen}
              value={gen}
              onChange={(e) => updateHash({ gen: parseInt(e.target.value, 10), team: undefined })}
              className="accent-accent-red"
            />
            <span className="text-accent-yellow w-8">{gen}</span>
          </label>
        </div>
      </header>

      <p className="text-[11px] text-slate-400 leading-relaxed max-w-3xl">
        Top-10 teams of the selected (island, gen), ranked by fitness. Fitness = win-rate across all
        K sampled opponents in that generation. Click a row to inspect the 6-slot team
        (species/item/EV preset/moves). Items in red text mark known-irrational picks (e.g., kingdra
        with deepseatooth = legal; metagross with poisonbarb = effectively no-op vs steel-type carrier).
      </p>

      {detailMissing && (
        <div className="bg-base-900 rounded p-4 text-xs font-mono text-slate-500">
          Generation details missing (generations/island{island}_gen{gen}.json not found)
        </div>
      )}

      {detail && (
        <div className="grid grid-cols-[1.3fr_1fr] gap-4">
          <div>
            <PixelLabel className="text-slate-400 mb-2" level="h3">TOP-10 TEAMS</PixelLabel>
            <div className="flex flex-col gap-1.5">
              {top10.map((r, idx) => (
                <TeamCard key={r.genome.genome_hash}
                  rank={idx + 1} record={r}
                  selected={r.genome.genome_hash === selectedHash}
                  onSelect={() => updateHash({ team: r.genome.genome_hash })}
                />
              ))}
            </div>
          </div>

          <div>
            <PixelLabel className="text-slate-400 mb-2" level="h3">SELECTED · 6 SLOTS</PixelLabel>
            {selectedDecoded && (
              <div className="grid grid-cols-2 gap-2">
                {selectedDecoded.map((g, i) => <MonSlot key={i} gene={g} />)}
              </div>
            )}
            {!selectedDecoded && (
              <div className="text-xs text-slate-500 font-mono">cannot decode this team</div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
