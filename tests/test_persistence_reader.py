"""reader 单元测试 —— roundtrip / schema 版本 / partial JSONL 容错。"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from pokeevo.persistence.reader import (
    SchemaVersionMismatch,
    iter_hof_events,
    iter_migrations,
    iter_timeline,
    load_generation_detail,
    load_meta,
)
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


def _write_full_run(tmp_path: Path) -> Path:
    """用 writer 产出一份完整的 run,供 reader 反读测试。"""
    run_dir = tmp_path / "fullrun"

    meta = RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id="20260518T0000Z-deadbeef",
        started_at="2026-05-18T00:00:00Z",
        finished_at=None,
        config={"islands": 2},
        seeds={"global": 42, "island_0": 1, "island_1": 2},
        island_count=2,
        git_head="deadbeef",
    )
    summary = GenerationSummary(
        island_id=0, generation=0,
        best_fitness=0.7, mean_fitness=0.5, std_fitness=0.1,
        diversity_index=0.0, archetype_histogram={},
        top_team_hashes=["h0"], hof_size_island=1, hof_size_global=2,
        wall_clock_seconds=1.0,
    )
    ref = GenomeRef(genome_hash="h0", encoded="enc0")
    detail = GenerationDetail(
        island_id=0, generation=0,
        individuals=[
            IndividualRecord(genome=ref, fitness=0.6, win_rate=0.6,
                             opponent_hashes=["h1"], wins_vs={"h1": 2}),
        ],
        sparse_winrate_matrix=[("h0", "h1", 2, 3)],
    )
    hof = HallOfFameEvent(
        timestamp="2026-05-18T00:10:00Z",
        event="add", scope="island", island_id=0, generation=0,
        genome=ref, reason="seed",
    )
    global_hof = HallOfFameEvent(
        timestamp="2026-05-18T00:11:00Z",
        event="add", scope="global", island_id=None, generation=0,
        genome=ref, reason="seed",
    )
    mig = MigrationEvent(
        timestamp="2026-05-18T00:20:00Z",
        generation=5, from_island=0, to_island=1,
        migrant=ref, replaced=None, reevaluated_fitness=0.55,
    )

    # manager writer 写 meta / timeline / global hof / migration
    with EvolutionLogWriter(run_dir, role="manager") as m:
        m.write_meta(meta)
        m.append_timeline(summary)
        m.append_global_hof_event(global_hof)
        m.append_migration(mig)
        m.finalize_meta("2026-05-18T01:00:00Z")

    # island writer 写 detail + island hof —— manager 已建过 run_dir + 写过 meta
    # (Task 4 已让 island role 容忍 run_dir 非空)
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as i:
        i.write_generation_detail(detail)
        i.append_island_hof_event(hof)

    return run_dir


def test_load_meta_roundtrip(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    meta = load_meta(run_dir)
    assert isinstance(meta, RunMeta)
    assert meta.schema_version == SCHEMA_VERSION
    assert meta.finished_at == "2026-05-18T01:00:00Z"
    assert meta.island_count == 2


def test_iter_timeline_roundtrip(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    items = list(iter_timeline(run_dir))
    assert len(items) == 1
    assert isinstance(items[0], GenerationSummary)
    assert items[0].best_fitness == 0.7


def test_load_generation_detail_roundtrip(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    detail = load_generation_detail(run_dir, island_id=0, generation=0)
    assert isinstance(detail, GenerationDetail)
    assert detail.individuals[0].fitness == 0.6
    # sparse_winrate_matrix 是 list[tuple[...]];JSON 反序列化得回 list[list[...]],
    # reader 应在 dataclass 实例化时还原成 tuple
    assert isinstance(detail.sparse_winrate_matrix[0], tuple)


def test_iter_hof_events_island(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    items = list(iter_hof_events(run_dir, scope="island", island_id=0))
    assert len(items) == 1
    assert items[0].scope == "island"


def test_iter_hof_events_global(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    items = list(iter_hof_events(run_dir, scope="global"))
    assert len(items) == 1
    assert items[0].scope == "global"
    assert items[0].island_id is None


def test_iter_hof_events_scope_island_id_validation(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    with pytest.raises(ValueError, match="island_id"):
        list(iter_hof_events(run_dir, scope="island"))
    with pytest.raises(ValueError, match="global"):
        list(iter_hof_events(run_dir, scope="global", island_id=0))


def test_iter_migrations_roundtrip(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    items = list(iter_migrations(run_dir))
    assert len(items) == 1
    assert items[0].from_island == 0
    assert items[0].to_island == 1


def test_schema_version_mismatch_major(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    meta_path = run_dir / "meta.json"
    data = json.loads(meta_path.read_text())
    data["schema_version"] = "2.0"
    meta_path.write_text(json.dumps(data))
    with pytest.raises(SchemaVersionMismatch):
        load_meta(run_dir)


def test_schema_version_same_major_ok(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    meta_path = run_dir / "meta.json"
    data = json.loads(meta_path.read_text())
    data["schema_version"] = "1.99"
    meta_path.write_text(json.dumps(data))
    meta = load_meta(run_dir)  # 不应抛
    assert meta.schema_version == "1.99"


def test_iter_tolerates_partial_jsonl_tail(tmp_path: Path, caplog):
    import logging
    run_dir = _write_full_run(tmp_path)
    timeline = run_dir / "timeline.jsonl"
    with open(timeline, "ab") as fh:
        fh.write(b'{"island_id":0,"generation":1,"best_fitness":0.8')  # 半行
    # pokeevo root logger propagate=False,需手动附加 caplog.handler 才能捕获日志
    pokeevo_logger = logging.getLogger("pokeevo")
    pokeevo_logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger="pokeevo.persistence.reader"):
            items = list(iter_timeline(run_dir))
    finally:
        pokeevo_logger.removeHandler(caplog.handler)
    # 第一行正常解析;第二行半行被跳过
    assert len(items) == 1
    assert "skip corrupt line" in caplog.text, "应发出 warning 日志告诉用户跳过了坏行"


def test_load_generation_detail_corrupt_raises(tmp_path: Path):
    run_dir = _write_full_run(tmp_path)
    gen_path = run_dir / "generations" / "island0_gen0.json"
    gen_path.write_text("{not valid json")
    with pytest.raises(json.JSONDecodeError):
        load_generation_detail(run_dir, island_id=0, generation=0)


def test_iter_migrations_missing_file_yields_empty(tmp_path: Path):
    """整个 run 里从未发生迁移 → migrations.jsonl 不存在,iter 应 yield 空,不抛。"""
    run_dir = tmp_path / "no_migrations"
    # 用 island writer 创目录(manager 会建 migrations.jsonl 句柄,island 不会)
    with EvolutionLogWriter(run_dir, role="island", island_id=0) as w:
        pass
    assert not (run_dir / "migrations.jsonl").exists(), "前提:文件确实不存在"
    items = list(iter_migrations(run_dir))
    assert items == []


def test_iter_timeline_empty_file_yields_empty(tmp_path: Path):
    """manager init 建了空 timeline.jsonl 但从未 append → iter 应 yield 空,不抛。"""
    run_dir = tmp_path / "empty_timeline"
    with EvolutionLogWriter(run_dir, role="manager") as w:
        pass  # 不调 append_timeline
    timeline = run_dir / "timeline.jsonl"
    assert timeline.exists(), "manager init 应创空文件"
    assert timeline.stat().st_size == 0, "前提:文件大小为 0"
    items = list(iter_timeline(run_dir))
    assert items == []


def test_public_api_imports():
    """spec §8 公共 API 必须能从 pokeevo.persistence 顶层 import。"""
    from pokeevo.persistence import (
        SCHEMA_VERSION,
        RunMeta,
        GenomeRef,
        GenerationSummary,
        IndividualRecord,
        GenerationDetail,
        HallOfFameEvent,
        MigrationEvent,
        EvolutionLogWriter,
        load_meta,
        iter_timeline,
        load_generation_detail,
        iter_hof_events,
        iter_migrations,
        SchemaVersionMismatch,
        encode_genome_ref,
        decode_genome_ref,
        generate_run_id,
    )
    # 每个 symbol 都拿到
    assert SCHEMA_VERSION == "1.0"
    assert EvolutionLogWriter is not None


def test_load_meta_without_status_defaults_to_finished(tmp_path):
    """旧 run 的 meta.json 无 status 字段 → load_meta 不崩,status 回退。"""
    import orjson
    from pokeevo.persistence.reader import load_meta
    run_dir = tmp_path / "20260101T0000Z-oldrun"
    run_dir.mkdir()
    # 模拟旧 schema:无 status 字段,finished_at 非 None
    (run_dir / "meta.json").write_bytes(orjson.dumps({
        "schema_version": "1.0", "run_id": run_dir.name,
        "started_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T01:00:00+00:00",
        "config": {}, "seeds": {}, "island_count": 2, "git_head": None,
    }))
    meta = load_meta(run_dir)
    # 旧 run finished_at 非 None → status 推断为 finished
    assert meta.status == "finished"


def test_load_meta_without_status_running_when_no_finished_at(tmp_path):
    import orjson
    from pokeevo.persistence.reader import load_meta
    run_dir = tmp_path / "20260101T0000Z-partial"
    run_dir.mkdir()
    (run_dir / "meta.json").write_bytes(orjson.dumps({
        "schema_version": "1.0", "run_id": run_dir.name,
        "started_at": "2026-01-01T00:00:00+00:00", "finished_at": None,
        "config": {}, "seeds": {}, "island_count": 2, "git_head": None,
    }))
    meta = load_meta(run_dir)
    assert meta.status == "running"


def test_end_to_end_demo(tmp_path: Path):
    """spec §12 验证标准的 5 行 demo:writer 写 → reader 读回。"""
    from pokeevo.persistence import (
        SCHEMA_VERSION,
        EvolutionLogWriter,
        GenerationSummary,
        RunMeta,
        generate_run_id,
        iter_timeline,
        load_meta,
    )

    run_id = generate_run_id()
    run_dir = tmp_path / "runs" / run_id

    meta = RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id=run_id,
        started_at="2026-05-18T00:00:00Z",
        finished_at=None,
        config={"demo": True},
        seeds={"global": 1},
        island_count=1,
        git_head=None,
    )
    summary = GenerationSummary(
        island_id=0, generation=0,
        best_fitness=0.5, mean_fitness=0.3, std_fitness=0.1,
        diversity_index=0.0, archetype_histogram={},
        top_team_hashes=[], hof_size_island=0, hof_size_global=0,
        wall_clock_seconds=0.0,
    )

    with EvolutionLogWriter(run_dir, role="manager") as w:
        w.write_meta(meta)
        w.append_timeline(summary)
        w.finalize_meta("2026-05-18T00:30:00Z")

    loaded_meta = load_meta(run_dir)
    assert loaded_meta.run_id == run_id
    assert loaded_meta.finished_at == "2026-05-18T00:30:00Z"
    loaded = list(iter_timeline(run_dir))
    assert len(loaded) == 1
    assert loaded[0].best_fitness == 0.5
