import type {
  RunsIndex, RunMeta, GenerationSummary, GenerationDetail,
  HallOfFameEvent, MigrationEvent, AnalysisJson, Gene,
} from './types'

// 简单 in-memory 缓存:同一 url 二次调用复用 Promise
const cache = new Map<string, Promise<unknown>>()

function memoFetch<T>(url: string, fn: (r: Response) => Promise<T>): Promise<T> {
  const existing = cache.get(url) as Promise<T> | undefined
  if (existing) return existing
  const p = fetch(url).then(async (r) => {
    if (!r.ok) throw new Error(`fetch ${url}: ${r.status}`)
    return fn(r)
  })
  cache.set(url, p)
  return p
}

function nullableFetch<T>(url: string, fn: (r: Response) => Promise<T>): Promise<T | null> {
  return fetch(url).then(async (r) => {
    if (r.status === 404) return null
    if (!r.ok) throw new Error(`fetch ${url}: ${r.status}`)
    return fn(r)
  })
}

const BASE = 'data'

export async function fetchRunsIndex(): Promise<RunsIndex> {
  return memoFetch(`${BASE}/runs.index.json`, (r) => r.json() as Promise<RunsIndex>)
}

export async function fetchRunMeta(runId: string): Promise<RunMeta> {
  return memoFetch(`${BASE}/runs/${runId}/meta.json`, (r) => r.json() as Promise<RunMeta>)
}

async function fetchJsonl<T>(url: string): Promise<T[]> {
  return memoFetch(url, async (r) => {
    const text = await r.text()
    return text.split('\n').filter(Boolean).map((line) => JSON.parse(line) as T)
  })
}

export async function fetchTimeline(runId: string): Promise<GenerationSummary[]> {
  return fetchJsonl<GenerationSummary>(`${BASE}/runs/${runId}/timeline.jsonl`)
}

export async function fetchGeneration(
  runId: string, islandId: number, generation: number,
): Promise<GenerationDetail | null> {
  return nullableFetch(
    `${BASE}/runs/${runId}/generations/island${islandId}_gen${generation}.json`,
    (r) => r.json() as Promise<GenerationDetail>,
  )
}

export async function fetchIslandHof(
  runId: string, islandId: number,
): Promise<HallOfFameEvent[]> {
  return fetchJsonl<HallOfFameEvent>(`${BASE}/runs/${runId}/halloffame/island${islandId}.jsonl`)
    .catch((e) => {
      console.warn(`fetchIslandHof(${runId}, ${islandId}) failed:`, e)
      return []
    })
}

export async function fetchGlobalHof(runId: string): Promise<HallOfFameEvent[]> {
  return fetchJsonl<HallOfFameEvent>(`${BASE}/runs/${runId}/halloffame/global.jsonl`)
    .catch((e) => {
      console.warn(`fetchGlobalHof(${runId}) failed:`, e)
      return []
    })
}

export async function fetchMigrations(runId: string): Promise<MigrationEvent[]> {
  return fetchJsonl<MigrationEvent>(`${BASE}/runs/${runId}/migrations.jsonl`)
    .catch((e) => {
      console.warn(`fetchMigrations(${runId}) failed:`, e)
      return []
    })
}

export async function fetchAnalysis(runId: string): Promise<AnalysisJson | null> {
  return nullableFetch(
    `${BASE}/runs/${runId}/analysis/analysis.json`,
    (r) => r.json() as Promise<AnalysisJson>,
  )
}

export async function fetchReplay(
  runId: string, battleId: string,
): Promise<string | null> {
  return nullableFetch(
    `${BASE}/runs/${runId}/replays/${battleId}.log`,
    (r) => r.text(),
  )
}

export async function fetchReplayIndex(runId: string): Promise<string[]> {
  return nullableFetch(
    `${BASE}/runs/${runId}/replays/index.json`,
    (r) => r.json() as Promise<string[]>,
  ).then((v) => v ?? [])
}

// Genome decode (mirrors pokeevo.persistence.codec.decode_genome_ref)
export function decodeGenome(encoded: string): Gene[] {
  const json = atob(encoded)
  const payload = JSON.parse(json) as Array<[string, string[], string, string]>
  return payload.map(([species, moves, item, ev_preset]) => ({
    species, moves, item, ev_preset,
  }))
}

// test helper
export function _clearCache(): void {
  cache.clear()
}
