"""模块 G —— 进程间消息 dataclass。

所有消息 frozen=True,用于 multiprocessing.Queue 跨进程传输。
genome 字段统一用 base64-encoded str(`pokeevo.persistence.codec.encode_genome_ref`
拿到的 GenomeRef.encoded),避免跨进程 pickle TeamGenome(可避免但 base64
通用、序列化稳定且与持久化 schema 一致)。
"""
from __future__ import annotations

from dataclasses import dataclass

from pokeevo.persistence.schema import GenerationSummary, HallOfFameEvent


@dataclass(frozen=True)
class SummaryMsg:
    """岛 → manager:一代摘要,manager 写 timeline.jsonl。"""
    summary: GenerationSummary


@dataclass(frozen=True)
class GlobalHofCandidate:
    """岛 → manager:岛端 IslandRunner 给出的 global HoF 候选。

    manager 持有权威 global_hof,统一走 admit 决定是否真接受;岛端不预判。
    """
    island_id: int
    generation: int
    genome_encoded: str       # base64
    genome_hash: str
    fitness: float


@dataclass(frozen=True)
class MigrateRequest:
    """岛 → manager:本岛屏障到达,提交 best-M。

    best_m_encoded 顺序 = 按 fitness 降序(best 在 [0])。
    """
    island_id: int
    generation: int
    best_m_encoded: list[str]


@dataclass(frozen=True)
class MigrateInbound:
    """manager → 岛:本岛要接收的 migrants + 累积的 global HoF 广播。

    岛拿到后:
    1. 用 hof_broadcast 同步本岛的 global_hof_local 副本
    2. 对每个 migrants_encoded 解码 + 在本岛重评估 + 替换 worst-M
    3. 上报 MigrateDone
    """
    from_island: int
    generation: int
    migrants_encoded: list[str]
    hof_broadcast: list[HallOfFameEvent]


@dataclass(frozen=True)
class MigrateDone:
    """岛 → manager:实际完成迁移,manager 据此写 migrations.jsonl 每 migrant 一行。

    所有 list 字段同长度 = M;index i 对应同一对 (migrant_i, replaced_i)。
    """
    island_id: int                   # destination(本岛)
    from_island: int
    generation: int
    migrant_encoded: list[str]       # base64
    migrant_hashes: list[str]
    replaced_encoded: list[str]      # base64
    replaced_hashes: list[str]
    migrant_fitnesses: list[float]   # 在本岛重评估的 fitness


@dataclass(frozen=True)
class ShutdownSentinel:
    """manager → 岛:异常路径,让岛干净退出。

    岛在 inbox.get() 收到此消息后,清理 server / cache / writer 并退出。
    """
    reason: str


@dataclass(frozen=True)
class WorkerError:
    """岛 → manager:子进程内部异常,manager 据此触发 shutdown 全部岛。"""
    island_id: int
    reason: str
    traceback_text: str
