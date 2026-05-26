"""report 单测:build_analysis 字段齐全 + render_figures 产出 PNG。"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import pytest

from pokeevo.analyze import (
    AnalyzeConfig,
    build_analysis,
    load_run,
    render_figures,
    write_analysis_artifacts,
)
from tests.fixtures.build_minimal_run import build_minimal_run


def test_build_analysis_schema_complete(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0, 1), generations=3, pop_size=4)
    loaded = load_run(run_dir)

    analysis = build_analysis(loaded, AnalyzeConfig())

    # 顶层字段
    assert analysis["analysis_schema_version"] == "1.0"
    assert "run_id" in analysis
    assert "generated_at" in analysis
    assert "config" in analysis
    assert "archetype_catalog" in analysis
    assert "by_generation" in analysis
    assert "intransitivity" in analysis

    # by_generation 长度 = islands * generations
    assert len(analysis["by_generation"]) == 2 * 3
    sample = analysis["by_generation"][0]
    for key in (
        "island_id", "generation", "best_fitness", "mean_fitness",
        "diversity_index", "archetype_histogram", "hof_baseline_winrate",
    ):
        assert key in sample

    # archetype_catalog 至少 1 个
    assert len(analysis["archetype_catalog"]) >= 1
    for entry in analysis["archetype_catalog"]:
        for key in ("label", "exemplar_hash", "exemplar_species", "size_at_fit"):
            assert key in entry

    # intransitivity 字段
    intra = analysis["intransitivity"]
    for key in (
        "step", "triplets_checked", "triplets_skipped_cache_miss",
        "triplets_rps", "examples",
    ):
        assert key in intra


def test_build_analysis_is_json_serializable(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    loaded = load_run(run_dir)
    analysis = build_analysis(loaded, AnalyzeConfig())
    # json.dumps 不抛
    s = json.dumps(analysis)
    assert "analysis_schema_version" in s


def test_render_figures_produces_four_pngs(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0, 1), generations=3, pop_size=4)
    loaded = load_run(run_dir)
    analysis = build_analysis(loaded, AnalyzeConfig())
    out = tmp_path / "figures"
    out.mkdir()
    paths = render_figures(analysis, out)
    assert len(paths) == 4
    for p in paths:
        assert p.exists()
        assert p.stat().st_size > 0
        assert p.suffix == ".png"


def test_build_analysis_value_invariants(tmp_path: Path) -> None:
    """build_analysis 返回结构的数值不变式。"""
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0, 1), generations=3, pop_size=4)
    loaded = load_run(run_dir)
    analysis = build_analysis(loaded, AnalyzeConfig())

    # per-generation 数值不变式
    for entry in analysis["by_generation"]:
        assert entry["best_fitness"] >= entry["mean_fitness"]
        assert 0.0 <= entry["diversity_index"] <= 1.0
        # archetype_histogram 总和 = pop_size(每个体被 project 到唯一 label)
        assert sum(entry["archetype_histogram"].values()) == 4
        wr = entry["hof_baseline_winrate"]
        assert wr is None or 0.0 <= wr <= 1.0

    # archetype_catalog: size_at_fit 总和 = fit pool 大小(每代选 ≥ 中位数的个体)
    catalog_sum = sum(e["size_at_fit"] for e in analysis["archetype_catalog"])
    # pop_size=4 → 中位数选出 idx∈{1,2,3} = 3 个体/(island,gen);共 2*3 单元 → 18
    assert catalog_sum == 18

    intra = analysis["intransitivity"]
    assert intra["triplets_rps"] <= intra["triplets_checked"] + intra["triplets_skipped_cache_miss"]
    assert intra["triplets_rps"] >= 0


def test_write_analysis_artifacts_full_flow(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    out_dir = write_analysis_artifacts(load_run(run_dir), AnalyzeConfig())
    assert out_dir.exists()
    assert (out_dir / "analysis.json").exists()
    assert (out_dir / "figures").is_dir()
    pngs = list((out_dir / "figures").glob("*.png"))
    assert len(pngs) == 4


def test_no_figures_flag_skips_pngs(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    cfg = AnalyzeConfig(no_figures=True)
    out_dir = write_analysis_artifacts(load_run(run_dir), cfg)
    assert (out_dir / "analysis.json").exists()
    assert not (out_dir / "figures").exists()
