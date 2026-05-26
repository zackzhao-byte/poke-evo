"""持久化 schema —— 集中 dataclass + SCHEMA_VERSION。

前后端共用契约。所有 dataclass 都是 frozen+slots;字段名 / 顺序是契约,
不要随便改名。新增字段保持 backward-compatible 时 minor 升;删除 / 改名 / 改义
要 major 升并提供 migration。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class RunMeta:
    """run 级元信息;写在 runs/<run_id>/meta.json,一次写 + 关停时补 finished_at。"""

    schema_version: str
    run_id: str
    started_at: str                       # ISO8601 UTC
    finished_at: str | None               # None = 仍在跑或异常终止
    config: dict                          # config/default.yaml 的快照,原样存
    seeds: dict[str, int]                 # 例 {"global": 42, "island_0": 1, ...}
    island_count: int
    git_head: str | None                  # 启动时 HEAD sha;非 git 仓库为 None
    status: str = "running"               # running | finished | paused;旧 run 无此字段 → load_meta 推断


@dataclass(frozen=True, slots=True)
class GenomeRef:
    """genome 的自包含引用:hash 用于查表,encoded 是 base64(encode(genome)) 反序列化用。

    reader 拿到 GenomeRef 不需要运行期的 species pool 就能还原 TeamGenome,
    解耦前端 / analyze_run.py 与运行时数据层。
    """

    genome_hash: str
    encoded: str                          # standard base64,见 codec.py


@dataclass(frozen=True, slots=True)
class GenerationSummary:
    """一代摘要;写在 timeline.jsonl 每行一条。"""

    island_id: int
    generation: int
    best_fitness: float
    mean_fitness: float
    std_fitness: float
    diversity_index: float                # Step 5 给语义;本 step 占位 0.0
    archetype_histogram: dict[str, int]   # Step 7 才填;本 step 接受 {}
    top_team_hashes: list[str]            # 前 10 个 genome hash
    hof_size_island: int
    hof_size_global: int
    wall_clock_seconds: float


@dataclass(frozen=True, slots=True)
class IndividualRecord:
    """一代内某个体的明细。"""

    genome: GenomeRef
    fitness: float
    win_rate: float
    opponent_hashes: list[str]            # 这一代对手的 genome_hash 列表
    wins_vs: dict[str, int]               # opponent_hash -> 胜场,聚合 G 局后


@dataclass(frozen=True, slots=True)
class GenerationDetail:
    """一代完整种群;写在 generations/island<i>_gen<g>.json,整代原子一次写。"""

    island_id: int
    generation: int
    individuals: list[IndividualRecord]
    sparse_winrate_matrix: list[tuple[str, str, int, int]]   # 每元素 (a_hash, b_hash, wins_a, total)


@dataclass(frozen=True, slots=True)
class HallOfFameEvent:
    """名人堂的 add/evict 事件;append 到 halloffame/{island<i>,global}.jsonl。"""

    timestamp: str                        # ISO8601
    event: Literal["add", "evict"]
    scope: Literal["island", "global"]
    island_id: int | None                 # global scope 时为 None
    generation: int
    genome: GenomeRef
    reason: str                           # 自由文本


@dataclass(frozen=True, slots=True)
class MigrationEvent:
    """迁移事件;append 到 migrations.jsonl。"""

    timestamp: str
    generation: int
    from_island: int
    to_island: int
    migrant: GenomeRef
    replaced: GenomeRef | None            # None = 还未触发替换
    reevaluated_fitness: float | None     # None = 未重评估
