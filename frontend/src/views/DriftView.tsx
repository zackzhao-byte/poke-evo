import { useEffect, useMemo, useState } from 'react'
import {
  LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid,
  ResponsiveContainer, AreaChart, Area, Legend, ReferenceLine,
} from 'recharts'
import { PixelLabel } from '../components/PixelLabel'
import {
  fetchAnalysis, fetchRunMeta, fetchTimeline,
} from '../lib/data'
import type {
  AnalysisJson, GenerationSummary, RunMeta,
} from '../lib/types'
import { archetypeColor, islandColor } from '../lib/colors'
import type { HashState } from '../lib/url-state'

interface Props {
  runId: string
  hash: HashState
  updateHash: (patch: Partial<HashState>) => void
}

interface RollingPoint {
  generation: number
  [k: string]: number | null
}

function rollingMean(values: Array<number | null>, win: number): Array<number | null> {
  if (win <= 1) return values
  const out: Array<number | null> = []
  for (let i = 0; i < values.length; i++) {
    const lo = Math.max(0, i - win + 1)
    const slice = values.slice(lo, i + 1).filter((v): v is number => v !== null)
    out.push(slice.length === 0 ? null : slice.reduce((a, b) => a + b, 0) / slice.length)
  }
  return out
}

export function DriftView({ runId, hash, updateHash }: Props) {
  const [timeline, setTimeline] = useState<GenerationSummary[] | null>(null)
  const [meta, setMeta] = useState<RunMeta | null>(null)
  const [analysis, setAnalysis] = useState<AnalysisJson | null>(null)
  const [enabledIslands, setEnabledIslands] = useState<Set<number>>(new Set())
  const [smooth, setSmooth] = useState<number>(1)

  useEffect(() => {
    fetchTimeline(runId).then(setTimeline)
    fetchRunMeta(runId).then((m) => {
      setMeta(m)
      setEnabledIslands(new Set(Array.from({ length: m.island_count }, (_, i) => i)))
    })
    fetchAnalysis(runId).then(setAnalysis)
  }, [runId])

  const fitnessData: RollingPoint[] = useMemo(() => {
    if (!timeline || !meta) return []
    const byKey = new Map<string, GenerationSummary>()
    for (const r of timeline) byKey.set(`${r.island_id}-${r.generation}`, r)
    const gens = Array.from(new Set(timeline.map((r) => r.generation))).sort((a, b) => a - b)
    const result: RollingPoint[] = gens.map((g) => ({ generation: g }))
    for (let i = 0; i < meta.island_count; i++) {
      const bestSeries = gens.map((g) => {
        const r = byKey.get(`${i}-${g}`)
        return r ? r.best_fitness : null
      })
      const meanSeries = gens.map((g) => {
        const r = byKey.get(`${i}-${g}`)
        return r ? r.mean_fitness : null
      })
      const bestSmoothed = rollingMean(bestSeries, smooth)
      const meanSmoothed = rollingMean(meanSeries, smooth)
      gens.forEach((_, idx) => {
        result[idx][`best_${i}`] = bestSmoothed[idx]
        result[idx][`mean_${i}`] = meanSmoothed[idx]
      })
    }
    return result
  }, [timeline, meta, smooth])

  const archetypeAreaData = useMemo(() => {
    if (!analysis) return null
    const byGen = analysis.by_generation
    const gens = Array.from(new Set(byGen.map((r) => r.generation))).sort((a, b) => a - b)
    const labels = analysis.archetype_catalog.map((c) => c.label)
    return {
      labels,
      rows: gens.map((g) => {
        const row: Record<string, number> & { generation: number } = { generation: g }
        let totalForGen = 0
        for (const r of byGen.filter((x) => x.generation === g)) {
          for (const [k, v] of Object.entries(r.archetype_histogram)) {
            row[k] = (row[k] ?? 0) + v
            totalForGen += v
          }
        }
        // 归一化为 0..1 占比
        for (const k of labels) {
          if (totalForGen > 0) row[k] = (row[k] ?? 0) / totalForGen
        }
        return row
      }),
    }
  }, [analysis])

  const hofBaseline = useMemo(() => {
    if (!analysis) return null
    const byGen = analysis.by_generation
    const gens = Array.from(new Set(byGen.map((r) => r.generation))).sort((a, b) => a - b)
    return gens.map((g) => {
      const rs = byGen.filter((x) => x.generation === g && x.hof_baseline_winrate != null)
      const vals = rs.map((r) => r.hof_baseline_winrate!)
      const mean = vals.length > 0 ? vals.reduce((a, b) => a + b, 0) / vals.length : null
      return { generation: g, hof_baseline: mean }
    })
  }, [analysis])

  if (!timeline || !meta) {
    return <div className="text-slate-500 font-mono text-sm">loading...</div>
  }

  return (
    <div className="flex flex-col gap-6 max-w-6xl">
      <header className="flex items-baseline justify-between">
        <PixelLabel className="text-accent-yellow" level="h2">▶ Metagame Drift</PixelLabel>
        <div className="flex items-center gap-4 text-xs font-mono text-slate-400">
          <label className="flex items-center gap-2">
            smooth
            <select
              className="bg-base-700 text-slate-200 px-2 py-1 rounded"
              value={smooth}
              onChange={(e) => setSmooth(parseInt(e.target.value, 10))}
            >
              <option value={1}>1</option>
              <option value={3}>3</option>
              <option value={5}>5</option>
            </select>
          </label>
          <div className="flex gap-1">
            {Array.from({ length: meta.island_count }, (_, i) => i).map((i) => (
              <button
                key={i}
                onClick={() => {
                  const next = new Set(enabledIslands)
                  if (next.has(i)) next.delete(i); else next.add(i)
                  setEnabledIslands(next)
                }}
                className={`px-2 py-1 rounded font-mono text-[10px] ${
                  enabledIslands.has(i)
                    ? 'border'
                    : 'border border-transparent opacity-30'
                }`}
                style={{
                  borderColor: enabledIslands.has(i) ? islandColor(i) : undefined,
                  color: islandColor(i),
                }}
              >
                Isle {i}
              </button>
            ))}
          </div>
        </div>
      </header>

      <section>
        <PixelLabel className="text-slate-400 mb-2" level="h3">FITNESS · BEST / MEAN</PixelLabel>
        <p className="text-[11px] text-slate-400 mb-2 leading-relaxed max-w-3xl">
          Per-island fitness across generations. <b>Fitness</b> = average win-rate of the individual
          across <code className="text-accent-yellow">K</code> sampled opponents drawn from
          <code className="text-accent-yellow"> population ∪ island_HoF ∪ global_HoF</code> (deduped),
          with <code className="text-accent-yellow">G</code> battles per pair. Solid = best of generation,
          dashed = population mean. This is a <i>relative</i> metric (vs current peers); for absolute
          strength see "HoF baseline winrate" below.
        </p>
        <div className="h-72 bg-base-900 rounded p-2">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={fitnessData} onClick={(e) => {
              if (e?.activeLabel !== undefined) {
                const gen = parseInt(String(e.activeLabel), 10)
                if (Number.isFinite(gen)) {
                  const firstEnabled = Array.from(enabledIslands)[0] ?? 0
                  updateHash({ view: 'winrate', island: firstEnabled, gen })
                }
              }
            }}>
              <CartesianGrid stroke="#1e293b" strokeDasharray="2 2" />
              <XAxis dataKey="generation" tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" />
              <YAxis tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" domain={[0, 1]} />
              <Tooltip
                contentStyle={{ background: '#0b1220', border: '1px solid #1e293b', fontSize: 11 }}
                labelStyle={{ color: '#ffcb05' }}
              />
              <Legend wrapperStyle={{ fontSize: 11, color: '#94a3b8' }} />
              {hash.gen !== undefined && (
                <ReferenceLine x={hash.gen} stroke="#ffcb05" strokeDasharray="4 2"
                  strokeOpacity={0.5} />
              )}
              {Array.from(enabledIslands).flatMap((i) => [
                <Line key={`b${i}`} type="monotone" dataKey={`best_${i}`}
                  stroke={islandColor(i)} strokeWidth={2} dot={false}
                  name={`best i${i}`} connectNulls />,
                <Line key={`m${i}`} type="monotone" dataKey={`mean_${i}`}
                  stroke={islandColor(i)} strokeWidth={1} strokeDasharray="3 3" dot={false}
                  name={`mean i${i}`} connectNulls />,
              ])}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section>
        <PixelLabel className="text-slate-400 mb-2" level="h3">ARCHETYPE DISTRIBUTION + HOF BASELINE</PixelLabel>
        <p className="text-[11px] text-slate-400 mb-2 leading-relaxed max-w-3xl">
          <b>Archetypes</b> are clusters of similar team compositions discovered post-hoc by k-means
          (k = 8) over the full historical population, distance = species-jaccard. Each gen's stacked
          area shows the fraction of population sitting in each archetype — convergence is visible as
          one band swallowing the rest. <br/>
          <b>HoF baseline winrate</b> (red line) is the cross-cache win-rate of each gen's
          top team vs a <i>frozen</i> baseline panel (2 teams × 4 islands = 8 reference teams snapshot
          once). Unlike fitness, this is an <i>absolute</i> strength signal not affected by population
          drift — monotonic upward = real arms-race progress.
        </p>
        {!archetypeAreaData && (
          <div className="bg-base-900 rounded p-4 text-xs font-mono text-slate-500">
            analysis.json missing — run <span className="text-accent-yellow">scripts/analyze_run.py {runId}</span> then re-export.
          </div>
        )}
        {archetypeAreaData && (
          <div className="h-64 bg-base-900 rounded p-2">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={archetypeAreaData.rows}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="2 2" />
                <XAxis dataKey="generation" tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" />
                <YAxis tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" domain={[0, 1]} />
                <Tooltip
                  contentStyle={{ background: '#0b1220', border: '1px solid #1e293b', fontSize: 11 }}
                  labelStyle={{ color: '#ffcb05' }}
                />
                <Legend wrapperStyle={{ fontSize: 11, color: '#94a3b8' }} />
                {archetypeAreaData.labels.map((label) => (
                  <Area key={label} type="monotone" dataKey={label} stackId="1"
                    stroke={archetypeColor(label)} fill={archetypeColor(label)} />
                ))}
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
        {hofBaseline && (
          <div className="h-32 bg-base-900 rounded p-2 mt-2">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={hofBaseline}>
                <CartesianGrid stroke="#1e293b" strokeDasharray="2 2" />
                <XAxis dataKey="generation" tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" />
                <YAxis tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" domain={[0, 1]} />
                <Tooltip
                  contentStyle={{ background: '#0b1220', border: '1px solid #1e293b', fontSize: 11 }}
                  labelStyle={{ color: '#ffcb05' }}
                />
                <Line type="monotone" dataKey="hof_baseline" stroke="#ee1515" strokeWidth={2} dot={false}
                  name="HoF baseline winrate" connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>
    </div>
  )
}
