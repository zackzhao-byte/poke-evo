"""模块 C —— EvoTeambuilder。

poke-env Teambuilder 子类,持迭代器,每场对战开始前 yield_team 取下一队 packed
string。Step 5 立基础设施 + 单测;真用在 Step 6:一个 player 在一代内跨 K
对手 × G 局共 K×G 场对战,每场喂下一只 packed team。
"""
from __future__ import annotations

from typing import Iterable

from poke_env.teambuilder import Teambuilder


class EvoTeambuilder(Teambuilder):
    """每局 yield_team 从迭代器消费一个 packed team string。"""

    def __init__(self, packed_teams: Iterable[str]) -> None:
        super().__init__()
        self._iter = iter(packed_teams)

    def yield_team(self) -> str:
        try:
            return next(self._iter)
        except StopIteration:
            raise RuntimeError(
                "EvoTeambuilder exhausted: more battles requested than packed teams provided"
            )
