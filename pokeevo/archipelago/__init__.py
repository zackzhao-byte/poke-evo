"""模块 G —— 多岛屿编排 + 迁移。

公共 API:
- ArchipelagoManager: 主进程编排,持 N 个岛子进程 + 迁移屏障 + 全局 HoF 主控
- ArchipelagoConfig: 配置 dataclass(岛数 / 代数 / 迁移参数 / HoF 容量等)
- messages: 进程间消息 dataclass(SummaryMsg / GlobalHofCandidate /
  MigrateRequest / MigrateInbound / MigrateDone / ShutdownSentinel /
  WorkerError),跨进程 pickle 安全
- migration: 纯函数(ring_dest / pick_best_m / pick_worst_m_indices)
- worker.island_main: 子进程入口,可作 multiprocessing.Process target

用法见 scripts/run_archipelago_demo.py。

下游 step 待补:
- 断点续跑(检测 meta.finished_at=None + cache 存在 → resume)
- worker 端 archetype histogram / diversity index 计算钩
- analyze_run.py 跨代锦标赛(读 timeline.jsonl + generations/*.json + cache)
- CLI 入口 pokeevo/run.py(--config config/default.yaml)
"""
from pokeevo.archipelago.manager import ArchipelagoConfig, ArchipelagoManager
from pokeevo.archipelago.messages import (
    GlobalHofCandidate,
    MigrateDone,
    MigrateInbound,
    MigrateRequest,
    ShutdownSentinel,
    SummaryMsg,
    WorkerError,
)
from pokeevo.archipelago.migration import (
    pick_best_m,
    pick_worst_m_indices,
    ring_dest,
)
from pokeevo.archipelago.worker import island_main

__all__ = [
    "ArchipelagoConfig",
    "ArchipelagoManager",
    "SummaryMsg",
    "GlobalHofCandidate",
    "MigrateRequest",
    "MigrateInbound",
    "MigrateDone",
    "ShutdownSentinel",
    "WorkerError",
    "ring_dest",
    "pick_best_m",
    "pick_worst_m_indices",
    "island_main",
]
