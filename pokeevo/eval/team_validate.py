"""通过 vendored `pokemon-showdown validate-team` CLI 子进程校验 packed team。

CLI 协议:
  echo "<packed>" | vendor/pokemon-showdown/pokemon-showdown validate-team gen3ou
  exit 0 -> accept; exit 1 -> reject(stderr 含错误信息)。

不需要起服务器，无 websocket、无端口管理。每次调用约几十 ms。

⚠️ 超时必须整进程组 kill(2026-05-22 死锁根因之一):node validate-team 可能派生子进程,
仅 kill 直接子进程会留孤儿持 stdout pipe → communicate() 永久挂起 → 本函数永不返回。
本函数是同步阻塞调用,若在 async event loop 里被调用(见 play_n_battles_async),一次永挂
就冻结整个岛的事件循环 → wait_for 超时都不触发 → 全代死锁。故用 start_new_session 自成
进程组 + 超时时 killpg 整组,保证有界返回。调用方再用 asyncio.to_thread 包一层不阻塞 loop。
"""
from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SHOWDOWN_CLI = PROJECT_ROOT / "vendor" / "pokemon-showdown" / "pokemon-showdown"


def _kill_process_group(proc: subprocess.Popen) -> None:
    """SIGKILL 整个进程组(含 node 派生的孤儿子进程);失败回退 kill 直接子进程。"""
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


def validate_packed_team_via_cli(
    packed: str, format_id: str = "gen3ou", timeout: float = 10.0
) -> tuple[bool, str]:
    """返回 (accepted, message)。accepted 时 message 为空字符串。

    超时(含子进程派生孤儿导致的 pipe 挂起)→ 整进程组 kill,返回 (False, timeout 说明),
    保证在 ~timeout 秒内必返回,绝不无界挂起。
    """
    if not SHOWDOWN_CLI.exists():
        raise FileNotFoundError(
            f"找不到 Showdown CLI: {SHOWDOWN_CLI}。"
            f"请先 cd vendor/pokemon-showdown && npm install。"
        )
    # --skip-build 是这条路径的命门(2026-05-22 第三次 run 全 0 根因):
    # `pokemon-showdown validate-team` 的入口对非 server 命令会调 ensureBuilt(),而它判
    # `fs.existsSync('./dist')` 是相对【进程 CWD】的——本函数从项目根起子进程,'./dist'
    # 解析成 项目根/dist(不存在)→ 每次调用都触发 `node build`。dist 最新时是 ~0.3s no-op
    # (故偶发能过),但并发几十路 validate 各跑一个 `node build` 同时写 vendor/dist → 互相
    # 竞争污染 → 每个都退化成全量重建 >10s 超时 → 全 team 判非法 → 全 0 fitness、零对战。
    # 传 --skip-build 让入口的 build() 直接 return,把构建彻底移出热路径(dist 由
    # setup_showdown.sh / 起跑前 `node build` 预构建一次)。cwd 设到 showdown 目录,
    # 让任何相对路径判断都基于 vendor 而非调用方 CWD。
    # start_new_session=True:子进程自成新会话/进程组,超时可 killpg 整组,
    # 避免 node 派生子进程被遗漏成孤儿(持 stdout pipe → communicate 永挂)。
    proc = subprocess.Popen(
        [str(SHOWDOWN_CLI), "validate-team", format_id, "--skip-build"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        cwd=str(SHOWDOWN_CLI.parent),
    )
    try:
        out, err = proc.communicate(input=packed, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        # killpg 后 pipe 应即关闭,communicate 立即返回;再兜一个短 timeout 防极端。
        try:
            proc.communicate(timeout=2.0)
        except (subprocess.TimeoutExpired, ValueError, OSError):
            pass
        return False, f"validate-team timed out after {timeout}s (process group killed)"
    if proc.returncode == 0:
        return True, ""
    return False, (err or out).strip()
