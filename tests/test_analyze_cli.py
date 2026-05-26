"""analyze_run.py CLI 单测:argparse + 退出码 + 文件产出。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tests.fixtures.build_minimal_run import build_minimal_run


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analyze_run.py"


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, timeout=60,
    )


def test_cli_happy_path(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    result = _run_cli(str(run_dir))
    assert result.returncode == 0, result.stderr
    analysis_path = run_dir / "analysis" / "analysis.json"
    assert analysis_path.exists()
    data = json.loads(analysis_path.read_text())
    assert data["analysis_schema_version"] == "1.0"
    assert (run_dir / "analysis" / "figures").is_dir()


def test_cli_no_figures(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    result = _run_cli(str(run_dir), "--no-figures")
    assert result.returncode == 0, result.stderr
    assert (run_dir / "analysis" / "analysis.json").exists()
    assert not (run_dir / "analysis" / "figures").exists()


def test_cli_missing_run_dir(tmp_path: Path) -> None:
    result = _run_cli(str(tmp_path / "nonexistent"))
    assert result.returncode != 0


def test_cli_custom_output_dir(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    build_minimal_run(run_dir, islands=(0,), generations=3, pop_size=2)
    out_dir = tmp_path / "out"
    result = _run_cli(str(run_dir), "-o", str(out_dir))
    assert result.returncode == 0, result.stderr
    assert (out_dir / "analysis.json").exists()
