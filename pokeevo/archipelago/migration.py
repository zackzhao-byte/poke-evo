"""模块 G —— 迁移拓扑 + best/worst-M 挑选(纯函数)。

环形拓扑:island_i 的 migrant 流向 island_(i+1) % N。
best/worst 排序保持原顺序作 tie-break(Python sorted 稳定)。
"""
from __future__ import annotations

from typing import TypeVar

T = TypeVar("T")


def ring_dest(island_id: int, n_islands: int) -> int:
    """环形拓扑下,island_id 把 migrant 送给 (island_id + 1) % n_islands。

    n_islands=1 时自环(送给自己)——退化但合法,manager 在该情形下迁移变 no-op。
    """
    if n_islands < 1:
        raise ValueError(f"n_islands must be >= 1, got {n_islands}")
    if not (0 <= island_id < n_islands):
        raise ValueError(
            f"island_id {island_id} out of range [0, {n_islands})"
        )
    return (island_id + 1) % n_islands


def pick_best_m(
    population: list[T], fitnesses: list[float], m: int,
) -> list[T]:
    """按 fitness 降序取前 m 个 genome。

    - m=0 返回 [];m > len 返回全部按 fitness 降序排好。
    - tie 按 population 原顺序(Python sorted 稳定 + key=-fitness 时同 key 保序)。
    """
    if len(population) != len(fitnesses):
        raise ValueError(
            f"population length {len(population)} != "
            f"fitnesses length {len(fitnesses)}"
        )
    if m < 0:
        raise ValueError(f"m must be >= 0, got {m}")
    if m == 0:
        return []
    indexed = sorted(
        enumerate(fitnesses), key=lambda iv: (-iv[1], iv[0]),
    )
    take = min(m, len(population))
    return [population[i] for i, _ in indexed[:take]]


def pick_worst_m_indices(fitnesses: list[float], m: int) -> list[int]:
    """按 fitness 升序取前 m 个的索引(原序列中)。

    tie 按原顺序;m=0 返回 [];m > len 返回全部按 fitness 升序排好的索引。
    """
    if m < 0:
        raise ValueError(f"m must be >= 0, got {m}")
    if m == 0:
        return []
    indexed = sorted(
        enumerate(fitnesses), key=lambda iv: (iv[1], iv[0]),
    )
    take = min(m, len(fitnesses))
    return [i for i, _ in indexed[:take]]
