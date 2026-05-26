"""模块 F —— HallOfFame 单元测试。"""
from __future__ import annotations

import pytest

from pokeevo.genome import PokemonGene, TeamGenome
from pokeevo.island.halloffame import (
    HallOfFame, HallOfFameEntry, species_jaccard_distance,
)


def _team(species: list[str]) -> TeamGenome:
    """建一个 6 物种的最小 TeamGenome(招式/道具/EV 占位,本测试只关心物种集合)。"""
    assert len(species) == 6
    return TeamGenome(members=tuple(
        PokemonGene(
            species=s,
            moves=("tackle", "growl", "leer", "scratch"),
            item="leftovers",
            ev_preset="bulky_attacker",
        )
        for s in species
    ))


def test_species_jaccard_distance_identical():
    t = _team(["a", "b", "c", "d", "e", "f"])
    assert species_jaccard_distance(t, t) == 0.0


def test_species_jaccard_distance_disjoint():
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["g", "h", "i", "j", "k", "l"])
    assert species_jaccard_distance(t1, t2) == 1.0


def test_species_jaccard_distance_partial():
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["a", "b", "c", "d", "x", "y"])
    # |∩|=4, |∪|=8, distance = 1 - 4/8 = 0.5
    assert species_jaccard_distance(t1, t2) == 0.5


def test_admit_below_fitness_threshold_rejected():
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t = _team(["a", "b", "c", "d", "e", "f"])
    events = hof.admit(t, fitness=0.40, generation=0)
    assert events == []
    assert hof.size() == 0


def test_admit_to_empty_hof_succeeds():
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t = _team(["a", "b", "c", "d", "e", "f"])
    events = hof.admit(t, fitness=0.70, generation=0)
    assert len(events) == 1
    assert events[0].event == "add"
    assert events[0].reason == "admitted"
    assert hof.size() == 1


def test_admit_near_clone_weaker_rejected():
    """更弱(或等强)的近亲被拒,现任霸占生态位不变。"""
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["a", "b", "c", "d", "e", "x"])  # 5/6 重合,distance=1-5/7≈0.286 < 0.34
    hof.admit(t1, fitness=0.70, generation=0)
    events = hof.admit(t2, fitness=0.65, generation=1)  # 弱于现任
    assert events == []
    assert hof.size() == 1


def test_admit_near_clone_equal_fitness_rejected():
    """等强近亲保留现任(严格大于才替换)。"""
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["a", "b", "c", "d", "e", "x"])  # near clone
    hof.admit(t1, fitness=0.70, generation=0)
    events = hof.admit(t2, fitness=0.70, generation=1)  # 等强
    assert events == []
    assert hof.size() == 1


def test_admit_near_clone_stronger_in_niche_upgrade():
    """in-niche elitism:更强的同生态位变体就地替换现任,容量不变。"""
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["a", "b", "c", "d", "e", "x"])  # near clone, distance≈0.286 < 0.34
    hof.admit(t1, fitness=0.70, generation=0)
    events = hof.admit(t2, fitness=0.85, generation=1)  # 强于现任 → 升级
    assert len(events) == 2
    assert events[0].event == "evict"
    assert events[1].event == "add"
    assert hof.size() == 1
    # 留下的是更强的 t2,过时的 t1 被替换
    remaining = {tuple(sorted(g.species for g in e.genome.members))
                 for e in hof.members()}
    assert ("a", "b", "c", "d", "e", "x") in remaining
    assert ("a", "b", "c", "d", "e", "f") not in remaining


def test_admit_near_multiple_members_conservative_reject():
    """候选同时近邻多个成员(拥挤生态位)→ 保守拒绝,保住成员两两 ≥ 阈值不变量。"""
    hof = HallOfFame(capacity=4, fitness_threshold=0.55, jaccard_threshold=0.34)
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["a", "b", "c", "d", "g", "h"])  # 与 t1 距离 1-4/8=0.5 ≥ 0.34,互相 distinct
    hof.admit(t1, fitness=0.70, generation=0)
    hof.admit(t2, fitness=0.70, generation=1)
    # 候选与 t1、t2 各重合 5/6 → 与两者距离均 ≈0.286 < 0.34
    cand = _team(["a", "b", "c", "d", "e", "g"])
    events = hof.admit(cand, fitness=0.95, generation=2)  # 即便最强也拒
    assert events == []
    assert hof.size() == 2


def test_admit_distinct_to_unfilled_capacity():
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["g", "h", "i", "j", "k", "l"])
    hof.admit(t1, fitness=0.70, generation=0)
    events = hof.admit(t2, fitness=0.65, generation=1)
    assert len(events) == 1
    assert events[0].event == "add"
    assert hof.size() == 2


def test_admit_full_capacity_evicts_lowest_when_distinct_and_better():
    hof = HallOfFame(capacity=2, fitness_threshold=0.55, jaccard_threshold=0.34)
    t_weak = _team(["a", "b", "c", "d", "e", "f"])
    t_strong = _team(["g", "h", "i", "j", "k", "l"])
    hof.admit(t_weak, fitness=0.60, generation=0)
    hof.admit(t_strong, fitness=0.80, generation=1)
    # 容量满,候选与 t_weak 距离 1.0 ≥ threshold,fitness=0.75 > t_weak.fitness=0.60
    t_candidate = _team(["m", "n", "o", "p", "q", "r"])
    events = hof.admit(t_candidate, fitness=0.75, generation=2)
    assert len(events) == 2
    assert events[0].event == "evict"
    assert events[1].event == "add"
    assert hof.size() == 2
    remaining_species = {tuple(sorted(g.species for g in e.genome.members))
                        for e in hof.members()}
    assert ("g", "h", "i", "j", "k", "l") in remaining_species
    assert ("m", "n", "o", "p", "q", "r") in remaining_species


def test_admit_full_capacity_rejects_when_worse_than_all():
    hof = HallOfFame(capacity=2, fitness_threshold=0.55, jaccard_threshold=0.34)
    t_a = _team(["a", "b", "c", "d", "e", "f"])
    t_b = _team(["g", "h", "i", "j", "k", "l"])
    hof.admit(t_a, fitness=0.70, generation=0)
    hof.admit(t_b, fitness=0.80, generation=1)
    t_candidate = _team(["m", "n", "o", "p", "q", "r"])
    events = hof.admit(t_candidate, fitness=0.65, generation=2)  # 低于 min
    assert events == []
    assert hof.size() == 2


def test_genomes_returns_member_tuple():
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34)
    t1 = _team(["a", "b", "c", "d", "e", "f"])
    t2 = _team(["g", "h", "i", "j", "k", "l"])
    hof.admit(t1, fitness=0.70, generation=0)
    hof.admit(t2, fitness=0.65, generation=1)
    assert hof.genomes() == (t1, t2)


def test_hof_event_reason_strings():
    hof = HallOfFame(capacity=2, fitness_threshold=0.55, jaccard_threshold=0.34)
    t_a = _team(["a", "b", "c", "d", "e", "f"])
    t_b = _team(["a", "b", "c", "d", "e", "x"])  # near clone of t_a
    add_events = hof.admit(t_a, fitness=0.70, generation=0)
    # 更强的近亲触发 in-niche 升级:evict 现任 + add 候选。
    upgrade_events = hof.admit(t_b, fitness=0.75, generation=1)
    assert add_events[0].reason == "admitted"
    assert len(upgrade_events) == 2
    assert upgrade_events[0].event == "evict"
    assert upgrade_events[0].reason.startswith("in_niche_upgrade")
    assert upgrade_events[1].event == "add"
    assert upgrade_events[1].reason == "admitted"


def test_global_scope_has_no_island_id():
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34,
                     scope="global", island_id=None)
    t = _team(["a", "b", "c", "d", "e", "f"])
    events = hof.admit(t, fitness=0.70, generation=0)
    assert events[0].scope == "global"
    assert events[0].island_id is None


def test_island_scope_records_island_id():
    hof = HallOfFame(capacity=3, fitness_threshold=0.55, jaccard_threshold=0.34,
                     scope="island", island_id=2)
    t = _team(["a", "b", "c", "d", "e", "f"])
    events = hof.admit(t, fitness=0.70, generation=0)
    assert events[0].scope == "island"
    assert events[0].island_id == 2


def test_scope_island_id_consistency_enforced():
    with pytest.raises(ValueError, match="island_id"):
        HallOfFame(capacity=3, scope="island", island_id=None)
    with pytest.raises(ValueError, match="island_id"):
        HallOfFame(capacity=3, scope="global", island_id=0)
