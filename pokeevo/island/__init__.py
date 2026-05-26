"""模块 F —— 单岛共演化循环 + 名人堂。

公共 API(Step 5):
  HallOfFame, HallOfFameEntry, species_jaccard_distance
  IslandConfig, IslandRunner

Step 6 模块 G 待补:
  - worker.py:multiprocessing 子进程入口,把 IslandRunner.run 包成子进程目标
  - migration 屏障逻辑由 Step 6 manager 持有,本模块不感知迁移
  - IslandRunner 回调(on_summary / on_global_hof)换成 multiprocessing.Queue.put
    以支持跨进程通信(当前单岛 demo 是同进程 callable)
"""
from pokeevo.island.halloffame import (
    HallOfFame, HallOfFameEntry, species_jaccard_distance,
)
from pokeevo.island.runner import IslandConfig, IslandRunner

__all__ = [
    "HallOfFame", "HallOfFameEntry", "species_jaccard_distance",
    "IslandConfig", "IslandRunner",
]
