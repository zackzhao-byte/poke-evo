"""模块 E —— evaluate_individual。

对 K 个对手各跑 G 局(查缓存补足),聚合胜率。K 路 asyncio.gather 全并发。
catch InvalidPackedTeamError 按 D4 复合规则路由:
  - invalid_self=True(自身 team reject)→ fitness=0, per_opponent={}, 短路
  - invalid_self=False(对手 reject)→ 该对手贡献 (0, 0),不计入 fitness 分母
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Mapping, Sequence

from pokeevo.data.ev_presets import EVSpread
from pokeevo.data.pool import Gen3Pool
from pokeevo.eval.battle import InvalidPackedTeamError, play_n_battles_async
from pokeevo.eval.cache import BattleCache
from pokeevo.genome import TeamGenome, genome_hash
from pokeevo.team import build_packed_team


@dataclass(frozen=True, slots=True)
class IndividualEvalResult:
    fitness: float
    win_rate: float
    per_opponent: dict[str, tuple[int, int]]   # opp_hash -> (wins, total)
    invalid_self: bool


async def evaluate_individual(
    me: TeamGenome,
    opponents: Sequence[TeamGenome],
    *,
    g: int,
    port: int,
    pool: Gen3Pool,
    ev_presets: Mapping[str, EVSpread],
    cache: BattleCache,
    battle_format: str = "gen3ou",
) -> IndividualEvalResult:
    if g < 1:
        raise ValueError(f"g must be >= 1, got {g}")
    if len(opponents) < 1:
        raise ValueError("opponents must contain at least one genome")

    me_hash = genome_hash(me)
    me_packed = build_packed_team(me, pool, ev_presets)

    async def _vs_one(opp: TeamGenome) -> tuple[str, tuple[int, int], bool]:
        """打一个对手。返回 (opp_hash, (wins, total), invalid_self_flag)。
        invalid_self_flag=True 表示自身 invalid;调用方需短路其他对手。
        """
        opp_hash = genome_hash(opp)
        cached = cache.get(me_hash, opp_hash)
        wins_so_far, total_so_far = cached if cached is not None else (0, 0)
        remaining = g - total_so_far
        if remaining <= 0:
            # 缓存已足够,直接如实汇报累积(超出 g 局更精确)
            return opp_hash, (wins_so_far, total_so_far), False

        opp_packed = build_packed_team(opp, pool, ev_presets)
        try:
            battles = await play_n_battles_async(
                me_packed, opp_packed, port=port, n=remaining,
                battle_format=battle_format,
            )
        except InvalidPackedTeamError as exc:
            if exc.invalid_a:
                # 自身 invalid → 通知调用方短路
                return opp_hash, (0, 0), True
            # 仅对手 invalid → 该对手贡献 (0, 0)
            return opp_hash, (0, 0), False

        new_wins = wins_so_far
        for r in battles:
            cache.record(me_hash, opp_hash, winner=r.winner)
            if r.winner == "a":
                new_wins += 1
        return opp_hash, (new_wins, total_so_far + remaining), False

    results = await asyncio.gather(*(_vs_one(opp) for opp in opponents))

    # invalid_self 短路:任一返回 invalid_self_flag=True → fitness=0, per_opponent={}
    if any(flag for _, _, flag in results):
        return IndividualEvalResult(
            fitness=0.0, win_rate=0.0, per_opponent={}, invalid_self=True,
        )

    per_opponent: dict[str, tuple[int, int]] = {}
    rates: list[float] = []
    for opp_hash, (wins, total), _ in results:
        per_opponent[opp_hash] = (wins, total)
        if total > 0:
            rates.append(wins / total)

    fitness = sum(rates) / len(rates) if rates else 0.0
    return IndividualEvalResult(
        fitness=fitness, win_rate=fitness,
        per_opponent=per_opponent, invalid_self=False,
    )
