"""模块 F —— HallOfFame。

每岛 + 全局共用同一个类(由 scope/island_id 区分)。
准入:(fitness ≥ fitness_threshold) ∧ (与所有现有成员 species_jaccard_distance ≥ jaccard_threshold)。
容量满淘汰:候选 fitness 高且独立 → 替换"距候选最近"的低 fitness 成员。

返回 list[HallOfFameEvent](来自 pokeevo.persistence.schema),供 EvolutionLogWriter 追加。
0 events = reject;1 event = direct add;2 events = evict + add。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from pokeevo.genome import TeamGenome, genome_hash
from pokeevo.logging_setup import get_logger
from pokeevo.persistence.codec import encode_genome_ref
from pokeevo.persistence.schema import HallOfFameEvent

_logger = get_logger("island.halloffame")


@dataclass(frozen=True, slots=True)
class HallOfFameEntry:
    genome: TeamGenome
    fitness_at_admit: float
    generation_admitted: int


def species_jaccard_distance(g1: TeamGenome, g2: TeamGenome) -> float:
    """物种集合的 Jaccard 距离:1 - |∩| / |∪|。"""
    s1 = {g.species for g in g1.members}
    s2 = {g.species for g in g2.members}
    union = s1 | s2
    if not union:
        return 0.0
    inter = s1 & s2
    return 1.0 - len(inter) / len(union)


class HallOfFame:
    def __init__(
        self,
        *,
        capacity: int,
        fitness_threshold: float = 0.55,
        jaccard_threshold: float = 0.34,
        scope: Literal["island", "global"] = "global",
        island_id: int | None = None,
    ) -> None:
        if capacity < 1:
            raise ValueError(f"capacity must be >= 1, got {capacity}")
        if scope == "island" and island_id is None:
            raise ValueError("scope='island' requires island_id to be an int")
        if scope == "global" and island_id is not None:
            raise ValueError("scope='global' requires island_id=None")
        self._capacity = capacity
        self._fitness_threshold = fitness_threshold
        self._jaccard_threshold = jaccard_threshold
        self._scope = scope
        self._island_id = island_id
        self._members: list[HallOfFameEntry] = []

    def admit(
        self,
        candidate: TeamGenome,
        fitness: float,
        generation: int,
        now_iso: str | None = None,
    ) -> list[HallOfFameEvent]:
        # NaN-safe: NaN < x is False, so this rejects NaN naturally
        if not (fitness >= self._fitness_threshold):
            return []

        now = now_iso or datetime.now(timezone.utc).isoformat()
        cand_ref = encode_genome_ref(candidate)

        # 与现有成员的物种距离。近亲(< threshold)不再无条件拒,改为
        # in-niche elitism:同生态位内更强者就地替换现任。
        nearest_entry = None
        if self._members:
            distances = [
                (entry, species_jaccard_distance(candidate, entry.genome))
                for entry in self._members
            ]
            nearest_entry, nearest_dist = min(distances, key=lambda x: x[1])
            near = [d for (_, d) in distances if d < self._jaccard_threshold]
            if near:
                # 不变量保护:近邻多个成员=落在拥挤生态位,替换单个会残留近亲对,
                # 破坏"成员两两 ≥ threshold"。保守拒绝。
                if len(near) > 1:
                    return []
                # 仅近邻一个成员(=nearest_entry):候选严格更强才就地替换,
                # 否则保留现任。容量不变,不触发对其他成员的判断。
                if fitness <= nearest_entry.fitness_at_admit:
                    return []
                evicted_ref = encode_genome_ref(nearest_entry.genome)
                self._members.remove(nearest_entry)
                self._members.append(HallOfFameEntry(
                    genome=candidate, fitness_at_admit=fitness,
                    generation_admitted=generation,
                ))
                return [
                    HallOfFameEvent(
                        timestamp=now, event="evict", scope=self._scope,
                        island_id=self._island_id, generation=generation,
                        genome=evicted_ref,
                        reason=f"in_niche_upgrade_{cand_ref.genome_hash[:8]}",
                    ),
                    HallOfFameEvent(
                        timestamp=now, event="add", scope=self._scope,
                        island_id=self._island_id, generation=generation,
                        genome=cand_ref, reason="admitted",
                    ),
                ]

        # 容量未满 → 直接 add
        if len(self._members) < self._capacity:
            new_entry = HallOfFameEntry(
                genome=candidate, fitness_at_admit=fitness,
                generation_admitted=generation,
            )
            self._members.append(new_entry)
            return [HallOfFameEvent(
                timestamp=now, event="add", scope=self._scope,
                island_id=self._island_id, generation=generation,
                genome=cand_ref, reason="admitted",
            )]

        # 容量满:nearest 必然存在(_members 非空)
        min_fitness = min(e.fitness_at_admit for e in self._members)
        if fitness <= min_fitness:
            return []
        # 替换距候选最近的成员;若该最近成员 fitness 已是最高,可能不被替换
        if fitness <= nearest_entry.fitness_at_admit:
            return []

        evicted_ref = encode_genome_ref(nearest_entry.genome)
        self._members.remove(nearest_entry)
        new_entry = HallOfFameEntry(
            genome=candidate, fitness_at_admit=fitness,
            generation_admitted=generation,
        )
        self._members.append(new_entry)
        return [
            HallOfFameEvent(
                timestamp=now, event="evict", scope=self._scope,
                island_id=self._island_id, generation=generation,
                genome=evicted_ref,
                reason=f"evicted_by_{cand_ref.genome_hash[:8]}",
            ),
            HallOfFameEvent(
                timestamp=now, event="add", scope=self._scope,
                island_id=self._island_id, generation=generation,
                genome=cand_ref, reason="admitted",
            ),
        ]

    def members(self) -> tuple[HallOfFameEntry, ...]:
        return tuple(self._members)

    def genomes(self) -> tuple[TeamGenome, ...]:
        return tuple(e.genome for e in self._members)

    def size(self) -> int:
        return len(self._members)

    def sync_event(self, event: HallOfFameEvent) -> None:
        """Idempotent 应用外部 admit 决策(用于岛端 global HoF 副本同步)。

        Step 6 加:manager 主控 global HoF + 广播事件给岛;岛端走此方法
        而非 admit,直接照搬决策不跑准入判断。

        - add: 解码 event.genome → TeamGenome,加入 _members(若已存在同 hash
          成员 no-op,保持幂等)。不写盘(岛端副本是纯内存只读)。
        - evict: 按 genome_hash 移除;不存在则 warning(理论上 manager 保证
          广播顺序,不应发生)。
        """
        from pokeevo.persistence.codec import decode_genome_ref
        cand_hash = event.genome.genome_hash
        if event.event == "add":
            for entry in self._members:
                if genome_hash(entry.genome) == cand_hash:
                    return  # 已存在,幂等 no-op
            decoded = decode_genome_ref(event.genome)
            self._members.append(HallOfFameEntry(
                genome=decoded,
                fitness_at_admit=0.0,
                generation_admitted=event.generation,
            ))
        elif event.event == "evict":
            for entry in list(self._members):
                if genome_hash(entry.genome) == cand_hash:
                    self._members.remove(entry)
                    return
            _logger.warning(
                "sync_event evict unknown hash=%s scope=%s island_id=%s",
                cand_hash, self._scope, self._island_id,
            )
        else:
            raise ValueError(f"unknown event type: {event.event!r}")
