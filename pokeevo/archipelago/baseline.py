"""hof_baseline 运行期根治 —— 冻结跨岛共享面板 + baseline.json 读写。

面板 = spawn 前从各岛初始种群取确定性前缀;写 runs/<id>/baseline.json;
各岛每代对面板打一趟写 cache(见 IslandRunner._battle_baseline),
分析层 frozen 模式读 hash 查 cache。
"""
from __future__ import annotations

import json
from pathlib import Path

import orjson

from pokeevo.genome import TeamGenome
from pokeevo.persistence.codec import decode_genome_ref, encode_genome_ref
from pokeevo.persistence.schema import GenomeRef, SCHEMA_VERSION

_BASELINE_FILE = "baseline.json"


def freeze_panel(
    initial_populations: dict[int, list[TeamGenome]], *, per_island: int,
) -> list[TeamGenome]:
    """按 island_id 升序,各岛取前 per_island 只,拼成全局共享面板。"""
    panel: list[TeamGenome] = []
    for island_id in sorted(initial_populations):
        panel.extend(initial_populations[island_id][:per_island])
    return panel


def write_baseline(run_dir: Path, panel: list[TeamGenome]) -> None:
    refs = [encode_genome_ref(g) for g in panel]
    payload = {
        "schema_version": SCHEMA_VERSION,
        "panel": [{"genome_hash": r.genome_hash, "encoded": r.encoded} for r in refs],
    }
    (Path(run_dir) / _BASELINE_FILE).write_bytes(
        orjson.dumps(payload, option=orjson.OPT_INDENT_2)
    )


def read_baseline_refs(run_dir: Path) -> list[GenomeRef]:
    """读 baseline.json → GenomeRef 列表;文件不存在 → []。"""
    path = Path(run_dir) / _BASELINE_FILE
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [GenomeRef(genome_hash=e["genome_hash"], encoded=e["encoded"])
            for e in data.get("panel", [])]


def read_baseline_hashes(run_dir: Path) -> list[str]:
    return [r.genome_hash for r in read_baseline_refs(run_dir)]


def read_baseline_genomes(run_dir: Path) -> list[TeamGenome]:
    return [decode_genome_ref(r) for r in read_baseline_refs(run_dir)]
