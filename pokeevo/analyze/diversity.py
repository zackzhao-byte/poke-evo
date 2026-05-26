"""population_diversity: 种群成对 species_jaccard_distance 均值。"""
from __future__ import annotations

from typing import Sequence

from pokeevo.genome import TeamGenome
from pokeevo.island.halloffame import species_jaccard_distance


def population_diversity(genomes: Sequence[TeamGenome]) -> float:
    """返回种群 species-set 多样性 ∈ [0, 1]。N < 2 返回 0.0。"""
    n = len(genomes)
    if n < 2:
        return 0.0
    total = 0.0
    pairs = 0
    for i in range(n):
        for j in range(i + 1, n):
            total += species_jaccard_distance(genomes[i], genomes[j])
            pairs += 1
    return total / pairs
