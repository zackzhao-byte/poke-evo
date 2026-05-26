"""结构化诊断日志 —— 从第一天起。

约定:所有模块用 get_logger(__name__-style-suffix) 取 logger,根 logger 名为
"pokeevo"。setup_logging() 幂等,可选写文件;在 GA 真正跑起来后由 run.py 在每个
run 目录下调用 setup_logging(log_dir=runs/<id>/logs)。
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

_ROOT_NAME = "pokeevo"
_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_configured = False


def setup_logging(level: int = logging.INFO, log_dir: Path | None = None) -> None:
    """配置根 logger。幂等:重复调用不叠加 handler。

    传 log_dir 时额外挂一个文件 handler(写 <log_dir>/pokeevo.log)。
    """
    global _configured
    root = logging.getLogger(_ROOT_NAME)
    root.setLevel(level)
    root.propagate = False

    if not _configured:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(stream)
        _configured = True

    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        target = log_dir / "pokeevo.log"
        already = any(
            isinstance(h, logging.FileHandler)
            and Path(h.baseFilename) == target.resolve()
            for h in root.handlers
        )
        if not already:
            file_handler = logging.FileHandler(target, encoding="utf-8")
            file_handler.setFormatter(logging.Formatter(_FORMAT))
            root.addHandler(file_handler)


def get_logger(suffix: str) -> logging.Logger:
    """取一个 "pokeevo.<suffix>" 命名空间下的 logger。"""
    if not _configured:
        setup_logging()
    return logging.getLogger(f"{_ROOT_NAME}.{suffix}")
