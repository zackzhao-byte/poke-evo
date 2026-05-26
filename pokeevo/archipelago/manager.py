"""模块 G —— 主进程编排。

设计要点:
- ArchipelagoManager 持 N 个 multiprocessing.Process(每岛一个)。
- 每岛一对 Queue:events_out_i(岛→manager)+ inbox_i(manager→岛)。
- daemon drain 线程:N 个轻量子线程,每线程一个 events_out_i,把消息合并到
  主线程消费的 merged_queue。
- 主线程跑 migration_coordinator:从 merged_queue 取消息,根据类型派发动作
  (写 timeline / 累积 global HoF candidate / pending migrate / 写 migration)。
- 屏障凑齐 N 个 MigrateRequest → 跑权威 global_hof.admit → 写 global.jsonl →
  打包 hof_broadcast → 环形分发 inbox。

测试钩:_handle_message(msg, state) 是"准纯函数"(返回 'actions' 列表 instead of
直接写盘 / queue.put),让 unit 测试可断言。它对 state 参数显式可变,且在
MigrateRequest 屏障路径上对 self._global_hof 有副作用(admit 权威 global HoF
是 spec D3 的语义,不可避免)。真正写盘 + queue.put 由 _apply_actions 执行。
"""
from __future__ import annotations

import dataclasses
import multiprocessing as mp
import queue
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from pokeevo.archipelago.messages import (
    GlobalHofCandidate, MigrateDone, MigrateInbound, MigrateRequest,
    ShutdownSentinel, SummaryMsg, WorkerError,
)
from pokeevo.archipelago.baseline import freeze_panel, read_baseline_genomes, write_baseline
from pokeevo.archipelago.migration import ring_dest
from pokeevo.archipelago.resume import ResumePlan, plan_resume, truncate_logs
from pokeevo.persistence.reader import load_meta
from pokeevo.data.ev_presets import EVSpread
from pokeevo.data.pool import Gen3Pool
from pokeevo.genome import TeamGenome
from pokeevo.island.halloffame import HallOfFame
from pokeevo.island.runner import IslandConfig
from pokeevo.logging_setup import get_logger
from pokeevo.persistence import (
    EvolutionLogWriter, RunMeta, SCHEMA_VERSION,
)
from pokeevo.persistence.codec import decode_genome_ref, encode_genome_ref
from pokeevo.persistence.schema import (
    GenomeRef, HallOfFameEvent, MigrationEvent,
)

_logger = get_logger("archipelago.manager")


@dataclass(frozen=True)
class ArchipelagoConfig:
    n_islands: int = 4
    n_generations: int = 40
    migration_every_k: int = 5
    migration_size_m: int = 2
    base_port: int = 8000
    island_population_size: int = 24
    elitism: int = 2
    n_opponents_from_population: int = 6
    g_battles_per_pair: int = 3
    hof_capacity_island: int = 8
    hof_capacity_global: int = 12
    hof_fitness_threshold: float = 0.0
    hof_jaccard_threshold: float = 0.34
    seed_base: int = 42
    battle_format: str = "gen3ou"
    baseline_panel_per_island: int = 2
    g_baseline: int = 1
    baseline_enabled: bool = True
    # 物种池裁剪上限(demo 脚本构造 pool 用)。存进 meta 以便续跑自动恢复,
    # 免去每次 --resume 都得手传 --pool-cap(漏传会缩错池 → KeyError 秒崩)。
    pool_cap: int = 28


@dataclass
class _CoordinatorState:
    n_islands: int
    pending_migrate: dict[int, MigrateRequest] = field(default_factory=dict)
    pending_global_hof_candidates: list[GlobalHofCandidate] = field(default_factory=list)
    summaries_count: int = 0


Action = tuple[str, ...]


class ArchipelagoManager:
    def __init__(
        self,
        *,
        config: ArchipelagoConfig,
        run_dir: Path,
        pool: Gen3Pool,
        ev_presets: Mapping[str, EVSpread],
        showdown_exec: Path,
        initial_populations: dict[int, list[TeamGenome]],
    ) -> None:
        if config.n_islands < 1:
            raise ValueError(f"n_islands must be >= 1, got {config.n_islands}")
        if set(initial_populations.keys()) != set(range(config.n_islands)):
            raise ValueError(
                f"initial_populations keys must be 0..{config.n_islands-1}, "
                f"got {sorted(initial_populations.keys())}"
            )
        for i, pop in initial_populations.items():
            if len(pop) != config.island_population_size:
                raise ValueError(
                    f"island {i} initial population size {len(pop)} != "
                    f"config.island_population_size {config.island_population_size}"
                )
        self._config = config
        self._run_dir = run_dir
        self._pool = pool
        self._ev_presets = ev_presets
        self._showdown_exec = showdown_exec
        self._initial_populations = initial_populations
        self._global_hof = HallOfFame(
            capacity=config.hof_capacity_global,
            fitness_threshold=config.hof_fitness_threshold,
            jaccard_threshold=config.hof_jaccard_threshold,
            scope="global", island_id=None,
        )
        self._writer: EvolutionLogWriter | None = None
        self._processes: list[mp.Process] = []
        self._events_outs: list[Any] = []  # mp.Queue typed as Any for cross-platform
        self._inboxes: list[Any] = []
        self._merged: queue.Queue | None = None
        self._drain_threads: list[threading.Thread] = []
        self._drain_stop = threading.Event()
        self._stop_event: Any = None
        self._stop_requested = False
        self._resume = False
        self._resume_plan: ResumePlan | None = None

    @classmethod
    def for_resume(
        cls, *, run_dir: Path, pool: Gen3Pool,
        ev_presets: Mapping[str, EVSpread], showdown_exec: Path,
        n_generations_override: int | None = None,
    ) -> "ArchipelagoManager":
        """从既有 run_dir 构造续跑 manager:读 meta 重建 config + 跑 ResumePlanner。

        n_generations_override:扩展代数用。普通续跑从 g_resume=min(末代)重跑(cache 命中)
        再续到 config.n_generations;给更大的值即可把已跑完的 run 续到更多代(如 30→40),
        因 worker 是 `for gen in range(resume_generation, n_generations)`,重跑末代无损(命中缓存)。
        """
        run_dir = Path(run_dir)
        meta = load_meta(run_dir)
        fields = {f.name for f in dataclasses.fields(ArchipelagoConfig)}
        config = ArchipelagoConfig(
            **{k: v for k, v in meta.config.items() if k in fields}
        )
        if n_generations_override is not None:
            if n_generations_override <= 0:
                raise ValueError(
                    f"n_generations_override 必须 >0,got {n_generations_override}"
                )
            config = dataclasses.replace(config, n_generations=n_generations_override)
        plan = plan_resume(run_dir, config.n_islands)
        mgr = cls(
            config=config, run_dir=run_dir, pool=pool, ev_presets=ev_presets,
            showdown_exec=showdown_exec,
            initial_populations=plan.island_start_populations,
        )
        mgr._resume = True
        mgr._resume_plan = plan
        return mgr

    def _handle_message(
        self, msg: Any, state: _CoordinatorState,
    ) -> list[Action]:
        actions: list[Action] = []
        if isinstance(msg, SummaryMsg):
            actions.append(("append_timeline", msg.summary))
            state.summaries_count += 1
            return actions
        if isinstance(msg, GlobalHofCandidate):
            state.pending_global_hof_candidates.append(msg)
            return actions
        if isinstance(msg, MigrateRequest):
            state.pending_migrate[msg.island_id] = msg
            if len(state.pending_migrate) == state.n_islands:
                hof_events: list[HallOfFameEvent] = []
                now = datetime.now(timezone.utc).isoformat()
                for cand in state.pending_global_hof_candidates:
                    decoded = decode_genome_ref(GenomeRef(
                        genome_hash=cand.genome_hash,
                        encoded=cand.genome_encoded,
                    ))
                    evts = self._global_hof.admit(
                        decoded, cand.fitness, cand.generation, now_iso=now,
                    )
                    hof_events.extend(evts)
                for e in hof_events:
                    actions.append(("append_global_hof_event", e))
                state.pending_global_hof_candidates.clear()
                requests = dict(state.pending_migrate)
                state.pending_migrate.clear()
                for src_id in range(state.n_islands):
                    dest = ring_dest(src_id, state.n_islands)
                    src_req = requests[src_id]
                    inbound = MigrateInbound(
                        from_island=src_id,
                        generation=src_req.generation,
                        migrants_encoded=src_req.best_m_encoded,
                        hof_broadcast=hof_events,
                    )
                    actions.append(("inbox_put", dest, inbound))
            return actions
        if isinstance(msg, MigrateDone):
            for i, mh in enumerate(msg.migrant_hashes):
                event = MigrationEvent(
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    generation=msg.generation,
                    from_island=msg.from_island,
                    to_island=msg.island_id,
                    migrant=GenomeRef(
                        genome_hash=mh, encoded=msg.migrant_encoded[i],
                    ),
                    replaced=GenomeRef(
                        genome_hash=msg.replaced_hashes[i],
                        encoded=msg.replaced_encoded[i],
                    ),
                    reevaluated_fitness=msg.migrant_fitnesses[i],
                )
                actions.append(("append_migration", event))
            return actions
        if isinstance(msg, WorkerError):
            actions.append(("worker_error", msg))
            return actions
        _logger.warning("unknown message type: %s", type(msg).__name__)
        return actions

    def _apply_actions(self, actions: list[Action]) -> None:
        for action in actions:
            kind = action[0]
            if kind == "append_timeline":
                assert self._writer is not None
                self._writer.append_timeline(action[1])
            elif kind == "append_global_hof_event":
                assert self._writer is not None
                self._writer.append_global_hof_event(action[1])
            elif kind == "append_migration":
                assert self._writer is not None
                self._writer.append_migration(action[1])
            elif kind == "inbox_put":
                _, dest_id, payload = action
                self._inboxes[dest_id].put(payload)
            elif kind == "worker_error":
                _logger.error(
                    "worker error from island %d: %s",
                    action[1].island_id, action[1].reason,
                )
            else:
                _logger.warning("unknown action kind: %s", kind)

    def run(self) -> None:
        if self._resume:
            self._run_resume()
            return
        # ---- 以下为全新 run 逻辑(fresh) ----
        self._run_dir.mkdir(parents=True, exist_ok=True)
        run_id = self._run_dir.name
        self._writer = EvolutionLogWriter(self._run_dir, role="manager")
        started_at = datetime.now(timezone.utc).isoformat()
        self._writer.write_meta(RunMeta(
            schema_version=SCHEMA_VERSION,
            run_id=run_id,
            started_at=started_at, finished_at=None,
            config=dataclasses.asdict(self._config),   # 完整 config
            seeds={
                "global": self._config.seed_base,
                **{f"island_{i}": self._config.seed_base + i
                   for i in range(self._config.n_islands)},
            },
            island_count=self._config.n_islands, git_head=None,
            status="running",
        ))
        # 冻结 baseline 面板(全新 run)
        panel_encoded: list[str] = []
        if self._config.baseline_enabled and self._config.baseline_panel_per_island > 0:
            panel = freeze_panel(
                self._initial_populations,
                per_island=self._config.baseline_panel_per_island,
            )
            write_baseline(self._run_dir, panel)
            panel_encoded = [encode_genome_ref(g).encoded for g in panel]
        self._spawn_and_coordinate(
            start_populations=self._initial_populations,
            resume_generation=0,
            island_hof_events={i: [] for i in range(self._config.n_islands)},
            global_seed_events=[],
            panel_encoded=panel_encoded,
        )

    def _run_resume(self) -> None:
        plan = self._resume_plan
        assert plan is not None
        # 1. 截断 ≥ g_resume(起始种群已在 plan 内 load,先于截断)
        truncate_logs(self._run_dir, plan.g_resume, self._config.n_islands)
        # 2. 重建权威 global HoF
        self._global_hof = HallOfFame(
            capacity=self._config.hof_capacity_global,
            fitness_threshold=self._config.hof_fitness_threshold,
            jaccard_threshold=self._config.hof_jaccard_threshold,
            scope="global", island_id=None,
        )
        for e in plan.global_hof_events:
            self._global_hof.sync_event(e)
        # 3. resume 模式 writer + 标 running
        self._writer = EvolutionLogWriter(self._run_dir, role="manager", resume=True)
        self._writer.mark_running()
        # 4. baseline 面板:重载既有 baseline.json(不重新冻结)
        panel = read_baseline_genomes(self._run_dir)
        panel_encoded = [encode_genome_ref(g).encoded for g in panel]
        # 5. 起进程 + 协调(从 g_resume 起)
        self._spawn_and_coordinate(
            start_populations=plan.island_start_populations,
            resume_generation=plan.g_resume,
            island_hof_events=plan.island_hof_events,
            global_seed_events=plan.global_hof_events,
            panel_encoded=panel_encoded,
        )

    def _spawn_and_coordinate(
        self, *,
        start_populations: dict[int, list[TeamGenome]],
        resume_generation: int,
        island_hof_events: dict[int, list[HallOfFameEvent]],
        global_seed_events: list[HallOfFameEvent],
        panel_encoded: list[str],
    ) -> None:
        self._merged = queue.Queue()
        ctx = mp.get_context("spawn")
        self._stop_event = ctx.Event()
        self._install_signal_handlers()
        from pokeevo.archipelago.worker import island_main
        from pokeevo.ga.params import GAParams
        for i in range(self._config.n_islands):
            events_out = ctx.Queue()
            inbox = ctx.Queue()
            self._events_outs.append(events_out)
            self._inboxes.append(inbox)
            island_config = IslandConfig(
                island_id=i,
                population_size=self._config.island_population_size,
                elitism=self._config.elitism,
                n_opponents_from_population=self._config.n_opponents_from_population,
                g_battles_per_pair=self._config.g_battles_per_pair,
                battle_format=self._config.battle_format,
                ga_params=GAParams(),
            )
            p = ctx.Process(
                target=island_main,
                kwargs=dict(
                    island_id=i, n_islands=self._config.n_islands,
                    n_generations=self._config.n_generations,
                    migration_every_k=self._config.migration_every_k,
                    migration_size_m=self._config.migration_size_m,
                    showdown_exec=self._showdown_exec,
                    base_port=self._config.base_port,
                    run_dir=self._run_dir,
                    pool=self._pool, ev_presets=self._ev_presets,
                    initial_population=start_populations[i],
                    island_config=island_config,
                    hof_capacity=self._config.hof_capacity_island,
                    hof_fitness_threshold=self._config.hof_fitness_threshold,
                    hof_jaccard_threshold=self._config.hof_jaccard_threshold,
                    np_seed=self._config.seed_base + i,
                    py_seed=self._config.seed_base + i + 1000,
                    events_out=events_out, inbox=inbox,
                    resume_generation=resume_generation,
                    island_hof_events=island_hof_events.get(i, []),
                    global_hof_seed_events=global_seed_events,
                    baseline_panel_encoded=panel_encoded,
                    g_baseline=self._config.g_baseline,
                    stop_event=self._stop_event,
                ),
                daemon=False,
            )
            p.start()
            self._processes.append(p)
        for i, eq in enumerate(self._events_outs):
            t = threading.Thread(target=self._drain_loop, args=(i, eq), daemon=True)
            t.start()
            self._drain_threads.append(t)
        state = _CoordinatorState(n_islands=self._config.n_islands)
        target_summaries = self._config.n_islands * (
            self._config.n_generations - resume_generation
        )
        crashed = False
        stop_broadcast = False
        try:
            while state.summaries_count < target_summaries:
                if self._stop_requested and not stop_broadcast:
                    self._broadcast_shutdown()
                    stop_broadcast = True
                try:
                    msg = self._merged.get(timeout=1.0)
                except queue.Empty:
                    for p in self._processes:
                        if (not p.is_alive() and p.exitcode is not None
                                and p.exitcode != 0):
                            _logger.error(
                                "island process exited with %s, aborting", p.exitcode)
                            crashed = True
                            break
                    if crashed:
                        break
                    if self._stop_requested and all(
                        not p.is_alive() for p in self._processes
                    ):
                        break
                    continue
                actions = self._handle_message(msg, state)
                self._apply_actions(actions)
                if any(a[0] == "worker_error" for a in actions):
                    crashed = True
                    break
        finally:
            self.shutdown(crashed=crashed, paused=self._stop_requested and not crashed)

    def _drain_loop(self, island_id: int, q: Any) -> None:
        _logger.debug("drain thread for island %d started", island_id)
        while not self._drain_stop.is_set():
            try:
                msg = q.get(timeout=0.5)
            except queue.Empty:
                continue
            assert self._merged is not None
            self._merged.put(msg)

    def request_stop(self) -> None:
        """请求优雅停:置标志 + set 共享 event(各岛下一代顶部检测)。

        信号 handler 与测试都走这里。幂等。
        """
        self._stop_requested = True
        if self._stop_event is not None:
            self._stop_event.set()

    def _install_signal_handlers(self) -> None:
        import signal
        def _handler(signum, frame):
            _logger.info("received signal %s, requesting graceful stop", signum)
            self.request_stop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _handler)
            except ValueError:
                # 非主线程(如测试)装不了 handler;忽略
                pass

    def _broadcast_shutdown(self) -> None:
        """给所有存活岛 inbox 推 ShutdownSentinel,解开屏障阻塞的岛。"""
        for i, inbox in enumerate(self._inboxes):
            if self._processes[i].is_alive():
                try:
                    inbox.put(ShutdownSentinel(reason="graceful_stop"))
                except Exception:  # noqa: BLE001
                    pass

    def shutdown(self, *, crashed: bool = False, paused: bool = False) -> None:
        """优雅关停。crashed=True 时广播 ShutdownSentinel;paused=True 时标 paused 状态。"""
        if crashed:
            self._broadcast_shutdown()
        for p in self._processes:
            p.join(timeout=10)
            if p.is_alive():
                _logger.warning("island %d still alive after 10s, terminating", p.pid)
                p.terminate()
                p.join(timeout=5)
        self._drain_stop.set()
        for t in self._drain_threads:
            t.join(timeout=2)
        if self._writer is not None:
            if paused:
                self._writer.mark_paused()
            elif not crashed:
                self._writer.finalize_meta(datetime.now(timezone.utc).isoformat())
            self._writer.close()
