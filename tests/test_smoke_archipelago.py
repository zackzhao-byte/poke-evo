"""集成测试:多岛端到端 smoke run。

启 2 个真 Showdown 子进程,Step 6 完整路径走通。
"""
from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import numpy as np
import pytest

from pokeevo.archipelago import ArchipelagoConfig, ArchipelagoManager
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.ga.random_init import random_population
from pokeevo.persistence import (
    generate_run_id,
    iter_hof_events,
    iter_migrations,
    iter_timeline,
    load_generation_detail,
    load_meta,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOWDOWN_EXEC = PROJECT_ROOT / "vendor" / "pokemon-showdown" / "pokemon-showdown"


def _shrink_pool(pool: Gen3Pool, keep_n: int) -> Gen3Pool:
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


@pytest.mark.integration
def test_smoke_run_2_islands_3_generations(tmp_path):
    pool_full = load_pool()
    presets = load_ev_presets()
    pool = _shrink_pool(pool_full, keep_n=10)
    run_id = generate_run_id()
    run_dir = tmp_path / run_id
    n_islands, n_gen, m_migrate, k_migrate = 2, 3, 1, 2
    pop_size = 6
    rng = np.random.default_rng(7)
    initial_populations = {
        i: random_population(pop_size, pool, presets, rng)
        for i in range(n_islands)
    }
    config = ArchipelagoConfig(
        n_islands=n_islands, n_generations=n_gen,
        migration_every_k=k_migrate, migration_size_m=m_migrate,
        base_port=8200,
        island_population_size=pop_size, elitism=1,
        n_opponents_from_population=3, g_battles_per_pair=1,
        hof_capacity_island=4, hof_capacity_global=4,
        hof_fitness_threshold=0.0, hof_jaccard_threshold=0.34,
        seed_base=7,
    )
    mgr = ArchipelagoManager(
        config=config, run_dir=run_dir, pool=pool, ev_presets=presets,
        showdown_exec=SHOWDOWN_EXEC,
        initial_populations=initial_populations,
    )
    try:
        mgr.run()
    finally:
        subprocess.run(
            ["pkill", "-f", "pokemon-showdown"],
            check=False, capture_output=True,
        )
    meta = load_meta(run_dir)
    assert meta.finished_at is not None
    timeline_records = list(iter_timeline(run_dir))
    assert len(timeline_records) == n_islands * n_gen
    for i in range(n_islands):
        for g in range(n_gen):
            detail = load_generation_detail(run_dir, island_id=i, generation=g)
            assert detail.island_id == i
            assert detail.generation == g
            assert len(detail.individuals) == pop_size
    global_events = list(iter_hof_events(run_dir, scope="global"))
    assert any(e.event == "add" for e in global_events)
    for i in range(n_islands):
        island_events = list(
            iter_hof_events(run_dir, scope="island", island_id=i)
        )
        _ = island_events
    expected_migrations = ((n_gen - 1) // k_migrate) * n_islands * m_migrate
    migrations = list(iter_migrations(run_dir))
    assert len(migrations) == expected_migrations
    for i in range(n_islands):
        db_path = run_dir / "cache" / f"island_{i}.db"
        assert db_path.exists()
        with sqlite3.connect(db_path) as conn:
            n_rows = conn.execute(
                "SELECT COUNT(*) FROM battle_pairs WHERE total_played > 0"
            ).fetchone()[0]
        assert n_rows > 0
