"""模块 D —— GA 算子单元测试(hypothesis property-based + 边界 example)。"""
import dataclasses
from types import MappingProxyType

import numpy as np
import pytest
from hypothesis import given, strategies as st

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.legality import validate
from pokeevo.data.pool import Gen3Pool, SpeciesData
from pokeevo.genome import (
    MOVES_PER_GENE,
    TEAM_SIZE,
    PokemonGene,
    TeamGenome,
    genome_hash,
)
from pokeevo.ga.params import GAParams
from pokeevo.ga._guard import guard_legal
from pokeevo.ga.random_init import random_gene, random_genome, random_population
from pokeevo.ga.selection import select_parents, tournament_select
from pokeevo.ga.crossover import crossover
from pokeevo.ga.mutation import mutate

# --- 共享测试基底:真实 Gen3 池(39 物种),模块级只加载一次 ---
POOL = load_pool()
PRESETS = load_ev_presets()
_SPECIES_IDS = POOL.species_ids()      # sorted
_ITEMS = sorted(POOL.items)
_PRESET_NAMES = sorted(PRESETS)


def _legal_genome(species_offset: int = 0) -> TeamGenome:
    """从真实池确定性地造一支合法队(不依赖 random_init,供精确断言用)。

    species_offset 让两支队的物种集合可控:offset 0 用物种 0..5,offset 6 用 6..11,
    彼此不相交;offset 0 与 offset 3 部分重叠。
    """
    sids = _SPECIES_IDS[species_offset:species_offset + TEAM_SIZE]
    members = tuple(
        PokemonGene(
            species=sid,
            moves=tuple(sorted(POOL.get_species(sid).legal_moves)[:MOVES_PER_GENE]),
            item=_ITEMS[0],
            ev_preset=_PRESET_NAMES[0],
        )
        for sid in sids
    )
    return TeamGenome(members=members)


def _tiny_pool() -> Gen3Pool:
    """3 物种的池,用于触发 random_genome 的'物种不足 6 种'错误分支。"""
    def _sp(sid: str) -> SpeciesData:
        return SpeciesData(
            species_id=sid,
            name=sid.title(),
            types=("Normal",),
            base_stats=MappingProxyType({"hp": 100, "atk": 100, "def": 100,
                                         "spa": 100, "spd": 100, "spe": 100}),
            ability="Pressure",
            nature="Hardy",
            legal_moves=frozenset({"tackle", "growl", "swift", "rest", "toxic"}),
        )
    return Gen3Pool(
        schema_version=1, generation=3, tier="gen3ou", level=100,
        items=frozenset({"leftovers"}),
        species={sid: _sp(sid) for sid in ("aaa", "bbb", "ccc")},
    )


@st.composite
def legal_genomes(draw) -> TeamGenome:
    """独立于 random_genome 的合法基因组策略:真实池抽 6 互异物种,每只 4 互异合法招。"""
    species = draw(
        st.lists(st.sampled_from(_SPECIES_IDS),
                 min_size=TEAM_SIZE, max_size=TEAM_SIZE, unique=True)
    )
    members = []
    for sid in species:
        legal_moves = sorted(POOL.get_species(sid).legal_moves)
        moves = draw(
            st.lists(st.sampled_from(legal_moves),
                     min_size=MOVES_PER_GENE, max_size=MOVES_PER_GENE, unique=True)
        )
        item = draw(st.sampled_from(_ITEMS))
        ev = draw(st.sampled_from(_PRESET_NAMES))
        members.append(
            PokemonGene(species=sid, moves=tuple(moves), item=item, ev_preset=ev)
        )
    return TeamGenome(members=tuple(members))


# ==================== Task 1: GAParams ====================

def test_gaparams_defaults():
    p = GAParams()
    assert p.tournament_size == 3
    assert p.gene_mutation_rate == 0.25
    assert (p.w_move, p.w_item, p.w_ev, p.w_species) == (0.5, 0.2, 0.15, 0.15)


def test_gaparams_is_frozen():
    p = GAParams()
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.tournament_size = 5


def test_gaparams_rejects_bad_tournament_size():
    with pytest.raises(ValueError):
        GAParams(tournament_size=0)


def test_gaparams_rejects_bad_mutation_rate():
    with pytest.raises(ValueError):
        GAParams(gene_mutation_rate=1.5)


def test_gaparams_rejects_negative_weight():
    with pytest.raises(ValueError):
        GAParams(w_move=-0.1)


def test_gaparams_rejects_zero_weight_sum():
    with pytest.raises(ValueError):
        GAParams(w_move=0.0, w_item=0.0, w_ev=0.0, w_species=0.0)


# ==================== Task 2: guard_legal ====================

def test_guard_legal_passes_legal_genome():
    g = _legal_genome(0)
    assert guard_legal(g, POOL, PRESETS) is g


def test_guard_legal_raises_on_illegal_genome():
    g = _legal_genome(0)
    bad_member = g.members[0]._replace(item="notanitem")
    bad = TeamGenome(members=(bad_member,) + g.members[1:])
    with pytest.raises(RuntimeError):
        guard_legal(bad, POOL, PRESETS)


# ==================== Task 3: random_init ====================

@given(species_id=st.sampled_from(_SPECIES_IDS),
       seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_random_gene_well_formed(species_id, seed):
    gene = random_gene(species_id, POOL, PRESETS, np.random.default_rng(seed))
    assert gene.species == species_id
    assert len(gene.moves) == MOVES_PER_GENE
    assert len(set(gene.moves)) == MOVES_PER_GENE
    legal = POOL.get_species(species_id).legal_moves
    assert all(m in legal for m in gene.moves)
    assert gene.item in POOL.items
    assert gene.ev_preset in PRESETS


@given(seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_random_genome_always_legal(seed):
    genome = random_genome(POOL, PRESETS, np.random.default_rng(seed))
    assert validate(genome, POOL, PRESETS) == []
    assert len({g.species for g in genome.members}) == TEAM_SIZE


def test_random_genome_deterministic():
    g1 = random_genome(POOL, PRESETS, np.random.default_rng(123))
    g2 = random_genome(POOL, PRESETS, np.random.default_rng(123))
    assert g1 == g2


def test_random_population_size_and_legality():
    pop = random_population(8, POOL, PRESETS, np.random.default_rng(0))
    assert len(pop) == 8
    assert all(validate(g, POOL, PRESETS) == [] for g in pop)


def test_random_population_zero():
    assert random_population(0, POOL, PRESETS, np.random.default_rng(0)) == []


def test_random_population_negative_raises():
    with pytest.raises(ValueError):
        random_population(-1, POOL, PRESETS, np.random.default_rng(0))


def test_random_gene_unknown_species_raises():
    with pytest.raises(KeyError):
        random_gene("notapokemon", POOL, PRESETS, np.random.default_rng(0))


def test_random_genome_too_few_species_raises():
    with pytest.raises(ValueError):
        random_genome(_tiny_pool(), PRESETS, np.random.default_rng(0))


# ==================== Task 4: selection ====================

def _population(n: int) -> list[TeamGenome]:
    """n 支物种集合互不相同的合法队(genome_hash 互异,可映射回 fitness)。"""
    return [_legal_genome(i) for i in range(n)]


def test_tournament_select_returns_member():
    pop = _population(10)
    fit = [float(i) for i in range(10)]
    sel = tournament_select(pop, fit, np.random.default_rng(0), k=3)
    assert sel in pop


def test_tournament_select_pressure():
    pop = _population(20)
    fit = [float(i) for i in range(20)]
    fit_by_hash = {genome_hash(g): f for g, f in zip(pop, fit)}
    rng = np.random.default_rng(42)
    selected = [
        fit_by_hash[genome_hash(tournament_select(pop, fit, rng, k=3))]
        for _ in range(2000)
    ]
    # 选择压力:被选中者平均 fitness 高于种群平均
    assert np.mean(selected) > np.mean(fit)
    # 最优个体被选中概率高于均匀随机 1/20
    best_count = sum(1 for f in selected if f == 19.0)
    assert best_count / len(selected) > 1 / 20


def test_select_parents_count():
    pop = _population(10)
    fit = [float(i) for i in range(10)]
    parents = select_parents(pop, fit, 25, np.random.default_rng(1), k=3)
    assert len(parents) == 25
    assert all(p in pop for p in parents)


def test_tournament_select_deterministic():
    pop = _population(15)
    fit = [float(i) for i in range(15)]
    s1 = tournament_select(pop, fit, np.random.default_rng(7), k=4)
    s2 = tournament_select(pop, fit, np.random.default_rng(7), k=4)
    assert s1 == s2


def test_tournament_select_empty_raises():
    with pytest.raises(ValueError):
        tournament_select([], [], np.random.default_rng(0), k=3)


def test_tournament_select_length_mismatch_raises():
    pop = _population(5)
    with pytest.raises(ValueError):
        tournament_select(pop, [1.0, 2.0], np.random.default_rng(0), k=3)


def test_tournament_select_bad_k_raises():
    pop = _population(5)
    fit = [float(i) for i in range(5)]
    with pytest.raises(ValueError):
        tournament_select(pop, fit, np.random.default_rng(0), k=0)


def test_select_parents_negative_n_raises():
    pop = _population(5)
    fit = [float(i) for i in range(5)]
    with pytest.raises(ValueError):
        select_parents(pop, fit, -1, np.random.default_rng(0))


# ==================== Task 5: crossover ====================

@given(pa=legal_genomes(), pb=legal_genomes(),
       seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_crossover_child_legal(pa, pb, seed):
    child = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(seed))
    assert validate(child, POOL, PRESETS) == []
    assert len({g.species for g in child.members}) == TEAM_SIZE


@given(pa=legal_genomes(), pb=legal_genomes(),
       seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_crossover_genes_traceable_to_parents(pa, pb, seed):
    child = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(seed))
    parent_genes = set(pa.members) | set(pb.members)
    for gene in child.members:
        assert gene in parent_genes


@given(pa=legal_genomes(), pb=legal_genomes(),
       seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_crossover_child_species_subset_of_parents(pa, pb, seed):
    child = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(seed))
    union = {g.species for g in pa.members} | {g.species for g in pb.members}
    assert {g.species for g in child.members} <= union


def test_crossover_shared_core_preserved():
    pa = _legal_genome(0)   # 物种 0..5
    pb = _legal_genome(3)   # 物种 3..8 -> 共有 = 物种 3,4,5
    shared = ({g.species for g in pa.members}
              & {g.species for g in pb.members})
    assert len(shared) == 3
    child = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(7))
    assert shared <= {g.species for g in child.members}


def test_crossover_disjoint_parents():
    pa = _legal_genome(0)   # 物种 0..5
    pb = _legal_genome(6)   # 物种 6..11 -> 共有 = 空
    child = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(11))
    assert validate(child, POOL, PRESETS) == []
    assert len({g.species for g in child.members}) == TEAM_SIZE


def test_crossover_identical_parents():
    pa = _legal_genome(0)
    child = crossover(pa, pa, POOL, PRESETS, np.random.default_rng(3))
    assert ({g.species for g in child.members}
            == {g.species for g in pa.members})


def test_crossover_deterministic():
    pa, pb = _legal_genome(0), _legal_genome(4)
    c1 = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(99))
    c2 = crossover(pa, pb, POOL, PRESETS, np.random.default_rng(99))
    assert c1 == c2


def test_crossover_rejects_invalid_parent():
    pa = _legal_genome(0)
    dup = TeamGenome(members=(pa.members[0],) * TEAM_SIZE)  # 物种全重复 -> 非法
    with pytest.raises(ValueError):
        crossover(dup, pa, POOL, PRESETS, np.random.default_rng(0))
    with pytest.raises(ValueError):
        crossover(pa, dup, POOL, PRESETS, np.random.default_rng(0))


# ==================== Task 6: mutation ====================

@given(g=legal_genomes(), seed=st.integers(min_value=0, max_value=2**32 - 1))
def test_mutate_result_legal(g, seed):
    result = mutate(g, POOL, PRESETS, np.random.default_rng(seed), GAParams())
    assert validate(result, POOL, PRESETS) == []
    assert len({m.species for m in result.members}) == TEAM_SIZE


def test_mutate_zero_rate_is_identity():
    g = _legal_genome(0)
    result = mutate(g, POOL, PRESETS, np.random.default_rng(0),
                    GAParams(gene_mutation_rate=0.0))
    assert result == g


def test_mutate_deterministic():
    g = _legal_genome(0)
    r1 = mutate(g, POOL, PRESETS, np.random.default_rng(5), GAParams())
    r2 = mutate(g, POOL, PRESETS, np.random.default_rng(5), GAParams())
    assert r1 == r2


def test_mutate_full_rate_changes_every_gene():
    g = _legal_genome(0)
    result = mutate(g, POOL, PRESETS, np.random.default_rng(1),
                    GAParams(gene_mutation_rate=1.0))
    for original, mutated in zip(g.members, result.members):
        assert original != mutated


def test_mutate_only_move_weight_changes_only_moves():
    g = _legal_genome(0)
    params = GAParams(gene_mutation_rate=1.0, w_move=1.0,
                      w_item=0.0, w_ev=0.0, w_species=0.0)
    result = mutate(g, POOL, PRESETS, np.random.default_rng(2), params)
    for original, mutated in zip(g.members, result.members):
        assert mutated.species == original.species
        assert mutated.item == original.item
        assert mutated.ev_preset == original.ev_preset
        assert mutated.moves != original.moves


def test_mutate_change_count_is_bounded():
    g = _legal_genome(0)
    counts = []
    for seed in range(200):
        result = mutate(g, POOL, PRESETS, np.random.default_rng(seed),
                        GAParams(gene_mutation_rate=0.25))
        counts.append(sum(o != m for o, m in zip(g.members, result.members)))
    assert all(0 <= c <= TEAM_SIZE for c in counts)
    assert 0.5 < (sum(counts) / len(counts)) < 3.0   # 期望 ~1.5


# ==================== Task 7: 公共 API ====================

def test_public_api_exports():
    from pokeevo.ga import (
        GAParams,
        crossover,
        mutate,
        random_gene,
        random_genome,
        random_population,
        select_parents,
        tournament_select,
    )
    assert callable(crossover)
    assert callable(mutate)
    assert callable(tournament_select)
    assert GAParams().tournament_size == 3
