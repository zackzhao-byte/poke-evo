#!/usr/bin/env python
"""scripts/analyze_run.py — Step 7 CLI: 对一个 run 目录跑离线分析。

Usage:
  python scripts/analyze_run.py RUN_DIR [options]

输出:
  默认 RUN_DIR/analysis/analysis.json + figures/*.png(4 张)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from pokeevo.analyze import (
    AnalyzeConfig,
    build_analysis,
    load_run,
    render_figures,
    write_analysis_artifacts,
)
from pokeevo.logging_setup import get_logger, setup_logging


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Offline analyzer for a run directory."
    )
    p.add_argument("run_dir", type=Path, help="Path to runs/<id>/")
    p.add_argument(
        "-o", "--output-dir", type=Path, default=None,
        help="Override output dir (default: RUN_DIR/analysis)",
    )
    p.add_argument("--no-figures", action="store_true")
    p.add_argument("--rps-step", type=int, default=10)
    p.add_argument("--rps-min-total", type=int, default=1)
    p.add_argument("--archetype-threshold", type=float, default=0.5)
    p.add_argument("--archetype-max-clusters", type=int, default=8)
    p.add_argument(
        "--hof-baseline-mode", choices=("union", "snapshot"), default="union",
        help="baseline 集:union(全时段 add 并集,默认)或 snapshot(固定代)",
    )
    p.add_argument(
        "--hof-snapshot-gen", type=int, default=0,
        help="仅 --hof-baseline-mode=snapshot 时生效",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    # 让 -v 透传到 pokeevo root logger,DEBUG 才能露出 analyze.archetype /
    # analyze.intransitivity 等模块的细节日志
    if args.verbose:
        setup_logging(level=logging.DEBUG)
    logger = get_logger("analyze.cli")

    if not args.run_dir.exists():
        print(f"error: run_dir does not exist: {args.run_dir}", file=sys.stderr)
        return 2
    if not args.run_dir.is_dir():
        print(f"error: not a directory: {args.run_dir}", file=sys.stderr)
        return 2

    logger.info("loading run %s", args.run_dir)
    try:
        loaded = load_run(args.run_dir)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    cfg = AnalyzeConfig(
        rps_step=args.rps_step,
        rps_min_total=args.rps_min_total,
        hof_baseline_mode=args.hof_baseline_mode,
        hof_snapshot_generation=args.hof_snapshot_gen,
        archetype_threshold=args.archetype_threshold,
        archetype_max_clusters=args.archetype_max_clusters,
        no_figures=args.no_figures,
    )

    # 自定义 output dir 时直接调底层 build + render(不走 RUN_DIR/<subdir> 默认)
    if args.output_dir is not None:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        analysis = build_analysis(loaded, cfg)
        (args.output_dir / "analysis.json").write_text(
            json.dumps(analysis, indent=2), encoding="utf-8",
        )
        if not cfg.no_figures:
            render_figures(analysis, args.output_dir / "figures")
        out_dir = args.output_dir
    else:
        out_dir = write_analysis_artifacts(loaded, cfg)

    logger.info("analysis written to %s", out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
