#!/usr/bin/env python3
"""从 @pkmn Gen3 数据 + 人工策划白名单构建 data/gen3_pool.json。

流水线:
  1. 把策划白名单的物种显示名写到临时文件;
  2. 调 `node scripts/dump_gen3_data.mjs <tmp>` 拿 Gen3 原始数据;
  3. 叠加策划(每物种标准特性 + 性格)、整形成冻结 schema、自校验、写文件。

运行:  python scripts/build_gen3_pool.py
前置:  Node.js + `cd scripts && npm install` 已完成。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DUMP_SCRIPT = PROJECT_ROOT / "scripts" / "dump_gen3_data.mjs"
OUTPUT = PROJECT_ROOT / "data" / "gen3_pool.json"
SCHEMA_VERSION = 1
LEVEL = 100
TIER = "gen3ou"

# --- 策划:Gen3 OU 禁单(构建期硬过滤,不进 pool.json) ----------------------
# Evasion Clause(招式) + OHKO Clause
BANNED_MOVES: frozenset[str] = frozenset({
    "swagger", "doubleteam", "minimize",          # Evasion Clause
    "fissure", "sheercold", "horndrill", "guillotine",  # OHKO Clause
    "sandattack", "mudslap", "flash", "smokescreen", "kinesis",  # 精度降招(trap+accuracy clause 防呆)
})
# Evasion Items + Gen3 OU 道具禁单
BANNED_ITEMS: frozenset[str] = frozenset({
    "brightpowder", "laxincense",   # Evasion Items
    "souldew",                       # Gen3 OU(Latios/Latias 持时禁,池中无此物种仍防呆)
})

# --- 策划:Gen3 OU 物种白名单 + 每物种的标准特性/性格 -----------------------
# 特性会被 .mjs 回报的可用特性列表校验;若某条特性非法,构建会报错并打印可选项,
# 据此改成竞技标准特性即可。性格是自由选择,恒合法。
SPECIES_CURATION: dict[str, dict[str, str]] = {
    "Tyranitar":  {"ability": "Sand Stream",   "nature": "Adamant"},
    "Salamence":  {"ability": "Intimidate",    "nature": "Adamant"},
    "Metagross":  {"ability": "Clear Body",    "nature": "Adamant"},
    "Swampert":   {"ability": "Torrent",       "nature": "Relaxed"},
    "Skarmory":   {"ability": "Keen Eye",      "nature": "Impish"},
    "Blissey":    {"ability": "Natural Cure",  "nature": "Calm"},
    "Snorlax":    {"ability": "Thick Fat",     "nature": "Careful"},
    "Gengar":     {"ability": "Levitate",      "nature": "Timid"},
    "Celebi":     {"ability": "Natural Cure",  "nature": "Bold"},
    "Jirachi":    {"ability": "Serene Grace",  "nature": "Careful"},
    "Aerodactyl": {"ability": "Rock Head",     "nature": "Jolly"},
    "Magneton":   {"ability": "Magnet Pull",   "nature": "Modest"},
    "Forretress": {"ability": "Sturdy",        "nature": "Impish"},
    "Gyarados":   {"ability": "Intimidate",    "nature": "Adamant"},
    "Heracross":  {"ability": "Guts",          "nature": "Adamant"},
    "Suicune":    {"ability": "Pressure",      "nature": "Bold"},
    "Zapdos":     {"ability": "Pressure",      "nature": "Timid"},
    "Jolteon":    {"ability": "Volt Absorb",   "nature": "Timid"},
    "Starmie":    {"ability": "Natural Cure",  "nature": "Timid"},
    "Dugtrio":    {"ability": "Arena Trap",    "nature": "Jolly"},
    "Claydol":    {"ability": "Levitate",      "nature": "Impish"},
    "Breloom":    {"ability": "Effect Spore",  "nature": "Adamant"},
    "Cloyster":   {"ability": "Shell Armor",   "nature": "Relaxed"},
    "Weezing":    {"ability": "Levitate",      "nature": "Bold"},
    "Milotic":    {"ability": "Marvel Scale",  "nature": "Bold"},
    "Flygon":     {"ability": "Levitate",      "nature": "Adamant"},
    "Marowak":    {"ability": "Rock Head",     "nature": "Adamant"},
    "Charizard":  {"ability": "Blaze",         "nature": "Timid"},
    "Ludicolo":   {"ability": "Swift Swim",    "nature": "Modest"},
    "Kingdra":    {"ability": "Swift Swim",    "nature": "Modest"},
    "Houndoom":   {"ability": "Flash Fire",    "nature": "Timid"},
    "Raikou":     {"ability": "Pressure",      "nature": "Timid"},
    "Moltres":    {"ability": "Pressure",      "nature": "Timid"},
    "Hariyama":   {"ability": "Guts",          "nature": "Adamant"},
    "Umbreon":    {"ability": "Synchronize",   "nature": "Careful"},
    "Regice":     {"ability": "Clear Body",    "nature": "Calm"},
    "Registeel":  {"ability": "Clear Body",    "nature": "Careful"},
    "Vaporeon":   {"ability": "Water Absorb",  "nature": "Bold"},
    "Venusaur":   {"ability": "Overgrow",      "nature": "Calm"},
}

# --- 策划:竞技相关的 Gen3 道具(须为 .mjs 回报的 legal_item_ids 子集)---------
# 已剔除 Gen3 OU 禁用道具(如 Soul Dew)。
CURATED_ITEMS: list[str] = [
    "leftovers", "choiceband", "lumberry", "salacberry", "liechiberry",
    "petayaberry", "sitrusberry", "chestoberry", "focusband",
    "scopelens", "kingsrock", "quickclaw", "shellbell", "whiteherb",
    "mentalherb", "thickclub", "lightball", "deepseatooth", "deepseascale",
    "charcoal", "mysticwater", "magnet", "miracleseed", "blackbelt",
    "blackglasses", "spelltag", "sharpbeak", "poisonbarb", "softsand",
    "hardstone", "silkscarf", "silverpowder", "metalcoat", "twistedspoon",
    "dragonfang", "nevermeltice",
]


def run_node_dump(species_names: list[str]) -> dict:
    """调 .mjs,返回解析后的原始数据。"""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tmp:
        json.dump(species_names, tmp)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", str(DUMP_SCRIPT), tmp_path],
            capture_output=True, text=True, check=True,
        )
    except FileNotFoundError:
        sys.exit("错误:找不到 node。请先安装 Node.js。")
    except subprocess.CalledProcessError as e:
        sys.exit(f"dump_gen3_data.mjs 失败:\n{e.stderr}")
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    return json.loads(result.stdout)


def build() -> dict:
    raw = run_node_dump(list(SPECIES_CURATION.keys()))
    legal_item_ids = set(raw["legal_item_ids"])
    move_gens: dict[str, int] = raw["move_gens"]

    # 防呆 1:策划道具不在 Gen3 合法集
    bad_items_unknown = [i for i in CURATED_ITEMS if i not in legal_item_ids]
    if bad_items_unknown:
        sys.exit(f"错误:策划道具不在 Gen3 合法道具集中:{bad_items_unknown}")

    # 防呆 2:策划道具撞 banlist(CURATED_ITEMS 定义时应已排除,此处捕获手误回归)
    bad_items_banned = [i for i in CURATED_ITEMS if i in BANNED_ITEMS]
    if bad_items_banned:
        sys.exit(f"错误:策划道具撞 OU banlist:{bad_items_banned}")

    species_out: dict[str, dict] = {}
    for name, curation in SPECIES_CURATION.items():
        entry = next(
            (s for s in raw["species"].values() if s["name"] == name), None
        )
        if entry is None:
            sys.exit(f"错误:Node dump 缺少物种 {name}")

        ability = curation["ability"]
        if ability not in entry["abilities"]:
            sys.exit(
                f"错误:{name} 的策划特性 {ability!r} 非法。"
                f"可选:{entry['abilities']}"
            )

        # 过滤:剔除 banned moves
        filtered_moves = [m for m in entry["legal_moves"] if m not in BANNED_MOVES]

        # 防呆 3:所有招式都来自 Gen <= 3(消费 move_gens 索引)
        # get 默认 99 是哨兵值:dump 中缺该招式时保守判失败,而非静默放行
        bad_gens = [m for m in filtered_moves if move_gens.get(m, 99) > 3]
        if bad_gens:
            sys.exit(f"错误:{name} 的 legal_moves 含 Gen>3 招式:{bad_gens}")

        # 阈值 ≥ 6(GA 变异余量)
        if len(filtered_moves) < 6:
            sys.exit(
                f"错误:{name} 过滤后合法招式仅 {len(filtered_moves)} 个(<6),"
                f"无法保证 GA 变异余量。过滤后:{filtered_moves}"
            )

        species_out[entry["id"]] = {
            "id": entry["id"],
            "name": entry["name"],
            "types": entry["types"],
            "base_stats": entry["base_stats"],
            "ability": ability,
            "nature": curation["nature"],
            "legal_moves": sorted(filtered_moves),
        }

    if len(species_out) < 30:
        sys.exit(f"错误:物种池只有 {len(species_out)} 种,应 ≥30")

    return {
        "schema_version": SCHEMA_VERSION,
        "generation": 3,
        "tier": TIER,
        "level": LEVEL,
        "items": sorted(CURATED_ITEMS),
        "species": species_out,
    }


def main() -> None:
    pool = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(pool, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"已写 {OUTPUT.relative_to(PROJECT_ROOT)}:"
        f"{len(pool['species'])} 物种、{len(pool['items'])} 道具。"
    )


if __name__ == "__main__":
    main()
