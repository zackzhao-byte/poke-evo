"""模块 B —— TeamGenome 不可变表示 + 稳定编码/hash。

不可变性:PokemonGene / TeamGenome 都是 NamedTuple。
规范化:canonicalize 排序 gene 内的招式(招式槽顺序无意义),但保留 6 个 gene 的
顺序(Gen3 无 team preview,slot 1 即首发,有战斗意义)。
稳定 hash:用 hashlib.sha1 而非内置 hash()——后者受 PYTHONHASHSEED 影响、跨进程
不稳定,无法做对战缓存键。
"""
from __future__ import annotations

import hashlib
from typing import NamedTuple

import orjson

TEAM_SIZE = 6
MOVES_PER_GENE = 4


class PokemonGene(NamedTuple):
    species: str               # 物种 id,如 "salamence"
    moves: tuple[str, ...]     # 4 个招式 id
    item: str                  # 道具 id
    ev_preset: str             # EV 预设名


class TeamGenome(NamedTuple):
    members: tuple[PokemonGene, ...]   # 6 个 gene,顺序有意义(首发)


def canonicalize(genome: TeamGenome) -> TeamGenome:
    """排序每个 gene 内的招式;保留 gene 顺序。"""
    return TeamGenome(
        members=tuple(
            PokemonGene(
                species=g.species,
                moves=tuple(sorted(g.moves)),
                item=g.item,
                ev_preset=g.ev_preset,
            )
            for g in genome.members
        )
    )


def encode(genome: TeamGenome) -> bytes:
    """规范化后做稳定序列化(orjson,字段顺序固定)。"""
    canon = canonicalize(genome)
    payload = [
        [g.species, list(g.moves), g.item, g.ev_preset] for g in canon.members
    ]
    return orjson.dumps(payload)


def decode(data: bytes) -> TeamGenome:
    """encode 的逆。返回的是规范形式(招式已排序)。"""
    payload = orjson.loads(data)
    return TeamGenome(
        members=tuple(
            PokemonGene(
                species=species,
                moves=tuple(moves),
                item=item,
                ev_preset=ev_preset,
            )
            for species, moves, item, ev_preset in payload
        )
    )


def genome_hash(genome: TeamGenome) -> str:
    """跨进程稳定的十六进制 hash,招式槽顺序无关、gene 顺序敏感。"""
    return hashlib.sha1(encode(genome)).hexdigest()
