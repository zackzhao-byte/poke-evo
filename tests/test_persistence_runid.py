"""run_id 生成单元测试。"""
from __future__ import annotations

import re
import subprocess
from unittest.mock import patch

from pokeevo.persistence.runid import generate_run_id


def test_runid_format_with_git():
    rid = generate_run_id()
    # 形如 20260518T1430Z-7a7e7553 或 20260518T1430Z-runlocal
    m = re.fullmatch(r"\d{8}T\d{4}Z-(?:[0-9a-f]{8}|runlocal)", rid)
    assert m, f"run_id {rid!r} 不符合格式"


def test_runid_fallback_no_git():
    def fake_run(*args, **kwargs):
        raise FileNotFoundError("git not installed")

    with patch.object(subprocess, "run", side_effect=fake_run):
        rid = generate_run_id()
    assert rid.endswith("-runlocal"), f"fallback 应以 -runlocal 结尾,实际 {rid!r}"
    assert re.fullmatch(r"\d{8}T\d{4}Z-runlocal", rid)


def test_runid_fallback_on_git_error():
    def fake_run(*args, **kwargs):
        # 模拟 git 进程返回非 0
        return subprocess.CompletedProcess(args=args[0] if args else [], returncode=128, stdout="", stderr="fatal")

    with patch.object(subprocess, "run", side_effect=fake_run):
        rid = generate_run_id()
    assert rid.endswith("-runlocal")


def test_runid_successive_calls_do_not_raise(monkeypatch):
    # 同一分钟内连续调用可能撞 timestamp + 同 git head(时间戳精度=分钟),
    # 故不断言不等,只验证函数本身可重入调用不抛异常
    rid1 = generate_run_id()
    rid2 = generate_run_id()
    assert isinstance(rid1, str) and isinstance(rid2, str)
