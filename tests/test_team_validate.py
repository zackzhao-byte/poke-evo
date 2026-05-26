"""单测 validate_packed_team_via_cli 的契约 —— 不联网、纯子进程。

packed 格式字段顺序（12 段）:
  nickname|species|item|ability|moves|nature|evs|gender|ivs|shiny|level|endstring
"""
import os
import time

import pytest

import pokeevo.eval.team_validate as tv_mod
from pokeevo.eval.team_validate import validate_packed_team_via_cli

# 基准有效队（seed=3 随机基因组，已知 gen3ou accept）
_VALID_PACKED = (
    "|breloom|blackglasses|Effect Spore|flash,poisonpowder,machpunch,hiddenpower"
    "|Adamant|252,0,0,216,0,40||||100|"
    "]|weezing|petayaberry|Levitate|psywave,thief,return,poisongas"
    "|Bold|252,0,0,216,0,40||||100|"
    "]|flygon|quickclaw|Levitate|substitute,screech,rocktomb,sandstorm"
    "|Adamant|4,0,0,252,0,252||||100|"
    "]|salamence|kingsrock|Intimidate|aerialace,endure,swift,snore"
    "|Adamant|252,0,0,216,0,40||||100|"
    "]|cloyster|deepseatooth|Shell Armor|barrier,sleeptalk,hiddenpower,torment"
    "|Relaxed|4,0,0,252,0,252||||100|"
    "]|suicune|chestoberry|Pressure|roar,icywind,bite,endure"
    "|Bold|252,0,252,0,4,0||||100|"
)


def test_known_valid_team_accepted():
    """基准有效队应被 Showdown gen3ou 接受。"""
    accepted, msg = validate_packed_team_via_cli(_VALID_PACKED, "gen3ou")
    assert accepted, f"expected accept, got reject: {msg}"


def test_invalid_team_rejected():
    """EV 超限（256 HP EV > 255 上限）应被 gen3ou 拒绝，且附带错误说明。"""
    # 将第一只宝可梦的 HP EV 改为 256（超出 gen3 255 上限）
    packed = _VALID_PACKED.replace(
        "|252,0,0,216,0,40||||100|",
        "|256,0,0,216,0,40||||100|",
        1,  # 只替换第一次出现
    )
    accepted, msg = validate_packed_team_via_cli(packed, "gen3ou")
    assert not accepted
    assert msg, "reject 应有 stderr 信息"


def test_timeout_with_orphan_child_returns_bounded(tmp_path, monkeypatch):
    """根因回归(2026-05-22):validate-team 派生孤儿子进程持 stdout pipe 时,
    超时必须 killpg 整组才能让 communicate 返回,否则永挂冻结调用方 event loop。

    假 CLI:派生一个后台子进程(继承 stdout)睡很久,父进程也睡很久。旧实现
    (subprocess.run + 仅杀直接子进程)会被孤儿持 pipe 拖到 ~30s;新实现 killpg
    整组 → 应在 ~timeout 秒内返回 (False, timeout 说明)。
    """
    fake = tmp_path / "fake-validate"
    fake.write_text(
        "#!/bin/sh\n"
        "sleep 30 &\n"   # 后台孤儿子进程,继承 stdout pipe
        "sleep 30\n"      # 父进程也挂住
    )
    fake.chmod(0o755)
    monkeypatch.setattr(tv_mod, "SHOWDOWN_CLI", fake)

    t0 = time.monotonic()
    accepted, msg = validate_packed_team_via_cli("anything", "gen3ou", timeout=1.0)
    elapsed = time.monotonic() - t0

    assert accepted is False
    assert "tim" in msg.lower()  # "timed out"
    # 关键:必须远小于脚本的 30s sleep(证明没被孤儿持 pipe 拖住)
    assert elapsed < 10.0, f"validate 超时未有界返回(被孤儿拖住?),耗时 {elapsed:.1f}s"


def test_timeout_kills_orphan_process_group(tmp_path, monkeypatch):
    """超时后整进程组被杀:脚本写一个 marker 文件的后台子进程若存活会在 2s 后写入;
    killpg 生效则 marker 永不出现。"""
    marker = tmp_path / "orphan_alive.marker"
    fake = tmp_path / "fake-validate"
    fake.write_text(
        "#!/bin/sh\n"
        f"( sleep 2; echo alive > '{marker}' ) &\n"  # 孤儿:2s 后写 marker
        "sleep 30\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr(tv_mod, "SHOWDOWN_CLI", fake)

    validate_packed_team_via_cli("anything", "gen3ou", timeout=0.5)
    time.sleep(3.0)  # 等过孤儿本应写 marker 的时刻
    assert not marker.exists(), "孤儿子进程未被 killpg 杀掉(marker 出现了)"
