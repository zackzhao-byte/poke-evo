from pathlib import Path

import pytest

from pokeevo.data import EVSpread, Gen3Pool, SpeciesData, load_ev_presets, load_pool

FIXTURE = Path(__file__).parent / "fixtures" / "mini_pool.json"


def test_load_pool_from_fixture():
    pool = load_pool(FIXTURE)
    assert isinstance(pool, Gen3Pool)
    assert pool.schema_version == 1
    assert pool.generation == 3
    assert pool.level == 100
    assert set(pool.species_ids()) == {
        "salamence", "blissey", "magneton", "tyranitar", "skarmory", "gengar",
    }
    assert "leftovers" in pool.items


def test_get_species_returns_speciesdata():
    pool = load_pool(FIXTURE)
    sal = pool.get_species("salamence")
    assert isinstance(sal, SpeciesData)
    assert sal.name == "Salamence"
    assert sal.types == ("Dragon", "Flying")
    assert sal.ability == "Intimidate"
    assert sal.nature == "Adamant"
    assert sal.base_stats["atk"] == 135
    assert "earthquake" in sal.legal_moves
    assert isinstance(sal.legal_moves, frozenset)


def test_get_species_unknown_raises():
    pool = load_pool(FIXTURE)
    with pytest.raises(KeyError):
        pool.get_species("mewtwo")


def test_load_ev_presets_default_path():
    presets = load_ev_presets()
    assert "physical_sweeper" in presets
    spread = presets["physical_sweeper"]
    assert isinstance(spread, EVSpread)
    assert spread.atk == 252
    assert spread.spe == 252


def test_ev_spread_rejects_total_over_510():
    with pytest.raises(ValueError, match="510"):
        EVSpread(hp=252, atk=252, def_=252, spa=0, spd=0, spe=0)


def test_ev_spread_rejects_stat_over_252():
    with pytest.raises(ValueError, match="252"):
        EVSpread(hp=0, atk=255, def_=0, spa=0, spd=0, spe=0)


def test_ev_spread_rejects_negative():
    with pytest.raises(ValueError):
        EVSpread(hp=-4, atk=0, def_=0, spa=0, spd=0, spe=0)
