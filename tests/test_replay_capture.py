"""模块 E —— play_one_battle_async replay capture integration 测试(起 Showdown)。"""
from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.eval import (
    ShowdownServer,
    play_one_battle_async,
    validate_packed_team_via_cli,
)
from pokeevo.ga.random_init import random_genome
from pokeevo.team import build_packed_team


pytestmark = pytest.mark.integration


SHOWDOWN_EXEC = (
    Path(__file__).resolve().parents[1] / "vendor" / "pokemon-showdown"
    / "pokemon-showdown"
)


def _find_two_accepted_seeds(pool, presets, start: int = 0, limit: int = 50) -> tuple[str, str]:
    """与 tests/test_battle_async.py 同款 helper:生成 2 个 Showdown 接受的 packed team。"""
    found: list[str] = []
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


def test_play_one_battle_async_fills_replay_text():
    pool = load_pool()
    presets = load_ev_presets()
    team_a, team_b = _find_two_accepted_seeds(pool, presets)

    with ShowdownServer(SHOWDOWN_EXEC) as srv:
        result = asyncio.run(play_one_battle_async(
            team_a, team_b, port=srv.port, seed=42,
        ))

    assert result.replay_text is not None, "replay_text should not be None"
    assert isinstance(result.replay_text, str)
    lines = result.replay_text.split("\n")
    # protocol log 应当包含至少一条 |turn|、一条 |move|、一条 |win| 或 |tie|
    tags = [
        ln.split("|", 2)[1] if ln.startswith("|") and "|" in ln[1:] else ""
        for ln in lines
    ]
    assert any(t == "turn" for t in tags), f"no |turn| in replay: tags={set(tags)}"
    assert any(t == "move" for t in tags), f"no |move| in replay: tags={set(tags)}"
    assert any(t in ("win", "tie") for t in tags), "no |win|/|tie| in replay"
