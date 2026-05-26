from pathlib import Path

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.data.legality import is_legal, validate
from pokeevo.genome import PokemonGene, TeamGenome

FIXTURE = Path(__file__).parent / "fixtures" / "mini_pool.json"


def _setup():
    return load_pool(FIXTURE), load_ev_presets()


def _gene(species, moves, item="leftovers", ev="physical_sweeper"):
    return PokemonGene(species=species, moves=tuple(moves), item=item, ev_preset=ev)


def _six(overrides=None):
    """造一支默认合法的 6 只互异物种队;overrides: {slot_index: PokemonGene}。"""
    base = [
        _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"]),
        _gene("blissey", ["softboiled", "seismictoss", "icebeam", "calmmind"]),
        _gene("magneton", ["thunderbolt", "hiddenpower", "substitute", "toxic"]),
        _gene("tyranitar", ["rockslide", "earthquake", "crunch", "dragondance"]),
        _gene("skarmory", ["spikes", "roar", "drillpeck", "rest"]),
        _gene("gengar", ["shadowball", "thunderbolt", "icepunch", "willowisp"]),
    ]
    for idx, gene in (overrides or {}).items():
        base[idx] = gene
    return TeamGenome(members=tuple(base))


def test_fully_legal_team_passes():
    pool, presets = _setup()
    assert validate(_six(), pool, presets) == []
    assert is_legal(_six(), pool, presets) is True


def test_size_violation_when_not_six():
    pool, presets = _setup()
    team = TeamGenome(members=_six().members[:3])
    errors = validate(team, pool, presets)
    assert any("队长" in e for e in errors)


def test_unknown_species():
    pool, presets = _setup()
    team = _six({0: _gene("mewtwo", ["psychic", "icebeam", "thunderbolt", "recover"])})
    errors = validate(team, pool, presets)
    assert any("mewtwo" in e for e in errors)
    assert is_legal(team, pool, presets) is False


def test_species_clause_duplicate():
    pool, presets = _setup()
    team = _six({1: _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"])})
    errors = validate(team, pool, presets)
    assert any("species clause" in e.lower() for e in errors)


def test_illegal_move_for_species():
    pool, presets = _setup()
    # blissey 不能学 earthquake(不在 fixture 的 legal_moves 里)
    team = _six({1: _gene("blissey", ["softboiled", "earthquake", "icebeam", "calmmind"])})
    errors = validate(team, pool, presets)
    assert any("earthquake" in e for e in errors)


def test_duplicate_moves_in_gene():
    pool, presets = _setup()
    team = _six({0: _gene("salamence", ["earthquake", "earthquake", "rockslide", "hiddenpower"])})
    errors = validate(team, pool, presets)
    assert any("互异" in e for e in errors)


def test_wrong_move_count():
    pool, presets = _setup()
    team = _six({0: _gene("salamence", ["earthquake", "rockslide", "hiddenpower"])})
    errors = validate(team, pool, presets)
    assert any("招式数" in e for e in errors)


def test_illegal_item():
    pool, presets = _setup()
    team = _six({0: _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"], item="masterball")})
    errors = validate(team, pool, presets)
    assert any("masterball" in e for e in errors)


def test_unknown_ev_preset():
    pool, presets = _setup()
    team = _six({0: _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"], ev="god_mode")})
    errors = validate(team, pool, presets)
    assert any("god_mode" in e for e in errors)
