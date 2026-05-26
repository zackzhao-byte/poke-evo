"""单元测试:ArchipelagoManager 协调器状态机(stub queue,不启子进程)。"""
from __future__ import annotations

import queue
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from pokeevo.archipelago.manager import (
    ArchipelagoConfig, ArchipelagoManager, _CoordinatorState,
)
from pokeevo.archipelago.messages import (
    GlobalHofCandidate, MigrateDone, MigrateInbound, MigrateRequest,
    SummaryMsg,
)
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.ga.random_init import random_population
from pokeevo.persistence.codec import encode_genome_ref
from pokeevo.persistence.schema import GenerationSummary


@pytest.fixture(scope="module")
def pool_presets():
    return load_pool(), load_ev_presets()


@pytest.fixture
def manager(tmp_path, pool_presets):
    pool, presets = pool_presets
    rng = np.random.default_rng(7)
    initial_populations = {
        i: random_population(4, pool, presets, rng) for i in range(2)
    }
    config = ArchipelagoConfig(
        n_islands=2, n_generations=3, migration_every_k=2,
        migration_size_m=1, base_port=9990,
        island_population_size=4, elitism=1,
        n_opponents_from_population=2, g_battles_per_pair=1,
        hof_capacity_island=4, hof_capacity_global=4,
    )
    mgr = ArchipelagoManager(
        config=config, run_dir=tmp_path / "run", pool=pool,
        ev_presets=presets,
        showdown_exec=Path("/dev/null"),
        initial_populations=initial_populations,
    )
    return mgr


def test_coordinator_summary_msg_writes_timeline(manager, pool_presets):
    state = _CoordinatorState(n_islands=2)
    summary = GenerationSummary(
        island_id=0, generation=0, best_fitness=0.7, mean_fitness=0.5,
        std_fitness=0.1, diversity_index=0.0, archetype_histogram={},
        top_team_hashes=[], hof_size_island=0, hof_size_global=0,
        wall_clock_seconds=1.0,
    )
    actions = manager._handle_message(SummaryMsg(summary=summary), state)
    timeline_writes = [a for a in actions if a[0] == "append_timeline"]
    assert len(timeline_writes) == 1
    assert timeline_writes[0][1] == summary


def test_coordinator_pending_migrate_requests(manager, pool_presets):
    pool, presets = pool_presets
    rng = np.random.default_rng(1)
    pop = random_population(2, pool, presets, rng)
    state = _CoordinatorState(n_islands=2)
    msg0 = MigrateRequest(
        island_id=0, generation=1,
        best_m_encoded=[encode_genome_ref(pop[0]).encoded],
    )
    actions = manager._handle_message(msg0, state)
    inbox_puts = [a for a in actions if a[0] == "inbox_put"]
    assert len(inbox_puts) == 0
    assert 0 in state.pending_migrate
    msg1 = MigrateRequest(
        island_id=1, generation=1,
        best_m_encoded=[encode_genome_ref(pop[1]).encoded],
    )
    actions = manager._handle_message(msg1, state)
    inbox_puts = [a for a in actions if a[0] == "inbox_put"]
    assert len(inbox_puts) == 2
    dest_islands = sorted(a[1] for a in inbox_puts)
    assert dest_islands == [0, 1]
    assert state.pending_migrate == {}


def test_coordinator_global_hof_admit_on_barrier(manager, pool_presets):
    pool, presets = pool_presets
    rng = np.random.default_rng(2)
    pop = random_population(2, pool, presets, rng)
    state = _CoordinatorState(n_islands=2)
    for i, g in enumerate(pop):
        ref = encode_genome_ref(g)
        cand = GlobalHofCandidate(
            island_id=i, generation=1, genome_encoded=ref.encoded,
            genome_hash=ref.genome_hash, fitness=0.8,
        )
        manager._handle_message(cand, state)
    assert len(state.pending_global_hof_candidates) == 2
    for i in range(2):
        msg = MigrateRequest(
            island_id=i, generation=1,
            best_m_encoded=[encode_genome_ref(pop[i]).encoded],
        )
        actions = manager._handle_message(msg, state)
    hof_writes = [a for a in actions if a[0] == "append_global_hof_event"]
    assert len(hof_writes) >= 1
    assert state.pending_global_hof_candidates == []


def test_coordinator_migrate_done_writes_migrations(manager, pool_presets):
    pool, presets = pool_presets
    rng = np.random.default_rng(3)
    pop = random_population(2, pool, presets, rng)
    state = _CoordinatorState(n_islands=2)
    migrant_ref = encode_genome_ref(pop[0])
    replaced_ref = encode_genome_ref(pop[1])
    done = MigrateDone(
        island_id=1, from_island=0, generation=1,
        migrant_encoded=[migrant_ref.encoded],
        migrant_hashes=[migrant_ref.genome_hash],
        replaced_encoded=[replaced_ref.encoded],
        replaced_hashes=[replaced_ref.genome_hash],
        migrant_fitnesses=[0.7],
    )
    actions = manager._handle_message(done, state)
    migration_writes = [a for a in actions if a[0] == "append_migration"]
    assert len(migration_writes) == 1
    event = migration_writes[0][1]
    assert event.from_island == 0
    assert event.to_island == 1
    assert event.generation == 1
    assert event.migrant.genome_hash == migrant_ref.genome_hash
    assert event.replaced.genome_hash == replaced_ref.genome_hash
    assert event.reevaluated_fitness == pytest.approx(0.7)


def test_config_has_baseline_fields():
    from pokeevo.archipelago import ArchipelagoConfig
    cfg = ArchipelagoConfig()
    assert cfg.baseline_panel_per_island == 2
    assert cfg.g_baseline == 1
    assert cfg.baseline_enabled is True


def test_manager_writes_full_config_and_baseline_json(tmp_path, monkeypatch):
    """不真起进程:打桩 _spawn_and_coordinate,只验证 meta 完整 config + baseline.json。"""
    import numpy as np
    from pokeevo.archipelago import ArchipelagoConfig, ArchipelagoManager
    from pokeevo.archipelago.baseline import read_baseline_hashes
    from pokeevo.data import load_ev_presets, load_pool
    from pokeevo.data.pool import Gen3Pool
    from pokeevo.ga.random_init import random_population
    from pokeevo.persistence.reader import load_meta

    pool_full = load_pool()
    sids = pool_full.species_ids()[:10]
    pool = Gen3Pool(
        schema_version=pool_full.schema_version, generation=pool_full.generation,
        tier=pool_full.tier, level=pool_full.level, items=pool_full.items,
        species={s: pool_full.get_species(s) for s in sids},
    )
    presets = load_ev_presets()
    rng = np.random.default_rng(7)
    pops = {i: random_population(4, pool, presets, rng) for i in range(2)}
    cfg = ArchipelagoConfig(
        n_islands=2, n_generations=2, migration_every_k=0, migration_size_m=1,
        island_population_size=4, elitism=1, n_opponents_from_population=2,
        g_battles_per_pair=1, hof_capacity_island=4, hof_capacity_global=4,
        seed_base=7, baseline_panel_per_island=2,
    )
    run_dir = tmp_path / "20260101T0000Z-test"
    mgr = ArchipelagoManager(
        config=cfg, run_dir=run_dir, pool=pool, ev_presets=presets,
        showdown_exec=tmp_path / "fake", initial_populations=pops,
    )
    # 打桩:起进程+协调换成 no-op,只跑前置写盘 + 收尾
    monkeypatch.setattr(mgr, "_spawn_and_coordinate", lambda **kw: None)
    mgr.run()
    meta = load_meta(run_dir)
    assert meta.config["elitism"] == 1
    assert meta.config["hof_capacity_island"] == 4
    assert meta.config["baseline_panel_per_island"] == 2
    assert len(read_baseline_hashes(run_dir)) == 4


def test_for_resume_reconstructs_config_and_plan(tmp_path, monkeypatch):
    """造一个「完成到 gen1」的部分 run,for_resume 应算出 g_resume + 重建 config。"""
    import dataclasses
    import numpy as np
    import orjson
    from pokeevo.archipelago import ArchipelagoConfig, ArchipelagoManager
    from pokeevo.data import load_ev_presets, load_pool
    from pokeevo.data.pool import Gen3Pool
    from pokeevo.ga.random_init import random_population
    from pokeevo.persistence.codec import encode_genome_ref
    from pokeevo.persistence.schema import (
        GenerationDetail, IndividualRecord, SCHEMA_VERSION,
    )

    pool_full = load_pool()
    sids = pool_full.species_ids()[:10]
    pool = Gen3Pool(
        schema_version=pool_full.schema_version, generation=pool_full.generation,
        tier=pool_full.tier, level=pool_full.level, items=pool_full.items,
        species={s: pool_full.get_species(s) for s in sids},
    )
    presets = load_ev_presets()
    run_dir = tmp_path / "20260101T0000Z-partial"
    run_dir.mkdir()
    (run_dir / "generations").mkdir()
    cfg = ArchipelagoConfig(
        n_islands=2, n_generations=4, migration_every_k=0, migration_size_m=1,
        island_population_size=4, elitism=1, n_opponents_from_population=2,
        g_battles_per_pair=1, hof_capacity_island=4, hof_capacity_global=4,
        seed_base=7,
    )
    (run_dir / "meta.json").write_bytes(orjson.dumps({
        "schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
        "started_at": "t0", "finished_at": None,
        "config": dataclasses.asdict(cfg), "seeds": {},
        "island_count": 2, "git_head": None, "status": "paused",
    }))
    rng = np.random.default_rng(7)
    for i in range(2):
        for g in range(2):
            pop = random_population(4, pool, presets, rng)
            detail = GenerationDetail(
                island_id=i, generation=g,
                individuals=[
                    IndividualRecord(genome=encode_genome_ref(x), fitness=0.5,
                                     win_rate=0.5, opponent_hashes=[], wins_vs={})
                    for x in pop
                ],
                sparse_winrate_matrix=[],
            )
            (run_dir / "generations" / f"island{i}_gen{g}.json").write_bytes(
                orjson.dumps(dataclasses.asdict(detail))
            )

    captured = {}
    def fake_spawn(self, **kw):
        captured.update(kw)
    monkeypatch.setattr(ArchipelagoManager, "_spawn_and_coordinate", fake_spawn)

    mgr = ArchipelagoManager.for_resume(
        run_dir=run_dir, pool=pool, ev_presets=presets,
        showdown_exec=tmp_path / "fake",
    )
    mgr.run()
    assert captured["resume_generation"] == 1   # min L_i = 1
    assert set(captured["start_populations"].keys()) == {0, 1}
    assert len(captured["start_populations"][0]) == 4

    # --- 扩展代数:n_generations_override 覆盖 meta 的 n_generations ---
    mgr_ext = ArchipelagoManager.for_resume(
        run_dir=run_dir, pool=pool, ev_presets=presets,
        showdown_exec=tmp_path / "fake",
        n_generations_override=40,
    )
    assert mgr_ext._config.n_generations == 40, "扩展:应覆盖为 40"
    # 其余 config 字段仍来自 meta(没被 override 污染)
    assert mgr_ext._config.n_islands == 2
    # 不给 override 时仍用 meta 原值(4)
    assert mgr._config.n_generations == 4
    # 非法 override 拒绝
    import pytest as _pytest
    with _pytest.raises(ValueError):
        ArchipelagoManager.for_resume(
            run_dir=run_dir, pool=pool, ev_presets=presets,
            showdown_exec=tmp_path / "fake", n_generations_override=0,
        )


def test_pool_cap_persists_in_config_and_roundtrips():
    """#2:pool_cap 进 ArchipelagoConfig → asdict 含它 → for_resume 重建能读回(免手传 --pool-cap)。"""
    import dataclasses
    from pokeevo.archipelago import ArchipelagoConfig
    cfg = ArchipelagoConfig(n_islands=4, pool_cap=28)
    d = dataclasses.asdict(cfg)
    assert d["pool_cap"] == 28, "pool_cap 应被序列化进 meta.config"
    # 老 run(meta.config 无 pool_cap)→ 过滤重建用默认值,向后兼容
    fields = {f.name for f in dataclasses.fields(ArchipelagoConfig)}
    legacy = {k: v for k, v in d.items() if k != "pool_cap" and k in fields}
    rebuilt = ArchipelagoConfig(**legacy)
    assert rebuilt.pool_cap == 28, "老 meta 无 pool_cap 时回退默认 28"


def test_request_stop_sets_flag_and_event():
    from pokeevo.archipelago import ArchipelagoManager
    import multiprocessing as mp
    mgr = ArchipelagoManager.__new__(ArchipelagoManager)   # 不跑 __init__ 的重活
    mgr._stop_requested = False
    mgr._stop_event = mp.get_context("spawn").Event()
    mgr.request_stop()
    assert mgr._stop_requested is True
    assert mgr._stop_event.is_set()
