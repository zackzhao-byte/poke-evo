"""模块 E —— evaluate_individual integration smoke(起 Showdown)。"""
from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.eval import ShowdownServer, validate_packed_team_via_cli
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import IndividualEvalResult, evaluate_individual
from pokeevo.ga.random_init import random_genome
from pokeevo.team import build_packed_team

SHOWDOWN_EXEC = (
    Path(__file__).resolve().parents[1] / "vendor" / "pokemon-showdown"
    / "pokemon-showdown"
)


def _find_accepted_genomes(pool, presets, k: int, start: int = 0, limit: int = 60):
    """找 k 个 Showdown 接受的 genome。"""
    found = []
    for seed in range(start, start + limit):
        rng = np.random.default_rng(seed)
        genome = random_genome(pool, presets, rng)
        packed = build_packed_team(genome, pool, presets)
        ok, _ = validate_packed_team_via_cli(packed, format_id="gen3ou")
        if ok:
            found.append(genome)
            if len(found) == k:
                return found
    raise RuntimeError(f"could not find {k} accepted genomes in [{start}, {start+limit})")


@pytest.mark.integration
def test_aggregates_winrate_over_K_opponents_G_battles():
    pool = load_pool()
    presets = load_ev_presets()
    genomes = _find_accepted_genomes(pool, presets, k=3)
    me, opp1, opp2 = genomes
    cache = BattleCache(db_path=None)
    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        result = asyncio.run(evaluate_individual(
            me, [opp1, opp2], g=2, port=srv.port,
            pool=pool, ev_presets=presets, cache=cache,
        ))
    assert isinstance(result, IndividualEvalResult)
    assert result.invalid_self is False
    assert len(result.per_opponent) == 2
    for opp_hash, (wins, total) in result.per_opponent.items():
        assert total == 2
        assert 0 <= wins <= 2
    assert 0.0 <= result.fitness <= 1.0
    cache.close()


@pytest.mark.integration
def test_cache_hit_skips_replay():
    """跑两次相同 (me, opps);第二次完全命中缓存,Showdown 不再开新对战。"""
    pool = load_pool()
    presets = load_ev_presets()
    genomes = _find_accepted_genomes(pool, presets, k=3)
    me, opp1, opp2 = genomes
    cache = BattleCache(db_path=None)
    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        r1 = asyncio.run(evaluate_individual(
            me, [opp1, opp2], g=2, port=srv.port,
            pool=pool, ev_presets=presets, cache=cache,
        ))
        r2 = asyncio.run(evaluate_individual(
            me, [opp1, opp2], g=2, port=srv.port,
            pool=pool, ev_presets=presets, cache=cache,
        ))
    # 第二次完全靠缓存还原,与第一次一致
    assert r2.per_opponent == r1.per_opponent
    assert r2.fitness == pytest.approx(r1.fitness)
    cache.close()


@pytest.mark.integration
def test_invalid_self_short_circuits():
    """me 故意构造为 invalid → invalid_self=True, fitness=0, per_opponent={}。"""
    pool = load_pool()
    presets = load_ev_presets()
    # 找 2 个合法对手
    genomes = _find_accepted_genomes(pool, presets, k=2)
    opp1, opp2 = genomes
    # 找一个 Showdown reject 的 seed 作 me
    invalid_me = None
    for seed in range(200, 400):
        rng = np.random.default_rng(seed)
        genome = random_genome(pool, presets, rng)
        packed = build_packed_team(genome, pool, presets)
        ok, _ = validate_packed_team_via_cli(packed, format_id="gen3ou")
        if not ok:
            invalid_me = genome
            break
    if invalid_me is None:
        pytest.skip("could not find a rejected genome in [200, 400)")

    cache = BattleCache(db_path=None)
    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        result = asyncio.run(evaluate_individual(
            invalid_me, [opp1, opp2], g=1, port=srv.port,
            pool=pool, ev_presets=presets, cache=cache,
        ))
    assert result.invalid_self is True
    assert result.fitness == 0.0
    assert result.per_opponent == {}
    cache.close()


@pytest.mark.integration
def test_invalid_opponent_only_zeros_that_pair():
    """opp1 合法, opp2 invalid → per_opponent[opp1] 有数据,opp2=(0,0),
    fitness 只看 opp1。"""
    pool = load_pool()
    presets = load_ev_presets()
    genomes = _find_accepted_genomes(pool, presets, k=2)
    me, opp1 = genomes
    invalid_opp = None
    for seed in range(200, 400):
        rng = np.random.default_rng(seed)
        genome = random_genome(pool, presets, rng)
        packed = build_packed_team(genome, pool, presets)
        ok, _ = validate_packed_team_via_cli(packed, format_id="gen3ou")
        if not ok:
            invalid_opp = genome
            break
    if invalid_opp is None:
        pytest.skip("could not find a rejected genome in [200, 400)")

    cache = BattleCache(db_path=None)
    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        result = asyncio.run(evaluate_individual(
            me, [opp1, invalid_opp], g=2, port=srv.port,
            pool=pool, ev_presets=presets, cache=cache,
        ))
    assert result.invalid_self is False
    from pokeevo.genome import genome_hash
    h_opp1 = genome_hash(opp1)
    h_invalid = genome_hash(invalid_opp)
    assert result.per_opponent[h_opp1][1] == 2  # total
    assert result.per_opponent[h_invalid] == (0, 0)
    # fitness 只用 opp1 的胜率(opp2 total=0 不计入分母)
    expected = result.per_opponent[h_opp1][0] / 2
    assert result.fitness == pytest.approx(expected)
    cache.close()
