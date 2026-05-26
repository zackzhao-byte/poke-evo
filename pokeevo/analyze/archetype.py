"""archetype: 单链层次聚类 + 距离阈值切割 + medoid exemplar。

输入: 全 run 的 fit pool(典型: 各 (island, gen) 单元 fitness ≥ 中位数的个体)。
输出: ArchetypeModel(labels + exemplars)。
投影: 每个 genome → 距离最近 exemplar 的 label。
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from pokeevo.genome import TeamGenome
from pokeevo.island.halloffame import species_jaccard_distance
from pokeevo.logging_setup import get_logger

_logger = get_logger("analyze.archetype")

_RNG_SEED = 0   # 抽样确定性


@dataclass(frozen=True, slots=True)
class ArchetypeModel:
    labels: tuple[str, ...]
    exemplars: Mapping[str, TeamGenome]
    distance_threshold: float


def _pairwise_distance_matrix(genomes: Sequence[TeamGenome]) -> np.ndarray:
    n = len(genomes)
    d = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        for j in range(i + 1, n):
            v = species_jaccard_distance(genomes[i], genomes[j])
            d[i, j] = d[j, i] = v
    return d


def _single_linkage_cluster(
    distance: np.ndarray, threshold: float
) -> list[list[int]]:
    """单链聚类: 合并距离 < threshold 的簇。

    距离=两簇成员间最小距离。返回 list of clusters(每 cluster 是成员索引 list)。
    """
    n = distance.shape[0]
    # 每索引一簇起步
    clusters: list[list[int]] = [[i] for i in range(n)]
    while len(clusters) > 1:
        # 找最小簇间距
        best = (float("inf"), -1, -1)
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                min_d = min(
                    distance[a, b] for a in clusters[i] for b in clusters[j]
                )
                if min_d < best[0]:
                    best = (min_d, i, j)
        if best[0] >= threshold:
            break
        _, i, j = best
        clusters[i] = clusters[i] + clusters[j]
        del clusters[j]
    return clusters


def _medoid_index(distance: np.ndarray, members: Sequence[int]) -> int:
    """簇内 medoid: 到其他成员平均距离最小者的全局索引。"""
    if len(members) == 1:
        return members[0]
    best_idx = members[0]
    best_avg = float("inf")
    for m in members:
        avg = sum(distance[m, other] for other in members if other != m) / (len(members) - 1)
        if avg < best_avg:
            best_avg = avg
            best_idx = m
    return best_idx


def fit_archetypes(
    genomes: Sequence[TeamGenome],
    *,
    distance_threshold: float = 0.5,
    max_clusters: int = 8,
    max_fit_pool: int = 500,
) -> ArchetypeModel:
    """单链聚类得到至多 max_clusters 个 archetype。

    fit pool > max_fit_pool 时按 RNG seed=0 抽样(确定性)。
    若聚出 > max_clusters,按 size 降序取前 max_clusters,残差成员合并到最近 top 簇。
    """
    if not genomes:
        return ArchetypeModel(labels=(), exemplars={}, distance_threshold=distance_threshold)

    pool: list[TeamGenome] = list(genomes)
    if len(pool) > max_fit_pool:
        rng = random.Random(_RNG_SEED)
        pool = rng.sample(pool, max_fit_pool)
        _logger.info("fit pool subsampled from %d to %d", len(genomes), max_fit_pool)

    distance = _pairwise_distance_matrix(pool)
    clusters = _single_linkage_cluster(distance, distance_threshold)

    # 按 size 降序排
    clusters.sort(key=lambda c: -len(c))

    # 残差合并(超过 max_clusters 的并入最近 top 簇)
    if len(clusters) > max_clusters:
        top = clusters[:max_clusters]
        residual = [m for c in clusters[max_clusters:] for m in c]
        for member in residual:
            # 找成员到每 top 簇的最小距离
            best_idx = 0
            best_d = float("inf")
            for ci, c in enumerate(top):
                d_ci = min(distance[member, other] for other in c)
                if d_ci < best_d:
                    best_d = d_ci
                    best_idx = ci
            top[best_idx].append(member)
        clusters = top
        # 再次按 size 排
        clusters.sort(key=lambda c: -len(c))

    labels: list[str] = []
    exemplars: dict[str, TeamGenome] = {}
    for idx, c in enumerate(clusters):
        label = f"A{idx}"
        labels.append(label)
        medoid = _medoid_index(distance, c)
        exemplars[label] = pool[medoid]

    return ArchetypeModel(
        labels=tuple(labels),
        exemplars=exemplars,
        distance_threshold=distance_threshold,
    )


def project_to_archetypes(
    genomes: Sequence[TeamGenome],
    model: ArchetypeModel,
) -> tuple[str, ...]:
    """每个 genome → 距离最近 exemplar 的 label。空模型抛 ValueError。"""
    if not model.labels:
        raise ValueError("ArchetypeModel is empty; fit at least one cluster first")
    out: list[str] = []
    for g in genomes:
        best_label = model.labels[0]
        best_d = float("inf")
        for label in model.labels:
            d = species_jaccard_distance(g, model.exemplars[label])
            if d < best_d:
                best_d = d
                best_label = label
        out.append(best_label)
    return tuple(out)


def archetype_histogram(
    genomes: Sequence[TeamGenome],
    model: ArchetypeModel,
) -> dict[str, int]:
    """直方图: 所有 model.labels 出现的 count(0 也保留)。"""
    labels = project_to_archetypes(genomes, model)
    hist = {lab: 0 for lab in model.labels}
    for lab in labels:
        hist[lab] += 1
    return hist
