"""BattleResult 不可变 dataclass 单元测试。"""
import dataclasses

import pytest

from pokeevo.eval.result import BattleResult


def test_battle_result_construct_minimal():
    r = BattleResult(winner="a", turns=12, battle_tag="battle-gen3ou-1", replay_text=None)
    assert r.winner == "a"
    assert r.turns == 12
    assert r.battle_tag == "battle-gen3ou-1"
    assert r.replay_text is None


def test_battle_result_is_frozen():
    r = BattleResult(winner="a", turns=1, battle_tag="x", replay_text=None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.turns = 2


def test_battle_result_rejects_bad_winner():
    with pytest.raises(ValueError):
        BattleResult(winner="c", turns=1, battle_tag="x", replay_text=None)


def test_battle_result_rejects_zero_turns():
    with pytest.raises(ValueError):
        BattleResult(winner="a", turns=0, battle_tag="x", replay_text=None)


def test_battle_result_rejects_empty_battle_tag():
    with pytest.raises(ValueError):
        BattleResult(winner="a", turns=1, battle_tag="", replay_text=None)


def test_battle_result_accepts_replay_text():
    r = BattleResult(winner="b", turns=5, battle_tag="t", replay_text="|move|...")
    assert r.replay_text == "|move|..."


def test_battle_result_tie_is_legal():
    r = BattleResult(winner="tie", turns=2, battle_tag="t", replay_text=None)
    assert r.winner == "tie"


def test_battle_result_rejects_whitespace_battle_tag():
    with pytest.raises(ValueError):
        BattleResult(winner="a", turns=1, battle_tag="   ", replay_text=None)
