"""EV 模板预设 —— 加载 data/ev_presets.json,EVSpread 自带 Gen3 EV 合法性校验。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "ev_presets.json"
_MAX_TOTAL = 510
_MAX_STAT = 252


@dataclass(frozen=True)
class EVSpread:
    """一个 EV 分配。注意 def_ 末尾下划线避开关键字;JSON 键为 "def"。"""

    hp: int
    atk: int
    def_: int
    spa: int
    spd: int
    spe: int

    def __post_init__(self) -> None:
        values = (self.hp, self.atk, self.def_, self.spa, self.spd, self.spe)
        for v in values:
            if not isinstance(v, int) or v < 0 or v > _MAX_STAT:
                raise ValueError(f"EV stat 必须在 0..{_MAX_STAT} 之间,得到 {v}")
        total = sum(values)
        if total > _MAX_TOTAL:
            raise ValueError(f"EV 总和 {total} 超过上限 {_MAX_TOTAL}")

    def as_dict(self) -> dict[str, int]:
        return {
            "hp": self.hp, "atk": self.atk, "def": self.def_,
            "spa": self.spa, "spd": self.spd, "spe": self.spe,
        }


def load_ev_presets(path: Path | None = None) -> dict[str, EVSpread]:
    """加载 EV 预设,键 = 预设名,值 = EVSpread(构造时即校验合法性)。"""
    path = Path(path) if path is not None else _DEFAULT_PATH
    raw = json.loads(path.read_text(encoding="utf-8"))
    presets: dict[str, EVSpread] = {}
    for name, spread in raw["presets"].items():
        presets[name] = EVSpread(
            hp=spread["hp"], atk=spread["atk"], def_=spread["def"],
            spa=spread["spa"], spd=spread["spd"], spe=spread["spe"],
        )
    return presets
