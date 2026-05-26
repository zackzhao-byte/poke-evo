"""baseline 面板冻结 + baseline.json 往返。"""
from __future__ import annotations

import numpy as np

from pokeevo.archipelago.baseline import (
    freeze_panel, write_baseline, read_baseline_refs, read_baseline_hashes,
)
from pokeevo.data import load_ev_presets, load_pool
from pokeevo.ga.random_init import random_population
from pokeevo.genome import genome_hash


def _shrink(pool, n):
    from pokeevo.data.pool import Gen3Pool
    sids = pool.species_ids()[:n]
    return Gen3Pool(
        schema_version=pool.schema_version, generation=pool.generation,
        tier=pool.tier, level=pool.level, items=pool.items,
        species={s: pool.get_species(s) for s in sids},
    )


def test_freeze_panel_takes_per_island_prefix():
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    rng = np.random.default_rng(1)
    pops = {i: random_population(6, pool, presets, rng) for i in range(3)}
    panel = freeze_panel(pops, per_island=2)
    # 3 岛 × 2 = 6,且顺序 = island0[:2] + island1[:2] + island2[:2]
    assert len(panel) == 6
    expected = pops[0][:2] + pops[1][:2] + pops[2][:2]
    assert [genome_hash(g) for g in panel] == [genome_hash(g) for g in expected]


def test_baseline_json_roundtrip(tmp_path):
    pool = _shrink(load_pool(), 10)
    presets = load_ev_presets()
    rng = np.random.default_rng(2)
    pops = {i: random_population(6, pool, presets, rng) for i in range(2)}
    panel = freeze_panel(pops, per_island=2)
    write_baseline(tmp_path, panel)
    assert (tmp_path / "baseline.json").exists()
    refs = read_baseline_refs(tmp_path)
    assert [r.genome_hash for r in refs] == [genome_hash(g) for g in panel]
    assert read_baseline_hashes(tmp_path) == [genome_hash(g) for g in panel]


def test_read_baseline_missing_returns_empty(tmp_path):
    assert read_baseline_refs(tmp_path) == []
    assert read_baseline_hashes(tmp_path) == []
