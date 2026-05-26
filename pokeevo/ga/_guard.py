"""方案 C 的 validate 守卫 —— 构造式算子产出后的兜底断言,生产路径上永不触发。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Mapping

from pokeevo.data.legality import validate

if TYPE_CHECKING:
    from pokeevo.data.ev_presets import EVSpread
    from pokeevo.data.pool import Gen3Pool
    from pokeevo.genome import TeamGenome


def guard_legal(
    genome: "TeamGenome",
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
) -> "TeamGenome":
    """genome 合法则原样返回;非法则抛 RuntimeError(说明算子的构造逻辑有 bug)。"""
    errors = validate(genome, pool, presets)
    if errors:
        raise RuntimeError(
            "GA 算子产出了非法基因组(构造逻辑 bug):" + "; ".join(errors)
        )
    return genome
