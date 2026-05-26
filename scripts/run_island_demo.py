"""单岛共演化端到端 demo(Step 5 验收用)。

用法:
    python scripts/run_island_demo.py \\
        --generations 3 --population 6 --g 1 --pool-cap 12 --seed 7

产出 runs/<run_id>/ 含 meta.json / timeline.jsonl(N 行)/ generations/island0_gen{0..N-1}.json
/ halloffame/island0.jsonl / cache/island_0.db / logs/showdown/。
"""
from __future__ import annotations

import argparse
import asyncio
import random
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval import ShowdownServer
from pokeevo.eval.cache import BattleCache
from pokeevo.ga.params import GAParams
from pokeevo.ga.random_init import random_population
from pokeevo.island import HallOfFame, IslandConfig, IslandRunner
from pokeevo.logging_setup import get_logger
from pokeevo.persistence import (
    EvolutionLogWriter, RunMeta, SCHEMA_VERSION, generate_run_id,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOWDOWN_EXEC = PROJECT_ROOT / "vendor" / "pokemon-showdown" / "pokemon-showdown"
RUNS_DIR = PROJECT_ROOT / "runs"

log = get_logger("island.demo")


def _shrink_pool(pool: Gen3Pool, keep_n: int) -> Gen3Pool:
    """裁剪物种池到 keep_n 只,demo 用,缩小搜索空间 + 加快收敛。
    透传 pool 的所有 metadata 字段(schema_version / generation / tier / level / items)。
    """
    species_ids = pool.species_ids()[:keep_n]
    species_dict = {sid: pool.get_species(sid) for sid in species_ids}
    return Gen3Pool(
        schema_version=pool.schema_version,
        generation=pool.generation,
        tier=pool.tier,
        level=pool.level,
        items=pool.items,
        species=species_dict,
    )


async def _run_async(args: argparse.Namespace) -> Path:
    pool_full = load_pool()
    presets = load_ev_presets()
    pool = _shrink_pool(pool_full, keep_n=args.pool_cap)
    log.info("pool shrunk to %d species", len(pool.species_ids()))

    run_id = generate_run_id()
    run_dir = RUNS_DIR / run_id
    log.info("run_dir = %s", run_dir)

    manager_writer = EvolutionLogWriter(run_dir, role="manager")
    island_writer = EvolutionLogWriter(run_dir, role="island", island_id=0)

    started_at = datetime.now(timezone.utc).isoformat()
    manager_writer.write_meta(RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id=run_id,
        started_at=started_at, finished_at=None,
        config={
            "generations": args.generations, "population": args.population,
            "g": args.g, "pool_cap": args.pool_cap, "seed": args.seed,
        },
        seeds={"global": args.seed, "island_0": args.seed},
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

    np_rng = np.random.default_rng(args.seed)
    py_rng = random.Random(args.seed + 1)
    population = random_population(args.population, pool, presets, np_rng)
    log.info("initial population: %d genomes", len(population))

    config = IslandConfig(
        island_id=0,
        population_size=args.population,
        elitism=1,
        n_opponents_from_population=max(2, args.population // 2),
        g_battles_per_pair=args.g,
        ga_params=GAParams(),
    )

    def on_summary(summary):
        log.info(
            "gen=%d best=%.3f mean=%.3f std=%.3f hof_island=%d hof_global=%d elapsed=%.1fs",
            summary.generation, summary.best_fitness, summary.mean_fitness,
            summary.std_fitness, summary.hof_size_island, summary.hof_size_global,
            summary.wall_clock_seconds,
        )
        manager_writer.append_timeline(summary)

    def on_global_hof(events):
        for e in events:
            manager_writer.append_global_hof_event(e)

    log_dir = run_dir / "logs" / "showdown"
    with ShowdownServer(SHOWDOWN_EXEC, log_dir=log_dir) as srv:
        runner = IslandRunner(
            config=config, pool=pool, ev_presets=presets,
            hof=island_hof, global_hof=global_hof, cache=cache,
            port=srv.port,
            island_writer=island_writer,
            on_summary=on_summary, on_global_hof=on_global_hof,
            np_rng=np_rng, py_rng=py_rng,
        )
        await runner.run(population, n_generations=args.generations)

    island_writer.close()
    manager_writer.finalize_meta(datetime.now(timezone.utc).isoformat())
    manager_writer.close()
    cache.close()
    log.info("done. run_dir = %s", run_dir)
    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 5 single-island demo")
    parser.add_argument("--generations", type=int, default=3)
    parser.add_argument("--population", type=int, default=6)
    parser.add_argument("--g", type=int, default=1, help="battles per pair")
    parser.add_argument("--pool-cap", type=int, default=12, help="cap species pool")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    run_dir = asyncio.run(_run_async(args))
    print(f"run_dir = {run_dir}")


if __name__ == "__main__":
    main()
