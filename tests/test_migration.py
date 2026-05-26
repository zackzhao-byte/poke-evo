"""单元测试:迁移拓扑 + best/worst-M 挑选(纯函数)。"""
from __future__ import annotations

import pytest

from pokeevo.archipelago.migration import (
    pick_best_m, pick_worst_m_indices, ring_dest,
)


# ring_dest

def test_ring_dest_n4() -> None:
    assert ring_dest(0, 4) == 1
    assert ring_dest(1, 4) == 2
    assert ring_dest(2, 4) == 3
    assert ring_dest(3, 4) == 0


def test_ring_dest_n2_swap() -> None:
    assert ring_dest(0, 2) == 1
    assert ring_dest(1, 2) == 0


def test_ring_dest_n1_self() -> None:
    assert ring_dest(0, 1) == 0


def test_ring_dest_invalid_island() -> None:
    with pytest.raises(ValueError):
        ring_dest(4, 4)
    with pytest.raises(ValueError):
        ring_dest(-1, 4)


def test_ring_dest_invalid_n() -> None:
    with pytest.raises(ValueError):
        ring_dest(0, 0)


# pick_best_m

def test_pick_best_m_basic() -> None:
    pop = ["A", "B", "C", "D"]
    fits = [0.3, 0.9, 0.1, 0.6]
    assert pick_best_m(pop, fits, 2) == ["B", "D"]


def test_pick_best_m_zero() -> None:
    assert pick_best_m(["A"], [0.5], 0) == []


def test_pick_best_m_m_ge_len() -> None:
    pop = ["A", "B"]
    fits = [0.1, 0.9]
    assert pick_best_m(pop, fits, 5) == ["B", "A"]


def test_pick_best_m_ties_preserve_input_order() -> None:
    # ties: 0.5 出现三次,稳定排序保留原顺序
    pop = ["A", "B", "C", "D"]
    fits = [0.5, 0.5, 0.9, 0.5]
    result = pick_best_m(pop, fits, 3)
    assert result == ["C", "A", "B"]  # C(0.9) 优先,A/B 平手按原序


def test_pick_best_m_mismatched_length() -> None:
    with pytest.raises(ValueError):
        pick_best_m(["A", "B"], [0.5], 1)


# pick_worst_m_indices

def test_pick_worst_m_indices_basic() -> None:
    fits = [0.3, 0.9, 0.1, 0.6]
    assert pick_worst_m_indices(fits, 2) == [2, 0]  # 0.1 在 idx 2, 0.3 在 idx 0


def test_pick_worst_m_indices_zero() -> None:
    assert pick_worst_m_indices([0.5], 0) == []


def test_pick_worst_m_indices_m_ge_len() -> None:
    assert pick_worst_m_indices([0.9, 0.1], 5) == [1, 0]


def test_pick_worst_m_indices_ties() -> None:
    fits = [0.5, 0.5, 0.9, 0.5]
    # 三个 0.5 平手,按原顺序 0, 1, 3;取前 2 个 worst → [0, 1]
    result = pick_worst_m_indices(fits, 2)
    assert result == [0, 1]
