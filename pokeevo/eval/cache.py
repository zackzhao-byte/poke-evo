"""模块 E —— 对战缓存。

无序基因组对键(内部 normalize 成 (low, high)),SQLite 落盘 + in-memory 后备。
线程模型:Step 5 单进程单 event loop,无并发写;Step 6 多岛各持自己的 DB 文件
(runs/<id>/cache/island_<i>.db),进程隔离。本类内部不加锁。

数据流约定:
  - record(hash_a, hash_b, winner="a"|"b"|"tie")  累加一局
  - get(hash_a, hash_b) -> (wins_for_a, total_played) | None
    内部把 (a, b) normalize 成 (low, high),存 wins_low;查询时按 a/b 与 low/high
    关系翻转返回的 wins。tie 进 total 不进任一 wins。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS battle_pairs (
    hash_low TEXT NOT NULL,
    hash_high TEXT NOT NULL,
    wins_low INTEGER NOT NULL DEFAULT 0,
    wins_high INTEGER NOT NULL DEFAULT 0,
    total_played INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (hash_low, hash_high)
);
"""

_UPSERT_SQL = """
INSERT INTO battle_pairs (hash_low, hash_high, wins_low, wins_high, total_played)
VALUES (?, ?, ?, ?, 1)
ON CONFLICT(hash_low, hash_high) DO UPDATE SET
    wins_low = wins_low + excluded.wins_low,
    wins_high = wins_high + excluded.wins_high,
    total_played = total_played + 1
"""

_SELECT_SQL = (
    "SELECT wins_low, wins_high, total_played FROM battle_pairs "
    "WHERE hash_low = ? AND hash_high = ?"
)


class BattleCache:
    """SQLite 落盘 + in-memory 后备的对战缓存。"""

    def __init__(self, db_path: Path | None) -> None:
        """db_path=None 表示纯内存(测试用);否则连接 SQLite,首次建表。
        Path 类型为契约,实现接受任何 str-able 路径。
        """
        target = ":memory:" if db_path is None else str(db_path)
        self._conn = sqlite3.connect(target)
        self._conn.execute(_SCHEMA_SQL)
        self._conn.commit()

    def get(self, hash_a: str, hash_b: str) -> tuple[int, int] | None:
        low, high, a_is_low = self._normalize(hash_a, hash_b)
        row = self._conn.execute(_SELECT_SQL, (low, high)).fetchone()
        if row is None:
            return None
        wins_low, wins_high, total = row
        wins_a = wins_low if a_is_low else wins_high
        return (wins_a, total)

    def record(
        self, hash_a: str, hash_b: str, *, winner: Literal["a", "b", "tie"]
    ) -> None:
        if winner not in ("a", "b", "tie"):
            raise ValueError(f"winner must be 'a'|'b'|'tie', got {winner!r}")
        low, high, a_is_low = self._normalize(hash_a, hash_b)
        wins_low_delta = 0
        wins_high_delta = 0
        if winner == "a":
            if a_is_low:
                wins_low_delta = 1
            else:
                wins_high_delta = 1
        elif winner == "b":
            if a_is_low:
                wins_high_delta = 1
            else:
                wins_low_delta = 1
        # tie: 两个 delta 都是 0
        self._conn.execute(_UPSERT_SQL, (low, high, wins_low_delta, wins_high_delta))
        self._conn.commit()

    @staticmethod
    def _normalize(hash_a: str, hash_b: str) -> tuple[str, str, bool]:
        """返回 (low, high, a_is_low)。a_is_low=True 表示 hash_a 即 low 侧。"""
        if hash_a <= hash_b:
            return hash_a, hash_b, True
        return hash_b, hash_a, False

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "BattleCache":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
