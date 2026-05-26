"""packed_format.pack_pokemon —— 单 pokemon 字段拼装单测。

packed-pokemon 格式(参 poke-env TeambuilderPokemon.from_packed):
  nickname|species|item|ability|moves|nature|evs|gender|ivs|shiny|level|endstring
11 个 `|` 分隔出 12 段。本步 Step 3 endstring 留空字符串。
"""
from poke_env.teambuilder import Teambuilder

from pokeevo.team.packed_format import pack_pokemon


def test_segment_count():
    s = pack_pokemon(
        species="salamence",
        item="choiceband",
        ability="Intimidate",
        moves=("earthquake", "rockslide", "brickbreak", "hiddenpower"),
        nature="Adamant",
        evs={"hp": 4, "atk": 252, "def": 0, "spa": 0, "spd": 0, "spe": 252},
        level=100,
    )
    # 12 段 = 11 个 `|`
    assert s.count("|") == 11, f"expected 11 pipes, got {s.count('|')!r} in {s!r}"


def test_field_order_and_values():
    s = pack_pokemon(
        species="tyranitar",
        item="leftovers",
        ability="Sand Stream",
        moves=("rockslide", "earthquake", "crunch", "pursuit"),
        nature="Adamant",
        evs={"hp": 252, "atk": 252, "def": 4, "spa": 0, "spd": 0, "spe": 0},
        level=100,
    )
    parts = s.split("|")
    # nickname | species | item | ability | moves | nature | evs | gender | ivs | shiny | level | endstring
    assert parts[0] == ""
    assert parts[1] == "tyranitar"
    assert parts[2] == "leftovers"
    assert parts[3] == "Sand Stream"
    assert parts[4] == "rockslide,earthquake,crunch,pursuit"
    assert parts[5] == "Adamant"
    assert parts[6] == "252,252,4,0,0,0"
    assert parts[7] == ""        # gender
    assert parts[8] == ""        # ivs(空 → 全 31 默认)
    assert parts[9] == ""        # shiny
    assert parts[10] == "100"
    assert parts[11] == ""       # endstring(取全默认)


def test_evs_order_is_hp_atk_def_spa_spd_spe():
    """EVs 字段顺序硬约定:hp, atk, def, spa, spd, spe(Showdown packed 标准)。"""
    s = pack_pokemon(
        species="blissey",
        item="leftovers",
        ability="Natural Cure",
        moves=("softboiled", "seismictoss", "calmmind", "toxic"),
        nature="Calm",
        evs={"hp": 252, "atk": 0, "def": 4, "spa": 0, "spd": 252, "spe": 0},
        level=100,
    )
    assert s.split("|")[6] == "252,0,4,0,252,0"


def test_evs_missing_key_defaults_to_zero():
    s = pack_pokemon(
        species="blissey",
        item="leftovers",
        ability="Natural Cure",
        moves=("softboiled", "seismictoss", "calmmind", "toxic"),
        nature="Calm",
        evs={"hp": 252, "spd": 252, "def": 4},   # 缺 atk/spa/spe
        level=100,
    )
    assert s.split("|")[6] == "252,0,4,0,252,0"


def test_round_trips_via_poke_env_parser():
    """poke-env TeambuilderPokemon.from_packed 能解我们的串,字段一一对应。"""
    s = pack_pokemon(
        species="metagross",
        item="choiceband",
        ability="Clear Body",
        moves=("meteormash", "earthquake", "explosion", "rockslide"),
        nature="Adamant",
        evs={"hp": 4, "atk": 252, "spe": 252},
        level=100,
    )
    pokemons = Teambuilder.parse_packed_team(s)
    assert len(pokemons) == 1
    p = pokemons[0]
    assert p.species == "metagross"
    assert p.item == "choiceband"
    assert p.ability == "Clear Body"
    assert p.moves == ["meteormash", "earthquake", "explosion", "rockslide"]
    assert p.nature == "Adamant"
    # poke-env stores evs in the same order as Showdown packed: hp, atk, def, spa, spd, spe
    assert p.evs == [4, 252, 0, 0, 0, 252]
    assert p.level == 100
    assert p.ivs == [31, 31, 31, 31, 31, 31]   # poke-env 0.15 将空 IVS 段解析为全 31 列表


def test_no_newlines_in_output():
    """packed 串单行;含 \\n 会被 Showdown 当成多队分隔。"""
    s = pack_pokemon(
        species="salamence",
        item="choiceband",
        ability="Intimidate",
        moves=("earthquake", "rockslide", "brickbreak", "hiddenpower"),
        nature="Adamant",
        evs={"atk": 252, "spe": 252, "hp": 4},
        level=100,
    )
    assert "\n" not in s
    assert "\r" not in s
