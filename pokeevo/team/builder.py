"""模块 C —— TeamGenome → Showdown packed-team 字符串。

每只 6 通过 packed_format.pack_pokemon 拼出,6 只之间用 `]` 分隔。
ability / nature 从 pool 里的物种策划拿(human-readable 形态),Showdown 解析端
内部 toID() 匹配,接受 human-readable 与 id 两种形态。
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from pokeevo.data.pool import Gen3Pool
from pokeevo.data import EVSpread
from pokeevo.genome import TeamGenome
from pokeevo.team.packed_format import pack_pokemon

LEVEL: Final[int] = 100


def build_packed_team(
    genome: TeamGenome,
    pool: Gen3Pool,
    ev_presets: Mapping[str, EVSpread],
) -> str:
    """把 6 只 PokemonGene 拼成 Showdown packed-team 字符串。

    ev_presets: 由 pokeevo.data.load_ev_presets() 加载的 {preset_name: EVSpread}。
    gene.ev_preset 必须是 ev_presets 的合法键(由模块 D 算子守卫,这里不再重复校验)。
    """
    packed_mons = []
    for gene in genome.members:
        species_data = pool.get_species(gene.species)
        ev_spread = ev_presets[gene.ev_preset]
        packed_mons.append(
            pack_pokemon(
                species=gene.species,
                item=gene.item,
                ability=species_data.ability,
                moves=gene.moves,
                nature=species_data.nature,
                evs=ev_spread.as_dict(),
                level=LEVEL,
            )
        )
    return "]".join(packed_mons)
