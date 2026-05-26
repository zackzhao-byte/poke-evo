"""IslandRunner._battle_baseline:对面板每成员打一趟,滤掉自身,胜率不进 GA。"""
from __future__ import annotations

import asyncio

import numpy as np

import pokeevo.island.runner as runner_mod
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import IndividualEvalResult
from pokeevo.ga.random_init import random_population
from pokeevo.genome import genome_hash
from pokeevo.island.halloffame import HallOfFame
from pokeevo.island.runner import IslandConfig, IslandRunner


def _shrink(pool, n):
    sids = pool.species_ids()[:n]
    return Gen3Pool(
        schema_version=pool.schema_version, generation=pool.generation,
        tier=pool.tier, level=pool.level, items=pool.items,
        species={s: pool.get_species(s) for s in sids},
    )


def _mk_runner(pool, presets, panel, g_baseline=1):
    cfg = IslandConfig(island_id=0, population_size=4, elitism=1,
                       n_opponents_from_population=2, g_battles_per_pair=1)
    return IslandRunner(
        config=cfg, pool=pool, ev_presets=presets,
        hof=HallOfFame(capacity=4, scope="island", island_id=0),
        global_hof=HallOfFame(capacity=4, scope="global"),
        cache=BattleCache(db_path=None), port=9999,
        island_writer=None,  # _battle_baseline 不用 writer
        on_summary=lambda s: None, on_global_hof=lambda e: None,
        np_rng=np.random.default_rng(0), py_rng=__import__("random").Random(0),
        baseline_panel=panel, g_baseline=g_baseline,
    )


def test_battle_baseline_calls_eval_per_individual_with_panel(monkeypatch):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    rng = np.random.default_rng(3)
    population = random_population(4, pool, presets, rng)
    panel = random_population(3, pool, presets, rng)

    calls = []

    async def fake_eval(me, opponents, **kwargs):
        calls.append((genome_hash(me), [genome_hash(o) for o in opponents]))
        return IndividualEvalResult(fitness=0.9, win_rate=0.9, per_opponent={}, invalid_self=False)

    monkeypatch.setattr(runner_mod, "evaluate_individual", fake_eval)
    runner = _mk_runner(pool, presets, panel)
    asyncio.run(runner._battle_baseline(population))

    # 每个个体调用一次,opponents = 面板(滤掉与自身同 hash 的)
    assert len(calls) == 4
    panel_hashes = {genome_hash(p) for p in panel}
    for me_hash, opp_hashes in calls:
        assert set(opp_hashes) <= panel_hashes
        assert me_hash not in opp_hashes


def test_battle_baseline_noop_when_panel_empty(monkeypatch):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    population = random_population(4, pool, presets, np.random.default_rng(4))
    called = False

    async def fake_eval(*a, **k):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(runner_mod, "evaluate_individual", fake_eval)
    runner = _mk_runner(pool, presets, panel=[])
    asyncio.run(runner._battle_baseline(population))
    assert called is False
