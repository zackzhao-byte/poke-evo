"""模块 E —— 对战缓存单元测试。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from pokeevo.eval.cache import BattleCache


def test_in_memory_get_returns_none_for_missing():
    cache = BattleCache(db_path=None)
    assert cache.get("aaa", "bbb") is None
    cache.close()


def test_record_then_get_a_won():
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="a")
    assert cache.get("aaa", "bbb") == (1, 1)
    cache.close()


def test_record_then_get_b_won():
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="b")
    assert cache.get("aaa", "bbb") == (0, 1)
    cache.close()


def test_record_then_get_tie():
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="tie")
    assert cache.get("aaa", "bbb") == (0, 1)
    cache.close()


def test_unordered_pair_symmetry():
    """get(a,b) wins_for_a 与 get(b,a) wins_for_b 之和 = total。"""
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="a")
    cache.record("aaa", "bbb", winner="a")
    cache.record("aaa", "bbb", winner="b")
    wa, ta = cache.get("aaa", "bbb")
    wb, tb = cache.get("bbb", "aaa")
    assert ta == tb == 3
    assert wa + wb == 3
    assert wa == 2 and wb == 1
    cache.close()


def test_accumulate_multiple_records():
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="a")
    cache.record("aaa", "bbb", winner="a")
    cache.record("aaa", "bbb", winner="b")
    assert cache.get("aaa", "bbb") == (2, 3)
    cache.close()


def test_sqlite_roundtrip(tmp_path: Path):
    """落盘 SQLite 后,新开 connection 能读到一致数据。"""
    db_path = tmp_path / "cache.db"
    with BattleCache(db_path=db_path) as cache:
        cache.record("aaa", "bbb", winner="a")
        cache.record("aaa", "bbb", winner="b")
        cache.record("ccc", "ddd", winner="tie")
    # 重开
    with BattleCache(db_path=db_path) as cache2:
        assert cache2.get("aaa", "bbb") == (1, 2)
        assert cache2.get("ccc", "ddd") == (0, 1)
        assert cache2.get("xxx", "yyy") is None


def test_self_battle_edge_case():
    """hash_a == hash_b 不抛异常(边界保险,正常路径不安排自我对战)。"""
    cache = BattleCache(db_path=None)
    cache.record("aaa", "aaa", winner="a")
    assert cache.get("aaa", "aaa") == (1, 1)
    cache.close()


def test_record_invalid_winner_raises_value_error():
    cache = BattleCache(db_path=None)
    with pytest.raises(ValueError, match="winner must be"):
        cache.record("aaa", "bbb", winner="x")  # type: ignore[arg-type]
    cache.close()


def test_tie_symmetry():
    """tie 局:get(a,b) 与 get(b,a) wins 均为 0,total 一致。"""
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="tie")
    assert cache.get("aaa", "bbb") == (0, 1)
    assert cache.get("bbb", "aaa") == (0, 1)
    cache.close()


def test_mixed_winners_symmetry():
    """混合 a/b/tie 局:wins_a + wins_b + ties == total,wins_a/wins_b 双向对称正确。"""
    cache = BattleCache(db_path=None)
    cache.record("aaa", "bbb", winner="a")  # a wins
    cache.record("aaa", "bbb", winner="a")  # a wins
    cache.record("aaa", "bbb", winner="b")  # b wins
    cache.record("aaa", "bbb", winner="tie")  # tie
    wa, ta = cache.get("aaa", "bbb")
    wb, tb = cache.get("bbb", "aaa")
    assert ta == tb == 4
    assert wa == 2  # 不含 tie
    assert wb == 1  # 不含 tie
