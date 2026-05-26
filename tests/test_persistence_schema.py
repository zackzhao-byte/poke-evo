"""schema 层单元测试 —— 验证 dataclass 不可变性、字段集稳定、版本常量正确。"""
from __future__ import annotations

import dataclasses
import re

import pytest

from pokeevo.persistence.schema import (
    SCHEMA_VERSION,
    RunMeta,
    GenomeRef,
    GenerationSummary,
    IndividualRecord,
    GenerationDetail,
    HallOfFameEvent,
    MigrationEvent,
)


ALL_DATACLASSES = [
    RunMeta,
    GenomeRef,
    GenerationSummary,
    IndividualRecord,
    GenerationDetail,
    HallOfFameEvent,
    MigrationEvent,
]


@pytest.mark.parametrize("cls", ALL_DATACLASSES)
def test_dataclasses_are_frozen_slots(cls):
    assert dataclasses.is_dataclass(cls), f"{cls.__name__} not a dataclass"
    params = cls.__dataclass_params__
    assert params.frozen, f"{cls.__name__} not frozen"
    assert "__slots__" in cls.__dict__, f"{cls.__name__} not slots"


def test_schema_version_constant():
    assert SCHEMA_VERSION == "1.0"
    assert re.fullmatch(r"\d+\.\d+", SCHEMA_VERSION), "SCHEMA_VERSION must be MAJOR.MINOR"


def test_run_meta_field_set_stable():
    sample = RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id="x",
        started_at="2026-05-18T00:00:00Z",
        finished_at=None,
        config={},
        seeds={"global": 42},
        island_count=4,
        git_head=None,
    )
    expected = {
        "schema_version", "run_id", "started_at", "finished_at",
        "config", "seeds", "island_count", "git_head", "status",
    }
    assert set(dataclasses.asdict(sample).keys()) == expected


def test_generation_summary_field_set_stable():
    sample = GenerationSummary(
        island_id=0, generation=0,
        best_fitness=0.0, mean_fitness=0.0, std_fitness=0.0,
        diversity_index=0.0, archetype_histogram={},
        top_team_hashes=[], hof_size_island=0, hof_size_global=0,
        wall_clock_seconds=0.0,
    )
    expected = {
        "island_id", "generation", "best_fitness", "mean_fitness", "std_fitness",
        "diversity_index", "archetype_histogram", "top_team_hashes",
        "hof_size_island", "hof_size_global", "wall_clock_seconds",
    }
    assert set(dataclasses.asdict(sample).keys()) == expected


def test_frozen_assignment_blocked():
    ref = GenomeRef(genome_hash="abc", encoded="xyz")
    with pytest.raises(dataclasses.FrozenInstanceError):
        ref.genome_hash = "tampered"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# 字段集稳定性测试 —— 5 个剩余 dataclass
# ---------------------------------------------------------------------------

_GENOME_REF = GenomeRef(genome_hash="h1", encoded="enc1")
_GENOME_REF2 = GenomeRef(genome_hash="h2", encoded="enc2")

_INDIVIDUAL = IndividualRecord(
    genome=_GENOME_REF,
    fitness=1.0,
    win_rate=0.5,
    opponent_hashes=["h2"],
    wins_vs={"h2": 3},
)

_FIELD_STABILITY_CASES: list[tuple[object, set[str]]] = [
    (
        _GENOME_REF,
        {"genome_hash", "encoded"},
    ),
    (
        _INDIVIDUAL,
        {"genome", "fitness", "win_rate", "opponent_hashes", "wins_vs"},
    ),
    (
        GenerationDetail(
            island_id=0,
            generation=0,
            individuals=[_INDIVIDUAL],
            sparse_winrate_matrix=[("h1", "h2", 3, 5)],
        ),
        {"island_id", "generation", "individuals", "sparse_winrate_matrix"},
    ),
    (
        HallOfFameEvent(
            timestamp="2026-05-18T00:00:00Z",
            event="add",
            scope="island",
            island_id=0,
            generation=1,
            genome=_GENOME_REF,
            reason="best",
        ),
        {"timestamp", "event", "scope", "island_id", "generation", "genome", "reason"},
    ),
    (
        MigrationEvent(
            timestamp="2026-05-18T00:00:00Z",
            generation=2,
            from_island=0,
            to_island=1,
            migrant=_GENOME_REF,
            replaced=_GENOME_REF2,
            reevaluated_fitness=0.8,
        ),
        {
            "timestamp", "generation", "from_island", "to_island",
            "migrant", "replaced", "reevaluated_fitness",
        },
    ),
]

_STABILITY_IDS = [
    "GenomeRef",
    "IndividualRecord",
    "GenerationDetail",
    "HallOfFameEvent",
    "MigrationEvent",
]


@pytest.mark.parametrize("sample,expected_fields", _FIELD_STABILITY_CASES, ids=_STABILITY_IDS)
def test_field_set_stable(sample: object, expected_fields: set[str]):
    actual = set(dataclasses.asdict(sample).keys())
    assert actual == expected_fields
