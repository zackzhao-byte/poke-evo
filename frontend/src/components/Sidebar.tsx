import type { RunMeta, RunsIndex } from '../lib/types'
import type { ViewKey } from '../lib/url-state'
import { PixelLabel } from './PixelLabel'
import { RunPicker } from './RunPicker'
import { ViewNav } from './ViewNav'

interface Props {
  runsIndex: RunsIndex | null
  currentRunId: string | undefined
  currentRunMeta: RunMeta | null
  currentView: ViewKey
  onPickRun: (runId: string) => void
  onPickView: (view: ViewKey) => void
}

// GA hyperparameters surfaced to the UI with hover tooltips explaining each.
// Native `title` attribute is enough — no JS tooltip library needed.
const GA_PARAM_TIPS: Array<{ key: string; label: string; tip: string }> = [
  { key: 'island_population_size', label: 'pop',
    tip: 'Population size per island. Each generation evaluates this many individuals per island.' },
  { key: 'n_generations', label: 'gens',
    tip: 'Total generations. Each generation = evaluate fitness + apply selection/crossover/mutation + (optional) migrate.' },
  { key: 'g_battles_per_pair', label: 'G',
    tip: 'Battles per opponent pair. Showdown is RNG-heavy (crit/miss/Metronome), so G > 1 reduces variance at the cost of compute. v4 used G=3.' },
  { key: 'n_opponents_from_population', label: 'K',
    tip: 'Opponents sampled per individual from the current population. Total opponents per indv ≈ K ∪ island_HoF ∪ global_HoF (deduped), so HoF growth automatically widens K over time.' },
  { key: 'elitism', label: 'elite',
    tip: 'Number of top individuals copied to the next generation unchanged (no mutation). Protects best-so-far from being lost to RNG.' },
  { key: 'migration_every_k', label: 'k_mig',
    tip: 'Migration interval in generations. Every k_mig generations, M migrants from each island ring-shift to the next island (i → (i+1) mod N).' },
  { key: 'migration_size_m', label: 'M',
    tip: 'Migrants per migration event per island (top-M by fitness sent to ring-next neighbor). Higher M = stronger gene flow, more homogenization.' },
  { key: 'hof_capacity_island', label: 'HoF/isle',
    tip: 'Island Hall of Fame capacity. Top elites preserved across generations and reused as recurring opponents (raising the floor for newcomers).' },
  { key: 'hof_capacity_global', label: 'HoF/glob',
    tip: 'Global (cross-island) Hall of Fame capacity. Best elites from any island; shared as opponents to all islands.' },
  { key: 'hof_jaccard_threshold', label: 'HoF jac',
    tip: 'Species-jaccard distance threshold for HoF admission. Candidates closer than this to any member are treated as same niche: only admitted if strictly stronger (in_niche_upgrade).' },
  { key: 'baseline_panel_per_island', label: 'base/isle',
    tip: 'Frozen baseline panel size per island (snapshot once at gen 0). Used to compute the absolute HoF baseline winrate metric.' },
  { key: 'g_baseline', label: 'G_base',
    tip: 'Battles per pair vs the baseline panel (separate from G). Often kept at 1 to limit compute since baseline is large.' },
  { key: 'pool_cap', label: 'pool',
    tip: 'Maximum species in the search pool. Smaller pool = faster convergence but limits ceiling (e.g. cap=28 cannot reach metagame coverage of cap=150).' },
  { key: 'seed_base', label: 'seed',
    tip: 'Master RNG seed. Same seed + same HEAD + same machine ≈ same initial population (deterministic up to non-deterministic Showdown battles).' },
  { key: 'battle_format', label: 'format',
    tip: 'Showdown battle format (gen3ou = Gen 3 OverUsed singles). Determines legal species, items, and clauses.' },
]

function GAParams({ config }: { config: Record<string, unknown> }) {
  return (
    <div className="mt-1 grid grid-cols-2 gap-x-2 gap-y-0.5">
      {GA_PARAM_TIPS.map((p) => {
        const v = config?.[p.key]
        if (v === undefined || v === null) return null
        return (
          <div key={p.key} title={p.tip} className="cursor-help truncate">
            {p.label}: <span className="text-slate-300">{String(v)}</span>
          </div>
        )
      })}
    </div>
  )
}

export function Sidebar(props: Props) {
  const meta = props.currentRunMeta
  return (
    <aside className="w-64 bg-base-900 border-r-2 border-base-700 flex flex-col">
      <div className="px-4 py-4 border-b-2 border-accent-red">
        <PixelLabel className="text-accent-yellow" level="h1">▶ POKE-EVO</PixelLabel>
      </div>

      <div className="px-4 py-4 border-b border-base-700">
        <PixelLabel className="text-accent-yellow mb-2" level="h3">RUN</PixelLabel>
        <RunPicker
          index={props.runsIndex}
          currentRunId={props.currentRunId}
          onSelect={props.onPickRun}
        />
        {meta && (
          <div className="mt-3 text-[10px] font-mono text-slate-500 leading-snug">
            <div>islands: <span className="text-slate-300">{meta.island_count}</span></div>
            <div>started: <span className="text-slate-300">{meta.started_at.slice(0, 16)}</span></div>
            <div>finished: <span className="text-slate-300">{meta.finished_at?.slice(0, 16) ?? '—'}</span></div>
            {meta.git_head && (
              <div>git: <span className="text-slate-300">{meta.git_head.slice(0, 8)}</span></div>
            )}
            <div className="mt-2 pt-2 border-t border-base-700 text-slate-600">GA params (hover for tip)</div>
            <GAParams config={meta.config} />
          </div>
        )}
      </div>

      <div className="px-4 py-4 flex-1">
        <PixelLabel className="text-accent-yellow mb-2" level="h3">VIEWS</PixelLabel>
        <ViewNav current={props.currentView} onSelect={props.onPickView} />
      </div>
    </aside>
  )
}
