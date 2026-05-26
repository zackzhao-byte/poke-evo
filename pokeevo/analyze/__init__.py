"""模块 — pokeevo.analyze: 只读分析层(Step 7)。

设计 spec:docs/superpowers/specs/2026-05-20-step7-analyze-run-design.md

公共 API:
  Loader:
    LoadedGeneration, LoadedRun, load_run

  Diversity:
    population_diversity

  Archetype:
    ArchetypeModel, fit_archetypes, project_to_archetypes, archetype_histogram

  Intransitivity:
    TripletResult, IntransitivityReport, detect_rps_triplets

  HoF baseline:
    hof_snapshot_at, hof_union_snapshot, hof_baseline_winrate_trajectory

  Report:
    AnalyzeConfig, build_analysis, render_figures, write_analysis_artifacts

CLI 入口:scripts/analyze_run.py(包外,用 -m 无入口点,直接 python 调)

下游契约(Step 8 前端):
- 通过 scripts/export_for_frontend.py 把 runs/<id>/analysis/ 拷进静态站点
- 按 analysis.json 的 analysis_schema_version='1.0' 字段读
- archetype 颜色映射按 label 字符串(A0/A1/...);label 按 fit pool 内 size 降序稳定
- 不读 timeline.jsonl 的 archetype_histogram/diversity_index 占位字段
"""
from pokeevo.analyze.archetype import (
    ArchetypeModel,
    archetype_histogram,
    fit_archetypes,
    project_to_archetypes,
)
from pokeevo.analyze.diversity import population_diversity
from pokeevo.analyze.hof_baseline import (
    hof_baseline_winrate_trajectory,
    hof_snapshot_at,
    hof_union_snapshot,
)
from pokeevo.analyze.intransitivity import (
    IntransitivityReport,
    TripletResult,
    detect_rps_triplets,
)
from pokeevo.analyze.loader import LoadedGeneration, LoadedRun, load_run
from pokeevo.analyze.report import (
    AnalyzeConfig,
    build_analysis,
    render_figures,
    write_analysis_artifacts,
)

__all__ = [
    # loader
    "LoadedGeneration", "LoadedRun", "load_run",
    # diversity
    "population_diversity",
    # archetype
    "ArchetypeModel", "fit_archetypes", "project_to_archetypes",
    "archetype_histogram",
    # intransitivity
    "TripletResult", "IntransitivityReport", "detect_rps_triplets",
    # hof baseline
    "hof_snapshot_at", "hof_union_snapshot", "hof_baseline_winrate_trajectory",
    # report
    "AnalyzeConfig", "build_analysis", "render_figures",
    "write_analysis_artifacts",
]
