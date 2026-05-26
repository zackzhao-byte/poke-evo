// Mirrors pokeevo.persistence.schema (v1.0) — field names are contract.
// Keep this file in sync; tests/test_ts_schema_in_sync.py guards this.

export interface RunMeta {
  schema_version: string
  run_id: string
  started_at: string
  finished_at: string | null
  config: Record<string, unknown>
  seeds: Record<string, number>
  island_count: number
  git_head: string | null
  status: string
}

export interface GenomeRef {
  genome_hash: string
  encoded: string
}

export interface GenerationSummary {
  island_id: number
  generation: number
  best_fitness: number
  mean_fitness: number
  std_fitness: number
  diversity_index: number
  archetype_histogram: Record<string, number>
  top_team_hashes: string[]
  hof_size_island: number
  hof_size_global: number
  wall_clock_seconds: number
}

export interface IndividualRecord {
  genome: GenomeRef
  fitness: number
  win_rate: number
  opponent_hashes: string[]
  wins_vs: Record<string, number>
}

export interface GenerationDetail {
  island_id: number
  generation: number
  individuals: IndividualRecord[]
  sparse_winrate_matrix: Array<[string, string, number, number]>
}

export interface HallOfFameEvent {
  timestamp: string
  event: 'add' | 'evict'
  scope: 'island' | 'global'
  island_id: number | null
  generation: number
  genome: GenomeRef
  reason: string
}

export interface MigrationEvent {
  timestamp: string
  generation: number
  from_island: number
  to_island: number
  migrant: GenomeRef
  replaced: GenomeRef | null
  reevaluated_fitness: number | null
}

// Step 7 analysis schema
export interface ArchetypeCatalogEntry {
  label: string
  exemplar_hash: string
  exemplar_species: string[]
  size_at_fit: number
}

export interface AnalysisByGeneration {
  island_id: number
  generation: number
  best_fitness: number
  mean_fitness: number
  diversity_index: number
  archetype_histogram: Record<string, number>
  hof_baseline_winrate: number | null
}

export interface IntransitivityExample {
  generation_triplet: [number, number, number]
  hashes: [string, string, string]
}

export interface AnalysisJson {
  analysis_schema_version: string
  run_id: string
  generated_at: string
  config: Record<string, unknown>
  archetype_catalog: ArchetypeCatalogEntry[]
  by_generation: AnalysisByGeneration[]
  intransitivity: {
    step: number
    triplets_checked: number
    triplets_skipped_cache_miss: number
    triplets_rps: number
    examples: IntransitivityExample[]
  }
}

// Step 8 frontend index
export interface RunsIndexEntry {
  run_id: string
  label: string
  finished: boolean
  started_at: string
  finished_at: string | null
  island_count: number
  n_generations: number
  has_analysis: boolean
  has_replays: boolean
}

export interface RunsIndex {
  runs_index_schema_version: string
  generated_at: string
  runs: RunsIndexEntry[]
}

// Decoded genome (browser-side decode of GenomeRef.encoded)
export interface Gene {
  species: string
  moves: string[]
  item: string
  ev_preset: string
}
