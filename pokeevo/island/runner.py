"""模块 F —— IslandRunner。

一代主循环:对手组装 → asyncio.gather over population: evaluate_individual →
fitness 向量 → write_generation_detail + top-1 HoF admit(岛 + 全局)→
on_summary / on_global_hof 回调上交 manager → 可选 migration_hook(屏障)→
精英直通 top-E + tournament_select × (N-E) + crossover + mutate → 新种群 N。

与多进程解耦:on_summary / on_global_hof 是 callable;单岛 demo 直连
manager_writer 方法,多岛 manager 改为 Queue.put。`migration_hook` 是
keyword-only 参数,默认 None;多岛 worker 在屏障代传入,hook 内做迁移屏障 +
重评估 + 替换 worst-M,返回 (new_pop, new_fits) 替代下一代起点。
"""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Awaitable, Callable, Mapping, Sequence

import numpy as np

from pokeevo.data.ev_presets import EVSpread
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval.battle import play_one_battle_async
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import IndividualEvalResult, evaluate_individual
from pokeevo.ga import (
    GAParams, crossover, mutate, select_parents,
)
from pokeevo.genome import TeamGenome, genome_hash
from pokeevo.island.halloffame import HallOfFame
from pokeevo.logging_setup import get_logger
from pokeevo.persistence import (
    EvolutionLogWriter, GenerationDetail, GenerationSummary,
    HallOfFameEvent, IndividualRecord,
)
from pokeevo.persistence.codec import encode_genome_ref
from pokeevo.team import build_packed_team

_logger = get_logger("island.runner")


MigrationHookT = Callable[
    [int, list[TeamGenome], list[float]],
    Awaitable[tuple[list[TeamGenome], list[float]]],
]


@dataclass(frozen=True)
class IslandConfig:
    island_id: int
    population_size: int = 24
    elitism: int = 2
    n_opponents_from_population: int = 6
    g_battles_per_pair: int = 3
    battle_format: str = "gen3ou"
    ga_params: GAParams = field(default_factory=GAParams)


class IslandRunner:
    def __init__(
        self,
        *,
        config: IslandConfig,
        pool: Gen3Pool,
        ev_presets: Mapping[str, EVSpread],
        hof: HallOfFame,
        global_hof: HallOfFame,
        cache: BattleCache,
        port: int,
        island_writer: EvolutionLogWriter,
        on_summary: Callable[[GenerationSummary], None],
        on_global_hof: Callable[[list[HallOfFameEvent]], None],
        np_rng: np.random.Generator,
        py_rng: random.Random,
        baseline_panel: Sequence[TeamGenome] = (),
        g_baseline: int = 1,
    ) -> None:
        if config.elitism < 0 or config.elitism > config.population_size:
            raise ValueError(
                f"elitism must be in [0, population_size], got {config.elitism}"
            )
        self._config = config
        self._pool = pool
        self._ev_presets = ev_presets
        self._hof = hof
        self._global_hof = global_hof
        self._cache = cache
        self._port = port
        self._island_writer = island_writer
        self._on_summary = on_summary
        self._on_global_hof = on_global_hof
        self._np_rng = np_rng
        self._py_rng = py_rng
        self._baseline_panel = list(baseline_panel)
        self._g_baseline = g_baseline

    def _sample_opponents(
        self, population: Sequence[TeamGenome], me: TeamGenome,
    ) -> list[TeamGenome]:
        """K 个从 population 随机抽(去掉自身)+ island HoF + global HoF;
        按 genome_hash 去重,保留首次出现顺序。"""
        me_hash = genome_hash(me)
        pool_candidates = [g for g in population if genome_hash(g) != me_hash]
        k_pop = min(self._config.n_opponents_from_population, len(pool_candidates))
        sampled = self._py_rng.sample(pool_candidates, k_pop) if k_pop > 0 else []
        merged = list(sampled) + list(self._hof.genomes()) + list(self._global_hof.genomes())
        seen: set[str] = {me_hash}
        unique: list[TeamGenome] = []
        for g in merged:
            h = genome_hash(g)
            if h in seen:
                continue
            seen.add(h)
            unique.append(g)
        return unique

    async def _battle_baseline(self, population: list[TeamGenome]) -> None:
        """hof_baseline 运行期根治:对冻结面板每成员打一趟写 cache,胜率不进 GA。

        滤掉与个体同 hash 的面板成员(避免自打);若滤空则跳过该个体。
        """
        if not self._baseline_panel:
            return

        async def _cover(ind: TeamGenome) -> None:
            ind_hash = genome_hash(ind)
            opps = [p for p in self._baseline_panel if genome_hash(p) != ind_hash]
            if not opps:
                return
            await evaluate_individual(
                ind, opps, g=self._g_baseline, port=self._port,
                pool=self._pool, ev_presets=self._ev_presets,
                cache=self._cache, battle_format=self._config.battle_format,
            )

        await asyncio.gather(*(_cover(ind) for ind in population))

    async def run_generation(
        self,
        population: list[TeamGenome],
        generation: int,
        *,
        migration_hook: MigrationHookT | None = None,
    ) -> tuple[list[TeamGenome], list[float]]:
        if len(population) != self._config.population_size:
            raise ValueError(
                f"population size {len(population)} != "
                f"config.population_size {self._config.population_size}"
            )
        gen_start = time.monotonic()

        async def _eval_one(me: TeamGenome) -> IndividualEvalResult:
            opps = self._sample_opponents(population, me)
            if not opps:
                # 极端边界:种群=1 且两个 HoF 都空。返回 fitness=0。
                return IndividualEvalResult(
                    fitness=0.0, win_rate=0.0, per_opponent={}, invalid_self=False,
                )
            return await evaluate_individual(
                me, opps, g=self._config.g_battles_per_pair,
                port=self._port, pool=self._pool, ev_presets=self._ev_presets,
                cache=self._cache, battle_format=self._config.battle_format,
            )

        eval_results: list[IndividualEvalResult] = await asyncio.gather(
            *(_eval_one(g) for g in population)
        )
        fitnesses = [r.fitness for r in eval_results]

        # 写本代明细
        individuals_records = [
            IndividualRecord(
                genome=encode_genome_ref(g),
                fitness=r.fitness, win_rate=r.win_rate,
                opponent_hashes=list(r.per_opponent.keys()),
                wins_vs={h: w for h, (w, _t) in r.per_opponent.items()},
            )
            for g, r in zip(population, eval_results)
        ]
        sparse_matrix: list[tuple[str, str, int, int]] = []
        for g, r in zip(population, eval_results):
            self_hash = genome_hash(g)
            for opp_hash, (wins, total) in r.per_opponent.items():
                sparse_matrix.append((self_hash, opp_hash, wins, total))

        self._island_writer.write_generation_detail(GenerationDetail(
            island_id=self._config.island_id,
            generation=generation,
            individuals=individuals_records,
            sparse_winrate_matrix=sparse_matrix,
        ))

        # Step 6.5: baseline 覆盖对战(写 cache,胜率不进 GA)
        await self._battle_baseline(population)

        # HoF 更新(以本代 top-1 为 candidate)
        order = sorted(range(len(population)), key=lambda i: fitnesses[i], reverse=True)
        top_idx = order[0]
        top_genome = population[top_idx]
        top_fitness = fitnesses[top_idx]
        now = datetime.now(timezone.utc).isoformat()
        island_events = self._hof.admit(top_genome, top_fitness, generation, now_iso=now)
        for e in island_events:
            self._island_writer.append_island_hof_event(e)

        # HoF admit 'add' 事件触发一次补战 → 抓 replay 写盘。
        # opp 取 per_opponent 第一条 key:即 _sample_opponents 序的首项
        # (population 采样 ∪ 岛 HoF ∪ 全局 HoF, 去重保序)。
        admitted_add = [e for e in island_events if e.event == "add"]
        if admitted_add and eval_results[top_idx].per_opponent:
            opp_hash = next(iter(eval_results[top_idx].per_opponent.keys()))
            opp_genome = self._lookup_genome_by_hash(opp_hash, population)
            if opp_genome is not None:
                try:
                    await self._capture_replay(
                        candidate=top_genome,
                        opponent=opp_genome,
                        generation=generation,
                    )
                except Exception as exc:  # noqa: BLE001
                    _logger.warning(
                        "replay capture failed for island %s gen %s: %s",
                        self._config.island_id, generation, exc,
                    )
            else:
                _logger.warning(
                    "replay capture: cannot resolve opponent hash %s "
                    "in population / island HoF / global HoF (island %s gen %s)",
                    opp_hash, self._config.island_id, generation,
                )

        global_events = self._global_hof.admit(
            top_genome, top_fitness, generation, now_iso=now,
        )
        if global_events:
            self._on_global_hof(global_events)

        # 摘要(先于 hook,on_summary 需在 hook 之前触发)
        fit_arr = np.array(fitnesses, dtype=float)
        top_hashes = [genome_hash(population[i]) for i in order[:10]]
        elapsed = time.monotonic() - gen_start
        summary = GenerationSummary(
            island_id=self._config.island_id,
            generation=generation,
            best_fitness=float(fit_arr.max()),
            mean_fitness=float(fit_arr.mean()),
            std_fitness=float(fit_arr.std()),
            diversity_index=0.0,           # Step 7 给语义
            archetype_histogram={},         # Step 7 给语义
            top_team_hashes=top_hashes,
            hof_size_island=self._hof.size(),
            hof_size_global=self._global_hof.size(),
            wall_clock_seconds=elapsed,
        )
        self._on_summary(summary)

        # Step 6:迁移屏障 hook(可选),在 on_summary 之后、select_parents 之前调用
        if migration_hook is not None:
            new_pop_after_hook, new_fits_after_hook = await migration_hook(
                generation, population, fitnesses,
            )
            if len(new_pop_after_hook) != self._config.population_size:
                raise ValueError(
                    f"migration_hook returned population of size "
                    f"{len(new_pop_after_hook)}, expected "
                    f"{self._config.population_size}"
                )
            if len(new_fits_after_hook) != self._config.population_size:
                raise ValueError(
                    f"migration_hook returned fitnesses of size "
                    f"{len(new_fits_after_hook)}, expected "
                    f"{self._config.population_size}"
                )
            population = new_pop_after_hook
            fitnesses = list(new_fits_after_hook)
            order = sorted(
                range(len(population)),
                key=lambda i: fitnesses[i], reverse=True,
            )

        # 下一代:精英 + 锦标赛 + 交叉 + 变异
        elitism = self._config.elitism
        elites = [population[i] for i in order[:elitism]]
        n_offspring = self._config.population_size - elitism
        offspring: list[TeamGenome] = []
        if n_offspring > 0:
            parents = select_parents(
                population, fitnesses, n=n_offspring * 2,
                rng=self._np_rng,
                k=self._config.ga_params.tournament_size,
            )
            for i in range(n_offspring):
                p1, p2 = parents[2 * i], parents[2 * i + 1]
                child = crossover(p1, p2, self._pool, self._ev_presets, self._np_rng)
                child = mutate(
                    child, self._pool, self._ev_presets, self._np_rng,
                    self._config.ga_params,
                )
                offspring.append(child)
        new_population = elites + offspring
        return new_population, fitnesses

    def _lookup_genome_by_hash(
        self, target_hash: str, population: list[TeamGenome],
    ) -> TeamGenome | None:
        """按 genome_hash 查 TeamGenome:种群优先,然后岛 HoF,然后全局 HoF。

        找不到返回 None(理论上 IndividualEvalResult.per_opponent 的 key 来自
        opponents,而 opponents = 种群子集 + island HoF + global HoF,三者并集
        覆盖所有合法 opp_hash;但子进程间状态可能有微小漂移,所以容错返回 None)。
        """
        for g in population:
            if genome_hash(g) == target_hash:
                return g
        for g in self._hof.genomes():
            if genome_hash(g) == target_hash:
                return g
        for g in self._global_hof.genomes():
            if genome_hash(g) == target_hash:
                return g
        return None

    async def _capture_replay(
        self,
        *,
        candidate: TeamGenome,
        opponent: TeamGenome,
        generation: int,
    ) -> None:
        """跑一场 candidate vs opponent 抓 replay → 写 runs/<id>/replays/。

        文件名 hash 字典序排序(lo, hi),避免 a/b 互换出现两份;两边 packed team
        已在本代 evaluate_individual 内被 Showdown validate-team 接受,跳过 CLI 验证
        (play_one_battle_async 不走验证网关)。
        """
        cand_hash = genome_hash(candidate)
        opp_hash = genome_hash(opponent)
        lo, hi = sorted([cand_hash, opp_hash])
        filename = (
            f"gen{generation}_island{self._config.island_id}"
            f"_{lo[:8]}_vs_{hi[:8]}.log"
        )
        team_a = build_packed_team(candidate, self._pool, self._ev_presets)
        team_b = build_packed_team(opponent, self._pool, self._ev_presets)
        result = await play_one_battle_async(
            team_a, team_b, port=self._port,
            battle_format=self._config.battle_format,
        )
        if result.replay_text is None:
            _logger.warning(
                "replay capture: BattleResult.replay_text was None for %s",
                filename,
            )
            return
        self._island_writer.write_replay(filename, result.replay_text)
        _logger.debug(
            "replay captured: island=%s gen=%s file=%s (%d chars)",
            self._config.island_id, generation, filename,
            len(result.replay_text),
        )

    async def run(
        self,
        initial_population: list[TeamGenome],
        n_generations: int,
    ) -> tuple[list[TeamGenome], list[float]]:
        if n_generations < 1:
            raise ValueError(f"n_generations must be >= 1, got {n_generations}")
        population = initial_population
        fitnesses: list[float] = []
        for gen in range(n_generations):
            population, fitnesses = await self.run_generation(population, gen)
        return population, fitnesses
