"""EvolutionLogWriter 单元测试 —— Task 4 覆盖骨架(目录/role/句柄);Task 5/6 扩展。"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from pokeevo.persistence.schema import (
    SCHEMA_VERSION,
    GenerationDetail,
    GenerationSummary,
    GenomeRef,
    HallOfFameEvent,
    IndividualRecord,
    MigrationEvent,
    RunMeta,
)
from pokeevo.persistence.writer import EvolutionLogWriter


def test_directory_setup_manager(tmp_path: Path):
    run_dir = tmp_path / "run1"
    writer = EvolutionLogWriter(run_dir, role="manager")
    try:
        assert run_dir.is_dir()
        assert (run_dir / "generations").is_dir()
        assert (run_dir / "halloffame").is_dir()
        assert (run_dir / "cache").is_dir()
        assert (run_dir / "logs").is_dir()
        assert (run_dir / "replays").is_dir()
        assert (run_dir / "timeline.jsonl").is_file()
        assert (run_dir / "halloffame" / "global.jsonl").is_file()
        assert (run_dir / "migrations.jsonl").is_file()
    finally:
        writer.close()


def test_directory_setup_island(tmp_path: Path):
    run_dir = tmp_path / "run2"
    writer = EvolutionLogWriter(run_dir, role="island", island_id=0)
    try:
        assert (run_dir / "generations").is_dir()
        assert (run_dir / "halloffame").is_dir()
        assert (run_dir / "cache").is_dir()
        assert (run_dir / "logs").is_dir()
        assert (run_dir / "replays").is_dir()
        assert (run_dir / "halloffame" / "island0.jsonl").is_file()
    finally:
        writer.close()


def test_manager_existing_empty_run_dir_accepted(tmp_path: Path):
    run_dir = tmp_path / "run3"
    run_dir.mkdir()
    writer = EvolutionLogWriter(run_dir, role="manager")
    writer.close()


def test_manager_existing_nonempty_run_dir_rejected(tmp_path: Path):
    run_dir = tmp_path / "run4"
    run_dir.mkdir()
    (run_dir / "some_file.txt").write_text("preexisting")
    with pytest.raises(FileExistsError):
        EvolutionLogWriter(run_dir, role="manager")


def test_island_accepts_run_dir_pre_created_by_manager(tmp_path: Path):
    """Step 5 真实场景:manager 先建 run_dir + 写 meta;岛子进程后启动 island writer。"""
    run_dir = tmp_path / "run5"
    # 先 manager
    with EvolutionLogWriter(run_dir, role="manager") as m:
        (run_dir / "meta.json").write_text('{"placeholder": true}')
    # 再 island —— 不应 FileExistsError
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as i:
        assert (run_dir / "halloffame").is_dir()


def test_role_manager_must_not_pass_island_id(tmp_path: Path):
    with pytest.raises(ValueError, match="manager"):
        EvolutionLogWriter(tmp_path / "r", role="manager", island_id=0)


def test_role_island_requires_island_id(tmp_path: Path):
    with pytest.raises(ValueError, match="island_id"):
        EvolutionLogWriter(tmp_path / "r", role="island")


def test_role_invalid_value(tmp_path: Path):
    with pytest.raises(ValueError, match="role"):
        EvolutionLogWriter(tmp_path / "r", role="bogus")  # type: ignore[arg-type]


def test_context_manager_closes(tmp_path: Path):
    run_dir = tmp_path / "ctx"
    with EvolutionLogWriter(run_dir, role="manager") as w:
        assert run_dir.is_dir()
        handles_snapshot = list(w._append_handles.values())
    assert w._closed
    assert all(fh.closed for fh in handles_snapshot), "全部 append 句柄应在 __exit__ 后关闭"
    # close 后再 close 应幂等(不抛)
    w.close()


def _sample_meta() -> RunMeta:
    return RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id="20260518T0000Z-deadbeef",
        started_at="2026-05-18T00:00:00Z",
        finished_at=None,
        config={"islands": 4},
        seeds={"global": 42, "island_0": 1},
        island_count=4,
        git_head="deadbeef",
    )


def _sample_summary(g: int = 0) -> GenerationSummary:
    return GenerationSummary(
        island_id=0, generation=g,
        best_fitness=0.7, mean_fitness=0.5, std_fitness=0.1,
        diversity_index=0.0, archetype_histogram={},
        top_team_hashes=["h0", "h1"], hof_size_island=2, hof_size_global=4,
        wall_clock_seconds=3.14,
    )


def _sample_genome_ref(suffix: str = "a") -> GenomeRef:
    return GenomeRef(genome_hash=f"hash{suffix}", encoded=f"enc{suffix}")


def test_write_meta_and_finalize(tmp_path: Path):
    run_dir = tmp_path / "rm"
    with EvolutionLogWriter(run_dir, role="manager") as w:
        w.write_meta(_sample_meta())
        meta_path = run_dir / "meta.json"
        assert meta_path.exists()
        loaded = json.loads(meta_path.read_text())
        assert loaded["finished_at"] is None
        assert loaded["schema_version"] == SCHEMA_VERSION

        w.finalize_meta("2026-05-18T01:00:00Z")
        loaded = json.loads(meta_path.read_text())
        assert loaded["finished_at"] == "2026-05-18T01:00:00Z"
        # 其他字段不动
        assert loaded["run_id"] == "20260518T0000Z-deadbeef"


def test_write_meta_twice_raises(tmp_path: Path):
    with EvolutionLogWriter(tmp_path / "rm", role="manager") as w:
        w.write_meta(_sample_meta())
        with pytest.raises(RuntimeError, match="meta"):
            w.write_meta(_sample_meta())


def test_finalize_before_write_meta_raises(tmp_path: Path):
    with EvolutionLogWriter(tmp_path / "rm", role="manager") as w:
        with pytest.raises(RuntimeError, match="meta"):
            w.finalize_meta("2026-05-18T01:00:00Z")


def test_timeline_append_preserves_order(tmp_path: Path):
    run_dir = tmp_path / "rt"
    with EvolutionLogWriter(run_dir, role="manager") as w:
        for g in range(3):
            w.append_timeline(_sample_summary(g))
    lines = (run_dir / "timeline.jsonl").read_text().splitlines()
    assert len(lines) == 3
    parsed = [json.loads(line) for line in lines]
    assert [p["generation"] for p in parsed] == [0, 1, 2]


def test_global_hof_append(tmp_path: Path):
    run_dir = tmp_path / "rg"
    event = HallOfFameEvent(
        timestamp="2026-05-18T00:10:00Z",
        event="add", scope="global", island_id=None,
        generation=5, genome=_sample_genome_ref("g"), reason="win_rate_threshold",
    )
    with EvolutionLogWriter(run_dir, role="manager") as w:
        w.append_global_hof_event(event)
    line = (run_dir / "halloffame" / "global.jsonl").read_text().strip()
    parsed = json.loads(line)
    assert parsed["scope"] == "global"
    assert parsed["genome"]["genome_hash"] == "hashg"


def test_migration_append(tmp_path: Path):
    run_dir = tmp_path / "rmig"
    event = MigrationEvent(
        timestamp="2026-05-18T00:20:00Z",
        generation=10, from_island=0, to_island=1,
        migrant=_sample_genome_ref("m"),
        replaced=_sample_genome_ref("r"),
        reevaluated_fitness=0.6,
    )
    with EvolutionLogWriter(run_dir, role="manager") as w:
        w.append_migration(event)
    line = (run_dir / "migrations.jsonl").read_text().strip()
    parsed = json.loads(line)
    assert parsed["from_island"] == 0
    assert parsed["to_island"] == 1
    assert parsed["reevaluated_fitness"] == 0.6


def test_manager_cannot_call_island_methods(tmp_path: Path):
    with EvolutionLogWriter(tmp_path / "rmi", role="manager") as w:
        detail = GenerationDetail(island_id=0, generation=0, individuals=[], sparse_winrate_matrix=[])
        with pytest.raises(AssertionError):
            w.write_generation_detail(detail)
        with pytest.raises(AssertionError):
            w.append_island_hof_event(HallOfFameEvent(
                timestamp="t", event="add", scope="island", island_id=0,
                generation=0, genome=_sample_genome_ref(), reason="x",
            ))


def test_island_cannot_call_manager_methods(tmp_path: Path):
    with EvolutionLogWriter(tmp_path / "rim", role="island", island_id=0) as w:
        with pytest.raises(AssertionError):
            w.write_meta(_sample_meta())
        with pytest.raises(AssertionError):
            w.append_timeline(_sample_summary())
        with pytest.raises(AssertionError):
            w.append_global_hof_event(HallOfFameEvent(
                timestamp="t", event="add", scope="global", island_id=None,
                generation=0, genome=_sample_genome_ref(), reason="x",
            ))
        with pytest.raises(AssertionError):
            w.append_migration(MigrationEvent(
                timestamp="t", generation=0, from_island=0, to_island=1,
                migrant=_sample_genome_ref(), replaced=None, reevaluated_fitness=None,
            ))


def _sample_detail(generation: int = 0) -> GenerationDetail:
    return GenerationDetail(
        island_id=0,
        generation=generation,
        individuals=[
            IndividualRecord(
                genome=_sample_genome_ref("a"),
                fitness=0.6, win_rate=0.6,
                opponent_hashes=["hashb"],
                wins_vs={"hashb": 2},
            ),
        ],
        sparse_winrate_matrix=[("hasha", "hashb", 2, 3)],
    )


def test_generation_detail_atomic_write(tmp_path: Path):
    run_dir = tmp_path / "rd"
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as w:
        w.write_generation_detail(_sample_detail(0))
    target = run_dir / "generations" / "island0_gen0.json"
    assert target.exists()
    assert not (run_dir / "generations" / "island0_gen0.json.tmp").exists()
    loaded = json.loads(target.read_text())
    assert loaded["generation"] == 0
    assert len(loaded["individuals"]) == 1
    assert loaded["individuals"][0]["fitness"] == 0.6


def test_generation_detail_atomic_failure_preserves_old(tmp_path: Path):
    run_dir = tmp_path / "rdf"
    target = run_dir / "generations" / "island0_gen0.json"
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as w:
        # 先写一份"旧"代
        w.write_generation_detail(_sample_detail(0))
        old_content = target.read_text()

        # 第二次写时让 os.replace 抛
        with patch("pokeevo.persistence.writer.os.replace", side_effect=OSError("boom")):
            with pytest.raises(OSError, match="boom"):
                w.write_generation_detail(_sample_detail(0))

    # 旧文件应仍存在且内容未被覆盖
    assert target.read_text() == old_content
    # tmp 文件可能残留(由 reader 不识别 .tmp 兜底),但生产路径未被破坏
    # —— 这是 atomic write 的关键不变量


def test_island_hof_isolation(tmp_path: Path):
    run_dir = tmp_path / "rhi"
    event = HallOfFameEvent(
        timestamp="2026-05-18T00:00:00Z",
        event="add", scope="island", island_id=0,
        generation=3, genome=GenomeRef(genome_hash="hashi", encoded="enci"), reason="seed",
    )
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as w:
        w.append_island_hof_event(event)
    island_log = run_dir / "halloffame" / "island0.jsonl"
    global_log = run_dir / "halloffame" / "global.jsonl"
    assert island_log.exists()
    assert not global_log.exists(), "island writer 不应碰 global.jsonl"
    parsed = json.loads(island_log.read_text().strip())
    assert parsed["island_id"] == 0
    assert parsed["scope"] == "island"
    # JSONL 行不带 indent(_append_jsonl 不传 OPT_INDENT_2)
    assert b"\n  " not in island_log.read_bytes(), "JSONL 应是 dense,不带 indent"
    # 嵌套 GenomeRef 通过 asdict 展平 → stdlib json 互操 roundtrip
    assert parsed["genome"]["genome_hash"] == "hashi"
    assert parsed["genome"]["encoded"] == "enci"


def test_writer_resume_mode_appends_and_skips_nonempty_guard(tmp_path):
    """resume=True:既有非空 run_dir 不报 FileExistsError,append 续写 timeline。"""
    from pokeevo.persistence.writer import EvolutionLogWriter
    from pokeevo.persistence.schema import GenerationSummary, RunMeta, SCHEMA_VERSION
    run_dir = tmp_path / "run1"
    # 先正常建一个 run + 写 1 行 timeline + meta
    w = EvolutionLogWriter(run_dir, role="manager")
    w.write_meta(RunMeta(
        schema_version=SCHEMA_VERSION, run_id="run1",
        started_at="t0", finished_at=None, config={}, seeds={},
        island_count=1, git_head=None,
    ))
    w.append_timeline(_mk_summary(0))   # helper 见下
    w.close()
    # resume 打开:不报错,且能继续 append
    w2 = EvolutionLogWriter(run_dir, role="manager", resume=True)
    w2.append_timeline(_mk_summary(1))
    w2.mark_paused()
    w2.close()
    from pokeevo.persistence.reader import iter_timeline, load_meta
    rows = list(iter_timeline(run_dir))
    assert [r.generation for r in rows] == [0, 1]
    assert load_meta(run_dir).status == "paused"


def _mk_summary(gen):
    from pokeevo.persistence.schema import GenerationSummary
    return GenerationSummary(
        island_id=0, generation=gen, best_fitness=0.5, mean_fitness=0.5,
        std_fitness=0.0, diversity_index=0.0, archetype_histogram={},
        top_team_hashes=[], hof_size_island=0, hof_size_global=0,
        wall_clock_seconds=1.0,
    )


def test_two_islands_write_separate_files(tmp_path: Path):
    run_dir = tmp_path / "rmulti"
    # 模拟 2 个岛子进程顺序写(本测试不涉真多进程,只验文件路径分工)
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as w0:
        w0.write_generation_detail(_sample_detail(0))
    detail1 = dataclasses.replace(_sample_detail(0), island_id=1)
    with EvolutionLogWriter(run_dir, role="island", island_id=1) as w1:
        w1.write_generation_detail(detail1)
    assert (run_dir / "generations" / "island0_gen0.json").exists()
    assert (run_dir / "generations" / "island1_gen0.json").exists()
