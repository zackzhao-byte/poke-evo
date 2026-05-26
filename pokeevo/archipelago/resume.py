"""Step 6.5 —— 续跑规划 + 日志截断。

ResumePlanner(只读):算 G_resume = min_i(L_i),载各岛起始种群,切分 HoF 事件。
LogTruncator(Task 4 追加):截断 ≥ G_resume 的产物。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from pokeevo.genome import TeamGenome
from pokeevo.logging_setup import get_logger
from pokeevo.persistence.codec import decode_genome_ref
from pokeevo.persistence.reader import (
    iter_hof_events, load_generation_detail,
)
from pokeevo.persistence.schema import HallOfFameEvent

_logger = get_logger("archipelago.resume")


class ResumeError(Exception):
    """run_dir 不可续跑(如某岛连 gen0 都没完成)。"""


@dataclass
class ResumePlan:
    g_resume: int
    island_start_populations: dict[int, list[TeamGenome]]
    island_hof_events: dict[int, list[HallOfFameEvent]]
    global_hof_events: list[HallOfFameEvent] = field(default_factory=list)


def _last_complete_gen(run_dir: Path, island_id: int) -> int:
    """该岛最高的、detail 文件存在的代号;无任何 detail → -1。"""
    gens_dir = Path(run_dir) / "generations"
    if not gens_dir.exists():
        return -1
    prefix = f"island{island_id}_gen"
    best = -1
    for p in gens_dir.glob(f"{prefix}*.json"):
        if p.name.endswith(".tmp"):
            continue
        try:
            g = int(p.stem[len(prefix):])
        except ValueError:
            continue
        best = max(best, g)
    return best


def plan_resume(run_dir: Path | str, n_islands: int) -> ResumePlan:
    run_dir = Path(run_dir)
    last = {i: _last_complete_gen(run_dir, i) for i in range(n_islands)}
    g_resume = min(last.values())
    if g_resume < 0:
        missing = [i for i, g in last.items() if g < 0]
        raise ResumeError(
            f"run {run_dir.name} 无法续跑:岛 {missing} 连 gen0 都未完成。请重新开 run。"
        )
    start_pops: dict[int, list[TeamGenome]] = {}
    for i in range(n_islands):
        detail = load_generation_detail(run_dir, i, g_resume)
        start_pops[i] = [decode_genome_ref(ind.genome) for ind in detail.individuals]
    island_events: dict[int, list[HallOfFameEvent]] = {}
    for i in range(n_islands):
        island_events[i] = [
            e for e in iter_hof_events(run_dir, scope="island", island_id=i)
            if e.generation < g_resume
        ]
    global_events = [
        e for e in iter_hof_events(run_dir, scope="global")
        if e.generation < g_resume
    ]
    _logger.info(
        "resume plan: g_resume=%d (last per island=%s)", g_resume, last,
    )
    return ResumePlan(
        g_resume=g_resume,
        island_start_populations=start_pops,
        island_hof_events=island_events,
        global_hof_events=global_events,
    )


def _truncate_jsonl(path: Path, g_resume: int) -> None:
    """重写 path,只保留 generation < g_resume 的行;坏行(半截 JSON)丢弃。原子。"""
    if not path.exists():
        return
    kept: list[str] = []
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            raw_strip = raw.strip()
            if not raw_strip:
                continue
            try:
                obj = json.loads(raw_strip)
            except json.JSONDecodeError:
                continue   # 半截尾行容忍
            if obj.get("generation", 0) < g_resume:
                kept.append(raw_strip)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for line in kept:
            fh.write(line + "\n")
    os.replace(tmp, path)


def _delete_generation_files(run_dir: Path, g_resume: int) -> None:
    gens_dir = run_dir / "generations"
    if not gens_dir.exists():
        return
    for p in list(gens_dir.glob("island*_gen*.json")) + list(gens_dir.glob("*.tmp")):
        # 解析 gen 号:islandX_genN.json
        stem = p.name
        if "_gen" not in stem:
            continue
        try:
            g = int(stem.split("_gen", 1)[1].split(".", 1)[0])
        except (ValueError, IndexError):
            continue
        if g >= g_resume:
            p.unlink(missing_ok=True)


def _delete_replay_files(run_dir: Path, g_resume: int) -> None:
    reps = run_dir / "replays"
    if not reps.exists():
        return
    for p in reps.glob("gen*.log"):
        try:
            g = int(p.name[len("gen"):].split("_", 1)[0])
        except (ValueError, IndexError):
            continue
        if g >= g_resume:
            p.unlink(missing_ok=True)


def truncate_logs(run_dir: Path | str, g_resume: int, n_islands: int) -> None:
    """续跑前清掉 ≥ g_resume 的产物(cache 保留),使日志如同从未到达那些代。"""
    run_dir = Path(run_dir)
    _truncate_jsonl(run_dir / "timeline.jsonl", g_resume)
    _truncate_jsonl(run_dir / "migrations.jsonl", g_resume)
    _truncate_jsonl(run_dir / "halloffame" / "global.jsonl", g_resume)
    for i in range(n_islands):
        _truncate_jsonl(run_dir / "halloffame" / f"island{i}.jsonl", g_resume)
    _delete_generation_files(run_dir, g_resume)
    _delete_replay_files(run_dir, g_resume)
    _logger.info("truncated logs to gen < %d (cache preserved)", g_resume)
