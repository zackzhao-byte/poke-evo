"""worker._run_island_loop:resume_generation 起始代、seed HoF、stop_event 提前停。"""
from __future__ import annotations

import asyncio
import queue
import random

import numpy as np

import pokeevo.archipelago.worker as worker_mod
from pokeevo.archipelago.worker import _run_island_loop
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import IndividualEvalResult
from pokeevo.ga.random_init import random_population
from pokeevo.island.runner import IslandConfig
from pokeevo.persistence.codec import encode_genome_ref
from pokeevo.persistence.schema import GenomeRef, HallOfFameEvent


def _shrink(pool, n):
    sids = pool.species_ids()[:n]
    return Gen3Pool(
        schema_version=pool.schema_version, generation=pool.generation,
        tier=pool.tier, level=pool.level, items=pool.items,
        species={s: pool.get_species(s) for s in sids},
    )


class _StubWriter:
    def __init__(self): self.detail_gens = []
    def write_generation_detail(self, d): self.detail_gens.append(d.generation)
    def append_island_hof_event(self, e): pass
    def write_replay(self, *a, **k): pass
    def close(self): pass


def _run(monkeypatch, *, resume_generation, n_generations, island_hof_events=None,
         stop_event=None):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    pop = random_population(4, pool, presets, np.random.default_rng(5))

    async def fake_eval(me, opponents, **kwargs):
        return IndividualEvalResult(fitness=0.6, win_rate=0.6, per_opponent={}, invalid_self=False)

    # 每代评估实际走 IslandRunner → pokeevo.island.runner.evaluate_individual;
    # 迁移 hook 走 worker 模块的引用。两处都打桩,避免连真 Showdown 而挂起。
    import pokeevo.island.runner as runner_mod
    monkeypatch.setattr(worker_mod, "evaluate_individual", fake_eval)
    monkeypatch.setattr(runner_mod, "evaluate_individual", fake_eval)
    writer = _StubWriter()
    cfg = IslandConfig(island_id=0, population_size=4, elitism=1,
                       n_opponents_from_population=2, g_battles_per_pair=1)
    asyncio.run(_run_island_loop(
        island_id=0, n_islands=1, n_generations=n_generations,
        migration_every_k=0, migration_size_m=0,
        pool=pool, ev_presets=presets, initial_population=pop,
        island_config=cfg, hof_capacity=4, hof_fitness_threshold=0.0,
        hof_jaccard_threshold=0.34,
        np_rng=np.random.default_rng(0), py_rng=random.Random(0),
        port=9999, run_dir=None,
        events_out=queue.Queue(), inbox=queue.Queue(),
        island_writer=writer, cache=BattleCache(db_path=None),
        resume_generation=resume_generation,
        island_hof_events=island_hof_events or [],
        global_hof_seed_events=[],
        baseline_panel=[], g_baseline=1,
        stop_event=stop_event,
    ))
    return writer


def test_resume_generation_starts_loop_at_g(monkeypatch):
    writer = _run(monkeypatch, resume_generation=2, n_generations=5)
    # 只跑 gen 2,3,4
    assert writer.detail_gens == [2, 3, 4]


def test_seed_island_hof_events_rebuilds_membership(monkeypatch):
    # 构造一个 add 事件 seed island HoF → 不抛、循环正常跑
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    g0 = random_population(1, pool, presets, np.random.default_rng(6))[0]
    ref = encode_genome_ref(g0)
    evt = HallOfFameEvent(
        timestamp="t", event="add", scope="island", island_id=0,
        generation=0, genome=ref, reason="x",
    )
    writer = _run(monkeypatch, resume_generation=1, n_generations=2,
                  island_hof_events=[evt])
    assert writer.detail_gens == [1]


def test_stop_event_breaks_before_starting_generation(monkeypatch):
    import threading
    ev = threading.Event()
    ev.set()   # 立即置位 → 第一代顶部就 break
    writer = _run(monkeypatch, resume_generation=0, n_generations=5, stop_event=ev)
    assert writer.detail_gens == []   # 一代都没跑
