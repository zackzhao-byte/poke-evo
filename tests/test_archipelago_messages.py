"""单元测试:进程间消息 dataclass(pickle 往返 + 字段)。"""
from __future__ import annotations

import pickle

import pytest

from pokeevo.archipelago.messages import (
    GlobalHofCandidate,
    MigrateDone,
    MigrateInbound,
    MigrateRequest,
    ShutdownSentinel,
    SummaryMsg,
    WorkerError,
)
from pokeevo.persistence.schema import GenerationSummary, GenomeRef, HallOfFameEvent


def _make_summary() -> GenerationSummary:
    return GenerationSummary(
        island_id=0, generation=1,
        best_fitness=0.7, mean_fitness=0.5, std_fitness=0.1,
        diversity_index=0.0, archetype_histogram={},
        top_team_hashes=["abc123"],
        hof_size_island=1, hof_size_global=2,
        wall_clock_seconds=12.3,
    )


def _make_hof_event() -> HallOfFameEvent:
    return HallOfFameEvent(
        timestamp="2026-05-19T10:00:00+00:00", event="add",
        scope="global", island_id=None, generation=1,
        genome=GenomeRef(genome_hash="h0", encoded="ZW5jMA=="),
        reason="admitted",
    )


@pytest.mark.parametrize("msg", [
    SummaryMsg(summary=_make_summary()),
    GlobalHofCandidate(island_id=0, generation=1, genome_encoded="ZW5j",
                       genome_hash="h1", fitness=0.8),
    MigrateRequest(island_id=0, generation=1, best_m_encoded=["a", "b"]),
    MigrateInbound(from_island=0, generation=1,
                   migrants_encoded=["m1", "m2"],
                   hof_broadcast=[_make_hof_event()]),
    MigrateDone(island_id=1, from_island=0, generation=1,
                migrant_encoded=["m1"], migrant_hashes=["mh1"],
                replaced_encoded=["r1"], replaced_hashes=["rh1"],
                migrant_fitnesses=[0.7]),
    ShutdownSentinel(reason="peer_crashed"),
    WorkerError(island_id=2, reason="port_in_use",
                traceback_text="Traceback ..."),
])
def test_message_pickle_roundtrip(msg) -> None:
    blob = pickle.dumps(msg)
    restored = pickle.loads(blob)
    assert restored == msg


def test_summary_msg_immutable() -> None:
    msg = SummaryMsg(summary=_make_summary())
    with pytest.raises((AttributeError, TypeError)):
        msg.summary = _make_summary()  # type: ignore[misc]
