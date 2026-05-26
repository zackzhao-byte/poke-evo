"""LogTruncator:截断 ≥ g_resume 的 jsonl 行 + 删 generations/replays;cache 保留。"""
from __future__ import annotations

import json

from pokeevo.archipelago.resume import truncate_logs


def _write_jsonl(path, gens):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for g in gens:
            fh.write(json.dumps({"generation": g, "island_id": 0}) + "\n")


def test_truncate_jsonl_keeps_below_g_resume(tmp_path):
    _write_jsonl(tmp_path / "timeline.jsonl", [0, 1, 2, 3])
    _write_jsonl(tmp_path / "migrations.jsonl", [1, 3])
    _write_jsonl(tmp_path / "halloffame" / "global.jsonl", [0, 2, 3])
    _write_jsonl(tmp_path / "halloffame" / "island0.jsonl", [0, 1, 2])
    truncate_logs(tmp_path, g_resume=2, n_islands=1)
    def gens(p):
        return [json.loads(l)["generation"] for l in open(p)]
    assert gens(tmp_path / "timeline.jsonl") == [0, 1]
    assert gens(tmp_path / "migrations.jsonl") == [1]
    assert gens(tmp_path / "halloffame" / "global.jsonl") == [0]
    assert gens(tmp_path / "halloffame" / "island0.jsonl") == [0, 1]


def test_truncate_deletes_generation_and_replay_files(tmp_path):
    gens = tmp_path / "generations"; gens.mkdir()
    for g in range(4):
        (gens / f"island0_gen{g}.json").write_text("{}")
    reps = tmp_path / "replays"; reps.mkdir()
    (reps / "gen1_island0_aa_vs_bb.log").write_text("x")
    (reps / "gen3_island0_cc_vs_dd.log").write_text("x")
    cache = tmp_path / "cache"; cache.mkdir()
    (cache / "island_0.db").write_text("db")
    truncate_logs(tmp_path, g_resume=2, n_islands=1)
    remaining = sorted(p.name for p in gens.glob("*.json"))
    assert remaining == ["island0_gen0.json", "island0_gen1.json"]
    assert not (reps / "gen3_island0_cc_vs_dd.log").exists()
    assert (reps / "gen1_island0_aa_vs_bb.log").exists()
    assert (cache / "island_0.db").exists()   # cache 保留


def test_truncate_tolerates_corrupt_tail_line(tmp_path):
    p = tmp_path / "timeline.jsonl"
    p.write_text('{"generation": 0, "island_id": 0}\n{"generation": 1, "isla')  # 半截
    truncate_logs(tmp_path, g_resume=5, n_islands=1)
    rows = [json.loads(l) for l in open(p)]
    assert [r["generation"] for r in rows] == [0]   # 坏行被丢
