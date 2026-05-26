"""模块 E —— play_n_battles_async integration 测试(起 Showdown)。"""
from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.eval import (
    InvalidPackedTeamError, ShowdownServer, validate_packed_team_via_cli,
)
from pokeevo.eval.battle import play_n_battles_async
from pokeevo.ga.random_init import random_genome
from pokeevo.team import build_packed_team

SHOWDOWN_EXEC = (
    Path(__file__).resolve().parents[1] / "vendor" / "pokemon-showdown"
    / "pokemon-showdown"
)


def _find_two_accepted_seeds(pool, presets, start: int = 0, limit: int = 50) -> tuple[str, str]:
    """生成 2 个 Showdown 接受的 packed team。沿用 Step 3 测试 helper 思路。"""
    found = []
    for seed in range(start, start + limit):
        rng = np.random.default_rng(seed)
        genome = random_genome(pool, presets, rng)
        packed = build_packed_team(genome, pool, presets)
        ok, _ = validate_packed_team_via_cli(packed, format_id="gen3ou")
        if ok:
            found.append(packed)
            if len(found) == 2:
                return found[0], found[1]
    raise RuntimeError(f"could not find 2 accepted seeds in [{start}, {start+limit})")


@pytest.mark.integration
def test_play_n_battles_returns_n_results():
    pool = load_pool()
    presets = load_ev_presets()
    team_a, team_b = _find_two_accepted_seeds(pool, presets)
    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        results = asyncio.run(play_n_battles_async(
            team_a, team_b, port=srv.port, n=3,
        ))
    assert len(results) == 3
    for r in results:
        assert r.winner in ("a", "b", "tie")
        assert r.turns >= 1


@pytest.mark.integration
def test_play_n_battles_pre_validate_rejects():
    """喂故意不合法的 team(空字符串)→ pre-validate 阶段就抛。"""
    pool = load_pool()
    presets = load_ev_presets()
    team_a, _ = _find_two_accepted_seeds(pool, presets)
    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        with pytest.raises(InvalidPackedTeamError) as exc_info:
            asyncio.run(play_n_battles_async(
                team_a, "definitely-not-a-packed-team", port=srv.port, n=2,
            ))
        assert exc_info.value.invalid_b is True
        assert exc_info.value.invalid_a is False
