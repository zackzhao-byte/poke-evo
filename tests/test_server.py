"""模块 E —— ShowdownServer 构造期(不起子进程)单元测试。"""
from __future__ import annotations

import tempfile
from pathlib import Path

from pokeevo.eval.server import ShowdownServer


def test_log_dir_default_uses_tempfile(tmp_path: Path):
    """log_dir=None 时,log_dir 是临时目录(以 'showdown-' 开头)。"""
    fake_exec = tmp_path / "fake-showdown"  # 不存在也行,本测不调 start()
    srv = ShowdownServer(fake_exec)
    assert srv.log_dir.exists()
    assert srv.log_dir.name.startswith("showdown-")
    assert Path(tempfile.gettempdir()) in srv.log_dir.parents


def test_log_dir_explicit_path(tmp_path: Path):
    """传入 log_dir 时使用该路径,且会自动创建。"""
    fake_exec = tmp_path / "fake-showdown"
    target = tmp_path / "explicit_logs" / "island0"
    srv = ShowdownServer(fake_exec, log_dir=target)
    assert srv.log_dir == target
    assert target.exists()
    assert target.is_dir()


def test_log_dir_existing_path_reused(tmp_path: Path):
    """log_dir 已存在不报错(parents=True, exist_ok=True 语义)。"""
    fake_exec = tmp_path / "fake-showdown"
    target = tmp_path / "pre_existing"
    target.mkdir()
    srv = ShowdownServer(fake_exec, log_dir=target)
    assert srv.log_dir == target
