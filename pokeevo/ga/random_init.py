"""模块 D —— 初始种群生成。构造式:只产出合法基因组。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Mapping

import numpy as np

from pokeevo.ga._guard import guard_legal
from pokeevo.genome import MOVES_PER_GENE, TEAM_SIZE, PokemonGene, TeamGenome

if TYPE_CHECKING:
    from pokeevo.data.ev_presets import EVSpread
    from pokeevo.data.pool import Gen3Pool


def random_gene(
    species_id: str,
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
    rng: np.random.Generator,
) -> PokemonGene:
    """给定物种,构造一个合法 PokemonGene。物种未知 -> KeyError。"""
    species = pool.get_species(species_id)
    legal_moves = sorted(species.legal_moves)
    if len(legal_moves) < MOVES_PER_GENE:
        raise ValueError(
            f"物种 {species_id!r} 合法招式不足 {MOVES_PER_GENE} 个,"
            f"data/gen3_pool.json 构建期应已杜绝"
        )
    items = sorted(pool.items)
    if not items:
        raise ValueError("道具池为空")
    preset_names = sorted(presets)
    if not preset_names:
        raise ValueError("EV 预设为空")

    move_idx = rng.choice(len(legal_moves), size=MOVES_PER_GENE, replace=False)
    moves = tuple(legal_moves[int(i)] for i in move_idx)
    item = items[int(rng.integers(0, len(items)))]
    ev_preset = preset_names[int(rng.integers(0, len(preset_names)))]
    return PokemonGene(
        species=species_id, moves=moves, item=item, ev_preset=ev_preset
    )


def random_genome(
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
    rng: np.random.Generator,
) -> TeamGenome:
    """构造一个合法 TeamGenome:6 个互异物种,每个一个合法 gene。"""
    species_ids = pool.species_ids()
    if len(species_ids) < TEAM_SIZE:
        raise ValueError(
            f"物种池仅 {len(species_ids)} 种,不足组成 {TEAM_SIZE} 只互异队伍"
        )
    chosen_idx = rng.choice(len(species_ids), size=TEAM_SIZE, replace=False)
    members = tuple(
        random_gene(species_ids[int(i)], pool, presets, rng) for i in chosen_idx
    )
    return guard_legal(TeamGenome(members=members), pool, presets)


def random_population(
    size: int,
    pool: "Gen3Pool",
    presets: Mapping[str, "EVSpread"],
    rng: np.random.Generator,
) -> list[TeamGenome]:
    """生成 size 个独立的合法随机基因组。不强制基因组互异(搜索空间下重复概率极低)。"""
    if size < 0:
        raise ValueError(f"种群大小不能为负:{size}")
    return [random_genome(pool, presets, rng) for _ in range(size)]
