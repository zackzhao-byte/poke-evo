"""模块 F + H —— IslandRunner HoF admit 触发 replay 补战 + writer 写 replays/<>.log integration 测试。"""
from __future__ import annotations

import asyncio
import random
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval import ShowdownServer
from pokeevo.eval.cache import BattleCache
from pokeevo.ga.params import GAParams
from pokeevo.ga.random_init import random_population
from pokeevo.island import HallOfFame, IslandConfig, IslandRunner
from pokeevo.persistence import (
    EvolutionLogWriter, RunMeta, SCHEMA_VERSION,
)


pytestmark = pytest.mark.integration


SHOWDOWN_EXEC = (
    Path(__file__).resolve().parents[1] / "vendor" / "pokemon-showdown"
    / "pokemon-showdown"
)


def _shrink_pool(pool: Gen3Pool, keep_n: int = 12) -> Gen3Pool:
    """smoke 用裁剪:与 test_island_runner_smoke 同款,缩小搜索空间。"""
    species_ids = pool.species_ids()[:keep_n]
    species_dict = {sid: pool.get_species(sid) for sid in species_ids}
    return Gen3Pool(
        schema_version=pool.schema_version,
        generation=pool.generation,
        tier=pool.tier,
        level=pool.level,
        species=species_dict,
        items=pool.items,
    )


def test_island_runner_writes_replay_on_admit(tmp_path: Path):
    pool = _shrink_pool(load_pool(), keep_n=12)
    ev_presets = load_ev_presets()
    np_rng = np.random.default_rng(7)
    py_rng = random.Random(8)

    pop_size = 4
    population = random_population(pop_size, pool, ev_presets, np_rng)

    run_id = "20260520T0000Z-step8t2"
    run_dir = tmp_path / run_id
    manager_writer = EvolutionLogWriter(run_dir=run_dir, role="manager")
    manager_writer.write_meta(RunMeta(
        schema_version=SCHEMA_VERSION, run_id=run_id,
        started_at=datetime.now(timezone.utc).isoformat(),
        finished_at=None,
        config={}, seeds={"global": 7}, island_count=1, git_head="step8t2",
    ))
    island_writer = EvolutionLogWriter(run_dir=run_dir, role="island", island_id=0)

    config = IslandConfig(
        island_id=0, population_size=pop_size, elitism=1,
        n_opponents_from_population=2, g_battles_per_pair=1,
        battle_format="gen3ou", ga_params=GAParams(),
    )
    cache = BattleCache(db_path=run_dir / "cache" / "island_0.db")
    # threshold=0 + jaccard=0 → top-1 必然 admit,触发补战
    island_hof = HallOfFame(
        capacity=4, fitness_threshold=0.0, jaccard_threshold=0.0,
        scope="island", island_id=0,
    )
    global_hof = HallOfFame(
        capacity=4, fitness_threshold=0.0, jaccard_threshold=0.0,
        scope="global", island_id=None,
    )

    captured_summary: list = []
    def _capture_summary(s):
        captured_summary.append(s)

    async def _main() -> None:
        with ShowdownServer(SHOWDOWN_EXEC, log_dir=run_dir / "logs") as srv:
            runner = IslandRunner(
                config=config, pool=pool, ev_presets=ev_presets,
                hof=island_hof, global_hof=global_hof, cache=cache,
                port=srv.port, island_writer=island_writer,
                on_summary=_capture_summary, on_global_hof=lambda e: None,
                np_rng=np_rng, py_rng=py_rng,
            )
            await runner.run_generation(population, generation=0)

    try:
        asyncio.run(_main())
    finally:
        island_writer.close()
        manager_writer.close()
        cache.close()

    replay_files = list((run_dir / "replays").glob("*.log"))
    assert len(replay_files) >= 1, f"expected >=1 replay log, got {len(replay_files)}"
    # 命名:gen<g>_island<i>_<8hex>_vs_<8hex>.log
    name = replay_files[0].name
    # 防回归:断言 top-1 hash 前 8 hex 确实出现在文件名中 — 若 opp 改为随机选,
    # 仅靠正则仍会通过,但 cand 侧应稳定等于 top-1。
    assert captured_summary, "on_summary was never called"
    top_hash = captured_summary[0].top_team_hashes[0]
    expected_prefix = top_hash[:8]
    assert expected_prefix in name, (
        f"expected top-1 hash prefix {expected_prefix} in filename {name}"
    )
    assert re.fullmatch(
        r"gen\d+_island\d+_[0-9a-f]{8}_vs_[0-9a-f]{8}\.log", name,
    ), f"bad replay filename: {name}"
    # 内容必须是 Showdown protocol log
    text = replay_files[0].read_text(encoding="utf-8")
    assert "|turn|" in text
    assert "|move|" in text or "|switch|" in text
