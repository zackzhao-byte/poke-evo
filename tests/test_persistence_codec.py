"""codec 单元测试 —— roundtrip 与 hash 对齐。"""
from __future__ import annotations

import base64
import binascii

import pytest

from pokeevo.genome import (
    PokemonGene,
    TeamGenome,
    canonicalize,
    genome_hash,
)
from pokeevo.persistence.codec import (
    decode_genome_ref,
    encode_genome_ref,
)
from pokeevo.persistence.schema import GenomeRef


def _sample_genome() -> TeamGenome:
    return TeamGenome(
        members=tuple(
            PokemonGene(
                species=f"species{i}",
                moves=("tackle", "growl", "watergun", "ember"),
                item="leftovers",
                ev_preset="balanced",
            )
            for i in range(6)
        )
    )


def test_genome_ref_roundtrip():
    g = _sample_genome()
    ref = encode_genome_ref(g)
    assert isinstance(ref, GenomeRef)
    restored = decode_genome_ref(ref)
    assert canonicalize(restored) == canonicalize(g)


def test_genome_ref_hash_matches_genome_hash():
    g = _sample_genome()
    ref = encode_genome_ref(g)
    assert ref.genome_hash == genome_hash(g)


def test_encoded_is_standard_base64_str():
    g = _sample_genome()
    ref = encode_genome_ref(g)
    # standard base64 解码不应抛
    raw = base64.b64decode(ref.encoded.encode("ascii"))
    assert raw, "decoded bytes empty"
    # encoded 字段不应含 urlsafe 专属字符的"-"/"_"
    assert "-" not in ref.encoded
    assert "_" not in ref.encoded


def test_decode_raises_on_corrupt_base64():
    bad = GenomeRef(genome_hash="x", encoded="not!valid!base64!!!")
    with pytest.raises((binascii.Error, ValueError)):
        decode_genome_ref(bad)
