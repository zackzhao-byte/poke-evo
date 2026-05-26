"""scripts/export_for_frontend.py — end-to-end 单测,在 tmp 目录构造极小 run。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from pokeevo.persistence import (
    EvolutionLogWriter, GenerationDetail, GenerationSummary, RunMeta,
)


def _make_minimal_run(run_dir: Path, run_id: str, *, finished: bool) -> None:
    writer = EvolutionLogWriter(run_dir=run_dir, role="manager")
    writer.write_meta(RunMeta(
        schema_version="1.0", run_id=run_id,
        started_at="2026-05-20T00:00:00+00:00",
        finished_at="2026-05-20T00:01:00+00:00" if finished else None,
        config={"label": "test fixture"}, seeds={"global": 1},
        island_count=1, git_head=None,
    ))
    writer.append_timeline(GenerationSummary(
        island_id=0, generation=0,
        best_fitness=0.5, mean_fitness=0.4, std_fitness=0.1,
        diversity_index=0.0, archetype_histogram={},
        top_team_hashes=[], hof_size_island=0, hof_size_global=0,
        wall_clock_seconds=1.0,
    ))
    writer.close()

    island = EvolutionLogWriter(run_dir=run_dir, role="island", island_id=0)
    island.write_generation_detail(GenerationDetail(
        island_id=0, generation=0,
        individuals=[],
        sparse_winrate_matrix=[],
    ))
    island.write_replay("gen0_island0_aaaaaaaa_vs_bbbbbbbb.log", "|init|battle\n|win|p1\n")
    island.close()


def test_export_basic_one_run(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()

    run_id = "20260520T0000Z-step8t3a"
    _make_minimal_run(runs_dir / run_id, run_id, finished=True)

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, f"stderr={result.stderr}"

    # 索引文件
    idx_path = out_dir / "runs.index.json"
    assert idx_path.exists()
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    assert idx["runs_index_schema_version"] == "1.0"
    assert "generated_at" in idx
    assert len(idx["runs"]) == 1
    entry = idx["runs"][0]
    assert entry["run_id"] == run_id
    assert entry["finished"] is True
    assert entry["island_count"] == 1
    assert entry["n_generations"] == 1
    assert entry["has_replays"] is True
    assert entry["has_analysis"] is False

    # 拷贝文件
    base = out_dir / "runs" / run_id
    assert (base / "meta.json").exists()
    assert (base / "timeline.jsonl").exists()
    assert (base / "generations" / "island0_gen0.json").exists()
    assert (base / "replays" / "gen0_island0_aaaaaaaa_vs_bbbbbbbb.log").exists()
    # 不导出
    assert not (base / "cache").exists()
    assert not (base / "logs").exists()


def test_export_writes_replay_manifest(tmp_path: Path):
    """replays/ 非空时,export 应写 replays/index.json 列出 .log stems。"""
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()
    run_id = "20260520T0006Z-step8manifest"
    _make_minimal_run(runs_dir / run_id, run_id, finished=True)
    # _make_minimal_run writes one replay: gen0_island0_aaaaaaaa_vs_bbbbbbbb.log

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, f"stderr={result.stderr}"
    manifest = out_dir / "runs" / run_id / "replays" / "index.json"
    assert manifest.exists()
    stems = json.loads(manifest.read_text())
    assert "gen0_island0_aaaaaaaa_vs_bbbbbbbb" in stems


def test_export_skips_unfinished_by_default(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()
    _make_minimal_run(runs_dir / "run_unfinished", "run_unfinished", finished=False)

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0
    idx = json.loads((out_dir / "runs.index.json").read_text())
    assert idx["runs"] == []


def test_export_include_unfinished_flag(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()
    _make_minimal_run(runs_dir / "run_unfin", "run_unfin", finished=False)

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir),
         "--include-unfinished"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0
    idx = json.loads((out_dir / "runs.index.json").read_text())
    assert len(idx["runs"]) == 1
    assert idx["runs"][0]["finished"] is False


def test_export_n_generations_dedupes_across_islands(tmp_path: Path):
    """N 岛 × G 代写 N*G 行 timeline,n_generations 应等于 G(去重),不是 N*G。"""
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()

    run_id = "20260520T0002Z-step8t3c"
    run_dir = runs_dir / run_id
    writer = EvolutionLogWriter(run_dir=run_dir, role="manager")
    writer.write_meta(RunMeta(
        schema_version="1.0", run_id=run_id,
        started_at="2026-05-20T00:00:00+00:00",
        finished_at="2026-05-20T00:01:00+00:00",
        config={}, seeds={"global": 1},
        island_count=2, git_head=None,
    ))
    # 2 islands × 3 generations = 6 timeline rows; unique gens = 3
    for gen in range(3):
        for island in range(2):
            writer.append_timeline(GenerationSummary(
                island_id=island, generation=gen,
                best_fitness=0.5, mean_fitness=0.4, std_fitness=0.1,
                diversity_index=0.0, archetype_histogram={},
                top_team_hashes=[], hof_size_island=0, hof_size_global=0,
                wall_clock_seconds=1.0,
            ))
    writer.close()

    # Write generation_detail for each (island, gen) so reader validation passes
    for island in range(2):
        island_writer = EvolutionLogWriter(run_dir=run_dir, role="island", island_id=island)
        for gen in range(3):
            island_writer.write_generation_detail(GenerationDetail(
                island_id=island, generation=gen,
                individuals=[],
                sparse_winrate_matrix=[],
            ))
        island_writer.close()

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, f"stderr={result.stderr}"
    idx = json.loads((out_dir / "runs.index.json").read_text())
    entry = idx["runs"][0]
    assert entry["island_count"] == 2
    assert entry["n_generations"] == 3, (
        f"expected 3 unique gens, got {entry['n_generations']}"
    )
    assert entry["label"] == f"{run_id} · 2岛 × 3代", (
        f"unexpected label: {entry['label']}"
    )


def test_export_idempotent_overwrite(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()
    run_id = "20260520T0001Z-step8t3b"
    _make_minimal_run(runs_dir / run_id, run_id, finished=True)
    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, str(script),
             "--runs-dir", str(runs_dir), "--out-dir", str(out_dir)],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0
    # 第二次跑不应留下脏文件:目录只有 1 个 run + 1 个 index
    runs_listed = list((out_dir / "runs").iterdir())
    assert len(runs_listed) == 1


def test_export_skips_run_with_missing_meta(tmp_path: Path):
    """没 meta.json 的子目录被 skip + warning,不影响其它 run。"""
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()
    # 一个合法 run
    good_id = "20260520T0003Z-step8t3d"
    _make_minimal_run(runs_dir / good_id, good_id, finished=True)
    # 一个没 meta.json 的目录
    (runs_dir / "broken_no_meta").mkdir()
    (runs_dir / "broken_no_meta" / "stray_file.txt").write_text("")

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, f"stderr={result.stderr}"
    idx = json.loads((out_dir / "runs.index.json").read_text())
    # 仅 good_id 应该出现
    assert [e["run_id"] for e in idx["runs"]] == [good_id]
    # 坏目录不被拷贝
    assert not (out_dir / "runs" / "broken_no_meta").exists()


def test_export_unknown_run_id_fails(tmp_path: Path):
    """显式 --run-id 指定了不存在的 id 时,exit 2 + 不写空 index。"""
    runs_dir = tmp_path / "runs"
    out_dir = tmp_path / "out"
    runs_dir.mkdir()
    good_id = "20260520T0004Z-step8t3e"
    _make_minimal_run(runs_dir / good_id, good_id, finished=True)

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(out_dir),
         "--run-id", "nonexistent-run"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2, f"expected exit 2, got {result.returncode}; stderr={result.stderr}"


def test_export_refuses_overlap_out_and_runs_dir(tmp_path: Path):
    """--out-dir 与 --runs-dir 重叠 / 互为父子目录时拒绝运行(避免 rm 源)。"""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    good_id = "20260520T0005Z-step8t3f"
    _make_minimal_run(runs_dir / good_id, good_id, finished=True)

    script = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"

    # case 1: --out-dir == --runs-dir
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(runs_dir)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2, f"expected exit 2 (same dir); stderr={result.stderr}"

    # case 2: --out-dir nested under --runs-dir
    nested = runs_dir / "out_inside"
    result = subprocess.run(
        [sys.executable, str(script),
         "--runs-dir", str(runs_dir), "--out-dir", str(nested)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2, f"expected exit 2 (nested out under runs); stderr={result.stderr}"

    # case 3: --runs-dir nested under --out-dir(理论也禁,因为 mkdir(out_dir) 会建出 runs_dir 的祖先)
    # 跳过此 case:用户极少这样跑,case 1+2 已覆盖大部分实际 footgun
