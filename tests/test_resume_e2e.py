"""Step 6.5 集成:真 Showdown 跑小 run,验证续跑 / 优雅中断 / baseline 覆盖。"""
from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from pokeevo.archipelago import ArchipelagoConfig, ArchipelagoManager
from pokeevo.archipelago.resume import _last_complete_gen
from pokeevo.analyze.hof_baseline import hof_baseline_winrate_trajectory
from pokeevo.analyze.loader import load_run
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.ga.random_init import random_population
from pokeevo.persistence import generate_run_id, iter_timeline, load_meta

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOWDOWN_EXEC = PROJECT_ROOT / "vendor" / "pokemon-showdown" / "pokemon-showdown"


def _shrink(pool, n):
    sids = pool.species_ids()[:n]
    return Gen3Pool(
        schema_version=pool.schema_version, generation=pool.generation,
        tier=pool.tier, level=pool.level, items=pool.items,
        species={s: pool.get_species(s) for s in sids},
    )


def _mk_config(base_port, **over):
    d = dict(
        n_islands=2, n_generations=4, migration_every_k=0, migration_size_m=1,
        base_port=base_port, island_population_size=6, elitism=1,
        n_opponents_from_population=3, g_battles_per_pair=1,
        hof_capacity_island=4, hof_capacity_global=4,
        hof_fitness_threshold=0.0, hof_jaccard_threshold=0.34, seed_base=7,
        baseline_panel_per_island=2, g_baseline=1,
    )
    d.update(over)
    return ArchipelagoConfig(**d)


def _kill_showdown():
    subprocess.run(["pkill", "-f", "pokemon-showdown"], check=False,
                   capture_output=True)


@pytest.mark.integration
def test_resume_after_simulated_crash(tmp_path):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    run_dir = tmp_path / generate_run_id()
    cfg = _mk_config(8300)
    rng = np.random.default_rng(7)
    pops = {i: random_population(6, pool, presets, rng) for i in range(2)}
    mgr = ArchipelagoManager(config=cfg, run_dir=run_dir, pool=pool,
                             ev_presets=presets, showdown_exec=SHOWDOWN_EXEC,
                             initial_populations=pops)
    try:
        mgr.run()
    finally:
        _kill_showdown()
    assert load_meta(run_dir).status == "finished"

    # 模拟「崩在 gen2」:删两岛 gen>=2 的 detail(timeline 仍含,truncate 会清)
    for i in range(2):
        for g in (2, 3):
            (run_dir / "generations" / f"island{i}_gen{g}.json").unlink()
    assert _last_complete_gen(run_dir, 0) == 1

    # 续跑
    mgr2 = ArchipelagoManager.for_resume(
        run_dir=run_dir, pool=pool, ev_presets=presets, showdown_exec=SHOWDOWN_EXEC)
    try:
        mgr2.run()
    finally:
        _kill_showdown()

    meta = load_meta(run_dir)
    assert meta.status == "finished"
    # timeline:每 (island, gen) 唯一,共 2×4
    rows = list(iter_timeline(run_dir))
    keys = [(r.island_id, r.generation) for r in rows]
    assert len(keys) == len(set(keys)) == 2 * 4
    # 各岛 detail 连续 0..3
    for i in range(2):
        assert _last_complete_gen(run_dir, i) == 3


@pytest.mark.integration
def test_graceful_stop_marks_paused(tmp_path):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    run_dir = tmp_path / generate_run_id()
    cfg = _mk_config(8320, n_generations=8)
    rng = np.random.default_rng(7)
    pops = {i: random_population(6, pool, presets, rng) for i in range(2)}
    mgr = ArchipelagoManager(config=cfg, run_dir=run_dir, pool=pool,
                             ev_presets=presets, showdown_exec=SHOWDOWN_EXEC,
                             initial_populations=pops)

    def _stopper():
        # 等岛0 写出 gen1 detail 再请求停(确保有进度)
        target = run_dir / "generations" / "island0_gen1.json"
        for _ in range(600):   # 最多等 ~60s
            if target.exists():
                break
            time.sleep(0.1)
        mgr.request_stop()

    t = threading.Thread(target=_stopper, daemon=True)
    t.start()
    try:
        mgr.run()
    finally:
        _kill_showdown()
    meta = load_meta(run_dir)
    assert meta.status == "paused"
    assert _last_complete_gen(run_dir, 0) >= 0   # 至少 gen0 落盘


@pytest.mark.integration
def test_baseline_coverage_no_none(tmp_path):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    run_dir = tmp_path / generate_run_id()
    cfg = _mk_config(8340, n_generations=3)
    rng = np.random.default_rng(7)
    pops = {i: random_population(6, pool, presets, rng) for i in range(2)}
    mgr = ArchipelagoManager(config=cfg, run_dir=run_dir, pool=pool,
                             ev_presets=presets, showdown_exec=SHOWDOWN_EXEC,
                             initial_populations=pops)
    try:
        mgr.run()
    finally:
        _kill_showdown()
    loaded = load_run(run_dir)
    assert len(loaded.baseline_panel_hashes) == 4   # 2 岛 × 2
    traj = hof_baseline_winrate_trajectory(loaded, baseline="frozen")
    # 每个 (island, gen) 都有 cache 覆盖 → 非 None
    for island_id, per_gen in traj.items():
        for gen, wr in per_gen.items():
            assert wr is not None, f"island {island_id} gen {gen} 仍是 None"
