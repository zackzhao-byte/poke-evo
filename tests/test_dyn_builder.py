"""模块 C —— EvoTeambuilder 单元测试。"""
from __future__ import annotations

import pytest

from pokeevo.team.dyn_builder import EvoTeambuilder


def test_yield_team_consumes_iterator():
    builder = EvoTeambuilder(["packed_t1", "packed_t2"])
    assert builder.yield_team() == "packed_t1"
    assert builder.yield_team() == "packed_t2"


def test_yield_team_exhausted_raises():
    builder = EvoTeambuilder(["only_one"])
    builder.yield_team()
    with pytest.raises(RuntimeError, match="exhausted"):
        builder.yield_team()


def test_works_with_generator_expression():
    teams = (f"t{i}" for i in range(3))
    builder = EvoTeambuilder(teams)
    assert [builder.yield_team() for _ in range(3)] == ["t0", "t1", "t2"]
