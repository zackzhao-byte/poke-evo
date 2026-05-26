#!/usr/bin/env python3
"""scripts/export_for_frontend.py — 把 runs/<id>/ 精简拷贝到 frontend/public/data/。

读 spec docs/superpowers/specs/2026-05-20-step8-frontend-dashboard-design.md §5。

工作流:
  1. 扫 --runs-dir 下每个子目录(每个是一个 run)
  2. 用 pokeevo.persistence.reader.load_meta 校验 schema_version + 解析 meta
  3. 默认跳过 finished_at=None 的 run(--include-unfinished 可覆盖)
  4. rmtree 旧的 out/runs/<id>/ 后 mkdir,拷贝白名单文件 / 目录:
        meta.json, timeline.jsonl, migrations.jsonl,
        generations/, halloffame/, analysis/, replays/
     不导出: cache/, logs/, *.tmp
  5. 拷贝后再用 reader 整体校验一遍(timeline + 每代 detail + HoF events)
  6. 全部完成后写 out-dir/runs.index.json(按 started_at 倒序)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import logging
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from pokeevo.logging_setup import get_logger, setup_logging
from pokeevo.persistence import reader as run_reader

log = get_logger("scripts.export_for_frontend")


@dataclass(frozen=True)
class RunsIndexEntry:
    run_id: str
    label: str
    finished: bool
    started_at: str
    finished_at: str | None
    island_count: int
    n_generations: int
    has_analysis: bool
    has_replays: bool


# 白名单:只拷贝这些顶层文件/目录。cache/ logs/ 显式不导出。
COPY_FILES = ("meta.json", "timeline.jsonl", "migrations.jsonl")
COPY_DIRS = ("generations", "halloffame", "analysis", "replays")


def _label_from_meta(meta, n_generations: int) -> str:
    cfg_label = meta.config.get("label") if isinstance(meta.config, dict) else None
    if cfg_label:
        return str(cfg_label)
    return f"{meta.run_id} · {meta.island_count}岛 × {n_generations}代"


def _count_generations(out_run_dir: Path) -> int:
    """Number of distinct generations completed (per island).

    timeline.jsonl 每岛每代一行;对 N 岛 × G 代会有 N*G 行。
    本字段语义按 spec §4.1:per-island 生成代数(去重后 unique gen count),
    供前端 RunPicker 显示"40 代"而非"160 行"。
    """
    timeline = out_run_dir / "timeline.jsonl"
    if not timeline.exists():
        return 0
    seen: set[int] = set()
    with timeline.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            gen = obj.get("generation")
            if isinstance(gen, int):
                seen.add(gen)
    return len(seen)


def _has_replays(out_run_dir: Path) -> bool:
    rep = out_run_dir / "replays"
    return rep.exists() and any(rep.glob("*.log"))


def _has_analysis(out_run_dir: Path) -> bool:
    return (out_run_dir / "analysis" / "analysis.json").exists()


def _validate_copy(out_run: Path, island_count: int) -> None:
    """跑一遍 reader,任何异常意味着拷贝后的目录坏了 → 上层 skip + 清理。"""
    _ = run_reader.load_meta(out_run)
    timeline = list(run_reader.iter_timeline(out_run))
    # 用 timeline 里出现过的 (island_id, generation) 校验对应 generation JSON
    seen: set[tuple[int, int]] = {(s.island_id, s.generation) for s in timeline}
    gen_dir = out_run / "generations"
    for island_id, generation in seen:
        path = gen_dir / f"island{island_id}_gen{generation}.json"
        if path.exists():
            _ = run_reader.load_generation_detail(out_run, island_id, generation)
    # HoF: global + 每岛
    list(run_reader.iter_hof_events(out_run, scope="global"))
    for island_id in range(island_count):
        list(run_reader.iter_hof_events(out_run, scope="island", island_id=island_id))


def _export_one_run(
    src: Path, out_root: Path, *, include_unfinished: bool,
) -> RunsIndexEntry | None:
    if not (src / "meta.json").exists():
        log.warning("skip %s: no meta.json", src.name)
        return None
    try:
        meta = run_reader.load_meta(src)
    except Exception as exc:  # noqa: BLE001 — reader 抛多种异常都 skip
        log.warning("skip %s: meta read failed: %s", src.name, exc)
        return None
    if meta.finished_at is None and not include_unfinished:
        log.info("skip %s: unfinished (use --include-unfinished to override)", src.name)
        return None

    out_run = out_root / "runs" / meta.run_id
    # 幂等:整个 run 目录原子重建(先删后建),避免遗留旧文件污染
    if out_run.exists():
        shutil.rmtree(out_run)
    out_run.mkdir(parents=True)

    for name in COPY_FILES:
        s = src / name
        if s.exists():
            shutil.copy2(s, out_run / name)
    for name in COPY_DIRS:
        s = src / name
        if s.exists():
            shutil.copytree(s, out_run / name)

    # 拷贝后用 reader 重新解析,确保前端看到的就是合法 schema
    try:
        _validate_copy(out_run, meta.island_count)
    except Exception as exc:  # noqa: BLE001
        log.warning("skip %s: reader validation failed after copy: %s", src.name, exc)
        shutil.rmtree(out_run)
        return None

    # 写 replays manifest(前端静态站无法列目录,需显式清单)
    replays_dir = out_run / "replays"
    if replays_dir.exists():
        stems = sorted(p.stem for p in replays_dir.glob("*.log"))
        if stems:
            (replays_dir / "index.json").write_text(
                json.dumps(stems, indent=2) + "\n", encoding="utf-8",
            )

    n_gens = _count_generations(out_run)
    return RunsIndexEntry(
        run_id=meta.run_id,
        label=_label_from_meta(meta, n_gens),
        finished=meta.finished_at is not None,
        started_at=meta.started_at,
        finished_at=meta.finished_at,
        island_count=meta.island_count,
        n_generations=n_gens,
        has_analysis=_has_analysis(out_run),
        has_replays=_has_replays(out_run),
    )


def export_all(
    runs_dir: Path,
    out_dir: Path,
    *,
    selected_ids: Iterable[str] | None = None,
    include_unfinished: bool = False,
) -> int:
    runs_dir = Path(runs_dir)
    out_dir = Path(out_dir)

    if not runs_dir.exists():
        log.error("runs-dir does not exist: %s", runs_dir)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)

    runs_dir_abs = runs_dir.resolve()
    out_dir_abs = out_dir.resolve()
    if (runs_dir_abs == out_dir_abs
            or out_dir_abs.is_relative_to(runs_dir_abs)
            or runs_dir_abs.is_relative_to(out_dir_abs)):
        log.error(
            "--out-dir (%s) overlaps --runs-dir (%s); refusing to run to avoid rm-ing source",
            out_dir, runs_dir,
        )
        return 2

    (out_dir / "runs").mkdir(exist_ok=True)

    selected = set(selected_ids) if selected_ids else None
    entries: list[RunsIndexEntry] = []
    for sub in sorted(runs_dir.iterdir()):
        if not sub.is_dir():
            continue
        if selected is not None and sub.name not in selected:
            continue
        entry = _export_one_run(sub, out_dir, include_unfinished=include_unfinished)
        if entry is not None:
            entries.append(entry)

    if selected is not None:
        actual_run_ids = {
            sub.name for sub in runs_dir.iterdir()
            if sub.is_dir() and (sub / "meta.json").exists()
        }
        unmatched = selected - actual_run_ids
        if unmatched:
            log.error(
                "--run-id given but not found in --runs-dir: %s",
                sorted(unmatched),
            )
            return 2

    # started_at 倒序,前端默认展示最新 run
    entries.sort(key=lambda e: e.started_at, reverse=True)
    index_payload = {
        "runs_index_schema_version": "1.0",
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "runs": [asdict(e) for e in entries],
    }
    (out_dir / "runs.index.json").write_text(
        json.dumps(index_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    log.info("exported %d run(s) to %s", len(entries), out_dir)
    return 0


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs-dir", type=Path, default=Path("runs"))
    p.add_argument("--out-dir", type=Path, default=Path("frontend/public/data"))
    p.add_argument(
        "--run-id", action="append", default=None,
        help="只导出该 id;可多次给出。不指定则导全部已 finished。",
    )
    p.add_argument(
        "--include-unfinished", action="store_true",
        help="同时导出 finished_at=None 的 run(默认跳过)",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    ns = _parse_args(argv if argv is not None else sys.argv[1:])
    setup_logging(level=logging.DEBUG if ns.verbose else logging.INFO)
    return export_all(
        ns.runs_dir, ns.out_dir,
        selected_ids=ns.run_id, include_unfinished=ns.include_unfinished,
    )


if __name__ == "__main__":
    sys.exit(main())
