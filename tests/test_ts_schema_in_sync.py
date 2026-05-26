"""契约守卫:frontend TS types 字段集合必须与 pokeevo.persistence.schema dataclass 对齐。

后端 schema 加 / 删字段而忘了同步 frontend/src/lib/types.ts 时,本测试会红。
粗粒度对比 dataclass 名 + 字段名,不深入类型(TS 端用 unknown / Record 等通用类型)。
"""
from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from pokeevo.persistence import schema as backend_schema


EXPECTED_PAIRS: list[tuple[str, type]] = [
    ("RunMeta", backend_schema.RunMeta),
    ("GenomeRef", backend_schema.GenomeRef),
    ("GenerationSummary", backend_schema.GenerationSummary),
    ("IndividualRecord", backend_schema.IndividualRecord),
    ("GenerationDetail", backend_schema.GenerationDetail),
    ("HallOfFameEvent", backend_schema.HallOfFameEvent),
    ("MigrationEvent", backend_schema.MigrationEvent),
]


def _parse_ts_interfaces(text: str) -> dict[str, set[str]]:
    """Parse `export interface Name { field: ... }` blocks → {Name: {field1, ...}}."""
    result: dict[str, set[str]] = {}
    pattern = re.compile(
        r"export\s+interface\s+(\w+)\s*\{([^}]*)\}",
        re.DOTALL,
    )
    for m in pattern.finditer(text):
        name = m.group(1)
        body = m.group(2)
        fields: set[str] = set()
        for line in body.split("\n"):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            fm = re.match(r"^(\w+)\s*\??\s*:", line)
            if fm:
                fields.add(fm.group(1))
        result[name] = fields
    return result


def test_ts_types_mirror_python_dataclasses():
    ts_path = Path(__file__).parent.parent / "frontend" / "src" / "lib" / "types.ts"
    assert ts_path.exists(), f"types.ts not found at {ts_path}"
    text = ts_path.read_text(encoding="utf-8")
    interfaces = _parse_ts_interfaces(text)

    errors: list[str] = []
    for interface_name, dataclass_cls in EXPECTED_PAIRS:
        if interface_name not in interfaces:
            errors.append(f"missing TS interface: {interface_name}")
            continue
        py_fields = {f.name for f in dataclasses.fields(dataclass_cls)}
        ts_fields = interfaces[interface_name]
        missing_in_ts = py_fields - ts_fields
        extra_in_ts = ts_fields - py_fields
        if missing_in_ts:
            errors.append(
                f"{interface_name} missing fields in TS: {sorted(missing_in_ts)}"
            )
        if extra_in_ts:
            errors.append(
                f"{interface_name} has extra fields in TS not in Python: {sorted(extra_in_ts)}"
            )
    if errors:
        pytest.fail("\n".join(errors))


def test_runs_index_entry_matches_ts():
    """export 脚本的 RunsIndexEntry dataclass 字段集合 == TS RunsIndexEntry interface。"""
    import importlib.util
    import sys
    script_path = Path(__file__).parent.parent / "scripts" / "export_for_frontend.py"
    spec = importlib.util.spec_from_file_location("export_for_frontend", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # 注册到 sys.modules:dataclass 装饰器在 exec 期解析注解时需要按 __module__ 反查
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    py_fields = {f.name for f in dataclasses.fields(mod.RunsIndexEntry)}

    ts_path = Path(__file__).parent.parent / "frontend" / "src" / "lib" / "types.ts"
    interfaces = _parse_ts_interfaces(ts_path.read_text(encoding="utf-8"))
    assert "RunsIndexEntry" in interfaces, "RunsIndexEntry interface missing in types.ts"
    ts_fields = interfaces["RunsIndexEntry"]

    assert py_fields == ts_fields, (
        f"RunsIndexEntry drift: python-only={sorted(py_fields - ts_fields)}, "
        f"ts-only={sorted(ts_fields - py_fields)}"
    )
