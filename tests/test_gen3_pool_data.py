"""对真实 data/gen3_pool.json 的完整性断言 —— 在 build_gen3_pool.py 跑过后才会通过。"""
import json
from pathlib import Path

from pokeevo.data import load_pool


def test_real_pool_loads_and_is_sane():
    pool = load_pool()  # 缺省路径 = data/gen3_pool.json
    assert pool.schema_version == 1
    assert pool.generation == 3
    assert pool.tier == "gen3ou"
    assert pool.level == 100
    assert len(pool.species_ids()) >= 30
    assert len(pool.items) >= 20


def test_every_species_can_form_a_legal_gene():
    pool = load_pool()
    for sid in pool.species_ids():
        sp = pool.get_species(sid)
        assert len(sp.legal_moves) >= 6, f"{sid} 合法招式不足 6 个"
        assert sp.ability, f"{sid} 缺特性"
        assert sp.nature, f"{sid} 缺性格"
        assert len(sp.types) >= 1, f"{sid} 缺属性"
        assert all(v > 0 for v in sp.base_stats.values()), f"{sid} 种族值异常"


def test_pool_species_ids_match_keys():
    pool = load_pool()
    for sid in pool.species_ids():
        assert pool.get_species(sid).species_id == sid


BANNED_MOVES = frozenset({
    "swagger", "doubleteam", "minimize",
    "fissure", "sheercold", "horndrill", "guillotine",
    "sandattack", "mudslap", "flash", "smokescreen", "kinesis",
})
BANNED_ITEMS = frozenset({"brightpowder", "laxincense", "souldew"})
ANCHORS = json.loads(
    (Path(__file__).parent / "fixtures" / "learnset_anchors.json").read_text()
)


def test_no_banned_moves_leak_into_any_species():
    pool = load_pool()
    for sid in pool.species_ids():
        sp = pool.get_species(sid)
        leaked = sp.legal_moves & BANNED_MOVES
        assert not leaked, f"{sid} 含 banned moves: {sorted(leaked)}"


def test_no_banned_items_in_pool():
    pool = load_pool()
    leaked = set(pool.items) & BANNED_ITEMS
    assert not leaked, f"pool.items 含 banned items: {sorted(leaked)}"


def test_anchors_must_learn():
    pool = load_pool()
    for species_id, move_id in ANCHORS["must_learn"]:
        sp = pool.get_species(species_id)
        assert move_id in sp.legal_moves, (
            f"anchor 失败:{species_id} 必须能学 {move_id},"
            f"实际 legal_moves 全量:{sorted(sp.legal_moves)}"
        )


def test_anchors_must_not_learn():
    pool = load_pool()
    for species_id, move_id in ANCHORS["must_not_learn"]:
        sp = pool.get_species(species_id)
        assert move_id not in sp.legal_moves, (
            f"anchor 失败:{species_id} 必须不能学 {move_id},但出现在 legal_moves 中"
        )
