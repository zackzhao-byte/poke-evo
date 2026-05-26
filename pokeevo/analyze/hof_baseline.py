"""HoF baseline 胜率轨迹:snapshot at cutoff gen + 种群对 snapshot 的 cache 查询。"""
from __future__ import annotations

from typing import Iterable, Literal, Mapping

from pokeevo.analyze.loader import LoadedRun
from pokeevo.eval.cache import BattleCache
from pokeevo.logging_setup import get_logger
from pokeevo.persistence.schema import HallOfFameEvent

_logger = get_logger("analyze.hof_baseline")


def hof_snapshot_at(
    events: Iterable[HallOfFameEvent],
    *,
    upto_generation: int,
) -> tuple[str, ...]:
    """apply add/evict 流到 cutoff 代,返回该时刻 HoF 成员 hash 集(按首次 add 顺序)。"""
    members: list[str] = []
    for e in events:
        if e.generation > upto_generation:
            continue
        h = e.genome.genome_hash
        if e.event == "add":
            if h not in members:
                members.append(h)
        elif e.event == "evict":
            if h in members:
                members.remove(h)
            else:
                # Unknown evict = log corruption (writer guarantees add precedes evict
                # within retained window). Warn but don't fail — analyze is post-hoc.
                # Cross-reference: HallOfFame.sync_event warns on the same condition.
                _logger.warning(
                    "snapshot: evict for unknown hash=%s (gen=%d); skipping",
                    h, e.generation,
                )
        else:
            # Forward-compat: tolerate event types not in current schema
            # (Literal["add","evict"]); skip with a warning.
            _logger.warning(
                "snapshot: unknown event type=%r at gen=%d; skipping",
                e.event, e.generation,
            )
    return tuple(members)


def hof_union_snapshot(events: Iterable[HallOfFameEvent]) -> tuple[str, ...]:
    """全时段 baseline 集 = 所有 "add" 成员的并集(忽略 evict),按首次 add 顺序。

    与 `hof_snapshot_at` 的区别:不应用 evict。理由见 `hof_baseline_winrate_trajectory`
    的 baseline="union" 文档——固定快照在成员被踢后晚代失去 cache 覆盖,而 union
    包含后续加入的成员(晚代个体实际对战过),从而填补 None 洞。
    """
    members: list[str] = []
    for e in events:
        if e.event != "add":
            continue
        h = e.genome.genome_hash
        if h not in members:
            members.append(h)
    return tuple(members)


def hof_baseline_winrate_trajectory(
    loaded: LoadedRun,
    *,
    baseline: Literal["union", "snapshot", "frozen"] = "union",
    snapshot_generation: int = 0,
) -> Mapping[int, Mapping[int, float | None]]:
    """每 (island, generation) → 种群对 baseline 集的平均胜率(无 cache 覆盖 → None)。

    胜率 = sum(wins over (个体 × baseline 成员) 对) / sum(total over 同集合)。

    baseline 模式:
      - "union"(默认):baseline 集 = 全时段全局名人堂 add 并集(忽略 evict)。
        语义为「对历代所有名人堂精英」。修复固定快照的 None 洞——成员一旦被踢就
        不再被对战、晚代 cache 无覆盖 → None;union 含后续加入成员,晚代有覆盖。
      - "snapshot":baseline 集 = `snapshot_generation` 代时刻的名人堂成员
        (应用 add/evict 流到该 cutoff)。语义为「对某固定代的精英」,
        `snapshot_generation` 仅在此模式生效。保留以向后兼容。
      - "frozen"(Step 6.5 运行期根治):baseline 集 = `baseline.json` 冻结面板
        (`loaded.baseline_panel_hashes`)。运行期 runner 每代对面板打过一趟并写
        cache,保证每代每岛都有覆盖 → 零 None。面板缺失则面板为空、全 None。
    """
    if baseline == "frozen":
        snapshot = tuple(loaded.baseline_panel_hashes)
        baseline_desc = "frozen baseline panel"
    elif baseline == "union":
        snapshot = hof_union_snapshot(loaded.hof_global_events)
        baseline_desc = "union of all global HoF adds"
    else:
        snapshot = hof_snapshot_at(
            loaded.hof_global_events, upto_generation=snapshot_generation,
        )
        baseline_desc = f"snapshot @ gen {snapshot_generation}"
    out: dict[int, dict[int, float | None]] = {}
    if not snapshot:
        _logger.warning(
            "HoF baseline (%s) is empty; all winrates will be None",
            baseline_desc,
        )
        for island_id in loaded.islands:
            out[island_id] = {g: None for g in range(loaded.generations_per_island)}
        return out

    for island_id in loaded.islands:
        out[island_id] = {}
        cache_path = loaded.cache_paths.get(island_id)
        if cache_path is None:
            for g in range(loaded.generations_per_island):
                out[island_id][g] = None
            continue
        with BattleCache(cache_path) as bc:
            for lg in loaded.generations:
                if lg.island_id != island_id:
                    continue
                wins_sum = 0
                total_sum = 0
                for ind in lg.detail.individuals:
                    for hof_h in snapshot:
                        r = bc.get(ind.genome.genome_hash, hof_h)
                        if r is None:
                            continue
                        wins, total = r
                        wins_sum += wins
                        total_sum += total
                if total_sum == 0:
                    out[island_id][lg.generation] = None
                else:
                    out[island_id][lg.generation] = wins_sum / total_sum
    return out
