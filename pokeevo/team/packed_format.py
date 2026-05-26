"""模块 C —— Showdown packed-team 单 pokemon 字段拼装(纯字符串)。

packed-pokemon 格式(11 个 `|` 分隔 12 段),参考:
  - vendor/pokemon-showdown/sim/teams.ts  Teams.pack
  - poke_env.teambuilder.teambuilder_pokemon.TeambuilderPokemon.from_packed

字段顺序:
  nickname | species | item | ability | moves | nature | evs | gender | ivs | shiny | level | endstring

Step 3 约定:
  - nickname / gender / ivs / shiny / endstring 全留空(取 Showdown 默认)
  - moves 保留 gene 内原顺序(canonicalize 已在模块 B 完成)
  - evs 字段固定 6 位 hp/atk/def/spa/spd/spe,缺位补 0
  - ability / nature 用 human-readable(pool 里现存形态),Showdown 解析端会 toID 匹配
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

_EV_KEYS: tuple[str, ...] = ("hp", "atk", "def", "spa", "spd", "spe")


def pack_pokemon(
    *,
    species: str,
    item: str,
    ability: str,
    moves: Sequence[str],
    nature: str,
    evs: Mapping[str, int],
    level: int,
) -> str:
    """把单只 pokemon 字段拼成 Showdown packed-team 子串(11 个 `|` 12 段)。

    所有参数 keyword-only —— packed 格式字段顺序是格式约定,不希望被位置传参误读。

    本函数是纯字符串拼装,不做 EV / level / 招式合法性等范围校验。上游已由模块 D
    的 GA 算子(guard_legal + 数据驱动 pool)保证合法 gene,本函数信任输入。
    """
    moves_str = ",".join(moves)
    evs_str = ",".join(str(evs.get(k, 0)) for k in _EV_KEYS)
    return "|".join((
        "",            # nickname(空 → Showdown 用 species)
        species,
        item,
        ability,
        moves_str,
        nature,
        evs_str,
        "",            # gender
        "",            # ivs(空 → 默认全 31)
        "",            # shiny
        str(level),
        "",            # endstring(取全默认:happiness/hpType/gmax/tera 全空/None)
    ))
