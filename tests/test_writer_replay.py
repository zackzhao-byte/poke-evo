"""模块 H —— EvolutionLogWriter.write_replay unit 测试(replays/ 子目录写入 + bare-filename guard)。"""
from __future__ import annotations

from pathlib import Path

import pytest

from pokeevo.persistence.writer import EvolutionLogWriter


def test_write_replay_writes_file(tmp_path: Path):
    run_dir = tmp_path / "run_test"
    writer = EvolutionLogWriter(run_dir=run_dir, role="island", island_id=0)
    writer.write_replay("gen1_island0_aaaabbbb_vs_ccccdddd.log", "|init|battle\n|turn|1\n")
    f = run_dir / "replays" / "gen1_island0_aaaabbbb_vs_ccccdddd.log"
    assert f.exists()
    assert f.read_text(encoding="utf-8") == "|init|battle\n|turn|1\n"
    writer.close()


def test_write_replay_rejects_path_traversal(tmp_path: Path):
    run_dir = tmp_path / "run_test"
    writer = EvolutionLogWriter(run_dir=run_dir, role="island", island_id=0)
    try:
        with pytest.raises(ValueError, match="must be a bare filename"):
            writer.write_replay("../../etc/passwd", "x")
        with pytest.raises(ValueError, match="must be a bare filename"):
            writer.write_replay("sub/dir.log", "x")
        with pytest.raises(ValueError, match="must be a bare filename"):
            writer.write_replay("", "x")
        with pytest.raises(ValueError, match="must be a bare filename"):
            writer.write_replay(".hidden.log", "x")
    finally:
        writer.close()
