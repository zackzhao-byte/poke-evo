"""模块 E —— 单对战同步 wrapper(内部 asyncio.run 单局)。

Step 3 范围:同步 API,内部新建 event loop 跑一局。
Step 5 模块 F 将追加 async play_battle 兄弟函数(并发 K×G 用);本同步版保留作
集成测试入口、调试入口。两者共用 _play_one_battle_async 实现。

两边均用 poke-env 的 SimpleHeuristicsPlayer,固定不变,与 design.md §2 一致。
team 注入用 poke-env ConstantTeambuilder(吃 packed-team 字符串)。
"""
from __future__ import annotations

import asyncio
import os
import secrets

from poke_env import AccountConfiguration, ServerConfiguration
from poke_env.player import SimpleHeuristicsPlayer
from poke_env.teambuilder import ConstantTeambuilder

from pokeevo.eval.result import BattleResult
from pokeevo.eval.team_validate import validate_packed_team_via_cli
from pokeevo.logging_setup import get_logger

_logger = get_logger("eval.battle")

# 单局对战墙钟上限。SimpleHeuristics gen3ou 对战正常几秒内结束(极端长局 <60s),
# 超时只用于兜住"永不完成"的局(登录失败/服务器卡死)。见 _BATTLE_MAX_ATTEMPTS。
# 默认 90;可用环境变量 POKEEVO_BATTLE_TIMEOUT_S 覆盖。实测(2026-05-21,10 核机)每代开局
# poke-env 同时登录打爆 showdown 登录器 → 一批首次登录挂死,占满整个超时窗口才重试(必成功)。
# 90s → 每代白烧 ~30-40% 时间;调到 45s(仍 >正常对战)可砍掉约一半浪费且不丢数据。
_BATTLE_TIMEOUT_S = float(os.environ.get("POKEEVO_BATTLE_TIMEOUT_S", "90"))
# 单局总尝试次数(含首次)。瞬时故障(冷启动登录爆发)靠重试恢复;耗尽则跳过该局。
_BATTLE_MAX_ATTEMPTS = 3
# cleanup(websocket close)墙钟上限。死连接上的 close 会永久挂 → 连接泄漏 → 服务器被
# 僵尸连接活埋(2026-05-21 级联崩溃根因:2326 个 ESTABLISHED 泄漏)。有界后死连接也放弃。
_CLEANUP_TIMEOUT_S = 10.0
# 单进程(=单岛)内并发对战上限。背压:resume 从 gen4+ 满 HoF+面板会瞬时发起数百并发
# 登录,打爆刚冷启动的 Showdown 登录处理器 → 雪崩。节流到此值让服务器先热起来再上量。
# ⚠️ 这是 PER-ISLAND(每进程)上限:N → 4 岛共 4N 并发对战。必须匹配硬件核数!
# 本机 10 核:findings 实测 3 岛×~9 worker=27 进程"thrash 可控";4 岛保持总并发 ~32 → 每岛 8。
# 教训:设 96 → 4×96=384 并发挤 10 核 → 每局被 CPU 饿死 >90s 超时 → 重试死亡螺旋、零完成。
# 真正的健壮性来自有界 cleanup(不泄漏)+超时(不挂死);本节流既防泄漏又匹配 CPU 容量。
# 默认 8;可用环境变量 POKEEVO_BATTLE_CONCURRENCY 按硬件/阶段覆盖(不改代码即调)。
# 实测(2026-05-21,10 核机)gen0 冷启动 4 岛×8=32 并发叠加全员 validate-team node 突发 →
# 全槽超时、零完成;降到每岛 4(总 16)方能让 gen0 干净完成。
_BATTLE_CONCURRENCY = int(os.environ.get("POKEEVO_BATTLE_CONCURRENCY", "8"))
# 单进程(=单岛)内并发 validate-team 上限。每次 validate fork 一个 `pokemon-showdown
# validate-team` node 子进程,加载整个 Showdown dex 后退出(单独 ~0.75s CPU)。
# ㉓(2026-05-22)把 validate 从同步阻塞改成 asyncio.to_thread 解了"validate 冻结 loop"
# 死锁,却放开了无界并发:evaluate_individual 对 K 个对手 gather 并发,每路各 fork 一个
# node → 单岛一代瞬时数十、4 岛数百个 node 同时启动 → 10 核被抢爆 → 每个 validate
# wall-time 远超 10s 超时 → 全 invalid_a → invalid_self 短路 → 全 0 fitness、零对战。
# (_battle_semaphore 只包真正的对战,管不到 validate;旧 run gen0-24 能跑是因当时
# validate 是同步阻塞、被每岛 loop 天然串行化=有界。)故 validate 也需独立节流。
# ⚠️ PER-ISLAND:N → 4 岛共 4N 个 node 并发。本机 10 核默认 4(总 16,各 ~1.2s 远在
# 超时窗内);可用 POKEEVO_VALIDATE_CONCURRENCY 覆盖。
_VALIDATE_CONCURRENCY = int(os.environ.get("POKEEVO_VALIDATE_CONCURRENCY", "4"))

# per-event-loop 信号量:每个岛 worker 是独立进程独立 loop;按 loop 缓存,避免跨 loop 复用
# (测试用 asyncio.run 每次新 loop)。
_battle_semaphores: dict = {}
_validate_semaphores: dict = {}


def _battle_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _battle_semaphores.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(_BATTLE_CONCURRENCY)
        _battle_semaphores[loop] = sem
    return sem


def _validate_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _validate_semaphores.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(_VALIDATE_CONCURRENCY)
        _validate_semaphores[loop] = sem
    return sem


async def _safe_stop_listening(client, timeout: float = _CLEANUP_TIMEOUT_S) -> None:
    """Best-effort 有界关闭 client websocket。死连接上的 close 也最多等 timeout 秒就放弃,
    避免 cleanup 永久挂 → 连接泄漏。吞掉一切异常(含超时/取消),cleanup 不应再抛。"""
    try:
        await asyncio.wait_for(client._stop_listening(), timeout=timeout)
    except BaseException:
        pass


class InvalidPackedTeamError(RuntimeError):
    """Raised by play_one_battle when Showdown's validate-team rejects one or both teams.

    Step 5 模块 F 的 evaluate_individual 应 catch 此异常并按 0-fitness 处理
    (自然淘汰策略);Step 3 本层只产出 reject 信号,不决定 GA 政策。
    """

    def __init__(
        self,
        *,
        invalid_a: bool,
        invalid_b: bool,
        message_a: str = "",
        message_b: str = "",
    ) -> None:
        self.invalid_a = invalid_a
        self.invalid_b = invalid_b
        self.message_a = message_a
        self.message_b = message_b
        sides = []
        if invalid_a:
            sides.append("a")
        if invalid_b:
            sides.append("b")
        super().__init__(f"team(s) rejected by Showdown: {', '.join(sides)}")


def play_one_battle(
    team_a: str,
    team_b: str,
    *,
    port: int,
    battle_format: str = "gen3ou",
    seed: int | None = None,
) -> BattleResult:
    """跑一场 SimpleHeuristics vs SimpleHeuristics,返回结果。

    raises InvalidPackedTeamError: 任一 team 被 Showdown validate-team 拒接(~12%
        概率,见 Step 3.5 契约数据)。caller(典型场景:Step 5 evaluate_individual)
        负责 catch + 按 0-fitness 自然淘汰策略处理。
    """
    ok_a, err_a = validate_packed_team_via_cli(team_a, format_id=battle_format)
    ok_b, err_b = validate_packed_team_via_cli(team_b, format_id=battle_format)
    if not ok_a or not ok_b:
        raise InvalidPackedTeamError(
            invalid_a=not ok_a, invalid_b=not ok_b,
            message_a=err_a, message_b=err_b,
        )
    return asyncio.run(_play_one_battle_async(
        team_a, team_b, port=port, battle_format=battle_format, seed=seed,
    ))


async def _play_one_battle_async(
    team_a: str, team_b: str, *, port: int, battle_format: str, seed: int | None,
) -> BattleResult:
    loop = asyncio.get_running_loop()
    suffix = f"{seed:x}" if seed is not None else secrets.token_hex(4)
    server_config = ServerConfiguration(
        f"ws://127.0.0.1:{port}/showdown/websocket",
        "https://play.pokemonshowdown.com/action.php?",
    )
    account_a = AccountConfiguration(f"pokeevo-a-{suffix}", None)
    account_b = AccountConfiguration(f"pokeevo-b-{suffix}", None)

    player_a = SimpleHeuristicsPlayer(
        account_configuration=account_a, server_configuration=server_config,
        battle_format=battle_format, team=ConstantTeambuilder(team_a),
        max_concurrent_battles=1, loop=loop,
    )
    player_b = SimpleHeuristicsPlayer(
        account_configuration=account_b, server_configuration=server_config,
        battle_format=battle_format, team=ConstantTeambuilder(team_b),
        max_concurrent_battles=1, loop=loop,
    )

    try:
        await player_a.battle_against(player_b, n_battles=1)
        if not player_a.battles:
            raise RuntimeError("battle_against returned but player_a has no battles")
        battle = next(iter(player_a.battles.values()))
        if battle.won is True:
            winner = "a"
        elif battle.won is False:
            winner = "b"
        else:
            winner = "tie"
        # 用 poke-env 0.15.0 的 _build_replay_log() 渲染标准 Showdown replay log:
        # 含 >battle-tag 头 + |win|/|tie| 终态 fallback(边界情况下 _replay_data
        # 可能缺终态事件)。私有 API 风险:poke-env 锁 0.15.0,save_replay() 也
        # 调它,等同公有接口。
        replay_text = battle._build_replay_log()
        return BattleResult(
            winner=winner,
            turns=battle.turn,
            battle_tag=battle.battle_tag,
            replay_text=replay_text,
        )
    finally:
        # 用 _stop_listening 直调而非 stop_listening:后者走
        # handle_threaded_coroutines → run_coroutine_threadsafe,是给跨线程
        # 提交协程用的 API;我们已经在目标 loop 内,直接 await 底层 close 更
        # 可靠,exception path 下不会出现 wrap_future 取消问题。
        # 私有 API 风险:poke-env 锁定 0.15.0,_stop_listening 实现极简
        # (await self.websocket.close()),向前兼容性可接受。
        # 有界关闭:死连接上的 close 不能再无界挂(否则取消时 cleanup 卡死 → 连接泄漏 →
        # 服务器被僵尸连接活埋,见 _safe_stop_listening / _CLEANUP_TIMEOUT_S)。
        for p in (player_a, player_b):
            await _safe_stop_listening(p.ps_client)


async def play_n_battles_async(
    team_a: str,
    team_b: str,
    *,
    port: int,
    n: int,
    battle_format: str = "gen3ou",
    seed: int | None = None,
) -> list[BattleResult]:
    """同一对 (team_a, team_b) 跑 n 局,串行循环 n 次 _play_one_battle_async。

    pre-validate 只一次(同 packed team 跑 n 局,无需重复校验)。每局新建 player
    pair 并自洽 cleanup,避免 poke-env 0.15.0 在 n_battles>1 + ConstantTeambuilder
    场景下的 _battle_semaphore 死锁。

    并发杠杆在调用方:Step 5 evaluate_individual 对 K 个对手用 asyncio.gather
    并发 K 路 play_n_battles_async,让本岛 Showdown 跑满 CPU;单对内的 G 局
    串行(G 通常 1-3,串行成本可接受 vs 死锁风险)。

    raises InvalidPackedTeamError: pre-validate 阶段失败。
    """
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    # validate 是同步阻塞子进程调用;直接 await 前在 async loop 里 call 会冻结整个
    # event loop(2026-05-22 死锁根因:validate-team 卡住时 wait_for 超时都不触发、
    # 全代 0% CPU 死锁)。用 to_thread 移到线程池,loop 保持响应、其他 battle 的超时
    # 照常触发。配合 team_validate 内的 killpg 有界返回,彻底消除「validate 冻结 loop」。
    # ⚠️ 但 to_thread 会放开无界并发:K 路对手 gather 各 fork 一个 node validate-team
    # → 数十~数百 node 同时启动饿死 CPU → 全超时 → invalid_self 全 0(2026-05-22 第三次
    # run 全 0 根因)。故用 _validate_semaphore 限并发,各 node 远在超时窗内完成。
    async def _validate(team: str) -> tuple[bool, str]:
        async with _validate_semaphore():
            return await asyncio.to_thread(
                validate_packed_team_via_cli, team, format_id=battle_format
            )

    ok_a, err_a = await _validate(team_a)
    ok_b, err_b = await _validate(team_b)
    if not ok_a or not ok_b:
        raise InvalidPackedTeamError(
            invalid_a=not ok_a, invalid_b=not ok_b,
            message_a=err_a, message_b=err_b,
        )

    results: list[BattleResult] = []
    for i in range(n):
        # 每局派生独立 seed,保证账号 suffix 唯一(避免同 server 多局账号冲突)
        per_battle_seed = (seed + i) if seed is not None else None
        # 超时 + 有限重试 + 跳过:底层 battle_against 无超时,登录失败/服务器卡死
        # 会令其永久挂起 → 不加界则整代死锁(见 test_battle_timeout 头部根因记录)。
        # 每次重试都新建 player pair(_play_one_battle_async 内部),用新 seed 派生
        # 新账号,规避卡死连接。耗尽 _BATTLE_MAX_ATTEMPTS 仍失败 → 跳过该局,
        # 沿用 InvalidPackedTeamError→(0,0) 的优雅降级:evaluate_individual 容忍
        # total<g(不计入分母),保证每代有界完成。
        for attempt in range(1, _BATTLE_MAX_ATTEMPTS + 1):
            attempt_seed = (
                per_battle_seed + 100_000 * attempt
                if per_battle_seed is not None else None
            )
            try:
                # 信号量背压:限制本进程(本岛)同时在跑的对战数,避免瞬时数百并发登录
                # 打爆冷启动 Showdown。持有期含 battle + 有界 cleanup,故必须配合有界
                # cleanup 否则 permit 不释放 → 节流自身死锁。
                async with _battle_semaphore():
                    result = await asyncio.wait_for(
                        _play_one_battle_async(
                            team_a, team_b, port=port,
                            battle_format=battle_format, seed=attempt_seed,
                        ),
                        timeout=_BATTLE_TIMEOUT_S,
                    )
                results.append(result)
                break
            except asyncio.CancelledError:
                raise  # 优雅中断/取消必须透传,不当作 battle 故障
            except Exception as exc:  # noqa: BLE001 - 任何 battle 级故障都重试→跳过
                _logger.warning(
                    "battle attempt %d/%d failed on port %d (%s: %s); "
                    "%s",
                    attempt, _BATTLE_MAX_ATTEMPTS, port,
                    type(exc).__name__, exc,
                    "retrying" if attempt < _BATTLE_MAX_ATTEMPTS else "skipping battle",
                )
    return results


async def play_one_battle_async(
    team_a: str,
    team_b: str,
    *,
    port: int,
    battle_format: str = "gen3ou",
    seed: int | None = None,
) -> BattleResult:
    """play_one_battle 的 async 兄弟,不走 validate-team CLI 网关。

    调用者必须保证 team_a/team_b 已经过 validate-team(典型场景:Step 5/6
    IslandRunner 跑完一代后已 evaluate_individual 一遍,所有出现在
    fitness 计算里的 team 都已是合法的)。本函数为 Step 8 replay capture 服务,
    跳过 ~100ms × 2 的 CLI 验证;同步入口 play_one_battle 不变。
    """
    return await _play_one_battle_async(
        team_a, team_b, port=port, battle_format=battle_format, seed=seed,
    )
