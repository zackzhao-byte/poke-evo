"""模块 E —— 对战评估。

公共 API(Step 5 闭环):
  ShowdownServer                    —— Showdown 子进程生命周期 context manager
                                       (可接 log_dir 重定向日志,Step 5 Task 4)
  play_one_battle                   —— 同步单对战 wrapper(asyncio.run 单局)
  play_n_battles_async              —— 同对手 n 局串行(Task 5 修订:G 串行避 poke-env 死锁;并发杠杆在调用方 K 路 gather)
  BattleResult                      —— 单对战结果不可变值对象
  InvalidPackedTeamError            —— pre-validate reject 信号
  validate_packed_team_via_cli      —— Showdown validate-team CLI 离线契约校验
  BattleCache                       —— 对战缓存(SQLite + in-memory,Step 5 Task 1)
  IndividualEvalResult              —— 个体评估结果(Step 5 Task 6)
  evaluate_individual               —— K 对手 × G 局聚合(Step 5 Task 6)

Step 6 模块 G 待补:
  - worker.py 子进程入口(把 IslandRunner.run 包成 multiprocessing.Process 目标)
  - replay 归档到 runs/<id>/replays/(若 Step 6/7 决定需要)
"""
from pokeevo.eval.battle import (
    InvalidPackedTeamError,
    play_n_battles_async,
    play_one_battle,
    play_one_battle_async,
)
from pokeevo.eval.cache import BattleCache
from pokeevo.eval.individual import IndividualEvalResult, evaluate_individual
from pokeevo.eval.result import BattleResult
from pokeevo.eval.server import ShowdownServer
from pokeevo.eval.team_validate import validate_packed_team_via_cli

__all__ = [
    "BattleResult",
    "InvalidPackedTeamError",
    "ShowdownServer",
    "play_one_battle",
    "play_one_battle_async",
    "play_n_battles_async",
    "validate_packed_team_via_cli",
    "BattleCache",
    "IndividualEvalResult",
    "evaluate_individual",
]
