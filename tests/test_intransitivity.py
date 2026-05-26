"""非传递性检测单测:构造 cache 注入 RPS 关系,验证检测准确。"""
from __future__ import annotations

from pathlib import Path

import pytest

from pokeevo.analyze import IntransitivityReport, detect_rps_triplets
from pokeevo.analyze.loader import LoadedRun
from pokeevo.eval.cache import BattleCache
from tests.fixtures.build_minimal_run import build_minimal_run


def _inject_battles(
    cache_path: Path,
    a: str, b: str, c: str,
    *,
    a_beats_b: int,
    b_beats_a: int,
    b_beats_c: int,
    c_beats_b: int,
    c_beats_a: int,
    a_beats_c: int,
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with BattleCache(cache_path) as bc:
        for _ in range(a_beats_b):
            bc.record(a, b, winner="a")
        for _ in range(b_beats_a):
            bc.record(a, b, winner="b")
        for _ in range(b_beats_c):
            bc.record(b, c, winner="a")
        for _ in range(c_beats_b):
            bc.record(b, c, winner="b")
        for _ in range(c_beats_a):
            bc.record(c, a, winner="a")
        for _ in range(a_beats_c):
            bc.record(c, a, winner="b")


def test_rps_detected_one_triplet(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    info = build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=4)
    # generations: 3 → step 自适应=1
    # 取每代 best (fixture: 第 4 个 fitness=1.0 最高;按代分别取 hash)
    from pokeevo.analyze import load_run
    loaded = load_run(run_dir)
    bests = [
        max(g.detail.individuals, key=lambda i: i.fitness).genome.genome_hash
        for g in loaded.generations if g.island_id == 0
    ]
    assert len(bests) == 3
    a, b, c = bests
    # 注入: A>B(7-3), B>C(7-3), C>A(7-3) → RPS
    cache_path = run_dir / "cache" / "island_0.db"
    _inject_battles(
        cache_path, a, b, c,
        a_beats_b=7, b_beats_a=3,
        b_beats_c=7, c_beats_b=3,
        c_beats_a=7, a_beats_c=3,
    )

    # 重新 load 以拿到 cache_paths
    loaded = load_run(run_dir)
    report = detect_rps_triplets(loaded, step=1, min_total_played=1)

    assert isinstance(report, IntransitivityReport)
    assert report.step == 1
    assert report.triplets_checked == 1
    assert report.triplets_rps == 1
    assert len(report.examples) == 1
    ex = report.examples[0]
    assert ex.is_rps is True
    for wr in ex.winrates:
        assert wr > 0.5


def test_rps_detected_reverse_cycle(tmp_path: Path) -> None:
    """反向循环(B>A, C>B, A>C 即 A>C>B>A)也应当被识别为 RPS。

    `i<j<k` 一次枚举一个无序三元组,labels A/B/C 由 generation 编号决定,
    与谁赢谁输无关。若只检 forward `wr_ab>0.5 ∧ wr_bc>0.5 ∧ wr_ca>0.5`,
    则反向循环(全 wr < 0.5)会被漏掉,损失约一半真实 RPS。
    """
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=4)
    from pokeevo.analyze import load_run
    loaded = load_run(run_dir)
    bests = [
        max(g.detail.individuals, key=lambda i: i.fitness).genome.genome_hash
        for g in loaded.generations if g.island_id == 0
    ]
    a, b, c = bests
    cache_path = run_dir / "cache" / "island_0.db"
    # B>A(7-3), C>B(7-3), A>C(7-3) → 全 wr < 0.5,反向循环
    _inject_battles(
        cache_path, a, b, c,
        a_beats_b=3, b_beats_a=7,
        b_beats_c=3, c_beats_b=7,
        c_beats_a=3, a_beats_c=7,
    )
    loaded = load_run(run_dir)
    report = detect_rps_triplets(loaded, step=1, min_total_played=1)
    assert report.triplets_checked == 1
    assert report.triplets_rps == 1
    assert report.examples[0].is_rps is True
    for wr in report.examples[0].winrates:
        assert wr < 0.5


def test_no_rps_when_transitive(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=4)
    from pokeevo.analyze import load_run
    loaded = load_run(run_dir)
    bests = [
        max(g.detail.individuals, key=lambda i: i.fitness).genome.genome_hash
        for g in loaded.generations if g.island_id == 0
    ]
    a, b, c = bests
    cache_path = run_dir / "cache" / "island_0.db"
    # A>B, B>C, A>C (transitive)
    _inject_battles(
        cache_path, a, b, c,
        a_beats_b=7, b_beats_a=3,
        b_beats_c=7, c_beats_b=3,
        c_beats_a=3, a_beats_c=7,
    )
    loaded = load_run(run_dir)
    report = detect_rps_triplets(loaded, step=1, min_total_played=1)
    assert report.triplets_checked == 1
    assert report.triplets_rps == 0


def test_cache_miss_counted(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=4)
    from pokeevo.analyze import load_run
    loaded = load_run(run_dir)
    # 不注入任何 cache → triplet 应记为 skipped
    report = detect_rps_triplets(loaded, step=1, min_total_played=1)
    assert report.triplets_checked == 0
    assert report.triplets_skipped_cache_miss >= 1


def test_step_clamped_for_short_run(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=4)
    from pokeevo.analyze import load_run
    loaded = load_run(run_dir)
    report = detect_rps_triplets(loaded, step=10, min_total_played=1)
    # 3 代 // 3 = 1 → step clamp 到 1
    assert report.step == 1
