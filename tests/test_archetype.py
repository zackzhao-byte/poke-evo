"""archetype 单测:fit + project + histogram。"""
from __future__ import annotations

import pytest

from pokeevo.analyze import (
    ArchetypeModel,
    archetype_histogram,
    fit_archetypes,
    project_to_archetypes,
)
from pokeevo.genome import PokemonGene, TeamGenome


def _mk(species: tuple[str, ...]) -> TeamGenome:
    return TeamGenome(members=tuple(
        PokemonGene(species=s, moves=("a", "b", "c", "d"), item="x", ev_preset="y")
        for s in species
    ))


SIX_A = ("salamence", "tyranitar", "metagross", "skarmory", "blissey", "zapdos")
SIX_B = ("gengar", "alakazam", "starmie", "raikou", "celebi", "snorlax")
SIX_C = ("heracross", "machamp", "rhydon", "swampert", "donphan", "marowak")
SIX_D = ("charizard", "blastoise", "venusaur", "pikachu", "mewtwo", "mew")


def test_fit_all_clones_one_cluster() -> None:
    g = _mk(SIX_A)
    model = fit_archetypes([g] * 5, distance_threshold=0.5, max_clusters=8)
    assert len(model.labels) == 1
    assert model.labels == ("A0",)


def test_fit_disjoint_caps_at_max_clusters() -> None:
    # 4 个不相交 set + max_clusters=3 → 簇数 = 3 (残差合并)
    genomes = [_mk(SIX_A), _mk(SIX_B), _mk(SIX_C), _mk(SIX_D)]
    model = fit_archetypes(genomes, distance_threshold=0.99, max_clusters=3)
    assert len(model.labels) == 3
    assert all(lab.startswith("A") for lab in model.labels)


def test_fit_disjoint_under_max_yields_separate() -> None:
    genomes = [_mk(SIX_A), _mk(SIX_B), _mk(SIX_C)]
    model = fit_archetypes(genomes, distance_threshold=0.5, max_clusters=8)
    assert len(model.labels) == 3


def test_project_maps_clone_to_same_label() -> None:
    genomes = [_mk(SIX_A), _mk(SIX_B)]
    model = fit_archetypes(genomes, distance_threshold=0.5, max_clusters=8)
    labels = project_to_archetypes(genomes, model)
    # 同 genome project 到自己所属 archetype
    labels2 = project_to_archetypes([_mk(SIX_A)], model)
    assert labels2[0] == labels[0]


def test_histogram_counts_correct() -> None:
    genomes = [_mk(SIX_A), _mk(SIX_B), _mk(SIX_A)]
    model = fit_archetypes(genomes, distance_threshold=0.5, max_clusters=8)
    # 全部出现的 label 计数
    hist = archetype_histogram(genomes, model)
    assert sum(hist.values()) == 3
    # 所有 model.labels 都应在 hist key 集中(0 也保留)
    assert set(hist.keys()) == set(model.labels)


def test_fit_pool_size_cap_deterministic() -> None:
    """fit_pool_size 上限触发时,RNG seed=0 抽样保证确定性。"""
    # 构造 200 个 genome(其中一半 A,一半 B);cap=50 抽样应稳定。
    pool = [_mk(SIX_A)] * 100 + [_mk(SIX_B)] * 100
    m1 = fit_archetypes(pool, distance_threshold=0.5, max_clusters=8, max_fit_pool=50)
    m2 = fit_archetypes(pool, distance_threshold=0.5, max_clusters=8, max_fit_pool=50)
    assert m1.labels == m2.labels  # 同输入 + 同 seed → 同结果
