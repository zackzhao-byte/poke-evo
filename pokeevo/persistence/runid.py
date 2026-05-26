"""run_id 生成 —— UTC 时间戳 + git head(或 runlocal fallback)。

格式:YYYYMMDDTHHMMZ-<8 位 git head | runlocal>
例:20260518T1430Z-7a7e7553

时间戳精度到分钟够用(每分钟内人不会手动开多个 run);若同分钟连发,git head
不变就会撞——但本 step 不防御这种边角情况(YAGNI;真撞了 FileExistsError 会救场)。
"""
from __future__ import annotations

import subprocess
from datetime import datetime, timezone

from pokeevo.logging_setup import get_logger

_logger = get_logger("persistence.runid")


def _short_git_head() -> str | None:
    """取当前 HEAD 的 8 位 sha;不在 git 仓库或 git 缺失时返回 None。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except FileNotFoundError:
        _logger.debug("git CLI not found; falling back to runlocal")
        return None
    except subprocess.TimeoutExpired:
        _logger.debug("git rev-parse timed out (>5s); falling back to runlocal")
        return None
    if result.returncode != 0:
        _logger.debug(
            "git rev-parse returned %d: %s",
            result.returncode, result.stderr.strip(),
        )
        return None
    sha = result.stdout.strip()
    if len(sha) == 8 and all(c in "0123456789abcdef" for c in sha):
        return sha
    _logger.debug("git rev-parse output not 8-char hex: %r", sha)
    return None


def generate_run_id() -> str:
    """生成形如 ``20260518T1430Z-7a7e7553`` 的 run_id。"""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%MZ")
    head = _short_git_head()
    suffix = head if head is not None else "runlocal"
    return f"{ts}-{suffix}"
