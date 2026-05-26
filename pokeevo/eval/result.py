"""模块 E —— 单对战结果不可变值对象。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Winner = Literal["a", "b", "tie"]


@dataclass(frozen=True, slots=True)
class BattleResult:
    """单场对战的结果摘要。

    winner: 'a' / 'b' / 'tie';'a' / 'b' 对应 play_one_battle 的 team_a / team_b
    turns: 回合数,>= 1
    battle_tag: poke-env 给该场对战的唯一 tag(如 'battle-gen3ou-1234567')
    replay_text: Showdown protocol 日志全文。Step 3 暂置 None;Step 5 持久化层接入后填充
    """

    winner: Winner
    turns: int
    battle_tag: str
    replay_text: str | None

    def __post_init__(self) -> None:
        if self.winner not in ("a", "b", "tie"):
            raise ValueError(f"winner must be 'a' / 'b' / 'tie', got {self.winner!r}")
        if self.turns < 1:
            raise ValueError(f"turns must be >= 1, got {self.turns}")
        if not self.battle_tag.strip():
            raise ValueError("battle_tag must be non-empty")
