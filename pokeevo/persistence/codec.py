"""GenomeRef ↔ TeamGenome 的 base64 桥。

为什么不放进 schema.py:codec 依赖 pokeevo.genome,而 schema.py 是纯 dataclass
不带运行期依赖,前端 / analyze 工具可以只 import schema 不被拖累。
"""
from __future__ import annotations

import base64

from pokeevo.genome import TeamGenome, decode, encode, genome_hash
from pokeevo.persistence.schema import GenomeRef


def encode_genome_ref(genome: TeamGenome) -> GenomeRef:
    """TeamGenome → 自包含 GenomeRef(hash + standard base64 编码)。"""
    raw = encode(genome)
    return GenomeRef(
        genome_hash=genome_hash(genome),
        encoded=base64.b64encode(raw).decode("ascii"),
    )


def decode_genome_ref(ref: GenomeRef) -> TeamGenome:
    """GenomeRef → TeamGenome(规范形式;招式槽已排序)。

    **不校验** ``ref.genome_hash`` 与解码后 genome 的实际 hash 是否一致——
    调用方负责数据可信(writer/reader 写读自己的数据,前端只读静态 JSON)。
    手工构造 GenomeRef 让 hash 与 encoded 不匹配的情形不在职责范围内。
    """
    raw = base64.b64decode(ref.encoded.encode("ascii"))
    return decode(raw)
