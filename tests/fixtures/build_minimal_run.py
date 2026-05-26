"""共享 fixture: 用 EvolutionLogWriter 真接口造一个 minimal run dir。

约束: 与生产路径一致(用真 writer),保证测试目标是 reader+analyze 的契约,
而不是与 writer 实现脱节的捏造 JSON。
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pokeevo.genome import PokemonGene, TeamGenome
from pokeevo.persistence import (
    EvolutionLogWriter,
    GenerationDetail,
    GenerationSummary,
    HallOfFameEvent,
    IndividualRecord,
    RunMeta,
    SCHEMA_VERSION,
    encode_genome_ref,
)
from pokeevo.persistence.runid import generate_run_id


def _make_genome(species_set: tuple[str, ...]) -> TeamGenome:
    """从 6 物种构造一个最小 TeamGenome(招式/道具/EV 用占位)。"""
    if len(species_set) != 6:
        raise ValueError(f"need 6 species, got {len(species_set)}")
    return TeamGenome(
        members=tuple(
            PokemonGene(
                species=s,
                moves=("tackle", "growl", "leer", "scratch"),
                item="leftovers",
                ev_preset="bulky",
            )
            for s in species_set
        )
    )


def build_minimal_run(
    run_dir: Path,
    *,
    islands: tuple[int, ...] = (0, 1),
    generations: int = 3,
    pop_size: int = 4,
    species_pools: tuple[tuple[str, ...], ...] | None = None,
) -> dict:
    """造一个完整的 minimal run。

    返回 dict: {"genomes": list[TeamGenome], "hashes": list[str]} 方便测试断言。
    """
    if species_pools is None:
        # 4 套显著不同的 6-物种集,跨代轮换让 archetype 有信号
        species_pools = (
            ("salamence", "tyranitar", "metagross", "skarmory", "blissey", "zapdos"),
            ("gengar", "alakazam", "starmie", "raikou", "celebi", "snorlax"),
            ("heracross", "machamp", "rhydon", "swampert", "donphan", "marowak"),
            ("vaporeon", "jolteon", "flareon", "umbreon", "espeon", "sylveon"),
        )

    run_id = generate_run_id()
    started_at = datetime.now(timezone.utc).isoformat()

    # manager writes meta / timeline / global hof
    mgr = EvolutionLogWriter(run_dir, role="manager")
    mgr.write_meta(RunMeta(
        schema_version=SCHEMA_VERSION,
        run_id=run_id,
        started_at=started_at,
        finished_at=None,
        config={"islands": list(islands), "generations": generations},
        seeds={"global": 0, **{f"island_{i}": i for i in islands}},
        island_count=len(islands),
        git_head=None,
    ))

    all_genomes: list[TeamGenome] = []
    all_hashes: list[str] = []

    for gen in range(generations):
        for island_id in islands:
            # 每 (island, gen) pop_size 个体,按 (gen, island, idx) 轮换 pool 模板,
            # 招式/道具沿用占位,fitness 形成"代内有差异 + 代际漂移"
            individuals: list[IndividualRecord] = []
            sparse: list[tuple[str, str, int, int]] = []
            gen_genomes: list[TeamGenome] = []
            gen_hashes: list[str] = []
            for idx in range(pop_size):
                pool = species_pools[(gen + island_id + idx) % len(species_pools)]
                g = _make_genome(pool)
                gen_genomes.append(g)
                ref = encode_genome_ref(g)
                gen_hashes.append(ref.genome_hash)
            for idx, g in enumerate(gen_genomes):
                ref = encode_genome_ref(g)
                # 假 opponent: 同代其他个体,wins = idx 制造单调
                opp_hashes = [h for j, h in enumerate(gen_hashes) if j != idx]
                wins_vs = {h: (1 if k % 2 == 0 else 0) for k, h in enumerate(opp_hashes)}
                fitness = (idx + 1) / pop_size  # 0.25, 0.5, 0.75, 1.0
                individuals.append(IndividualRecord(
                    genome=ref,
                    fitness=fitness,
                    win_rate=fitness,
                    opponent_hashes=opp_hashes,
                    wins_vs=wins_vs,
                ))
            # 稀疏矩阵: 同代两两记录
            for i_a in range(pop_size):
                for i_b in range(i_a + 1, pop_size):
                    sparse.append((gen_hashes[i_a], gen_hashes[i_b], 1, 1))

            detail = GenerationDetail(
                island_id=island_id,
                generation=gen,
                individuals=individuals,
                sparse_winrate_matrix=sparse,
            )

            # island writer 写 detail
            isl = EvolutionLogWriter(run_dir, role="island", island_id=island_id)
            try:
                isl.write_generation_detail(detail)
            finally:
                isl.close()

            # manager 写 timeline
            mgr.append_timeline(GenerationSummary(
                island_id=island_id,
                generation=gen,
                best_fitness=max(i.fitness for i in individuals),
                mean_fitness=sum(i.fitness for i in individuals) / pop_size,
                std_fitness=0.0,
                diversity_index=0.0,                  # 占位,Step 7 不读
                archetype_histogram={},               # 占位
                top_team_hashes=gen_hashes,
                hof_size_island=1,
                hof_size_global=1,
                wall_clock_seconds=0.1,
            ))

            all_genomes.extend(gen_genomes)
            all_hashes.extend(gen_hashes)

    # 全局 HoF: gen 0 加入 island 0 第一个体
    seed_g = _make_genome(species_pools[0])
    seed_ref = encode_genome_ref(seed_g)
    mgr.append_global_hof_event(HallOfFameEvent(
        timestamp=started_at,
        event="add",
        scope="global",
        island_id=None,
        generation=0,
        genome=seed_ref,
        reason="seed",
    ))
    mgr.close()

    return {"genomes": all_genomes, "hashes": all_hashes, "run_id": run_id}
