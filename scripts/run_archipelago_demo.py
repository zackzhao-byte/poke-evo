"""多岛屿端到端 demo(Step 6 验收用)。

用法:
    python scripts/run_archipelago_demo.py \\
        --islands 2 --population 6 --generations 3 --g 1 \\
        --pool-cap 10 --k-migrate 2 --m-migrate 1 --seed 7

产出 runs/<run_id>/ 含:
  meta.json (finished_at 非 None)
  timeline.jsonl (n_islands × n_generations 行)
  generations/island{i}_gen{g}.json
  halloffame/island{i}.jsonl + halloffame/global.jsonl
  migrations.jsonl (⌊(n_gen-1)/K⌋ × n_islands × M 行)
  cache/island_{i}.db
  logs/island_{i}/showdown/
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from pokeevo.archipelago import ArchipelagoConfig, ArchipelagoManager
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.ga.random_init import random_population
from pokeevo.logging_setup import get_logger
from pokeevo.persistence import generate_run_id, load_meta

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOWDOWN_EXEC = PROJECT_ROOT / "vendor" / "pokemon-showdown" / "pokemon-showdown"
RUNS_DIR = PROJECT_ROOT / "runs"

log = get_logger("archipelago.demo")


def _shrink_pool(pool: Gen3Pool, keep_n: int) -> Gen3Pool:
    """裁剪物种池到 keep_n 只,demo 用,缩小搜索空间 + 加快收敛。"""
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 6 multi-island demo")
    parser.add_argument("--islands", type=int, default=2)
    parser.add_argument("--population", type=int, default=6)
    parser.add_argument(
        "--generations", type=int, default=None,
        help="代数;fresh 默认 3。--resume 时给出则覆盖 meta(扩展代数,如 30→40);不给则用 meta 原值。",
    )
    parser.add_argument("--g", type=int, default=1, help="battles per pair")
    parser.add_argument(
        "--pool-cap", type=int, default=None,
        help="物种池上限;fresh 默认 28。--resume 时不给则从 meta.json 自动恢复(免手传)。",
    )
    parser.add_argument("--k-migrate", type=int, default=2)
    parser.add_argument("--m-migrate", type=int, default=1)
    parser.add_argument("--base-port", type=int, default=8000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--resume", type=str, default=None,
                        help="续跑既有 run_id(其余参数从 meta.json 读)")
    parser.add_argument("--baseline-per-island", type=int, default=2)
    parser.add_argument("--g-baseline", type=int, default=1)
    parser.add_argument("--no-baseline", action="store_true")
    args = parser.parse_args()

    if args.resume:
        run_dir = RUNS_DIR / args.resume
        meta = load_meta(run_dir)
        # pool_cap:优先命令行;否则从 meta 自动恢复(老 run 无该字段 → 回退 28)。
        # 漏传 pool_cap 会缩错池 → 续跑载入的检查点基因组解析不到物种 → KeyError 秒崩。
        pool_cap = args.pool_cap if args.pool_cap is not None else meta.config.get("pool_cap", 28)
        log.info("resume pool_cap = %d (%s)", pool_cap,
                 "命令行" if args.pool_cap is not None else "meta 自动恢复")
        pool_full = load_pool()
        presets = load_ev_presets()
        pool = _shrink_pool(pool_full, keep_n=pool_cap)
        log.info("resuming run_dir = %s", run_dir)
        if args.generations is not None:
            log.info("覆盖 n_generations = %d(扩展代数)", args.generations)
        mgr = ArchipelagoManager.for_resume(
            run_dir=run_dir, pool=pool, ev_presets=presets,
            showdown_exec=SHOWDOWN_EXEC,
            n_generations_override=args.generations,
        )
        mgr.run()
        log.info("resume done. run_dir = %s", run_dir)
        print(f"run_dir = {run_dir}")
        return

    # fresh 默认:--generations 3、--pool-cap 28(None = 未显式给出)
    n_gen = args.generations if args.generations is not None else 3
    pool_cap = args.pool_cap if args.pool_cap is not None else 28
    pool_full = load_pool()
    presets = load_ev_presets()
    pool = _shrink_pool(pool_full, keep_n=pool_cap)
    log.info("pool shrunk to %d species", len(pool.species_ids()))

    run_id = generate_run_id()
    run_dir = RUNS_DIR / run_id
    log.info("run_dir = %s", run_dir)

    rng = np.random.default_rng(args.seed)
    initial_populations = {
        i: random_population(args.population, pool, presets, rng)
        for i in range(args.islands)
    }

    config = ArchipelagoConfig(
        n_islands=args.islands,
        n_generations=n_gen,
        migration_every_k=args.k_migrate,
        migration_size_m=args.m_migrate,
        base_port=args.base_port,
        island_population_size=args.population,
        elitism=1,
        n_opponents_from_population=max(2, args.population // 2),
        g_battles_per_pair=args.g,
        hof_capacity_island=4,
        hof_capacity_global=4,
        hof_fitness_threshold=0.0,
        hof_jaccard_threshold=0.34,
        seed_base=args.seed,
        baseline_panel_per_island=args.baseline_per_island,
        g_baseline=args.g_baseline,
        baseline_enabled=not args.no_baseline,
        pool_cap=pool_cap,  # 存进 meta,供 --resume 自动恢复(免手传 --pool-cap)
    )
    mgr = ArchipelagoManager(
        config=config, run_dir=run_dir, pool=pool, ev_presets=presets,
        showdown_exec=SHOWDOWN_EXEC,
        initial_populations=initial_populations,
    )
    mgr.run()
    log.info("done. run_dir = %s", run_dir)
    print(f"run_dir = {run_dir}")


if __name__ == "__main__":
    main()
