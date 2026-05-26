"""基因组级 Gen3 合法性校验。

依赖方向:为保持「运行期模块 A 不导入模块 B」,本模块通过结构化鸭子类型接收
genome(只读 .members / .species / .moves / .item / .ev_preset),TeamGenome 的
类型标注放在 TYPE_CHECKING 守卫里。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Mapping

if TYPE_CHECKING:
    from pokeevo.data.ev_presets import EVSpread
    from pokeevo.data.pool import Gen3Pool
    from pokeevo.genome import TeamGenome

TEAM_SIZE = 6
MOVES_PER_GENE = 4


def validate(
    genome: "TeamGenome",
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
) -> list[str]:
    """返回违规描述列表;空列表 = 合法。"""
    errors: list[str] = []
    members = genome.members

    if len(members) != TEAM_SIZE:
        errors.append(f"队长必须为 {TEAM_SIZE},得到 {len(members)}")

    seen_species: set[str] = set()
    for idx, gene in enumerate(members):
        # 物种存在性
        if gene.species not in pool.species:
            errors.append(f"slot {idx}: 未知物种 {gene.species!r}")
            # 物种未知时跳过依赖物种数据的后续检查
            continue
        species = pool.species[gene.species]

        # Species Clause(Gen3 OU 标准):无重复物种
        if gene.species in seen_species:
            errors.append(f"slot {idx}: species clause 违规,重复物种 {gene.species!r}")
        seen_species.add(gene.species)

        # 招式数量与互异性
        if len(gene.moves) != MOVES_PER_GENE:
            errors.append(
                f"slot {idx} ({gene.species}): 招式数必须为 {MOVES_PER_GENE},"
                f"得到 {len(gene.moves)}"
            )
        if len(set(gene.moves)) != len(gene.moves):
            errors.append(f"slot {idx} ({gene.species}): 招式必须互异 {gene.moves}")

        # 招式合法性
        for move in gene.moves:
            if move not in species.legal_moves:
                errors.append(
                    f"slot {idx} ({gene.species}): 非法招式 {move!r}"
                )

        # 道具合法性
        if gene.item not in pool.items:
            errors.append(f"slot {idx} ({gene.species}): 非法道具 {gene.item!r}")

        # EV 预设存在性
        if gene.ev_preset not in presets:
            errors.append(
                f"slot {idx} ({gene.species}): 未知 EV 预设 {gene.ev_preset!r}"
            )

    return errors


def is_legal(
    genome: "TeamGenome",
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
) -> bool:
    return not validate(genome, pool, presets)
