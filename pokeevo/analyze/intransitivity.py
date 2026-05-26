"""跨代锦标赛非传递性检测:每代 best,枚举三元组查 cache,检测 RPS。"""
from __future__ import annotations

from dataclasses import dataclass

from pokeevo.analyze.loader import LoadedRun
from pokeevo.eval.cache import BattleCache
from pokeevo.logging_setup import get_logger

_logger = get_logger("analyze.intransitivity")


@dataclass(frozen=True, slots=True)
class TripletResult:
    island_id: int
    gens: tuple[int, int, int]
    hashes: tuple[str, str, str]
    winrates: tuple[float, float, float]      # wr(A vs B), wr(B vs C), wr(C vs A)
    total_played: tuple[int, int, int]
    is_rps: bool


@dataclass(frozen=True, slots=True)
class IntransitivityReport:
    step: int
    triplets_checked: int                      # 三对都有 cache 记录的 triplet 数
    triplets_skipped_cache_miss: int
    triplets_rps: int
    examples: tuple[TripletResult, ...]


_MAX_EXAMPLES_NON_RPS = 5


def _best_per_generation(
    loaded: LoadedRun, island_id: int
) -> list[tuple[int, str]]:
    """返回 [(gen, best_hash), ...] 按 gen 升序。"""
    out: list[tuple[int, str]] = []
    for lg in loaded.generations:
        if lg.island_id != island_id:
            continue
        if not lg.detail.individuals:
            continue
        best = max(lg.detail.individuals, key=lambda i: i.fitness)
        out.append((lg.generation, best.genome.genome_hash))
    out.sort(key=lambda x: x[0])
    return out


def detect_rps_triplets(
    loaded: LoadedRun,
    *,
    step: int = 10,
    min_total_played: int = 1,
) -> IntransitivityReport:
    gens_total = loaded.generations_per_island
    # 自适应: step ≤ max(1, gens // 3)
    effective_step = min(step, max(1, gens_total // 3))

    rps_examples: list[TripletResult] = []
    non_rps_examples: list[TripletResult] = []
    checked = 0
    skipped = 0
    rps_count = 0

    for island_id in loaded.islands:
        cache_path = loaded.cache_paths.get(island_id)
        bests = _best_per_generation(loaded, island_id)
        sampled = [(g, h) for g, h in bests if g % effective_step == 0]
        if len(sampled) < 3:
            continue
        # 枚举三元组(严格递增)
        if cache_path is None:
            # 无 cache → 全部 skip
            n = len(sampled)
            for i in range(n):
                for j in range(i + 1, n):
                    for k in range(j + 1, n):
                        skipped += 1
            continue

        with BattleCache(cache_path) as bc:
            n = len(sampled)
            for i in range(n):
                for j in range(i + 1, n):
                    for k in range(j + 1, n):
                        ga, ha = sampled[i]
                        gb, hb = sampled[j]
                        gc, hc = sampled[k]
                        ab = bc.get(ha, hb)
                        bc_pair = bc.get(hb, hc)
                        ca = bc.get(hc, ha)
                        if (
                            ab is None or bc_pair is None or ca is None
                            or ab[1] < min_total_played
                            or bc_pair[1] < min_total_played
                            or ca[1] < min_total_played
                        ):
                            skipped += 1
                            continue
                        wr_ab = ab[0] / ab[1]
                        wr_bc = bc_pair[0] / bc_pair[1]
                        wr_ca = ca[0] / ca[1]
                        # Cycle in either orientation:
                        #   A>B>C>A  →  all three winrates > 0.5
                        #   B>A, C>B, A>C  →  all three < 0.5
                        # Transitive triples always have a mix of >0.5 and <0.5.
                        forward = wr_ab > 0.5 and wr_bc > 0.5 and wr_ca > 0.5
                        backward = wr_ab < 0.5 and wr_bc < 0.5 and wr_ca < 0.5
                        is_rps = forward or backward
                        triplet = TripletResult(
                            island_id=island_id,
                            gens=(ga, gb, gc),
                            hashes=(ha, hb, hc),
                            winrates=(wr_ab, wr_bc, wr_ca),
                            total_played=(ab[1], bc_pair[1], ca[1]),
                            is_rps=is_rps,
                        )
                        checked += 1
                        if is_rps:
                            rps_count += 1
                            rps_examples.append(triplet)
                        elif len(non_rps_examples) < _MAX_EXAMPLES_NON_RPS:
                            non_rps_examples.append(triplet)

    examples = tuple(rps_examples + non_rps_examples)
    _logger.info(
        "intransitivity: step=%d checked=%d rps=%d skipped=%d",
        effective_step, checked, rps_count, skipped,
    )
    return IntransitivityReport(
        step=effective_step,
        triplets_checked=checked,
        triplets_skipped_cache_miss=skipped,
        triplets_rps=rps_count,
        examples=examples,
    )
