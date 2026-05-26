"""单元测试:HallOfFame.sync_event(岛端 global HoF 副本同步,Step 6 加)。"""
from __future__ import annotations

import logging

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.ga.random_init import random_genome
from pokeevo.genome import genome_hash
from pokeevo.island.halloffame import HallOfFame
from pokeevo.persistence.codec import encode_genome_ref
from pokeevo.persistence.schema import HallOfFameEvent


@pytest.fixture(scope="module")
def pool() -> Gen3Pool:
    return load_pool()


@pytest.fixture(scope="module")
def presets():
    return load_ev_presets()


def _make_genome(pool: Gen3Pool, presets, seed: int):
    rng = np.random.default_rng(seed)
    return random_genome(pool, presets, rng)


def _add_event(genome, generation: int) -> HallOfFameEvent:
    return HallOfFameEvent(
        timestamp="2026-05-19T10:00:00+00:00", event="add",
        scope="global", island_id=None, generation=generation,
        genome=encode_genome_ref(genome), reason="manager-admit",
    )


def _evict_event(genome, generation: int) -> HallOfFameEvent:
    return HallOfFameEvent(
        timestamp="2026-05-19T11:00:00+00:00", event="evict",
        scope="global", island_id=None, generation=generation,
        genome=encode_genome_ref(genome), reason="manager-evict",
    )


def test_sync_add_increases_size(pool, presets):
    hof = HallOfFame(capacity=8, scope="global", island_id=None)
    g = _make_genome(pool, presets, seed=1)
    hof.sync_event(_add_event(g, generation=0))
    assert hof.size() == 1


def test_sync_add_duplicate_is_noop(pool, presets):
    hof = HallOfFame(capacity=8, scope="global", island_id=None)
    g = _make_genome(pool, presets, seed=2)
    hof.sync_event(_add_event(g, generation=0))
    hof.sync_event(_add_event(g, generation=1))
    assert hof.size() == 1


def test_sync_evict_existing(pool, presets):
    hof = HallOfFame(capacity=8, scope="global", island_id=None)
    g = _make_genome(pool, presets, seed=3)
    hof.sync_event(_add_event(g, generation=0))
    hof.sync_event(_evict_event(g, generation=1))
    assert hof.size() == 0


def test_sync_evict_unknown_warns(pool, presets, caplog):
    hof = HallOfFame(capacity=8, scope="global", island_id=None)
    g = _make_genome(pool, presets, seed=4)
    # propagate to caplog
    logger = logging.getLogger("pokeevo.island.halloffame")
    prev_prop = logger.propagate
    logger.propagate = True
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger="pokeevo.island.halloffame"):
            hof.sync_event(_evict_event(g, generation=0))
        assert any(
            "sync_event evict" in rec.message and "unknown" in rec.message.lower()
            for rec in caplog.records
        )
    finally:
        logger.removeHandler(caplog.handler)
        logger.propagate = prev_prop
    assert hof.size() == 0


def test_sync_event_does_not_run_admission(pool, presets):
    """sync_event 直接照搬 manager 决策,不跑 fitness/jaccard 准入逻辑。"""
    hof = HallOfFame(
        capacity=8,
        fitness_threshold=0.99,           # 几乎不可能通过
        jaccard_threshold=0.99,           # 几乎不可能通过
        scope="global", island_id=None,
    )
    g = _make_genome(pool, presets, seed=5)
    # 通过 admit 时一定 reject(因 threshold 极高)
    assert hof.admit(g, fitness=0.1, generation=0) == []
    # 但 sync_event add 仍然成功
    hof.sync_event(_add_event(g, generation=0))
    assert hof.size() == 1


def test_sync_event_genomes_includes_synced(pool, presets):
    hof = HallOfFame(capacity=8, scope="global", island_id=None)
    g1 = _make_genome(pool, presets, seed=6)
    g2 = _make_genome(pool, presets, seed=7)
    hof.sync_event(_add_event(g1, generation=0))
    hof.sync_event(_add_event(g2, generation=1))
    hashes = {genome_hash(g) for g in hof.genomes()}
    assert genome_hash(g1) in hashes
    assert genome_hash(g2) in hashes
