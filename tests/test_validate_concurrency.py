"""模块 E —— validate-team 并发上限 单元测试(不起 Showdown)。

根因(2026-05-22 调试,见 fullscale-run 记忆):㉓ 把 validate 从同步阻塞改成
asyncio.to_thread 解决"validate 冻结 loop"死锁,却放开了无界并发——一代里
evaluate_individual 对 K 个对手 gather 并发,每路 play_n_battles_async 各 fork 一个
`pokemon-showdown validate-team` node 子进程(单独 ~0.75s CPU)。单岛一代瞬时数十、
4 岛数百个 node 同时启动 → 10 核被抢爆 → 每个 validate wall-time 远超 10s 超时 →
全部 invalid_a → evaluate_individual 的 invalid_self 短路 → 全 0 fitness、零对战。

_battle_semaphore 只包真正的对战(_play_one_battle_async),管不到 validate。
修复:给 validate 也加 per-loop 信号量(POKEEVO_VALIDATE_CONCURRENCY),
让同时在跑的 validate-team node 子进程数有界、各自远在超时窗内完成。

本测试 monkeypatch validate 成"记录并发峰值"的假实现(经 to_thread 在线程池跑,
故用 threading.Lock 计数),驱动多路并发 play_n_battles_async,断言峰值 <= 上限。
"""
from __future__ import annotations

import asyncio
import threading
import time

import pokeevo.eval.battle as battle_mod
from pokeevo.eval.battle import play_n_battles_async
from pokeevo.eval.result import BattleResult


def test_validate_concurrency_is_bounded(monkeypatch):
    """多路并发 play_n_battles_async → 同时在跑的 validate 数不超过 VALIDATE_CONCURRENCY。

    修复前:validate 无界 → 峰值 = 并发路数(red);修复后:<= 上限(green)。
    """
    limit = 3
    n_calls = 20

    state = {"cur": 0, "max": 0}
    lock = threading.Lock()

    def fake_validate(team, format_id="gen3ou"):
        # 经 asyncio.to_thread 在 worker 线程里跑;真 sleep 制造重叠以测峰值。
        with lock:
            state["cur"] += 1
            state["max"] = max(state["max"], state["cur"])
        time.sleep(0.05)
        with lock:
            state["cur"] -= 1
        return (True, "")

    async def _instant_battle(*a, **k):
        return BattleResult(winner="a", turns=1, battle_tag="t", replay_text="")

    monkeypatch.setattr(battle_mod, "validate_packed_team_via_cli", fake_validate)
    monkeypatch.setattr(battle_mod, "_play_one_battle_async", _instant_battle)
    monkeypatch.setattr(battle_mod, "_VALIDATE_CONCURRENCY", limit)
    battle_mod._validate_semaphores.clear()

    async def _run():
        await asyncio.gather(
            *(play_n_battles_async("ta", "tb", port=9999, n=1) for _ in range(n_calls))
        )

    asyncio.run(_run())
    assert state["max"] <= limit, (
        f"validate 并发峰值 {state['max']} 超过上限 {limit}（无界 validate 会饿死 CPU → 全超时）"
    )
    # sanity:确实并发跑了(不是被串行成 1)
    assert state["max"] >= 2, f"信号量过紧,峰值仅 {state['max']}，未发挥并发"
