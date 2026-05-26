"""单元测试:IslandRunner.run_generation 的 migration_hook 参数(Step 6 加)。

不启 Showdown,用 mock evaluate_individual + mock writer 验证 hook 调用时机
+ 参数 + 返回值替代效果。
"""
from __future__ import annotations

import asyncio
import random
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import IndividualEvalResult
from pokeevo.ga.params import GAParams
from pokeevo.ga.random_init import random_population
from pokeevo.genome import TeamGenome
from pokeevo.island.halloffame import HallOfFame
from pokeevo.island.runner import IslandConfig, IslandRunner


@pytest.fixture(scope="module")
def fixtures():
    return load_pool(), load_ev_presets()


def _make_runner(tmp_path: Path, fixtures, on_summary, on_global_hof):
    pool, presets = fixtures
    np_rng = np.random.default_rng(42)
    py_rng = random.Random(43)
    population = random_population(4, pool, presets, np_rng)
    config = IslandConfig(
        island_id=0, population_size=4, elitism=1,
        n_opponents_from_population=2,
        g_battles_per_pair=1, ga_params=GAParams(),
    )
    cache = BattleCache(db_path=None)
    island_hof = HallOfFame(capacity=4, scope="island", island_id=0)
    global_hof = HallOfFame(capacity=4, scope="global", island_id=None)
    writer = MagicMock()
    runner = IslandRunner(
        config=config, pool=pool, ev_presets=presets,
        hof=island_hof, global_hof=global_hof,
        cache=cache, port=9999,
        island_writer=writer,
        on_summary=on_summary, on_global_hof=on_global_hof,
        np_rng=np_rng, py_rng=py_rng,
    )
    return runner, population, writer


def test_run_generation_without_hook_unchanged(tmp_path, fixtures):
    """不传 hook 时行为完全等于 Step 5(回归保护)。"""
    summaries = []

    def on_summary(s):
        summaries.append(s)

    def on_global_hof(evts):
        pass

    runner, population, writer = _make_runner(
        tmp_path, fixtures, on_summary, on_global_hof,
    )
    fake_results = [
        IndividualEvalResult(fitness=0.1 * (i + 1), win_rate=0.5,
                             per_opponent={"h0": (1, 2)}, invalid_self=False)
        for i in range(len(population))
    ]
    with patch("pokeevo.island.runner.evaluate_individual",
               new=AsyncMock(side_effect=fake_results)):
        new_pop, fits = asyncio.run(runner.run_generation(population, 0))
    assert len(summaries) == 1
    assert len(new_pop) == len(population)


def test_run_generation_with_hook_replaces_population(tmp_path, fixtures):
    """传 hook 时 hook 返回的 (new_pop, new_fits) 替代 population/fitnesses。"""
    summaries = []

    def on_summary(s):
        summaries.append(s)

    runner, population, writer = _make_runner(
        tmp_path, fixtures, on_summary, lambda evts: None,
    )

    hook_received = {}

    async def hook(gen, pop, fits):
        hook_received["gen"] = gen
        hook_received["pop_size"] = len(pop)
        hook_received["fits"] = list(fits)
        return [pop[0]] * len(pop), [0.9] * len(pop)

    fake_results = [
        IndividualEvalResult(fitness=0.1 * (i + 1), win_rate=0.5,
                             per_opponent={}, invalid_self=False)
        for i in range(len(population))
    ]
    with patch("pokeevo.island.runner.evaluate_individual",
               new=AsyncMock(side_effect=fake_results)):
        new_pop, fits = asyncio.run(runner.run_generation(
            population, 5, migration_hook=hook,
        ))
    assert hook_received["gen"] == 5
    assert hook_received["pop_size"] == 4
    assert len(new_pop) == 4
    assert len(summaries) == 1


def test_hook_called_after_on_summary(tmp_path, fixtures):
    """hook 调用时机:on_summary 之后(摘要已写)、select_parents 之前。"""
    call_order = []

    def on_summary(s):
        call_order.append("on_summary")

    runner, population, writer = _make_runner(
        tmp_path, fixtures, on_summary, lambda evts: None,
    )

    async def hook(gen, pop, fits):
        call_order.append("hook")
        return pop, fits

    fake_results = [
        IndividualEvalResult(fitness=0.5, win_rate=0.5, per_opponent={},
                             invalid_self=False)
        for _ in population
    ]
    with patch("pokeevo.island.runner.evaluate_individual",
               new=AsyncMock(side_effect=fake_results)):
        asyncio.run(runner.run_generation(population, 0, migration_hook=hook))
    assert call_order == ["on_summary", "hook"]


def test_hook_wrong_population_size_raises(tmp_path, fixtures):
    """hook 返回 population 长度错时抛 ValueError。"""
    runner, population, writer = _make_runner(
        tmp_path, fixtures, lambda s: None, lambda evts: None,
    )

    async def bad_hook(gen, pop, fits):
        return pop[:2], fits[:2]

    fake_results = [
        IndividualEvalResult(fitness=0.5, win_rate=0.5, per_opponent={},
                             invalid_self=False)
        for _ in population
    ]
    with patch("pokeevo.island.runner.evaluate_individual",
               new=AsyncMock(side_effect=fake_results)):
        with pytest.raises(ValueError, match="migration_hook returned"):
            asyncio.run(runner.run_generation(
                population, 0, migration_hook=bad_hook,
            ))


def test_hook_wrong_fitnesses_size_raises(tmp_path, fixtures):
    """hook 返回 fitnesses 长度错时抛 ValueError。"""
    runner, population, writer = _make_runner(
        tmp_path, fixtures, lambda s: None, lambda evts: None,
    )

    async def bad_hook(gen, pop, fits):
        return pop, [0.5]

    fake_results = [
        IndividualEvalResult(fitness=0.5, win_rate=0.5, per_opponent={},
                             invalid_self=False)
        for _ in population
    ]
    with patch("pokeevo.island.runner.evaluate_individual",
               new=AsyncMock(side_effect=fake_results)):
        with pytest.raises(ValueError, match="fitnesses of size"):
            asyncio.run(runner.run_generation(
                population, 0, migration_hook=bad_hook,
            ))
