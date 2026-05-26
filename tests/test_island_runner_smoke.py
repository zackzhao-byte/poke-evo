"""模块 F —— IslandRunner 端到端 smoke(起 Showdown,3 代 × 6 个体 × G=1)。"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval import ShowdownServer
from pokeevo.eval.cache import BattleCache
from pokeevo.ga.params import GAParams
from pokeevo.ga.random_init import random_population
from pokeevo.island import HallOfFame, IslandConfig, IslandRunner
from pokeevo.persistence import (
    EvolutionLogWriter, RunMeta, SCHEMA_VERSION, generate_run_id,
    iter_timeline, load_generation_detail, iter_hof_events,
)

SHOWDOWN_EXEC = (
    Path(__file__).resolve().parents[1] / "vendor" / "pokemon-showdown"
    / "pokemon-showdown"
)


def _shrink_pool(pool: Gen3Pool, keep_n: int = 12) -> Gen3Pool:
    """裁剪物种池到 keep_n 只,smoke test 用,缩小搜索空间 + 加快收敛。"""
    species_ids = pool.species_ids()[:keep_n]
    species_dict = {sid: pool.get_species(sid) for sid in species_ids}
    return Gen3Pool(
        schema_version=pool.schema_version,
        generation=pool.generation,
        tier=pool.tier,
        level=pool.level,
        species=species_dict,
        items=pool.items,
    )


@pytest.mark.integration
def test_run_3_generations_end_to_end(tmp_path: Path):
    pool_full = load_pool()
    presets = load_ev_presets()
    pool = _shrink_pool(pool_full, keep_n=12)

    run_dir = tmp_path / "run_smoke"
    manager_writer = EvolutionLogWriter(run_dir, role="manager")
    island_writer = EvolutionLogWriter(run_dir, role="island", island_id=0)

    now = datetime.now(timezone.utc).isoformat()
    manager_writer.write_meta(RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id=generate_run_id(),
        started_at=now, finished_at=None,
        config={"smoke": True}, seeds={"global": 7, "island_0": 7},
        island_count=1, git_head=None,
    ))

    cache = BattleCache(db_path=run_dir / "cache" / "island_0.db")
    island_hof = HallOfFame(
        capacity=4, fitness_threshold=0.0, jaccard_threshold=0.34,
        scope="island", island_id=0,
    )
    global_hof = HallOfFame(
        capacity=4, fitness_threshold=0.0, jaccard_threshold=0.34,
        scope="global", island_id=None,
    )

    np_rng = np.random.default_rng(7)
    py_rng = random.Random(8)
    population = random_population(6, pool, presets, np_rng)

    config = IslandConfig(
        island_id=0, population_size=6, elitism=1,
        n_opponents_from_population=2, g_battles_per_pair=1,
        ga_params=GAParams(),
    )

    def on_summary(summary):
        manager_writer.append_timeline(summary)

    def on_global_hof(events):
        for e in events:
            manager_writer.append_global_hof_event(e)

    async def main():
        with ShowdownServer(SHOWDOWN_EXEC, log_dir=run_dir / "logs") as srv:
            runner = IslandRunner(
                config=config, pool=pool, ev_presets=presets,
                hof=island_hof, global_hof=global_hof, cache=cache,
                port=srv.port,
                island_writer=island_writer,
                on_summary=on_summary, on_global_hof=on_global_hof,
                np_rng=np_rng, py_rng=py_rng,
            )
            final_pop, final_fit = await runner.run(population, n_generations=3)
        return final_pop, final_fit

    final_pop, final_fit = asyncio.run(main())

    assert len(final_pop) == 6
    assert len(final_fit) == 6
    assert all(0.0 <= f <= 1.0 for f in final_fit)

    island_writer.close()
    manager_writer.finalize_meta(datetime.now(timezone.utc).isoformat())
    manager_writer.close()
    cache.close()

    # 验证持久化结果可被 reader 还原
    summaries = list(iter_timeline(run_dir))
    assert len(summaries) == 3
    assert {s.generation for s in summaries} == {0, 1, 2}
    for g in range(3):
        detail = load_generation_detail(run_dir, island_id=0, generation=g)
        assert len(detail.individuals) == 6
    hof_events = list(iter_hof_events(run_dir, scope="island", island_id=0))
    assert len(hof_events) >= 1  # 至少第一代会有 add(threshold=0,直接进)
