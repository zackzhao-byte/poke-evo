"""模块 G —— 子进程入口。

设计要点:
- island_main: multiprocessing.Process target,内部 asyncio.run(_run_island_loop())。
  起 ShowdownServer + BattleCache + EvolutionLogWriter + IslandRunner。
- _run_island_loop: async 内核,可独立单元测试。接受预构造的 server port +
  run_dir(server / cache / writer 由调用方决定真起 or stub)。
- _mk_migration_hook: 工厂方法,产出绑定到 (events_out, inbox, runner state) 的
  async 闭包,在指定代触发屏障同步。

测试策略:单元测 _run_island_loop(stub queue,mock evaluate_individual);
真子进程 + 真 Showdown 端到端由集成测试覆盖。
"""
from __future__ import annotations

import asyncio
import multiprocessing as mp
import random
import traceback
from pathlib import Path
from typing import Mapping

import numpy as np

from pokeevo.archipelago.messages import (
    GlobalHofCandidate, MigrateDone, MigrateInbound, MigrateRequest,
    ShutdownSentinel, SummaryMsg, WorkerError,
)
from pokeevo.archipelago.migration import pick_best_m, pick_worst_m_indices
from pokeevo.data.ev_presets import EVSpread
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import evaluate_individual
from pokeevo.eval.server import ShowdownServer
from pokeevo.genome import TeamGenome, genome_hash
from pokeevo.island.halloffame import HallOfFame
from pokeevo.island.runner import IslandConfig, IslandRunner
from pokeevo.logging_setup import get_logger
from pokeevo.persistence import EvolutionLogWriter
from pokeevo.persistence.codec import decode_genome_ref, encode_genome_ref
from pokeevo.persistence.schema import GenomeRef

_logger = get_logger("archipelago.worker")


async def _run_island_loop(
    *,
    island_id: int,
    n_islands: int,
    n_generations: int,
    migration_every_k: int,           # 0 = 禁用迁移
    migration_size_m: int,
    pool: Gen3Pool,
    ev_presets: Mapping[str, EVSpread],
    initial_population: list[TeamGenome],
    island_config: IslandConfig,
    hof_capacity: int,
    hof_fitness_threshold: float,
    hof_jaccard_threshold: float,
    np_rng: np.random.Generator,
    py_rng: random.Random,
    port: int,
    run_dir: Path,
    events_out,
    inbox,
    island_writer: EvolutionLogWriter | None = None,
    cache: BattleCache | None = None,
    resume_generation: int = 0,
    island_hof_events: list = None,
    global_hof_seed_events: list = None,
    baseline_panel: list = None,
    g_baseline: int = 1,
    stop_event=None,
) -> None:
    """岛的 async 主循环(可独立单元测试)。

    `island_writer` / `cache` 默认 None → 内部创建真实实例(用于 island_main);
    显式传则使用传入的(用于单元测试 mock)。
    """
    own_writer = island_writer is None
    own_cache = cache is None
    if own_writer:
        island_writer = EvolutionLogWriter(
            run_dir, role="island", island_id=island_id,
        )
    if own_cache:
        cache = BattleCache(db_path=run_dir / "cache" / f"island_{island_id}.db")
    try:
        island_hof = HallOfFame(
            capacity=hof_capacity,
            fitness_threshold=hof_fitness_threshold,
            jaccard_threshold=hof_jaccard_threshold,
            scope="island", island_id=island_id,
        )
        global_hof_local = HallOfFame(
            capacity=hof_capacity,
            fitness_threshold=hof_fitness_threshold,
            jaccard_threshold=hof_jaccard_threshold,
            scope="global", island_id=None,
        )

        for e in (island_hof_events or []):
            island_hof.sync_event(e)
        for e in (global_hof_seed_events or []):
            global_hof_local.sync_event(e)

        def on_summary(s):
            events_out.put(SummaryMsg(summary=s))

        def on_global_hof_drop(_events):
            # 岛端 global_hof_local 是只读副本,其 admit 事件在 manager 主控
            # 模式下被丢弃。global HoF candidate 改由外循环代结束时主动上报
            # top-1 + fitness,manager 跑权威 admit。
            pass

        runner = IslandRunner(
            config=island_config, pool=pool, ev_presets=ev_presets,
            hof=island_hof, global_hof=global_hof_local,
            cache=cache, port=port,
            island_writer=island_writer,
            on_summary=on_summary, on_global_hof=on_global_hof_drop,
            np_rng=np_rng, py_rng=py_rng,
            baseline_panel=baseline_panel or [],
            g_baseline=g_baseline,
        )

        population = initial_population
        fitnesses: list[float] = []
        for gen in range(resume_generation, n_generations):
            if stop_event is not None and stop_event.is_set():
                _logger.info("island %d stop requested, breaking at gen %d", island_id, gen)
                break
            should_migrate = (
                migration_every_k > 0
                and (gen + 1) % migration_every_k == 0
                and gen < n_generations - 1
            )
            hook = (
                _mk_migration_hook(
                    island_id=island_id, port=port, pool=pool,
                    ev_presets=ev_presets, cache=cache,
                    events_out=events_out, inbox=inbox,
                    global_hof_local=global_hof_local,
                    migration_size_m=migration_size_m,
                    battle_format=island_config.battle_format,
                )
                if should_migrate else None
            )
            population, fitnesses = await runner.run_generation(
                population, gen, migration_hook=hook,
            )
            # 主动上报本代 top-1 作为 global HoF candidate
            if fitnesses:
                top_idx = max(range(len(fitnesses)), key=lambda i: fitnesses[i])
                top_genome = population[top_idx]
                top_ref = encode_genome_ref(top_genome)
                events_out.put(GlobalHofCandidate(
                    island_id=island_id, generation=gen,
                    genome_encoded=top_ref.encoded,
                    genome_hash=top_ref.genome_hash,
                    fitness=fitnesses[top_idx],
                ))
            # 若 hook 内已被 ShutdownSentinel 中断,直接退出
            if hook is not None and getattr(hook, "_shutdown_received", False):
                _logger.info("island %d received shutdown, exiting", island_id)
                break

    finally:
        if own_writer and island_writer is not None:
            island_writer.close()
        if own_cache and cache is not None:
            cache.close()


def _mk_migration_hook(
    *,
    island_id: int,
    port: int,
    pool: Gen3Pool,
    ev_presets: Mapping[str, EVSpread],
    cache: BattleCache,
    events_out,
    inbox,
    global_hof_local: HallOfFame,
    migration_size_m: int,
    battle_format: str,
):
    """构造一个 async migration_hook,绑定到当前岛的资源 + queues。

    返回的 hook 在 IslandRunner.run_generation 内被 await。
    """
    async def hook(
        gen: int, population: list[TeamGenome], fitnesses: list[float],
    ) -> tuple[list[TeamGenome], list[float]]:
        # 1. 挑 best-M + 上报 MigrateRequest
        best_m = pick_best_m(population, fitnesses, migration_size_m)
        events_out.put(MigrateRequest(
            island_id=island_id, generation=gen,
            best_m_encoded=[encode_genome_ref(g).encoded for g in best_m],
        ))
        # 2. 阻塞等 inbox
        msg = inbox.get()
        if isinstance(msg, ShutdownSentinel):
            _logger.info("island %d hook received shutdown", island_id)
            hook._shutdown_received = True  # type: ignore[attr-defined]
            return population, fitnesses
        if not isinstance(msg, MigrateInbound):
            raise RuntimeError(
                f"island {island_id} hook expected MigrateInbound, got "
                f"{type(msg).__name__}"
            )
        # 3. 同步 global HoF 副本
        for e in msg.hof_broadcast:
            global_hof_local.sync_event(e)
        # 4. 重评估 migrants
        # GenomeRef.genome_hash 用空字符串占位:decode_genome_ref 内部不校验 hash
        migrants = [decode_genome_ref(GenomeRef(genome_hash="", encoded=enc))
                    for enc in msg.migrants_encoded]
        migrant_fits: list[float] = []
        # 对手 = 本岛 population + global hof 副本,按 hash 去重
        opponents = list(population) + list(global_hof_local.genomes())
        seen: set[str] = set()
        unique_opps: list[TeamGenome] = []
        for g in opponents:
            h = genome_hash(g)
            if h in seen:
                continue
            seen.add(h)
            unique_opps.append(g)
        for mg in migrants:
            mg_hash = genome_hash(mg)
            opps_no_self = [g for g in unique_opps if genome_hash(g) != mg_hash]
            if not opps_no_self:
                migrant_fits.append(0.0)
                continue
            result = await evaluate_individual(
                mg, opps_no_self, g=1,
                port=port, pool=pool, ev_presets=ev_presets,
                cache=cache, battle_format=battle_format,
            )
            migrant_fits.append(result.fitness)
        # 5. 替换 worst-M
        worst_idx = pick_worst_m_indices(fitnesses, len(migrants))
        worst_set = set(worst_idx)
        replaced = [population[k] for k in worst_idx]
        new_pop: list[TeamGenome] = []
        new_fits: list[float] = []
        for k, (g, f) in enumerate(zip(population, fitnesses)):
            if k in worst_set:
                continue
            new_pop.append(g)
            new_fits.append(f)
        new_pop.extend(migrants)
        new_fits.extend(migrant_fits)
        # 6. 上报 MigrateDone
        events_out.put(MigrateDone(
            island_id=island_id, from_island=msg.from_island,
            generation=gen,
            migrant_encoded=msg.migrants_encoded,
            migrant_hashes=[genome_hash(mg) for mg in migrants],
            replaced_encoded=[encode_genome_ref(r).encoded for r in replaced],
            replaced_hashes=[genome_hash(r) for r in replaced],
            migrant_fitnesses=migrant_fits,
        ))
        return new_pop, new_fits

    hook._shutdown_received = False  # type: ignore[attr-defined]
    return hook


def island_main(
    *,
    island_id: int,
    n_islands: int,
    n_generations: int,
    migration_every_k: int,
    migration_size_m: int,
    showdown_exec: Path,
    base_port: int,
    run_dir: Path,
    pool: Gen3Pool,
    ev_presets: Mapping[str, EVSpread],
    initial_population: list[TeamGenome],
    island_config: IslandConfig,
    hof_capacity: int,
    hof_fitness_threshold: float,
    hof_jaccard_threshold: float,
    np_seed: int,
    py_seed: int,
    events_out: "mp.Queue",
    inbox: "mp.Queue",
    resume_generation: int = 0,
    island_hof_events: list = None,
    global_hof_seed_events: list = None,
    baseline_panel_encoded: list = None,
    g_baseline: int = 1,
    stop_event=None,
) -> None:
    """子进程入口(multiprocessing.Process target)。

    macOS spawn:所有参数都已 pickle 进来。本函数同步执行,内部 asyncio.run。
    异常时通过 events_out 上报 WorkerError 后 raise,exitcode != 0。
    """
    port = base_port + island_id
    log_dir = run_dir / "logs" / f"island_{island_id}" / "showdown"
    try:
        np_rng = np.random.default_rng(np_seed + 7919 * resume_generation)
        py_rng = random.Random(py_seed + 7919 * resume_generation)
        baseline_panel = [
            decode_genome_ref(GenomeRef(genome_hash="", encoded=enc))
            for enc in (baseline_panel_encoded or [])
        ]
        with ShowdownServer(showdown_exec, port=port, log_dir=log_dir) as srv:
            asyncio.run(_run_island_loop(
                island_id=island_id, n_islands=n_islands,
                n_generations=n_generations,
                migration_every_k=migration_every_k,
                migration_size_m=migration_size_m,
                pool=pool, ev_presets=ev_presets,
                initial_population=initial_population,
                island_config=island_config,
                hof_capacity=hof_capacity,
                hof_fitness_threshold=hof_fitness_threshold,
                hof_jaccard_threshold=hof_jaccard_threshold,
                np_rng=np_rng, py_rng=py_rng,
                port=srv.port, run_dir=run_dir,
                events_out=events_out, inbox=inbox,
                resume_generation=resume_generation,
                island_hof_events=island_hof_events or [],
                global_hof_seed_events=global_hof_seed_events or [],
                baseline_panel=baseline_panel,
                g_baseline=g_baseline,
                stop_event=stop_event,
            ))
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc()
        _logger.exception("island %d crashed: %s", island_id, exc)
        try:
            events_out.put(WorkerError(
                island_id=island_id, reason=str(exc), traceback_text=tb,
            ))
        except Exception:  # noqa: BLE001
            pass
        raise
