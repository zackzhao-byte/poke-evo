"""e2e: 跑既有 Step 5 demo run 的 analyze,断言产出齐全。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.mark.integration
def test_analyze_existing_step5_demo_run() -> None:
    """跑既有 runs/20260518T2016Z-8d052604 (Step 5 demo) 的 analyze。

    依赖:仓库 runs/ 目录已有 Step 5 demo 产物。若不存在则 skip。
    不修改既有 run 文件;analysis/ 会写入 run dir,测试后 cleanup。
    """
    project_root = Path(__file__).resolve().parents[1]
    run_dir = project_root / "runs" / "20260518T2016Z-8d052604"
    if not run_dir.exists():
        pytest.skip(f"existing demo run not found: {run_dir}")

    analysis_dir = run_dir / "analysis"
    # 测试前 cleanup
    if analysis_dir.exists():
        for child in analysis_dir.rglob("*"):
            if child.is_file():
                child.unlink()
        for child in sorted(
            analysis_dir.rglob("*"), key=lambda p: -len(p.parts)
        ):
            if child.is_dir():
                child.rmdir()
        analysis_dir.rmdir()

    from pokeevo.analyze import AnalyzeConfig, load_run, write_analysis_artifacts

    loaded = load_run(run_dir)
    out_dir = write_analysis_artifacts(loaded, AnalyzeConfig())

    try:
        # 断言产出齐全
        assert (out_dir / "analysis.json").exists()
        analysis = json.loads((out_dir / "analysis.json").read_text())
        assert analysis["analysis_schema_version"] == "1.0"
        assert analysis["run_id"] == loaded.meta.run_id
        # demo: 1 岛 × 3 代 = 3 entries
        assert len(analysis["by_generation"]) == 3 * 1
        # archetype catalog 非空
        assert len(analysis["archetype_catalog"]) >= 1
        # intransitivity step 自适应到 1(3 // 3 = 1)
        assert analysis["intransitivity"]["step"] == 1
        # 4 张图
        pngs = list((out_dir / "figures").glob("*.png"))
        assert len(pngs) == 4
    finally:
        # cleanup analysis dir
        if analysis_dir.exists():
            for child in analysis_dir.rglob("*"):
                if child.is_file():
                    child.unlink()
            for child in sorted(
                analysis_dir.rglob("*"), key=lambda p: -len(p.parts)
            ):
                if child.is_dir():
                    child.rmdir()
            analysis_dir.rmdir()
