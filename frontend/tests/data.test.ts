import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fetchRunsIndex, fetchRunMeta, fetchTimeline, fetchGeneration, _clearCache } from '../src/lib/data'

const sampleIndex = {
  runs_index_schema_version: '1.0',
  generated_at: '2026-05-20T00:00:00Z',
  runs: [{
    run_id: 'r1', label: 'r1', finished: true,
    started_at: '2026-05-20T00:00:00Z', finished_at: '2026-05-20T00:01:00Z',
    island_count: 1, n_generations: 1,
    has_analysis: false, has_replays: false,
  }],
}

describe('data', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    _clearCache()
  })

  it('fetchRunsIndex hits data/runs.index.json', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true, json: async () => sampleIndex,
    })
    vi.stubGlobal('fetch', fetchMock)
    const idx = await fetchRunsIndex()
    expect(fetchMock).toHaveBeenCalledWith('data/runs.index.json')
    expect(idx.runs.length).toBe(1)
  })

  it('caches identical requests', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true, json: async () => ({ schema_version: '1.0', run_id: 'r1' }),
    })
    vi.stubGlobal('fetch', fetchMock)
    await fetchRunMeta('r1')
    await fetchRunMeta('r1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('fetchTimeline parses JSONL line by line', async () => {
    const body = '{"island_id":0,"generation":0,"best_fitness":0.5,"mean_fitness":0.3,"std_fitness":0.1,"diversity_index":0.0,"archetype_histogram":{},"top_team_hashes":[],"hof_size_island":0,"hof_size_global":0,"wall_clock_seconds":1.0}\n{"island_id":0,"generation":1,"best_fitness":0.6,"mean_fitness":0.4,"std_fitness":0.1,"diversity_index":0.0,"archetype_histogram":{},"top_team_hashes":[],"hof_size_island":0,"hof_size_global":0,"wall_clock_seconds":1.0}\n'
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true, text: async () => body,
    }))
    const rows = await fetchTimeline('r1')
    expect(rows.length).toBe(2)
    expect(rows[1].best_fitness).toBe(0.6)
  })

  it('fetchGeneration returns null on 404', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 404 }))
    const detail = await fetchGeneration('r1', 0, 0)
    expect(detail).toBeNull()
  })
})
