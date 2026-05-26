"""Loader 单测: 用真 writer 造 minimal run,断言 LoadedRun 字段齐全。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pokeevo.analyze import load_run
from tests.fixtures.build_minimal_run import build_minimal_run


def test_load_run_basic_shape(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    info = build_minimal_run(run_dir, islands=(0, 1), generations=3, pop_size=4)

    loaded = load_run(run_dir)

    assert loaded.run_dir == run_dir
    assert loaded.meta.run_id == info["run_id"]
    assert loaded.meta.island_count == 2
    assert loaded.islands == (0, 1)
    assert loaded.generations_per_island == 3
    # 2 岛 × 3 代 = 6 LoadedGeneration,按 (island, gen) 排
    assert len(loaded.generations) == 6
    assert loaded.generations[0].island_id == 0
    assert loaded.generations[0].generation == 0
    assert loaded.generations[-1].island_id == 1
    assert loaded.generations[-1].generation == 2
    # detail + summary 配对
    assert len(loaded.generations[0].detail.individuals) == 4
    assert loaded.generations[0].summary.island_id == 0
    # HoF
    assert len(loaded.hof_global_events) == 1
    assert loaded.hof_global_events[0].event == "add"
    # cache_paths: 既有 fixture 不写 cache,paths 字典应是空(目录扫描)
    assert isinstance(loaded.cache_paths, dict)


def test_load_run_missing_meta(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        load_run(run_dir)


def test_load_run_partial_run_warns(tmp_path: Path, caplog) -> None:
    """meta.finished_at=None 加载成功 + warning。"""
    import logging
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=2, pop_size=2)
    # finished_at 由 fixture 留为 None
    from pokeevo.logging_setup import get_logger
    logger = get_logger("analyze.loader")
    logger.propagate = False
    logger.addHandler(caplog.handler)
    caplog.set_level(logging.WARNING, logger="pokeevo.analyze.loader")
    try:
        loaded = load_run(run_dir)
    finally:
        logger.removeHandler(caplog.handler)
    assert loaded.meta.finished_at is None
    assert any("partial" in r.message.lower() or "finished_at" in r.message.lower()
               for r in caplog.records)


def test_loaded_run_reads_baseline_panel_hashes(tmp_path):
    """load_run 读 baseline.json → LoadedRun.baseline_panel_hashes。"""
    from tests.fixtures.build_minimal_run import build_minimal_run
    from pokeevo.analyze.loader import load_run
    from pokeevo.archipelago.baseline import write_baseline
    run_dir = tmp_path / "run1"
    # build_minimal_run(run_dir, ...) 在 run_dir 内建 run,返回 {"genomes","hashes"}
    info = build_minimal_run(run_dir, islands=(0, 1), generations=3, pop_size=4)
    # 取该 run 的两只已知 genome 作面板,写 baseline.json
    panel = info["genomes"][:2]
    write_baseline(run_dir, panel)
    loaded = load_run(run_dir)
    assert len(loaded.baseline_panel_hashes) == 2
    assert set(loaded.baseline_panel_hashes) <= set(info["hashes"])
