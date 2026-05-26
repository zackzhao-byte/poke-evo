#!/usr/bin/env python3
"""Step 3.5 契约验收：N 个随机基因组逐个过 Showdown validate-team。

任一拒绝即非零退出。重建 data/gen3_pool.json 后必须跑通才算池可用。

用法: python scripts/validate_pool_via_showdown.py [--n 200] [--seed 0]
"""
from __future__ import annotations

import argparse
import sys

import numpy as np

from pokeevo.data import load_ev_presets, load_pool
from pokeevo.eval.team_validate import validate_packed_team_via_cli
from pokeevo.ga.random_init import random_genome
from pokeevo.team.builder import build_packed_team


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--format", default="gen3ou")
    args = parser.parse_args()

    pool = load_pool()
    presets = load_ev_presets()
    rng = np.random.default_rng(args.seed)

    rejects: list[tuple[int, str, str]] = []
    for i in range(args.n):
        genome = random_genome(pool, presets, rng)
        packed = build_packed_team(genome, pool, presets)
        accepted, msg = validate_packed_team_via_cli(packed, args.format)
        if not accepted:
            rejects.append((i, msg, packed))
            first_line = msg.splitlines()[0] if msg else "(empty)"
            print(f"[{i+1}/{args.n}] REJECT: {first_line}", file=sys.stderr)
        elif (i + 1) % 25 == 0:
            print(f"[{i+1}/{args.n}] ok")

    if rejects:
        print(f"\n失败：{len(rejects)}/{args.n} 个基因组被拒。前 3 例：", file=sys.stderr)
        for idx, msg, packed in rejects[:3]:
            print(f"--- genome #{idx} ---\n{packed}\n{msg}\n", file=sys.stderr)
        return 1

    print(f"\n通过：{args.n}/{args.n} 个基因组全 accept。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
