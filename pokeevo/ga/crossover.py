"""模块 D —— 交叉。species-set 重组:每个子代 gene 都是某亲本 gene 的逐字拷贝,
因而天然合法且满足 species clause。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Mapping

import numpy as np

from pokeevo.ga._guard import guard_legal
from pokeevo.genome import TEAM_SIZE, PokemonGene, TeamGenome

if TYPE_CHECKING:
    from pokeevo.data.ev_presets import EVSpread
    from pokeevo.data.pool import Gen3Pool


def crossover(
    parent_a: TeamGenome,
    parent_b: TeamGenome,
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
    rng: np.random.Generator,
) -> TeamGenome:
    """双亲重组,产出 1 个子代。亲本须是 6 个互异物种的合法基因组。

    算法:共有物种 -> 子代必得,gene 变体投硬币选;独有物种 -> 候选池,
    随机补满剩余槽位;6 个选中 gene 随机排序。
    """
    genes_a = {g.species: g for g in parent_a.members}
    genes_b = {g.species: g for g in parent_b.members}
    if len(genes_a) != TEAM_SIZE or len(genes_b) != TEAM_SIZE:
        raise ValueError("crossover 的亲本必须是 6 个互异物种的合法基因组")

    species_a, species_b = set(genes_a), set(genes_b)
    shared = sorted(species_a & species_b)
    exclusive = sorted(species_a ^ species_b)

    chosen: list[PokemonGene] = []
    for sp in shared:
        use_a = int(rng.integers(0, 2)) == 0
        chosen.append(genes_a[sp] if use_a else genes_b[sp])

    need_more = TEAM_SIZE - len(shared)
    if need_more > 0:
        pick_idx = rng.choice(len(exclusive), size=need_more, replace=False)
        for i in pick_idx:
            sp = exclusive[int(i)]
            chosen.append(genes_a[sp] if sp in genes_a else genes_b[sp])

    order = rng.permutation(len(chosen))
    child = TeamGenome(members=tuple(chosen[int(i)] for i in order))
    return guard_legal(child, pool, presets)
