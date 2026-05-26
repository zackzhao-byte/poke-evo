"""ResumePlanner:从 run_dir 目录树算 G_resume + 恢复种群/HoF 事件。"""
from __future__ import annotations

import dataclasses

import orjson
import pytest

from pokeevo.archipelago.resume import ResumeError, plan_resume
from pokeevo.persistence.schema import (
    GenerationDetail, GenomeRef, HallOfFameEvent, IndividualRecord,
)


def _write_detail(run_dir, island_id, gen, hashes):
    """写一个最小 GenerationDetail(individuals 用占位 encoded)。"""
    gens = run_dir / "generations"
    gens.mkdir(parents=True, exist_ok=True)
    detail = GenerationDetail(
        island_id=island_id, generation=gen,
        individuals=[
            IndividualRecord(
                genome=GenomeRef(genome_hash=h, encoded=_ENCODED[h]),
                fitness=0.5, win_rate=0.5, opponent_hashes=[], wins_vs={},
            ) for h in hashes
        ],
        sparse_winrate_matrix=[],
    )
    (gens / f"island{island_id}_gen{gen}.json").write_bytes(
        orjson.dumps(dataclasses.asdict(detail))
    )


def _hof_event(run_dir, scope, island_id, gen, h, event="add"):
    sub = run_dir / "halloffame"
    sub.mkdir(parents=True, exist_ok=True)
    fname = "global.jsonl" if scope == "global" else f"island{island_id}.jsonl"
    evt = HallOfFameEvent(
        timestamp="t", event=event, scope=scope, island_id=island_id,
        generation=gen, genome=GenomeRef(genome_hash=h, encoded=_ENCODED[h]),
        reason="x",
    )
    with open(sub / fname, "ab") as fh:
        fh.write(orjson.dumps(dataclasses.asdict(evt)) + b"\n")


# 真实可解码的 encoded:用 random_population 造两只,记 hash→encoded
def _make_encoded():
    import numpy as np
    from pokeevo.data import load_ev_presets, load_pool
    from pokeevo.data.pool import Gen3Pool
    from pokeevo.ga.random_init import random_population
    from pokeevo.genome import genome_hash
    from pokeevo.persistence.codec import encode_genome_ref
    pool = load_pool()
    sids = pool.species_ids()[:10]
    pool = Gen3Pool(
        schema_version=pool.schema_version, generation=pool.generation,
        tier=pool.tier, level=pool.level, items=pool.items,
        species={s: pool.get_species(s) for s in sids},
    )
    presets = load_ev_presets()
    pop = random_population(4, pool, presets, np.random.default_rng(99))
    out = {}
    for g in pop:
        ref = encode_genome_ref(g)
        out[ref.genome_hash] = ref.encoded
    return out, list(out.keys())


_ENCODED, _HASHES = _make_encoded()


def test_g_resume_is_min_over_islands(tmp_path):
    # 岛0 完成到 gen3,岛1 完成到 gen1 → g_resume = 1
    for g in range(4):
        _write_detail(tmp_path, 0, g, _HASHES[:2])
    for g in range(2):
        _write_detail(tmp_path, 1, g, _HASHES[:2])
    plan = plan_resume(tmp_path, n_islands=2)
    assert plan.g_resume == 1
    # 起始种群 = gen1 detail 的个体解码
    assert len(plan.island_start_populations[0]) == 2
    assert len(plan.island_start_populations[1]) == 2


def test_hof_events_split_below_g_resume(tmp_path):
    for g in range(3):
        _write_detail(tmp_path, 0, g, _HASHES[:2])
        _write_detail(tmp_path, 1, g, _HASHES[:2])
    # g_resume 将 = 2
    _hof_event(tmp_path, "island", 0, 0, _HASHES[0])
    _hof_event(tmp_path, "island", 0, 2, _HASHES[1])   # gen2 >= g_resume → 应被排除
    _hof_event(tmp_path, "global", None, 1, _HASHES[0])
    _hof_event(tmp_path, "global", None, 2, _HASHES[1])  # 排除
    plan = plan_resume(tmp_path, n_islands=2)
    assert plan.g_resume == 2
    assert [e.generation for e in plan.island_hof_events[0]] == [0]
    assert [e.generation for e in plan.global_hof_events] == [1]


def test_missing_gen0_raises(tmp_path):
    _write_detail(tmp_path, 0, 0, _HASHES[:2])
    # 岛1 一个 detail 都没有 → 无法续跑
    with pytest.raises(ResumeError):
        plan_resume(tmp_path, n_islands=2)
