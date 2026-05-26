"""report: 汇总 metrics 成 analysis.json + 出 4 张 matplotlib 图。

matplotlib 用 Agg backend(无 GUI 依赖),在模块顶层 `matplotlib.use('Agg')`。
"""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from pokeevo.analyze.archetype import (
    archetype_histogram,
    fit_archetypes,
    project_to_archetypes,
)
from pokeevo.analyze.diversity import population_diversity
from pokeevo.analyze.hof_baseline import hof_baseline_winrate_trajectory
from pokeevo.analyze.intransitivity import detect_rps_triplets
from pokeevo.analyze.loader import LoadedRun
from pokeevo.genome import TeamGenome, genome_hash
from pokeevo.logging_setup import get_logger
from pokeevo.persistence.codec import decode_genome_ref

_logger = get_logger("analyze.report")

ANALYSIS_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class AnalyzeConfig:
    rps_step: int = 10
    rps_min_total: int = 1
    # HoF baseline 集模式:"union"(默认,全时段 add 并集,无 None 洞)、
    # "snapshot"(固定 hof_snapshot_generation 代,后者仅在此模式生效)或
    # "frozen"(读 baseline.json 冻结面板,运行期保证 cache 全覆盖)。
    hof_baseline_mode: Literal["union", "snapshot", "frozen"] = "union"
    hof_snapshot_generation: int = 0
    archetype_threshold: float = 0.5
    archetype_max_clusters: int = 8
    no_figures: bool = False
    output_subdir: str = "analysis"


def _build_fit_pool(loaded: LoadedRun) -> list[TeamGenome]:
    """fit pool: 各 (island, gen) 单元内 fitness ≥ 该单元中位数的个体的 TeamGenome。"""
    pool: list[TeamGenome] = []
    for lg in loaded.generations:
        if not lg.detail.individuals:
            continue
        fits = sorted(i.fitness for i in lg.detail.individuals)
        n = len(fits)
        # 中位数(偶数取下中位)
        median = fits[(n - 1) // 2]
        for ind in lg.detail.individuals:
            if ind.fitness >= median:
                pool.append(decode_genome_ref(ind.genome))
    return pool


def build_analysis(loaded: LoadedRun, cfg: AnalyzeConfig = AnalyzeConfig()) -> dict:
    # archetype fit
    fit_pool = _build_fit_pool(loaded)
    model = fit_archetypes(
        fit_pool,
        distance_threshold=cfg.archetype_threshold,
        max_clusters=cfg.archetype_max_clusters,
    )

    archetype_catalog: list[dict] = []
    if model.labels:
        # size_at_fit: fit pool 中每 label 出现次数
        pool_labels = project_to_archetypes(fit_pool, model) if fit_pool else ()
        size_at_fit_map = {lab: 0 for lab in model.labels}
        for lab in pool_labels:
            size_at_fit_map[lab] += 1
        for label in model.labels:
            ex = model.exemplars[label]
            archetype_catalog.append({
                "label": label,
                "exemplar_hash": genome_hash(ex),
                "exemplar_species": [g.species for g in ex.members],
                "size_at_fit": size_at_fit_map[label],
            })

    # HoF baseline trajectory
    traj = hof_baseline_winrate_trajectory(
        loaded,
        baseline=cfg.hof_baseline_mode,
        snapshot_generation=cfg.hof_snapshot_generation,
    )

    # 跨代 RPS
    intra = detect_rps_triplets(
        loaded, step=cfg.rps_step, min_total_played=cfg.rps_min_total,
    )

    by_generation: list[dict] = []
    for lg in loaded.generations:
        pop_genomes = [decode_genome_ref(i.genome) for i in lg.detail.individuals]
        if model.labels:
            hist = archetype_histogram(pop_genomes, model)
        else:
            hist = {}
        div = population_diversity(pop_genomes)
        wr = traj.get(lg.island_id, {}).get(lg.generation)
        fits = [i.fitness for i in lg.detail.individuals]
        by_generation.append({
            "island_id": lg.island_id,
            "generation": lg.generation,
            "best_fitness": max(fits) if fits else 0.0,
            "mean_fitness": (sum(fits) / len(fits)) if fits else 0.0,
            "diversity_index": div,
            "archetype_histogram": hist,
            "hof_baseline_winrate": wr,
        })

    return {
        "analysis_schema_version": ANALYSIS_SCHEMA_VERSION,
        "run_id": loaded.meta.run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": dataclasses.asdict(cfg),
        "archetype_catalog": archetype_catalog,
        "by_generation": by_generation,
        "intransitivity": {
            "step": intra.step,
            "triplets_checked": intra.triplets_checked,
            "triplets_skipped_cache_miss": intra.triplets_skipped_cache_miss,
            "triplets_rps": intra.triplets_rps,
            "examples": [
                {
                    "island_id": ex.island_id,
                    "gens": list(ex.gens),
                    "hashes": list(ex.hashes),
                    "winrates": list(ex.winrates),
                    "total_played": list(ex.total_played),
                    "is_rps": ex.is_rps,
                }
                for ex in intra.examples
            ],
        },
    }


def _fig_archetype_drift(analysis: dict, out: Path) -> Path:
    """每岛 stacked area:archetype 占比随代。"""
    labels = [a["label"] for a in analysis["archetype_catalog"]]
    if not labels:
        # 空图 placeholder
        fig, ax = plt.subplots()
        ax.text(0.5, 0.5, "No archetypes fit", ha="center", va="center")
        ax.set_axis_off()
        fig.savefig(out, dpi=80)
        plt.close(fig)
        return out

    islands = sorted({entry["island_id"] for entry in analysis["by_generation"]})
    fig, axes = plt.subplots(
        len(islands), 1, figsize=(8, 3 * len(islands)), sharex=True,
        squeeze=False,
    )
    for row, island_id in enumerate(islands):
        ax = axes[row][0]
        rows = sorted(
            (e for e in analysis["by_generation"] if e["island_id"] == island_id),
            key=lambda e: e["generation"],
        )
        gens = [e["generation"] for e in rows]
        stacks = []
        for label in labels:
            totals = []
            for e in rows:
                h = e["archetype_histogram"]
                t = sum(h.values()) or 1
                totals.append(h.get(label, 0) / t)
            stacks.append(totals)
        ax.stackplot(gens, *stacks, labels=labels)
        ax.set_ylabel(f"island {island_id}\nshare")
        ax.set_ylim(0, 1)
    axes[-1][0].set_xlabel("generation")
    axes[0][0].legend(loc="upper right", fontsize=7)
    fig.suptitle("Archetype drift")
    fig.tight_layout()
    fig.savefig(out, dpi=100)
    plt.close(fig)
    return out


def _fig_diversity_trajectory(analysis: dict, out: Path) -> Path:
    islands = sorted({entry["island_id"] for entry in analysis["by_generation"]})
    fig, ax = plt.subplots(figsize=(8, 4))
    for island_id in islands:
        rows = sorted(
            (e for e in analysis["by_generation"] if e["island_id"] == island_id),
            key=lambda e: e["generation"],
        )
        ax.plot(
            [e["generation"] for e in rows],
            [e["diversity_index"] for e in rows],
            marker="o", label=f"island {island_id}",
        )
    ax.set_xlabel("generation")
    ax.set_ylabel("diversity_index (species jaccard)")
    ax.set_ylim(0, 1)
    ax.legend()
    fig.suptitle("Diversity trajectory")
    fig.tight_layout()
    fig.savefig(out, dpi=100)
    plt.close(fig)
    return out


def _fig_hof_baseline_winrate(analysis: dict, out: Path) -> Path:
    islands = sorted({entry["island_id"] for entry in analysis["by_generation"]})
    fig, ax = plt.subplots(figsize=(8, 4))
    for island_id in islands:
        rows = sorted(
            (e for e in analysis["by_generation"] if e["island_id"] == island_id),
            key=lambda e: e["generation"],
        )
        xs = [e["generation"] for e in rows]
        ys = [e["hof_baseline_winrate"] for e in rows]
        # None 处不连接: 拆成片段;label 只标在该岛第一个有效片段上,避免 legend 重复
        seg_x: list[int] = []
        seg_y: list[float] = []
        labeled = False
        for x, y in zip(xs, ys):
            if y is None:
                if seg_x:
                    lab = f"island {island_id}" if not labeled else None
                    ax.plot(seg_x, seg_y, marker="o", label=lab)
                    labeled = True
                    seg_x, seg_y = [], []
                continue
            seg_x.append(x)
            seg_y.append(y)
        if seg_x:
            lab = f"island {island_id}" if not labeled else None
            ax.plot(seg_x, seg_y, marker="o", label=lab)
    ax.axhline(0.5, color="gray", linestyle="--", alpha=0.5)
    ax.set_xlabel("generation")
    cfg = analysis["config"]
    mode = cfg.get("hof_baseline_mode", "snapshot")
    if mode == "frozen":
        baseline_label = "frozen baseline panel"
    elif mode == "union":
        baseline_label = "all-time HoF union"
    else:
        baseline_label = f"snapshot @ gen {cfg['hof_snapshot_generation']}"
    ax.set_ylabel(f"mean winrate vs {baseline_label}")
    ax.set_ylim(0, 1)
    # 仅在有 labeled artist 时画 legend,否则 matplotlib 会发 UserWarning
    handles, labels = ax.get_legend_handles_labels()
    if labels:
        ax.legend()
    fig.suptitle(f"HoF baseline winrate ({baseline_label})")
    fig.tight_layout()
    fig.savefig(out, dpi=100)
    plt.close(fig)
    return out


def _fig_intransitivity_examples(analysis: dict, out: Path) -> Path:
    examples = analysis["intransitivity"]["examples"]
    rps = [e for e in examples if e["is_rps"]]
    show = rps[:8] if rps else examples[:8]
    fig, ax = plt.subplots(figsize=(8, max(2, 0.6 * (len(show) or 1) + 1)))
    if not show:
        ax.text(0.5, 0.5, "No triplets to display", ha="center", va="center")
        ax.set_axis_off()
    else:
        y_labels = [
            f"isle{e['island_id']} gens{tuple(e['gens'])}"
            for e in show
        ]
        ys = np.arange(len(show))
        width = 0.25
        wr_ab = [e["winrates"][0] for e in show]
        wr_bc = [e["winrates"][1] for e in show]
        wr_ca = [e["winrates"][2] for e in show]
        ax.barh(ys - width, wr_ab, width, label="A vs B")
        ax.barh(ys, wr_bc, width, label="B vs C")
        ax.barh(ys + width, wr_ca, width, label="C vs A")
        ax.axvline(0.5, color="gray", linestyle="--", alpha=0.5)
        ax.set_yticks(ys)
        ax.set_yticklabels(y_labels)
        ax.set_xlim(0, 1)
        ax.set_xlabel("winrate")
        ax.legend()
    fig.suptitle(
        f"Intransitivity ({analysis['intransitivity']['triplets_rps']}"
        f" RPS / {analysis['intransitivity']['triplets_checked']} checked)"
    )
    fig.tight_layout()
    fig.savefig(out, dpi=100)
    plt.close(fig)
    return out


def render_figures(analysis: dict, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [
        _fig_archetype_drift(analysis, out_dir / "01_archetype_drift.png"),
        _fig_diversity_trajectory(analysis, out_dir / "02_diversity_trajectory.png"),
        _fig_hof_baseline_winrate(analysis, out_dir / "03_hof_baseline_winrate.png"),
        _fig_intransitivity_examples(analysis, out_dir / "04_intransitivity_examples.png"),
    ]
    return paths


def write_analysis_artifacts(
    loaded: LoadedRun, cfg: AnalyzeConfig = AnalyzeConfig(),
) -> Path:
    out_dir = loaded.run_dir / cfg.output_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    analysis = build_analysis(loaded, cfg)
    (out_dir / "analysis.json").write_text(
        json.dumps(analysis, indent=2), encoding="utf-8",
    )
    if not cfg.no_figures:
        render_figures(analysis, out_dir / "figures")
    _logger.info("analysis written to %s", out_dir)
    return out_dir
