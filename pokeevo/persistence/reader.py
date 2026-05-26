"""演化日志 reader —— 最小集,只解析 writer 产出。

Reader 不做字段级 validation(scope/event Literal 取值由 dataclass 反序列化时
不强制);只在 load_meta 校验 schema_version major 兼容。坏的 JSONL 行容忍并
warning,坏的 generation JSON 直接抛(整代写是原子的,坏了就是真坏)。
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Callable, Iterator, Literal, TypeVar

from pokeevo.logging_setup import get_logger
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

_logger = get_logger("persistence.reader")

_T = TypeVar("_T")


class SchemaVersionMismatch(Exception):
    """schema_version 的 major 与当前 SCHEMA_VERSION 不匹配。"""


def _major(version: str) -> str:
    return version.split(".", 1)[0]


def load_meta(run_dir: Path | str) -> RunMeta:
    run_dir = Path(run_dir)
    data = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    if "schema_version" not in data:
        raise SchemaVersionMismatch(
            f"meta.json missing 'schema_version' field; expected {SCHEMA_VERSION!r}"
        )
    file_version = data["schema_version"]
    if _major(file_version) != _major(SCHEMA_VERSION):
        raise SchemaVersionMismatch(
            f"schema_version major mismatch: file={file_version!r}, "
            f"current={SCHEMA_VERSION!r}"
        )
    # status 向后兼容:旧 meta 无该字段 → 按 finished_at 推断
    if "status" not in data:
        data["status"] = "finished" if data.get("finished_at") is not None else "running"
    # 仅保留 RunMeta 已知字段,容忍未来新增的额外 key(前向兼容)
    known = {f.name for f in dataclasses.fields(RunMeta)}
    return RunMeta(**{k: v for k, v in data.items() if k in known})


def iter_timeline(run_dir: Path | str) -> Iterator[GenerationSummary]:
    yield from _iter_jsonl(
        Path(run_dir) / "timeline.jsonl",
        _dict_to_generation_summary,
    )


def load_generation_detail(
    run_dir: Path | str, island_id: int, generation: int
) -> GenerationDetail:
    path = Path(run_dir) / "generations" / f"island{island_id}_gen{generation}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return _dict_to_generation_detail(data)


def iter_hof_events(
    run_dir: Path | str,
    scope: Literal["island", "global"],
    island_id: int | None = None,
) -> Iterator[HallOfFameEvent]:
    if scope == "island" and island_id is None:
        raise ValueError("scope='island' 时 island_id 必须给 int")
    if scope == "global" and island_id is not None:
        raise ValueError("scope='global' 时 island_id 必须为 None")
    if scope == "island":
        path = Path(run_dir) / "halloffame" / f"island{island_id}.jsonl"
    else:
        path = Path(run_dir) / "halloffame" / "global.jsonl"
    yield from _iter_jsonl(path, _dict_to_hof_event)


def iter_migrations(run_dir: Path | str) -> Iterator[MigrationEvent]:
    yield from _iter_jsonl(
        Path(run_dir) / "migrations.jsonl",
        _dict_to_migration_event,
    )


# ---------- 内部 ----------

def _iter_jsonl(path: Path, dict_to_record: Callable[[dict], _T]) -> Iterator[_T]:
    if not path.exists():
        return
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                _logger.warning(
                    "skip corrupt line %d in %s (partial tail tolerated)",
                    lineno, path,
                )
                continue
            yield dict_to_record(obj)


def _dict_to_genome_ref(d: dict) -> GenomeRef:
    return GenomeRef(**d)


def _dict_to_generation_summary(d: dict) -> GenerationSummary:
    return GenerationSummary(**d)


def _dict_to_individual_record(d: dict) -> IndividualRecord:
    return IndividualRecord(
        genome=_dict_to_genome_ref(d["genome"]),
        fitness=d["fitness"],
        win_rate=d["win_rate"],
        opponent_hashes=d["opponent_hashes"],
        wins_vs=d["wins_vs"],
    )


def _dict_to_generation_detail(d: dict) -> GenerationDetail:
    return GenerationDetail(
        island_id=d["island_id"],
        generation=d["generation"],
        individuals=[_dict_to_individual_record(x) for x in d["individuals"]],
        # JSON 反序列化的 list-of-list 还原成 tuple-of-tuple
        sparse_winrate_matrix=[tuple(row) for row in d["sparse_winrate_matrix"]],
    )


def _dict_to_hof_event(d: dict) -> HallOfFameEvent:
    return HallOfFameEvent(
        timestamp=d["timestamp"],
        event=d["event"],
        scope=d["scope"],
        island_id=d["island_id"],
        generation=d["generation"],
        genome=_dict_to_genome_ref(d["genome"]),
        reason=d["reason"],
    )


def _dict_to_migration_event(d: dict) -> MigrationEvent:
    return MigrationEvent(
        timestamp=d["timestamp"],
        generation=d["generation"],
        from_island=d["from_island"],
        to_island=d["to_island"],
        migrant=_dict_to_genome_ref(d["migrant"]),
        replaced=_dict_to_genome_ref(d["replaced"]) if d.get("replaced") else None,
        reevaluated_fitness=d.get("reevaluated_fitness"),
    )
