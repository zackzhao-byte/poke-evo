"""模块 D —— 锦标赛选择。纯函数,显式接收 rng。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

import numpy as np

if TYPE_CHECKING:
    from pokeevo.genome import TeamGenome


def tournament_select(
    population: Sequence["TeamGenome"],
    fitnesses: Sequence[float],
    rng: np.random.Generator,
    k: int = 3,
) -> "TeamGenome":
    """有放回抽 k 个个体,返回 fitness 最高者。"""
    if not population:
        raise ValueError("种群为空,无法选择")
    if len(population) != len(fitnesses):
        raise ValueError(
            f"population({len(population)}) 与 fitnesses({len(fitnesses)}) 长度不一致"
        )
    if k < 1:
        raise ValueError(f"锦标赛规模 k 必须 ≥ 1,得到 {k}")

    contender_idx = rng.integers(0, len(population), size=k)
    best_idx = max(contender_idx, key=lambda i: fitnesses[i])
    return population[best_idx]


def select_parents(
    population: Sequence["TeamGenome"],
    fitnesses: Sequence[float],
    n: int,
    rng: np.random.Generator,
    k: int = 3,
) -> list["TeamGenome"]:
    """跑 n 次锦标赛,得 n 个亲本。"""
    if n < 0:
        raise ValueError(f"亲本数 n 不能为负:{n}")
    return [tournament_select(population, fitnesses, rng, k) for _ in range(n)]
