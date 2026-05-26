"""模块 E —— play_n_battles_async 超时/重试/跳过 单元测试(不起 Showdown)。

根因(2026-05-21 调试):battle 链 `await player_a.battle_against(...)` 无超时。
登录失败/服务器卡死时该 await 永久挂起 → 外层 asyncio.gather 永不返回 →
某岛某代永不完成 → 迁移屏障死锁全局(锁屏 island1 死 + 两次 resume 卡死同源)。

修复:play_n_battles_async 给每局加 asyncio.wait_for 超时 + 有限重试,
彻底失败则跳过该局(不计入,沿用 InvalidPackedTeamError→(0,0) 的优雅降级范式),
保证每代必在有界时间完成。

测试用 monkeypatch 替换 _play_one_battle_async(模拟挂起/瞬时失败/成功)+
validate(直接放行),隔离超时编排逻辑,无需 Showdown。
"""
from __future__ import annotations

import asyncio

import pytest

import pokeevo.eval.battle as battle_mod
from pokeevo.eval.battle import play_n_battles_async
from pokeevo.eval.result import BattleResult


@pytest.fixture(autouse=True)
def _bypass_validate(monkeypatch):
    """跳过 Showdown CLI 校验,单元测试只测超时编排。"""
    monkeypatch.setattr(
        battle_mod, "validate_packed_team_via_cli",
        lambda team, format_id="gen3ou": (True, ""),
    )


def _ok_result() -> BattleResult:
    return BattleResult(winner="a", turns=1, battle_tag="t", replay_text="")


def test_skips_battle_that_hangs_forever(monkeypatch):
    """底层 battle 永久挂起 → play_n 在有界时间内返回(跳过该局),不死锁。"""
    async def _hang(*a, **k):
        await asyncio.Event().wait()  # 永不结束

    monkeypatch.setattr(battle_mod, "_play_one_battle_async", _hang)
    monkeypatch.setattr(battle_mod, "_BATTLE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(battle_mod, "_BATTLE_MAX_ATTEMPTS", 2)

    async def _run():
        # 外层 5s 兜底:修复前内层永久挂 → 这里 TimeoutError(red);修复后秒回(green)
        return await asyncio.wait_for(
            play_n_battles_async("ta", "tb", port=9999, n=1), timeout=5.0,
        )

    results = asyncio.run(_run())
    assert results == []  # 唯一一局重试耗尽 → 跳过


def test_retries_then_succeeds(monkeypatch):
    """前 N-1 次挂起,最后一次成功 → 拿到结果(瞬时故障靠重试恢复)。"""
    calls = {"n": 0}

    async def _flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] < 2:
            await asyncio.Event().wait()  # 第 1 次挂
        return _ok_result()

    monkeypatch.setattr(battle_mod, "_play_one_battle_async", _flaky)
    monkeypatch.setattr(battle_mod, "_BATTLE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(battle_mod, "_BATTLE_MAX_ATTEMPTS", 3)

    results = asyncio.run(play_n_battles_async("ta", "tb", port=9999, n=1))
    assert len(results) == 1
    assert results[0].winner == "a"
    assert calls["n"] == 2  # 第 1 次挂(超时), 第 2 次成功


def test_partial_success_across_n(monkeypatch):
    """n=2:第 1 局成功、第 2 局永久挂 → 返回 1 个结果(不阻塞另一局)。"""
    seen = {"seeds": []}

    async def _first_ok_then_hang(team_a, team_b, *, port, battle_format, seed):
        seen["seeds"].append(seed)
        if len(seen["seeds"]) == 1:
            return _ok_result()
        await asyncio.Event().wait()

    monkeypatch.setattr(battle_mod, "_play_one_battle_async", _first_ok_then_hang)
    monkeypatch.setattr(battle_mod, "_BATTLE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(battle_mod, "_BATTLE_MAX_ATTEMPTS", 1)

    results = asyncio.run(play_n_battles_async("ta", "tb", port=9999, n=2, seed=10))
    assert len(results) == 1


def test_safe_stop_listening_bounds_hung_close():
    """有界 cleanup:死连接上 _stop_listening 永久挂 → _safe_stop 仍在 timeout 内返回。

    这是 2026-05-21 级联崩溃的断链点:cleanup 不有界 → 连接泄漏 → 2326 僵尸连接
    活埋服务器。无界则下面外层 2s wait_for 触发(red);有界则秒回(green)。
    """
    class _HangClient:
        async def _stop_listening(self):
            await asyncio.Event().wait()

    async def _run():
        await asyncio.wait_for(
            battle_mod._safe_stop_listening(_HangClient(), timeout=0.05),
            timeout=2.0,
        )

    asyncio.run(_run())  # 不抛 = 有界成功


def test_concurrency_capped_by_semaphore(monkeypatch):
    """并发节流:同一进程内并发的 battle 数不超过 _BATTLE_CONCURRENCY(背压,防冷启动登录爆发)。"""
    monkeypatch.setattr(battle_mod, "_BATTLE_CONCURRENCY", 3)
    battle_mod._battle_semaphores.clear()  # 重置 per-loop 缓存,让新 cap 生效
    cur = {"n": 0, "max": 0}

    async def _track(*a, **k):
        cur["n"] += 1
        cur["max"] = max(cur["max"], cur["n"])
        await asyncio.sleep(0.02)
        cur["n"] -= 1
        return _ok_result()

    monkeypatch.setattr(battle_mod, "_play_one_battle_async", _track)

    async def _run():
        await asyncio.gather(*(
            play_n_battles_async("ta", "tb", port=1, n=1) for _ in range(12)
        ))

    asyncio.run(_run())
    assert cur["max"] <= 3, f"concurrency {cur['max']} exceeded cap 3"
