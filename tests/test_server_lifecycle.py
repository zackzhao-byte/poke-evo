"""模块 E 集成测试:Showdown 服务器生命周期 + 端到端单对战。

Task 5 阶段:仅启/停 + 端口状态。Task 6 阶段:加端到端 play_one_battle。
"""
import socket
from pathlib import Path

import numpy as np
import pytest

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.eval.battle import InvalidPackedTeamError, play_one_battle
from pokeevo.eval.result import BattleResult
from pokeevo.eval.server import ShowdownServer
from pokeevo.eval.team_validate import validate_packed_team_via_cli
from pokeevo.ga.random_init import random_genome
from pokeevo.team.builder import build_packed_team

SHOWDOWN_EXEC = Path("vendor/pokemon-showdown/pokemon-showdown")

pytestmark = pytest.mark.integration


def _tcp_listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except (ConnectionRefusedError, socket.timeout, OSError):
            return False


@pytest.fixture(scope="session")
def showdown_exec_path() -> Path:
    if not SHOWDOWN_EXEC.exists():
        pytest.skip(f"{SHOWDOWN_EXEC} not installed; run scripts/setup_showdown.sh")
    return SHOWDOWN_EXEC


def test_server_starts_and_listens(showdown_exec_path):
    srv = ShowdownServer(exec_path=showdown_exec_path)
    srv.start()
    try:
        assert _tcp_listening(srv.port), f"port {srv.port} should be listening after start()"
    finally:
        srv.stop()


def test_server_stops_releases_port(showdown_exec_path):
    srv = ShowdownServer(exec_path=showdown_exec_path)
    srv.start()
    port = srv.port
    srv.stop()
    # 服务器关停后,端口应不再监听(双重确认:进程退出 + 端口释放)
    assert not _tcp_listening(port), f"port {port} should be released after stop()"


def test_server_context_manager(showdown_exec_path):
    with ShowdownServer(exec_path=showdown_exec_path) as srv:
        assert _tcp_listening(srv.port)
    assert not _tcp_listening(srv.port)


def test_server_picks_free_port_by_default(showdown_exec_path):
    """port=None 时构造期自动挑空闲端口,与显式 8000 不冲突。"""
    s1 = ShowdownServer(exec_path=showdown_exec_path)
    s2 = ShowdownServer(exec_path=showdown_exec_path)
    assert s1.port != s2.port  # 两个独立实例端口不同
    assert 1024 <= s1.port <= 65535
    assert 1024 <= s2.port <= 65535


_POOL = load_pool()
_PRESETS = load_ev_presets()


def _pack(seed: int) -> str:
    return build_packed_team(
        random_genome(_POOL, _PRESETS, np.random.default_rng(seed)), _POOL, _PRESETS,
    )


def _find_two_accepted_seeds(start: int = 0, limit: int = 50) -> tuple[int, int]:
    """动态找两个 Showdown 接受的 seed,避免硬编码 seed 因数据层更新而失效。

    Step 3.5 实测 ~88% accept rate,limit=50 内找到两个的概率 > 99.9%。
    """
    accepted = []
    for seed in range(start, start + limit):
        team = _pack(seed)
        ok, _ = validate_packed_team_via_cli(team)
        if ok:
            accepted.append(seed)
            if len(accepted) == 2:
                return accepted[0], accepted[1]
    raise RuntimeError(
        f"未在 seed [{start},{start+limit}) 找到 2 个 Showdown 接受的随机基因组;"
        f"数据层可能严重退化"
    )


def test_play_one_battle_end_to_end(showdown_exec_path):
    """端到端里程碑:启服务器 → 两个 packed team → 单对战 → BattleResult 三不变量 → 关停。

    动态选 seed 避免硬编码失效;Step 3.5 后约 88% 的随机基因组被 Showdown 接受。
    """
    seed_a, seed_b = _find_two_accepted_seeds()
    team_a = _pack(seed_a)
    team_b = _pack(seed_b)
    with ShowdownServer(exec_path=showdown_exec_path) as srv:
        result = play_one_battle(
            team_a, team_b, port=srv.port, battle_format="gen3ou", seed=42,
        )
    assert isinstance(result, BattleResult)
    assert result.winner in ("a", "b", "tie")
    assert result.turns >= 1
    assert result.battle_tag


def test_play_one_battle_raises_on_invalid_team(showdown_exec_path):
    """invalid packed team 触发 InvalidPackedTeamError,而不是空跑一场或不可预测错误。

    把一个合法 team 的 first move 改成 swagger(Gen3 OU banlist) → reject。
    """
    seed_ok, _ = _find_two_accepted_seeds()
    valid_team = _pack(seed_ok)
    # swagger 在 Gen3 OU 是 banned move;把第一只的第一招直接替换为 swagger
    # packed-team 格式:nickname|species|item|ability|moves|nature|evs|...,]|...
    # 找第一段的 moves 位置(第 5 个 |),把第一个招式换成 swagger
    first_mon, rest = valid_team.split("]", 1)
    parts = first_mon.split("|")
    moves = parts[4].split(",")
    moves[0] = "swagger"
    parts[4] = ",".join(moves)
    invalid_first_mon = "|".join(parts)
    invalid_team_a = invalid_first_mon + "]" + rest

    # 不需要起服务器,因为 pre-validate 在 play_one_battle 入口就拒
    with pytest.raises(InvalidPackedTeamError) as exc_info:
        play_one_battle(
            invalid_team_a, valid_team, port=12345,  # port 不会用到
            battle_format="gen3ou", seed=42,
        )
    assert exc_info.value.invalid_a is True
    assert exc_info.value.invalid_b is False
    assert "swagger" in exc_info.value.message_a.lower() or \
           "banned" in exc_info.value.message_a.lower()
