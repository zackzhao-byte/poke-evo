"""population_diversity 单测。"""
from __future__ import annotations

import pytest

from pokeevo.analyze import population_diversity
from pokeevo.genome import PokemonGene, TeamGenome


def _mk(species: tuple[str, ...]) -> TeamGenome:
    return TeamGenome(members=tuple(
        PokemonGene(species=s, moves=("a", "b", "c", "d"), item="x", ev_preset="y")
        for s in species
    ))


SIX_A = ("salamence", "tyranitar", "metagross", "skarmory", "blissey", "zapdos")
SIX_B = ("gengar", "alakazam", "starmie", "raikou", "celebi", "snorlax")
SIX_C = ("heracross", "machamp", "rhydon", "swampert", "donphan", "marowak")


def test_diversity_empty_returns_zero() -> None:
    assert population_diversity([]) == 0.0


def test_diversity_single_returns_zero() -> None:
    assert population_diversity([_mk(SIX_A)]) == 0.0


def test_diversity_all_clones_zero() -> None:
    g = _mk(SIX_A)
    assert population_diversity([g, g, g]) == 0.0


def test_diversity_completely_disjoint_is_one() -> None:
    # 三个完全不相交集合,两两 jaccard 距离 = 1.0
    assert population_diversity([_mk(SIX_A), _mk(SIX_B), _mk(SIX_C)]) == pytest.approx(1.0)


def test_diversity_partial_overlap_known_value() -> None:
    # SIX_A vs SIX_A' 共享 4 物种 → intersection=4, union=8, dist=0.5
    g1 = _mk(SIX_A)
    a_minus_2 = SIX_A[:4] + ("aerodactyl", "lapras")
    g2 = _mk(a_minus_2)
    # 平均 = 0.5(只一对)
    assert population_diversity([g1, g2]) == pytest.approx(0.5)
