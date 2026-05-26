"""模块 H —— 演化日志持久化。

公共 API(spec §8):

Schema:
  SCHEMA_VERSION, RunMeta, GenomeRef, GenerationSummary,
  IndividualRecord, GenerationDetail, HallOfFameEvent, MigrationEvent

Writer:
  EvolutionLogWriter(role="manager"|"island", island_id=...)

Reader:
  load_meta, iter_timeline, load_generation_detail,
  iter_hof_events, iter_migrations, SchemaVersionMismatch

Codec(GenomeRef ↔ TeamGenome):
  encode_genome_ref, decode_genome_ref

Run id:
  generate_run_id

下游 step 依赖映射(spec §11):
  - Step 5 模块 F:EvolutionLogWriter(每岛子进程一个 island writer,manager
    writer 由 Step 6 manager 持有);evaluate_individual 代末调
    write_generation_detail + append_island_hof_event,摘要通过 Queue 上交。
  - Step 6 模块 G:manager drain Queue 后调 append_timeline /
    append_global_hof_event / append_migration。
  - Step 7 scripts/analyze_run.py:只用 reader;archetype_histogram /
    diversity_index 语义由 Step 7 给定(本 step 字段占位)。
  - Step 8 frontend:通过 scripts/export_for_frontend.py 拷 runs/<id>/,
    前端按 SCHEMA_VERSION + dataclass 字段名解析。
"""
from pokeevo.persistence.schema import (
    SCHEMA_VERSION,
    GenerationDetail,
    GenerationSummary,
    GenomeRef,
    HallOfFameEvent,
    IndividualRecord,
    MigrationEvent,
    RunMeta,
)
from pokeevo.persistence.writer import EvolutionLogWriter
from pokeevo.persistence.reader import (
    SchemaVersionMismatch,
    iter_hof_events,
    iter_migrations,
    iter_timeline,
    load_generation_detail,
    load_meta,
)
from pokeevo.persistence.codec import decode_genome_ref, encode_genome_ref
from pokeevo.persistence.runid import generate_run_id

__all__ = [
    "SCHEMA_VERSION",
    "RunMeta",
    "GenomeRef",
    "GenerationSummary",
    "IndividualRecord",
    "GenerationDetail",
    "HallOfFameEvent",
    "MigrationEvent",
    "EvolutionLogWriter",
    "load_meta",
    "iter_timeline",
    "load_generation_detail",
    "iter_hof_events",
    "iter_migrations",
    "SchemaVersionMismatch",
    "encode_genome_ref",
    "decode_genome_ref",
    "generate_run_id",
]
