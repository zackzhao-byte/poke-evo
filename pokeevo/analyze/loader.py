"""LoadedRun: 把 runs/<id>/ 解成内存结构,下游模块零文件 I/O。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from pokeevo.logging_setup import get_logger
from pokeevo.persistence import (
    GenerationDetail,
    GenerationSummary,
    HallOfFameEvent,
    RunMeta,
    iter_hof_events,
    iter_timeline,
    load_generation_detail,
    load_meta,
)

_logger = get_logger("analyze.loader")


@dataclass(frozen=True, slots=True)
class LoadedGeneration:
    """单 (island, generation) 的 detail + summary 配对。"""
    island_id: int
    generation: int
    detail: GenerationDetail
    summary: GenerationSummary


@dataclass(frozen=True)
class LoadedRun:
    run_dir: Path
    meta: RunMeta
    generations: tuple[LoadedGeneration, ...]            # 按 (island_id, generation) 排
    hof_global_events: tuple[HallOfFameEvent, ...]
    hof_island_events: Mapping[int, tuple[HallOfFameEvent, ...]]
    cache_paths: Mapping[int, Path]                       # island_id → cache db path
    islands: tuple[int, ...]                              # 排序唯一岛 id
    generations_per_island: int                           # 最长公共前缀
    baseline_panel_hashes: tuple[str, ...] = ()          # 运行期冻结面板 hash(frozen 模式)


def load_run(run_dir: Path | str) -> LoadedRun:
    run_dir = Path(run_dir)
    meta = load_meta(run_dir)

    timeline_path = run_dir / "timeline.jsonl"
    if not timeline_path.exists():
        raise FileNotFoundError(f"timeline.jsonl not found in {run_dir}")

    # timeline → (island, gen) 索引
    summaries: dict[tuple[int, int], GenerationSummary] = {}
    islands_seen: set[int] = set()
    max_gen_per_island: dict[int, int] = {}
    for s in iter_timeline(run_dir):
        summaries[(s.island_id, s.generation)] = s
        islands_seen.add(s.island_id)
        if s.generation + 1 > max_gen_per_island.get(s.island_id, 0):
            max_gen_per_island[s.island_id] = s.generation + 1

    if not summaries:
        raise FileNotFoundError(f"timeline.jsonl is empty in {run_dir}")

    islands = tuple(sorted(islands_seen))
    # 最长公共前缀: 每岛都有的代数(summaries 非空保证 islands 也非空)
    generations_per_island = min(max_gen_per_island[i] for i in islands)

    # 截断警告
    for i in islands:
        if max_gen_per_island[i] != generations_per_island:
            _logger.warning(
                "island %d has %d generations, common prefix truncated to %d",
                i, max_gen_per_island[i], generations_per_island,
            )

    # 加载每个 (island, gen) detail
    generations: list[LoadedGeneration] = []
    for island_id in islands:
        for gen in range(generations_per_island):
            detail = load_generation_detail(run_dir, island_id, gen)
            summary = summaries[(island_id, gen)]
            generations.append(LoadedGeneration(
                island_id=island_id,
                generation=gen,
                detail=detail,
                summary=summary,
            ))

    # HoF events
    hof_global = tuple(iter_hof_events(run_dir, scope="global"))
    hof_island: dict[int, tuple[HallOfFameEvent, ...]] = {}
    for island_id in islands:
        hof_island[island_id] = tuple(
            iter_hof_events(run_dir, scope="island", island_id=island_id)
        )

    # cache paths: 扫 cache/island_<i>.db
    cache_paths: dict[int, Path] = {}
    cache_dir = run_dir / "cache"
    if cache_dir.exists():
        for island_id in islands:
            p = cache_dir / f"island_{island_id}.db"
            if p.exists():
                cache_paths[island_id] = p

    if meta.finished_at is None:
        _logger.warning(
            "run %s has finished_at=None (partial run); loading anyway",
            meta.run_id,
        )

    from pokeevo.archipelago.baseline import read_baseline_hashes
    baseline_panel_hashes = tuple(read_baseline_hashes(run_dir))

    return LoadedRun(
        run_dir=run_dir,
        meta=meta,
        generations=tuple(generations),
        hof_global_events=hof_global,
        hof_island_events=hof_island,
        cache_paths=cache_paths,
        islands=islands,
        generations_per_island=generations_per_island,
        baseline_panel_hashes=baseline_panel_hashes,
    )
