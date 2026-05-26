"""build_packed_team —— 真实 39 物种池 + poke-env Teambuilder 往返验证。"""
import numpy as np
from poke_env.teambuilder import Teambuilder

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.ga.random_init import random_genome
from pokeevo.team.builder import build_packed_team

POOL = load_pool()
PRESETS = load_ev_presets()


def _genome(seed: int):
    return random_genome(POOL, PRESETS, np.random.default_rng(seed))


def test_returns_string_with_5_team_separators():
    """6 只用 `]` 分隔 → 输出含 5 个 `]`。"""
    s = build_packed_team(_genome(0), POOL, PRESETS)
    assert s.count("]") == 5


def test_no_newlines():
    s = build_packed_team(_genome(1), POOL, PRESETS)
    assert "\n" not in s
    assert "\r" not in s


def test_round_trip_via_poke_env_parse_packed_team():
    """poke-env Teambuilder.parse_packed_team 能解全 6 只,字段一致。"""
    genome = _genome(2)
    s = build_packed_team(genome, POOL, PRESETS)
    parsed = Teambuilder.parse_packed_team(s)
    assert len(parsed) == 6
    for parsed_mon, gene in zip(parsed, genome.members):
        assert parsed_mon.species == gene.species
        assert parsed_mon.item == gene.item
        # 招式集合相等(packed 不规范化招式顺序)
        assert set(parsed_mon.moves) == set(gene.moves)
        assert len(parsed_mon.moves) == 4
        # ability / nature 用 pool 里的 human-readable
        species_data = POOL.get_species(gene.species)
        assert parsed_mon.ability == species_data.ability
        assert parsed_mon.nature == species_data.nature
        # EV preset 解出来对得上
        # load_ev_presets 返回 EVSpread dataclass,用 as_dict() 转为 Mapping
        preset = PRESETS[gene.ev_preset].as_dict()
        assert parsed_mon.evs == [
            preset.get(k, 0) for k in ("hp", "atk", "def", "spa", "spd", "spe")
        ]
        assert parsed_mon.level == 100


def test_genome_slot_order_preserved():
    """gene 顺序 = packed 串内 pokemon 顺序(slot 1 即首发,设计要求)。"""
    genome = _genome(3)
    s = build_packed_team(genome, POOL, PRESETS)
    parsed = Teambuilder.parse_packed_team(s)
    assert [p.species for p in parsed] == [g.species for g in genome.members]


def test_many_random_genomes_all_parse():
    """100 个随机基因组全部能被 poke-env 解出 6 只 —— fuzz 真实池所有路径。"""
    for seed in range(100):
        g = _genome(seed)
        s = build_packed_team(g, POOL, PRESETS)
        parsed = Teambuilder.parse_packed_team(s)
        assert len(parsed) == 6, f"seed={seed} parsed {len(parsed)} mons from {s!r}"
