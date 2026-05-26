import logging
from pathlib import Path

from pokeevo.logging_setup import get_logger, setup_logging


def test_get_logger_returns_namespaced_logger():
    log = get_logger("eval.worker")
    assert isinstance(log, logging.Logger)
    assert log.name == "pokeevo.eval.worker"


def test_setup_logging_is_idempotent():
    setup_logging()
    setup_logging()
    root = logging.getLogger("pokeevo")
    # 重复调用不应叠加 handler
    assert len(root.handlers) == 1


def test_setup_logging_writes_file_handler(tmp_path: Path):
    setup_logging(log_dir=tmp_path)
    log = get_logger("test")
    log.info("hello-from-test")
    log_files = list(tmp_path.glob("*.log"))
    assert len(log_files) == 1
    assert "hello-from-test" in log_files[0].read_text()
