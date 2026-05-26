import { useEffect, useMemo, useState } from 'react'
import { PixelLabel } from '../components/PixelLabel'
import { MonSlot } from '../components/MonSlot'
import {
  fetchGlobalHof, fetchIslandHof, fetchRunMeta, fetchTimeline, decodeGenome,
  fetchReplayIndex,
} from '../lib/data'
import type { HallOfFameEvent, RunMeta, GenerationSummary } from '../lib/types'
import { islandColor, PALETTE } from '../lib/colors'
import { shortHash } from '../lib/format'
import type { HashState } from '../lib/url-state'

interface Props {
  runId: string
  hash: HashState
  updateHash: (patch: Partial<HashState>) => void
}

interface LaneEvent {
  event: HallOfFameEvent
  scope: 'global' | 'island'
  laneId: string
}

export function HofView({ runId, hash, updateHash }: Props) {
  const [meta, setMeta] = useState<RunMeta | null>(null)
  const [timeline, setTimeline] = useState<GenerationSummary[] | null>(null)
  const [globalEvents, setGlobalEvents] = useState<HallOfFameEvent[]>([])
  const [islandEvents, setIslandEvents] = useState<Map<number, HallOfFameEvent[]>>(new Map())
  const [replayStems, setReplayStems] = useState<string[]>([])

  useEffect(() => {
    let cancelled = false
    fetchReplayIndex(runId).then((s) => { if (!cancelled) setReplayStems(s) })
    return () => { cancelled = true }
  }, [runId])

  useEffect(() => {
    let cancelled = false
    fetchRunMeta(runId).then(async (m) => {
      if (cancelled) return
      setMeta(m)
      const ge = await fetchGlobalHof(runId)
      if (cancelled) return
      setGlobalEvents(ge)
      const islMap = new Map<number, HallOfFameEvent[]>()
      for (let i = 0; i < m.island_count; i++) {
        islMap.set(i, await fetchIslandHof(runId, i))
      }
      if (cancelled) return
      setIslandEvents(islMap)
    })
    fetchTimeline(runId).then((t) => { if (!cancelled) setTimeline(t) })
    return () => { cancelled = true }
  }, [runId])

  const maxGen = useMemo(() => {
    if (!timeline || timeline.length === 0) return 0
    return Math.max(...timeline.map((t) => t.generation), 0)
  }, [timeline])

  const lanes = useMemo<Array<{ id: string; label: string; color: string; events: HallOfFameEvent[] }>>(() => {
    if (!meta) return []
    const out: Array<{ id: string; label: string; color: string; events: HallOfFameEvent[] }> = [
      { id: 'global', label: 'GLOBAL', color: PALETTE.primary, events: globalEvents },
    ]
    for (let i = 0; i < meta.island_count; i++) {
      out.push({
        id: `island_${i}`, label: `ISLAND ${i}`, color: islandColor(i),
        events: islandEvents.get(i) ?? [],
      })
    }
    return out
  }, [meta, globalEvents, islandEvents])

  const allEvents: LaneEvent[] = useMemo(() => {
    const out: LaneEvent[] = []
    for (const lane of lanes) {
      for (const e of lane.events) {
        out.push({
          event: e,
          scope: lane.id === 'global' ? 'global' : 'island',
          laneId: lane.id,
        })
      }
    }
    return out
  }, [lanes])

  const selectedIdx = hash.event_idx ?? -1
  const selectedEvent = allEvents[selectedIdx] ?? null

  // 一个 swimlane 点 = (laneId, generation) 一组事件;点击展开同代所有事件
  const selectedGroup = useMemo<LaneEvent[]>(() => {
    if (!selectedEvent) return []
    const { laneId } = selectedEvent
    const gen = selectedEvent.event.generation
    return allEvents.filter((x) => x.laneId === laneId && x.event.generation === gen)
  }, [selectedEvent, allEvents])

  // 给一个 HoF event 找它对应的 replay stem(如果是 island add 事件)
  function findReplayStem(ev: HallOfFameEvent): string | null {
    if (ev.event !== 'add' || ev.scope !== 'island' || ev.island_id === null) return null
    const hash8 = ev.genome.genome_hash.slice(0, 8)
    const prefix = `gen${ev.generation}_island${ev.island_id}_`
    return replayStems.find((s) => s.startsWith(prefix) && s.includes(hash8)) ?? null
  }

  if (!meta) return <div className="text-slate-500 font-mono text-sm">loading...</div>

  return (
    <div className="flex flex-col gap-4 max-w-6xl">
      <header>
        <PixelLabel className="text-accent-yellow" level="h2">▶ Hall of Fame Lineage</PixelLabel>
        <p className="text-[11px] text-slate-400 mt-2 leading-relaxed max-w-3xl">
          Each lane shows the admit/evict timeline of one HoF (per-island capacity = 4 elites, plus a
          cross-island GLOBAL HoF with capacity 4). At every generation the island's top-1 candidate
          is offered to the local HoF; admission requires{' '}
          <span className="text-accent-yellow">fitness ≥ threshold</span> AND species-jaccard distance
          ≥ 0.34 vs all existing members. When the niche is occupied, a strictly stronger candidate
          replaces the closest member (<code className="text-accent-yellow">in_niche_upgrade</code>);
          when the HoF is full, the weakest member is evicted (<code className="text-accent-yellow">evicted_by</code>).
          GLOBAL HoF fills in gen 0 from 4 islands at once, so the bar starts with ×4 stacked events.
        </p>
      </header>

      <section>
        <PixelLabel className="text-slate-400 mb-3" level="h3">SWIMLANE TIMELINE</PixelLabel>
        <div className="flex flex-col gap-2">
          {lanes.map((lane) => (
            <div key={lane.id} className="flex items-center gap-3 font-mono text-[10px]">
              <span className="w-20 text-right" style={{ color: lane.color }}>{lane.label}</span>
              <div className="flex-1 relative h-6 bg-base-700 rounded">
                {(() => {
                  // 按 generation 分组,每代一个堆叠点(同代多事件共用一个点位)。
                  // 配对/批量 admit 是常态(global gen0 一次性 4 add 满载、岛的
                  // evict+add 配对换血),不再横向 fan-out 显得乱;改用右上角 ×N 徽章
                  // 标注事件数,点击展开同代全部事件到下方"SELECTED EVENT"详情面板。
                  const byGen = new Map<number, typeof lane.events>()
                  for (const ev of lane.events) {
                    if (!byGen.has(ev.generation)) byGen.set(ev.generation, [])
                    byGen.get(ev.generation)!.push(ev)
                  }
                  return Array.from(byGen.entries()).map(([gen, peers]) => {
                    const firstFlatIdx = allEvents.findIndex((x) => x.event === peers[0])
                    const xPct = maxGen > 0 ? (gen / maxGen) * 100 : 0
                    const hasAdd = peers.some((e) => e.event === 'add')
                    const isSelected = selectedEvent !== null
                      && selectedEvent.laneId === lane.id
                      && selectedEvent.event.generation === gen
                    return (
                      <div
                        key={`${lane.id}_g${gen}`}
                        className="absolute"
                        style={{ left: `calc(${xPct}% - 6px)`, top: '4px' }}
                      >
                        <button
                          onClick={() => updateHash({ event_idx: firstFlatIdx })}
                          title={`gen ${gen} · ${peers.length} event(s) (${peers.map((e) => e.event).join('/')})`}
                          className={`block w-3 h-4 rounded-sm transition-transform ${
                            isSelected ? 'scale-150 ring-2 ring-accent-yellow z-10' : ''
                          }`}
                          style={{
                            background: hasAdd ? lane.color : 'transparent',
                            border: hasAdd ? 'none' : '2px solid #94a3b8',
                          }}
                        />
                        {peers.length > 1 && (
                          <span
                            className="absolute -top-2 -right-2 text-[8px] text-accent-yellow font-bold leading-none px-0.5 rounded bg-base-900"
                            style={{ pointerEvents: 'none' }}
                          >
                            ×{peers.length}
                          </span>
                        )}
                      </div>
                    )
                  })
                })()}
              </div>
            </div>
          ))}
        </div>
        <div className="mt-3 font-mono text-[10px] text-slate-500 flex gap-4 flex-wrap">
          <span><span className="inline-block w-3 h-3 mr-1 align-middle bg-slate-400"/>gen with add = lane color, filled</span>
          <span><span className="inline-block w-3 h-3 border-2 border-slate-400 mr-1 align-middle"/>evict-only gen = hollow gray</span>
          <span><span className="text-accent-yellow font-bold">×N</span> = N events in that gen (click to expand)</span>
          <span className="ml-auto">x-axis: 0 .. {maxGen} gen</span>
        </div>
      </section>

      <section>
        <PixelLabel className="text-slate-400 mb-2" level="h3">SELECTED EVENT</PixelLabel>
        {!selectedEvent && (
          <div className="bg-base-900 rounded p-4 text-xs font-mono text-slate-500">
            Click any swimlane point to view details. ×N gens expand all N events simultaneously.
          </div>
        )}
        {selectedEvent && (
          <div className="flex flex-col gap-3">
            <div className="text-xs font-mono text-slate-400">
              gen <span className="text-accent-yellow font-bold">{selectedEvent.event.generation}</span>
              {' · '}
              lane <span className="text-accent-yellow font-bold">{selectedEvent.laneId}</span>
              {' · '}
              <span className="text-accent-yellow font-bold">{selectedGroup.length}</span> event(s)
            </div>
            {selectedGroup.map((g, gi) => {
              let decoded
              try { decoded = decodeGenome(g.event.genome.encoded) } catch { decoded = null }
              const stem = findReplayStem(g.event)
              const isEvict = g.event.event === 'evict'
              return (
                <div
                  key={gi}
                  className={`rounded p-3 text-xs font-mono ${
                    isEvict ? 'bg-base-900 border border-slate-700' : 'bg-base-900 border border-accent-yellow/30'
                  }`}
                >
                  <div className="grid grid-cols-2 gap-2 mb-3 text-slate-300">
                    <div>
                      event: <span className={isEvict ? 'text-slate-400' : 'text-accent-yellow'}>{g.event.event}</span>
                    </div>
                    <div>scope: <span className="text-accent-yellow">{g.event.scope}</span></div>
                    {g.event.island_id !== null && (
                      <div>island: <span className="text-accent-yellow">{g.event.island_id}</span></div>
                    )}
                    <div>hash: <span className="text-accent-yellow">{shortHash(g.event.genome.genome_hash)}</span></div>
                    <div className="col-span-2">reason: <span className="text-slate-400">{g.event.reason}</span></div>
                  </div>
                  {stem && (
                    <button
                      onClick={() => updateHash({ view: 'replay', battle: stem })}
                      className="mb-3 px-3 py-1.5 bg-accent-red text-white rounded font-mono text-xs hover:opacity-90"
                    >
                      ▶ Watch admission battle replay
                    </button>
                  )}
                  {decoded && (
                    <div className="grid grid-cols-3 gap-2">
                      {decoded.map((slot, i) => <MonSlot key={i} gene={slot} compact />)}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </section>
    </div>
  )
}
