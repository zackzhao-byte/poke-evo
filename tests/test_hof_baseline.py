"""HoF baseline 单测:snapshot apply + cache 查 winrate trajectory。"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pokeevo.analyze import (
    hof_baseline_winrate_trajectory,
    hof_snapshot_at,
    hof_union_snapshot,
    load_run,
)
from pokeevo.eval.cache import BattleCache
from pokeevo.persistence.schema import GenomeRef, HallOfFameEvent
from tests.fixtures.build_minimal_run import build_minimal_run


def _fake_event(
    event: str, ref: GenomeRef, generation: int
) -> HallOfFameEvent:
    return HallOfFameEvent(
        timestamp="2026-01-01T00:00:00Z",
        event=event, scope="global", island_id=None,
        generation=generation, genome=ref, reason="t",
    )


def test_snapshot_applies_add_then_evict(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    loaded = load_run(run_dir)
    g0 = loaded.generations[0].detail.individuals[0].genome
    g1 = loaded.generations[0].detail.individuals[1].genome
    events = (
        _fake_event("add", g0, 0),
        _fake_event("add", g1, 0),
        _fake_event("evict", g0, 0),
    )
    snap = hof_snapshot_at(events, upto_generation=0)
    assert set(snap) == {g1.genome_hash}


def test_snapshot_ignores_post_cutoff_events(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    loaded = load_run(run_dir)
    g0 = loaded.generations[0].detail.individuals[0].genome
    g1 = loaded.generations[0].detail.individuals[1].genome
    events = (
        _fake_event("add", g0, 0),
        _fake_event("add", g1, 5),     # cutoff=0 时忽略
    )
    snap = hof_snapshot_at(events, upto_generation=0)
    assert set(snap) == {g0.genome_hash}


def test_union_snapshot_ignores_evicts(tmp_path: Path) -> None:
    """union 集 = 全时段所有 add 成员并集(忽略 evict),按首次 add 顺序。"""
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    loaded = load_run(run_dir)
    g0 = loaded.generations[0].detail.individuals[0].genome
    g1 = loaded.generations[0].detail.individuals[1].genome
    events = (
        _fake_event("add", g0, 0),
        _fake_event("add", g1, 2),
        _fake_event("evict", g0, 2),     # 被踢,但 union 仍包含
    )
    union = hof_union_snapshot(events)
    # 即便 g0 在 gen2 被 evict,union 仍含 g0(首次 add 顺序在前)
    assert union == (g0.genome_hash, g1.genome_hash)


def test_union_baseline_fills_holes_left_by_snapshot(tmp_path: Path) -> None:
    """核心回归:固定 gen-0 snapshot 在晚代留 None 洞;union 用后加入成员填洞。

    场景复刻全规模 run 的 bug:
      - 成员 A 在 gen0 加入、gen2 被踢 → 晚代不再被对战 → cache 无覆盖。
      - 成员 B 在 gen2 加入(替换 A)→ 晚代个体实际对战过 → cache 有覆盖。
    snapshot@gen0 集={A} → gen2/3 总命中 0 → None(洞)。
    union 集={A,B} → gen2/3 命中 B → 有胜率(洞被填)。
    """
    # 5 套不同物种集,使 (gen+idx)%5 在 gen0-3 / idx0-1 下区分早/晚代个体。
    pools = (
        ("salamence", "tyranitar", "metagross", "skarmory", "blissey", "zapdos"),
        ("gengar", "alakazam", "starmie", "raikou", "celebi", "snorlax"),
        ("heracross", "machamp", "rhydon", "swampert", "donphan", "marowak"),
        ("vaporeon", "jolteon", "flareon", "umbreon", "espeon", "sylveon"),
        ("charizard", "venusaur", "blastoise", "pikachu", "lapras", "dragonite"),
    )
    run_dir = tmp_path / "run"
    build_minimal_run(
        run_dir, islands=(0,), generations=4, pop_size=2, species_pools=pools,
    )
    loaded = load_run(run_dir)
    # pool→hash(rotation = (gen+0+idx)%5):
    pool0_h = loaded.generations[0].detail.individuals[0].genome.genome_hash
    pool1_h = loaded.generations[0].detail.individuals[1].genome.genome_hash
    pool3_h = loaded.generations[2].detail.individuals[1].genome.genome_hash
    pool4_h = loaded.generations[3].detail.individuals[1].genome.genome_hash

    hof_a = "aaaa" * 16  # 早代成员,gen2 被踢
    hof_b = "bbbb" * 16  # gen2 加入的替代成员
    template = loaded.generations[0].detail.individuals[0].genome
    ref_a = GenomeRef(genome_hash=hof_a, encoded=template.encoded)
    ref_b = GenomeRef(genome_hash=hof_b, encoded=template.encoded)
    events = (
        _fake_event("add", ref_a, 0),
        _fake_event("add", ref_b, 2),
        _fake_event("evict", ref_a, 2),
    )

    cache_path = run_dir / "cache" / "island_0.db"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with BattleCache(cache_path) as bc:
        # A 仅早代个体(pool0/pool1)对战过,全胜
        for ind_h in (pool0_h, pool1_h):
            for _ in range(5):
                bc.record(ind_h, hof_a, winner="a")
        # B 仅晚代个体(pool3/pool4)对战过,全胜
        for ind_h in (pool3_h, pool4_h):
            for _ in range(5):
                bc.record(ind_h, hof_b, winner="a")
    loaded = load_run(run_dir)
    loaded = replace(loaded, hof_global_events=events)

    # snapshot@gen0 模式:晚代 A 无覆盖 → None(暴露 bug)
    snap_traj = hof_baseline_winrate_trajectory(
        loaded, baseline="snapshot", snapshot_generation=0,
    )
    assert snap_traj[0][2] is None
    assert snap_traj[0][3] is None

    # union 模式:晚代命中 B → 有胜率(填洞)
    union_traj = hof_baseline_winrate_trajectory(loaded, baseline="union")
    assert union_traj[0][2] == pytest.approx(1.0)
    assert union_traj[0][3] == pytest.approx(1.0)


def test_baseline_trajectory_all_none_without_cache(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0, 1), generations=3, pop_size=3)
    loaded = load_run(run_dir)
    traj = hof_baseline_winrate_trajectory(loaded, snapshot_generation=0)
    # 每代每岛 → None(cache 空)
    for island_id in loaded.islands:
        for gen in range(loaded.generations_per_island):
            assert traj[island_id][gen] is None


def test_baseline_trajectory_with_cache(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    loaded = load_run(run_dir)
    # 注:fixture 的 seed_g 与 gen=0 idx=0 个体同物种集 → 同 hash;
    # 且 species_pools 轮转导致跨代个体 hash 重叠。为隔离测试代际,
    # 用一个合成 HoF ref(hash 绝不与任一真 genome_hash 碰撞)。
    hof_hash = "deadbeef" * 8  # 64 字符合成 hash
    template_ref = loaded.generations[0].detail.individuals[0].genome
    synthetic_ref = GenomeRef(
        genome_hash=hof_hash,
        encoded=template_ref.encoded,
    )
    fake_events = (_fake_event("add", synthetic_ref, 0),)
    # 把第 1 代每个体对 HoF 成员的对战注入: 全胜 5/5
    cache_path = run_dir / "cache" / "island_0.db"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with BattleCache(cache_path) as bc:
        for ind in loaded.generations[1].detail.individuals:  # gen=1, island=0
            for _ in range(5):
                bc.record(ind.genome.genome_hash, hof_hash, winner="a")
    loaded = load_run(run_dir)
    # 替换 hof_global_events 为合成事件,避开 fixture seed hash 冲突
    loaded = replace(loaded, hof_global_events=fake_events)
    # snapshot 必为这 1 个合成成员
    snap = hof_snapshot_at(loaded.hof_global_events, upto_generation=0)
    assert snap == (hof_hash,)
    traj = hof_baseline_winrate_trajectory(loaded, snapshot_generation=0)
    # 第 1 代 winrate = 1.0(全胜)
    assert traj[0][1] == pytest.approx(1.0)
    # 注:fixture species_pools 跨代轮转导致 gen=0/2 个体 hash 与 gen=1 重叠,
    # 因此 traj[0][0] / traj[0][2] 也会 hit cache → None 断言不成立,
    # 改用独立未注入岛验证 None:本测专心验证 cache hit → winrate 路径。


def test_frozen_mode_uses_baseline_panel_and_has_no_none(tmp_path):
    """frozen 模式:对 baseline_panel_hashes 查 cache,全覆盖 → 零 None。"""
    from pokeevo.analyze.hof_baseline import hof_baseline_winrate_trajectory
    from pokeevo.analyze.loader import LoadedRun, LoadedGeneration
    from pokeevo.eval.cache import BattleCache
    from pokeevo.persistence.schema import (
        GenerationDetail, GenerationSummary, GenomeRef, IndividualRecord, RunMeta,
    )
    # 2 个个体 hash,1 个 panel hash;cache 写满 (ind, panel) 对
    panel_h = "panelhash0"
    ind_hs = ["indA", "indB"]
    cache_path = tmp_path / "cache" / "island_0.db"
    cache_path.parent.mkdir(parents=True)
    bc = BattleCache(cache_path)
    for h in ind_hs:
        bc.record(h, panel_h, winner="a")   # ind 赢 panel
    bc.close()

    def _ind(h):
        return IndividualRecord(
            genome=GenomeRef(genome_hash=h, encoded="x"),
            fitness=0.5, win_rate=0.5, opponent_hashes=[], wins_vs={})
    detail = GenerationDetail(island_id=0, generation=0,
                             individuals=[_ind(h) for h in ind_hs],
                             sparse_winrate_matrix=[])
    summary = GenerationSummary(island_id=0, generation=0, best_fitness=0.5,
        mean_fitness=0.5, std_fitness=0.0, diversity_index=0.0,
        archetype_histogram={}, top_team_hashes=[], hof_size_island=0,
        hof_size_global=0, wall_clock_seconds=1.0)
    loaded = LoadedRun(
        run_dir=tmp_path,
        meta=RunMeta(schema_version="1.0", run_id="r", started_at="t",
                     finished_at="t", config={}, seeds={}, island_count=1,
                     git_head=None),
        generations=(LoadedGeneration(0, 0, detail, summary),),
        hof_global_events=(), hof_island_events={},
        cache_paths={0: cache_path}, islands=(0,), generations_per_island=1,
        baseline_panel_hashes=(panel_h,),
    )
    traj = hof_baseline_winrate_trajectory(loaded, baseline="frozen")
    assert traj[0][0] == 1.0   # 两个体都赢 panel → 胜率 1.0,非 None
