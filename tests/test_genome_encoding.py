from pokeevo.genome import (
    PokemonGene,
    TeamGenome,
    canonicalize,
    decode,
    encode,
    genome_hash,
)


def _gene(species, moves, item="leftovers", ev="physical_sweeper"):
    return PokemonGene(species=species, moves=tuple(moves), item=item, ev_preset=ev)


def _team(genes):
    return TeamGenome(members=tuple(genes))


def _sample_team():
    return _team([
        _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"]),
        _gene("blissey", ["softboiled", "seismictoss", "icebeam", "calmmind"]),
        _gene("magneton", ["thunderbolt", "hiddenpower", "substitute", "toxic"]),
        _gene("tyranitar", ["rockslide", "earthquake", "crunch", "dragondance"]),
        _gene("skarmory", ["spikes", "roar", "drillpeck", "rest"]),
        _gene("gengar", ["shadowball", "thunderbolt", "icepunch", "willowisp"]),
    ])


def test_encode_decode_roundtrip_gives_canonical_form():
    team = _sample_team()
    assert decode(encode(team)) == canonicalize(team)


def test_move_order_within_gene_does_not_change_hash():
    a = _team([_gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"])] * 6)
    b = _team([_gene("salamence", ["hiddenpower", "rockslide", "earthquake", "dragondance"])] * 6)
    assert genome_hash(a) == genome_hash(b)


def test_gene_order_within_team_changes_hash():
    g1 = _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"])
    g2 = _gene("blissey", ["softboiled", "seismictoss", "icebeam", "calmmind"])
    rest = [_gene("magneton", ["thunderbolt", "hiddenpower", "substitute", "toxic"])] * 4
    a = _team([g1, g2, *rest])
    b = _team([g2, g1, *rest])
    assert genome_hash(a) != genome_hash(b)


def test_hash_is_stable_hex_string():
    team = _sample_team()
    h1 = genome_hash(team)
    h2 = genome_hash(team)
    assert h1 == h2
    assert isinstance(h1, str)
    int(h1, 16)  # 是合法十六进制


def test_different_genomes_have_different_hashes():
    a = _sample_team()
    b_genes = list(a.members)
    b_genes[0] = _gene("salamence", ["dragondance", "earthquake", "rockslide", "fireblast"])
    b = _team(b_genes)
    assert genome_hash(a) != genome_hash(b)


def test_canonicalize_is_idempotent():
    team = _sample_team()
    once = canonicalize(team)
    twice = canonicalize(once)
    assert once == twice


def test_canonicalize_sorts_moves_keeps_gene_order():
    team = _team([
        _gene("blissey", ["softboiled", "seismictoss", "icebeam", "calmmind"]),
        _gene("salamence", ["dragondance", "earthquake", "rockslide", "hiddenpower"]),
    ] + [_gene("magneton", ["thunderbolt", "hiddenpower", "substitute", "toxic"])] * 4)
    canon = canonicalize(team)
    assert canon.members[0].species == "blissey"  # gene 顺序不变
    assert canon.members[0].moves == ("calmmind", "icebeam", "seismictoss", "softboiled")  # 招式已排序
