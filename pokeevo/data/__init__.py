"""模块 A —— Gen3 数据层。Gen3 合法配置的唯一真相源,运行期只读。"""
from pokeevo.data.ev_presets import EVSpread, load_ev_presets
from pokeevo.data.legality import is_legal, validate
from pokeevo.data.pool import Gen3Pool, SpeciesData, load_pool

__all__ = [
    "EVSpread",
    "load_ev_presets",
    "Gen3Pool",
    "SpeciesData",
    "load_pool",
    "is_legal",
    "validate",
]
