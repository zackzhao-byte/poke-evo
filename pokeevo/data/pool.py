"""Gen3 物种池加载器 —— 运行期只读 data/gen3_pool.json。

SpeciesData / Gen3Pool 均为 frozen dataclass(字段不可重赋值)。
base_stats / species 字段类型为 plain dict(而非 MappingProxyType),以便跨进程
pickle(macOS spawn + multiprocessing 需要);项目内代码约定不修改这些 dict
的内容(frozen 仅保证 dataclass 字段不被替换,不保证内部 dict 不被 mutate)。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

_DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "gen3_pool.json"


@dataclass(frozen=True)
class SpeciesData:
    species_id: str
    name: str
    types: tuple[str, ...]
    base_stats: Mapping[str, int]
    ability: str
    nature: str
    legal_moves: frozenset[str]


@dataclass(frozen=True)
class Gen3Pool:
    schema_version: int
    generation: int
    tier: str
    level: int
    items: frozenset[str]
    species: Mapping[str, SpeciesData]

    def species_ids(self) -> list[str]:
        return sorted(self.species.keys())

    def get_species(self, species_id: str) -> SpeciesData:
        try:
            return self.species[species_id]
        except KeyError:
            raise KeyError(f"未知物种 id: {species_id!r}") from None


def load_pool(path: Path | None = None) -> Gen3Pool:
    """加载 Gen3 池。path 缺省指向项目根的 data/gen3_pool.json。"""
    path = Path(path) if path is not None else _DEFAULT_PATH
    raw = json.loads(path.read_text(encoding="utf-8"))
    species: dict[str, SpeciesData] = {}
    for sid, s in raw["species"].items():
        species[sid] = SpeciesData(
            species_id=s["id"],
            name=s["name"],
            types=tuple(s["types"]),
            base_stats=dict(s["base_stats"]),
            ability=s["ability"],
            nature=s["nature"],
            legal_moves=frozenset(s["legal_moves"]),
        )
    return Gen3Pool(
        schema_version=raw["schema_version"],
        generation=raw["generation"],
        tier=raw["tier"],
        level=raw["level"],
        items=frozenset(raw["items"]),
        species=species,
    )
