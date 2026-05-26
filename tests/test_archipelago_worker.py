"""单元测试:archipelago.worker 内 _run_island_loop 状态机(不启子进程)。"""
from __future__ import annotations

import asyncio
import queue
import random
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
import pytest

from pokeevo.archipelago.messages import (
    MigrateDone, MigrateInbound, MigrateRequest, ShutdownSentinel, SummaryMsg,
)
from pokeevo.archipelago.worker import _run_island_loop
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.eval.individual import IndividualEvalResult
from pokeevo.ga.params import GAParams
from pokeevo.ga.random_init import random_population
from pokeevo.island.runner import IslandConfig
from pokeevo.persistence.codec import encode_genome_ref


@pytest.fixture(scope="module")
def pool_presets():
    return load_pool(), load_ev_presets()


def _drain_queue_to_list(q):
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            return items


def _make_args(tmp_path, pool, presets, population, np_rng, py_rng, **overrides):
    config = IslandConfig(
        island_id=0, population_size=4, elitism=1,
        n_opponents_from_population=2,
        g_battles_per_pair=1, ga_params=GAParams(),
    )
    events_out: "queue.Queue" = queue.Queue()
    inbox: "queue.Queue" = queue.Queue()
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    (run_dir / "cache").mkdir(exist_ok=True)
    args = dict(
        island_id=0, n_islands=2, n_generations=2,
        migration_every_k=0, migration_size_m=0,
        pool=pool, ev_presets=presets,
        initial_population=population,
        island_config=config,
        hof_capacity=4, hof_fitness_threshold=0.0,
        hof_jaccard_threshold=0.34,
        np_rng=np_rng, py_rng=py_rng,
        port=9999, run_dir=run_dir,
        events_out=events_out, inbox=inbox,
    )
    args.update(overrides)
    return args, events_out, inbox


def test_run_island_loop_no_migration(tmp_path, pool_presets):
    """K=0 禁用迁移时:跑 2 代,events_out 收到 2 个 SummaryMsg,无 MigrateRequest。"""
    pool, presets = pool_presets
    np_rng = np.random.default_rng(7)
    py_rng = random.Random(8)
    population = random_population(4, pool, presets, np_rng)
    args, events_out, inbox = _make_args(tmp_path, pool, presets, population, np_rng, py_rng)
    fake_results = [
        IndividualEvalResult(fitness=0.5, win_rate=0.5, per_opponent={},
                             invalid_self=False)
        for _ in range(8)
    ]
    mock_eval = AsyncMock(side_effect=fake_results)
    with patch("pokeevo.island.runner.evaluate_individual", new=mock_eval), \
         patch("pokeevo.archipelago.worker.evaluate_individual", new=mock_eval):
        asyncio.run(_run_island_loop(**args))
    msgs = _drain_queue_to_list(events_out)
    summaries = [m for m in msgs if isinstance(m, SummaryMsg)]
    migrate_reqs = [m for m in msgs if isinstance(m, MigrateRequest)]
    assert len(summaries) == 2
    assert len(migrate_reqs) == 0


def test_run_island_loop_triggers_migration(tmp_path, pool_presets):
    """K=2 N_gen=3:gen=1 末触发 1 次屏障(MigrateRequest 发出 + 阻塞 inbox)。"""
    pool, presets = pool_presets
    np_rng = np.random.default_rng(7)
    py_rng = random.Random(8)
    population = random_population(4, pool, presets, np_rng)
    args, events_out, inbox = _make_args(
        tmp_path, pool, presets, population, np_rng, py_rng,
        n_generations=3, migration_every_k=2, migration_size_m=1,
    )
    migrant_ref = encode_genome_ref(population[1])
    inbox.put(MigrateInbound(
        from_island=1, generation=1,
        migrants_encoded=[migrant_ref.encoded],
        hof_broadcast=[],
    ))
    fake_results = [
        IndividualEvalResult(
            fitness=0.1 * ((i % 4) + 1), win_rate=0.5, per_opponent={},
            invalid_self=False,
        )
        for i in range(13)
    ]
    mock_eval = AsyncMock(side_effect=fake_results)
    with patch("pokeevo.island.runner.evaluate_individual", new=mock_eval), \
         patch("pokeevo.archipelago.worker.evaluate_individual", new=mock_eval):
        asyncio.run(_run_island_loop(**args))
    msgs = _drain_queue_to_list(events_out)
    summaries = [m for m in msgs if isinstance(m, SummaryMsg)]
    migrate_reqs = [m for m in msgs if isinstance(m, MigrateRequest)]
    migrate_dones = [m for m in msgs if isinstance(m, MigrateDone)]
    assert len(summaries) == 3
    assert len(migrate_reqs) == 1
    assert migrate_reqs[0].generation == 1
    assert len(migrate_reqs[0].best_m_encoded) == 1
    assert len(migrate_dones) == 1
    assert migrate_dones[0].generation == 1
    assert migrate_dones[0].from_island == 1
    assert migrate_dones[0].island_id == 0
    assert len(migrate_dones[0].migrant_encoded) == 1
    assert len(migrate_dones[0].replaced_encoded) == 1
    # 精确消耗 13 个 fake result:4 个体 × 3 代 + 1 migrant 重评估
    assert mock_eval.call_count == 13


def test_run_island_loop_shutdown_sentinel(tmp_path, pool_presets):
    """inbox 收到 ShutdownSentinel:岛在屏障 get 时立即跳出循环,无 MigrateDone。"""
    pool, presets = pool_presets
    np_rng = np.random.default_rng(7)
    py_rng = random.Random(8)
    population = random_population(4, pool, presets, np_rng)
    args, events_out, inbox = _make_args(
        tmp_path, pool, presets, population, np_rng, py_rng,
        n_generations=3, migration_every_k=2, migration_size_m=1,
    )
    inbox.put(ShutdownSentinel(reason="test"))
    fake_results = [
        IndividualEvalResult(fitness=0.5, win_rate=0.5, per_opponent={},
                             invalid_self=False)
        for _ in range(8)  # 2 代 × 4 个体(第 3 代被 shutdown 中断)
    ]
    mock_eval = AsyncMock(side_effect=fake_results)
    with patch("pokeevo.island.runner.evaluate_individual", new=mock_eval), \
         patch("pokeevo.archipelago.worker.evaluate_individual", new=mock_eval):
        asyncio.run(_run_island_loop(**args))
    msgs = _drain_queue_to_list(events_out)
    migrate_dones = [m for m in msgs if isinstance(m, MigrateDone)]
    assert len(migrate_dones) == 0
