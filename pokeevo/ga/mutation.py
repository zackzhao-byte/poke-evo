"""模块 D —— 变异。逐 gene、构造式:每种操作只产出合法结果。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Mapping, Sequence

import numpy as np

from pokeevo.ga._guard import guard_legal
from pokeevo.ga.params import GAParams
from pokeevo.ga.random_init import random_gene
from pokeevo.genome import MOVES_PER_GENE, PokemonGene, TeamGenome

if TYPE_CHECKING:
    from pokeevo.data.ev_presets import EVSpread
    from pokeevo.data.pool import Gen3Pool


def mutate(
    genome: TeamGenome,
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
    rng: np.random.Generator,
    params: GAParams = GAParams(),
) -> TeamGenome:
    """对 6 个 gene 各自以 params.gene_mutation_rate 概率施加一次变异操作。"""
    members = list(genome.members)
    for i in range(len(members)):
        if rng.random() < params.gene_mutation_rate:
            members[i] = _mutate_gene(
                members[i], members, pool, presets, rng, params
            )
    child = TeamGenome(members=tuple(members))
    return guard_legal(child, pool, presets)


def _mutate_gene(
    gene: PokemonGene,
    members: Sequence[PokemonGene],
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
    rng: np.random.Generator,
    params: GAParams,
) -> PokemonGene:
    """对单个 gene 施加一次构造式变异。按权重选操作;无可施加项时回退恒等。

    members 是变异过程中的实时队伍状态(含已变异的早期槽位),swap-species
    据此排除队上已有物种,保证 species clause。
    """
    species = pool.get_species(gene.species)
    candidates = {
        "move": sorted(set(species.legal_moves) - set(gene.moves)),
        "item": sorted(set(pool.items) - {gene.item}),
        "ev": sorted(set(presets) - {gene.ev_preset}),
        "species": sorted(set(pool.species_ids()) - {g.species for g in members}),
    }
    weights = {
        "move": params.w_move, "item": params.w_item,
        "ev": params.w_ev, "species": params.w_species,
    }
    feasible = [
        op for op in ("move", "item", "ev", "species")
        if candidates[op] and weights[op] > 0
    ]
    if not feasible:
        return gene  # 极端退化:无可施加的变异,恒等返回

    w = np.array([weights[op] for op in feasible], dtype=float)
    w = w / w.sum()
    op = feasible[int(rng.choice(len(feasible), p=w))]
    pick = candidates[op]

    if op == "move":
        slot = int(rng.integers(0, MOVES_PER_GENE))
        new_move = pick[int(rng.integers(0, len(pick)))]
        new_moves = list(gene.moves)
        new_moves[slot] = new_move
        return gene._replace(moves=tuple(new_moves))
    if op == "item":
        return gene._replace(item=pick[int(rng.integers(0, len(pick)))])
    if op == "ev":
        return gene._replace(ev_preset=pick[int(rng.integers(0, len(pick)))])
    # op == "species":整个 gene 换掉
    new_species = pick[int(rng.integers(0, len(pick)))]
    return random_gene(new_species, pool, presets, rng)
