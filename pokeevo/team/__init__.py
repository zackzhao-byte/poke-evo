"""模块 C —— 阵容构建(genome → Showdown packed-team 字符串 + 动态 Teambuilder)。

公共 API:
  build_packed_team(genome, pool, ev_presets) -> str
  EvoTeambuilder  —— poke-env Teambuilder 子类,持迭代器,每局 yield_team 取下一队
                     (Step 5 立基础设施,Step 6 跨对手共享 player 时用)
"""
from pokeevo.team.builder import build_packed_team
from pokeevo.team.dyn_builder import EvoTeambuilder

__all__ = ["build_packed_team", "EvoTeambuilder"]
