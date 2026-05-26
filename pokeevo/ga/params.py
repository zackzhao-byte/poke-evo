"""GA 算子参数 —— GAParams 不可变 dataclass,算子默认值的唯一来源。"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GAParams:
    """GA 算子的可调参数。frozen:不可变,可安全作函数默认值。

    变异操作权重 w_*:相对值即可,算子内部归一化;某项为 0 即禁用该操作。
    """

    tournament_size: int = 3
    gene_mutation_rate: float = 0.25
    w_move: float = 0.5
    w_item: float = 0.2
    w_ev: float = 0.15
    w_species: float = 0.15

    def __post_init__(self) -> None:
        if self.tournament_size < 1:
            raise ValueError(
                f"tournament_size 必须 ≥ 1,得到 {self.tournament_size}"
            )
        if not 0.0 <= self.gene_mutation_rate <= 1.0:
            raise ValueError(
                f"gene_mutation_rate 必须在 [0, 1],得到 {self.gene_mutation_rate}"
            )
        weights = (self.w_move, self.w_item, self.w_ev, self.w_species)
        if any(w < 0 for w in weights):
            raise ValueError(f"变异权重不能为负:{weights}")
        if sum(weights) <= 0:
            raise ValueError("变异权重之和必须 > 0")
