#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Tests for the ontology drift check (ADR-0238, #6429).

Each check runs over the committed corpus, and over a planted corpus in a
temporary root that shows it fails, so none passes on an empty corpus
(AC-4).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib.plugins.parsers.notation3 import BadSyntax

from vultron.metadata.base import repo_root
from vultron.metadata.file_loading import MetadataLoadErrors, display_path
from vultron.metadata.ontology.drift import (
    declared_vultron_terms,
    generated_paths,
    hand_written_drift,
    mapping_set_drift,
    mapping_set_files,
    parse_ontology,
    rdf_files,
)
from vultron.metadata.ontology.drift.rdf import _bad_syntax_position
from vultron.metadata.ontology.layer import ONTOLOGY_IRI
from vultron.metadata.ontology.sync import GENERATED_LAYERS
from vultron.metadata.ontology.turtle import VULTRON

_MISSING = "NoSuchVultronTerm"
_PREFIXES = (
    f"@prefix vultron: <{VULTRON}> .\n"
    "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
)


@pytest.fixture(scope="module")
def declared() -> frozenset[str]:
    terms = declared_vultron_terms()
    assert terms, "the generated layers declare no term"
    return terms


@pytest.fixture(scope="module")
def a_declared_term(declared: frozenset[str]) -> str:
    return sorted(declared)[0]


def _plant(root: Path, relative: str, text: str) -> Path:
    path = root / "ontology" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- AC-1: every ontology file parses ---------------------------------------


@pytest.mark.spec("VM-11-015")
def test_every_committed_ontology_file_parses() -> None:
    graphs = parse_ontology()
    assert graphs, "no RDF file under ontology/"
    assert set(graphs) == set(rdf_files())
    shown = {path.name for path in graphs}
    assert {"vultron.ttl", "activitystreams2.owl"} <= shown


@pytest.mark.spec("VM-11-015")
def test_a_file_that_does_not_parse_is_named_with_its_line(
    tmp_path: Path,
) -> None:
    _plant(tmp_path, "good.ttl", _PREFIXES + "vultron:A rdfs:label 'a' .\n")
    _plant(tmp_path, "bad.ttl", _PREFIXES + "vultron:A rdfs:label\n")
    _plant(tmp_path, "system/worse.owl", "this is not turtle .\n")
    _plant(
        tmp_path,
        "system/mid.ttl",
        _PREFIXES + "vultron:A rdfs:label 1 2 .\nvultron:B rdfs:label 'b' .\n",
    )
    # rdflib raises a ValueError, not BadSyntax, for a bad language tag.
    _plant(tmp_path, "tag.ttl", _PREFIXES + "vultron:A rdfs:label 'x'@123 .\n")
    with pytest.raises(MetadataLoadErrors) as raised:
        parse_ontology(tmp_path)
    failures = {
        failure.path: failure.line for failure in raised.value.failures
    }
    assert failures == {
        "ontology/bad.ttl": 3,
        "ontology/system/mid.ttl": 3,
        "ontology/system/worse.owl": 1,
        "ontology/tag.ttl": None,
    }
    assert "ontology/bad.ttl:3:21 " in str(raised.value)


@pytest.mark.spec("VM-11-015")
def test_an_upper_case_suffix_is_read_and_another_rdf_format_is_refused(
    tmp_path: Path,
) -> None:
    """No RDF file under ``ontology/`` goes unchecked for its suffix."""
    _plant(tmp_path, "upper.TTL", _PREFIXES + "vultron:A rdfs:label 'a' .\n")
    _plant(tmp_path, "other.rdf", "<rdf:RDF/>\n")
    _plant(tmp_path, "other.jsonld", "{}\n")
    assert [p.name for p in rdf_files(tmp_path)] == [
        "other.jsonld",
        "other.rdf",
        "upper.TTL",
    ]
    with pytest.raises(MetadataLoadErrors) as raised:
        parse_ontology(tmp_path)
    assert [f.path for f in raised.value.failures] == [
        "ontology/other.jsonld",
        "ontology/other.rdf",
    ]
    assert "reads only Turtle" in raised.value.failures[0].detail


@pytest.mark.spec("VM-11-015")
def test_a_file_that_is_not_utf8_is_named(tmp_path: Path) -> None:
    path = tmp_path / "ontology" / "latin.ttl"
    path.parent.mkdir()
    path.write_bytes(b"# caf\xe9\n")
    with pytest.raises(MetadataLoadErrors) as raised:
        parse_ontology(tmp_path)
    assert [f.path for f in raised.value.failures] == ["ontology/latin.ttl"]


# --- AC-2: hand-written files name only declared terms ----------------------


@pytest.mark.spec("VM-11-016")
def test_no_hand_written_file_names_an_undeclared_vultron_term(
    declared: frozenset[str],
) -> None:
    graphs = parse_ontology()
    hand_written = {
        path
        for path in graphs
        if display_path(path, repo_root()) not in generated_paths()
    }
    assert hand_written, "no hand-written ontology file to check"
    findings = hand_written_drift(graphs, declared)
    assert not findings, "\n".join(map(str, findings))


@pytest.mark.spec("VM-11-016")
def test_the_generated_paths_are_every_layer_the_entry_and_the_catalog() -> (
    None
):
    # Equality: a path wrongly listed here would exempt a hand-written file.
    assert generated_paths() == {
        *(layer.path for layer in GENERATED_LAYERS),
        "ontology/vultron.ttl",
        "ontology/catalog-v001.xml",
    }


@pytest.mark.spec("VM-11-016")
def test_a_hand_written_file_naming_an_undeclared_term_fails(
    tmp_path: Path, declared: frozenset[str], a_declared_term: str
) -> None:
    _plant(
        tmp_path,
        "hand.ttl",
        _PREFIXES
        + f"<{a_declared_term}> rdfs:seeAlso vultron:{_MISSING} .\n"
        + "vultron:AlsoMissing a rdfs:Class .\n",
    )
    findings = hand_written_drift(parse_ontology(tmp_path), declared, tmp_path)
    assert [(f.location, f.term) for f in findings] == [
        ("ontology/hand.ttl", str(VULTRON["AlsoMissing"])),
        ("ontology/hand.ttl", str(VULTRON[_MISSING])),
    ]
    assert _MISSING in str(findings[1])


@pytest.mark.spec("VM-11-016")
def test_a_hand_written_file_naming_only_declared_terms_passes(
    tmp_path: Path, declared: frozenset[str], a_declared_term: str
) -> None:
    _plant(
        tmp_path,
        "hand.ttl",
        _PREFIXES + f"<{a_declared_term}> rdfs:comment 'curated' .\n",
    )
    graphs = parse_ontology(tmp_path)
    assert graphs
    assert hand_written_drift(graphs, declared, tmp_path) == []


@pytest.mark.spec("VM-11-016")
def test_a_generated_file_is_not_checked_as_hand_written(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    """The in-sync check, not the drift check, holds a generated file."""
    _plant(
        tmp_path,
        "vultron.ttl",
        _PREFIXES + f"vultron:{_MISSING} a rdfs:Class .\n",
    )
    graphs = parse_ontology(tmp_path)
    assert graphs
    assert hand_written_drift(graphs, declared, tmp_path) == []


# --- AC-3: mapping sets name only declared terms ----------------------------


def _mapping_set(rows: list[str], curie_map: str | None = None) -> str:
    metadata = curie_map or (
        "# curie_map:\n"
        "#   vultron: https://certcc.github.io/Vultron/ns#\n"
        "#   vince: https://example.org/vince#\n"
        "# mapping_set_id: https://example.org/vince.sssom.tsv\n"
    )
    header = "subject_id\tpredicate_id\tobject_id\tmapping_justification\n"
    return metadata + header + "".join(f"{row}\n" for row in rows)


@pytest.mark.spec("VM-11-018")
def test_no_committed_mapping_set_names_an_undeclared_vultron_term(
    declared: frozenset[str],
) -> None:
    """Passes on no mapping sets: none exist until Epic #7256 adds them.
    The tests below prove the check fires on a planted set."""
    findings = mapping_set_drift(declared)
    assert not findings, "\n".join(map(str, findings))


@pytest.mark.spec("VM-11-018")
def test_a_mapping_set_row_naming_an_undeclared_term_fails(
    tmp_path: Path, declared: frozenset[str], a_declared_term: str
) -> None:
    local = a_declared_term.removeprefix(str(VULTRON))
    _plant(
        tmp_path,
        "vince/vince.sssom.tsv",
        _mapping_set(
            [
                f"vince:Case\tskos:exactMatch\tvultron:{local}\tsemapv:ManualMappingCuration",
                f"vince:Gone\tskos:exactMatch\tvultron:{_MISSING}\tsemapv:ManualMappingCuration",
                f"vince:Full\tskos:closeMatch\t{VULTRON}Unknown\tsemapv:ManualMappingCuration",
                "vince:Other\tskos:exactMatch\tother:Thing\tsemapv:ManualMappingCuration",
                "vince:Near\tskos:exactMatch\thttps://certcc.github.io/Vultron/ns/Case\tsemapv:ManualMappingCuration",
                "vince:None\tskos:exactMatch\t\tsemapv:ManualMappingCuration",
                "vince:Out\tskos:exactMatch\towl:Thing\tsemapv:ManualMappingCuration",
            ]
        ),
    )
    assert mapping_set_files(tmp_path)
    findings = mapping_set_drift(declared, tmp_path)
    shown = "ontology/vince/vince.sssom.tsv"
    # Four metadata lines, then the header on line 5: the rows start at 6.
    assert [(f.location, f.term) for f in findings] == [
        (f"{shown}:7", f"vultron:{_MISSING}"),
        (f"{shown}:8", f"{VULTRON}Unknown"),
        (f"{shown}:9", "other:Thing"),
        (f"{shown}:10", "https://certcc.github.io/Vultron/ns/Case"),
        (f"{shown}:11", "(empty)"),
    ]
    assert f"vultron:{_MISSING}" in str(findings[0])
    assert "curie_map does not declare" in findings[2].detail


@pytest.mark.spec("VM-11-018")
def test_a_vultron_subject_id_is_checked_too(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    _plant(
        tmp_path,
        "vince/reverse.sssom.tsv",
        _mapping_set(
            [
                f"vultron:{_MISSING}\tskos:exactMatch\tvince:Case\tsemapv:ManualMappingCuration"
            ]
        ),
    )
    findings = mapping_set_drift(declared, tmp_path)
    assert [f.term for f in findings] == [f"vultron:{_MISSING}"]


@pytest.mark.spec("VM-11-018")
def test_a_mapping_set_that_cannot_be_read_is_named(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    _plant(tmp_path, "a/no-object.sssom.tsv", "subject_id\tpredicate_id\n")
    _plant(
        tmp_path,
        "b/bad-yaml.sssom.tsv",
        _mapping_set([], curie_map="# curie_map: [unclosed\n"),
    )
    _plant(
        tmp_path,
        "c/bad-map.sssom.tsv",
        _mapping_set([], curie_map="# curie_map:\n#   vultron: 3\n"),
    )
    _plant(
        tmp_path,
        "d/list-map.sssom.tsv",
        _mapping_set([], curie_map="# curie_map: [vultron]\n"),
    )
    _plant(tmp_path, "e/no-subject.sssom.tsv", "object_id\tpredicate_id\n")
    with pytest.raises(MetadataLoadErrors) as raised:
        mapping_set_drift(declared, tmp_path)
    assert [f.path for f in raised.value.failures] == [
        "ontology/a/no-object.sssom.tsv",
        "ontology/b/bad-yaml.sssom.tsv",
        "ontology/c/bad-map.sssom.tsv",
        "ontology/d/list-map.sssom.tsv",
        "ontology/e/no-subject.sssom.tsv",
    ]
    assert raised.value.failures[0].line == 1
    assert "curie_map is not a mapping" in raised.value.failures[3].detail
    assert "no subject_id" in raised.value.failures[4].detail


@pytest.mark.spec("VM-11-018")
def test_a_stray_quote_in_a_mapping_set_hides_no_row(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    """SSSOM TSV does not quote: a quote must not join the rows after it."""
    _plant(
        tmp_path,
        "vince/quote.sssom.tsv",
        _mapping_set(
            [
                'vince:A\tskos:exactMatch\t"vince:x\tsemapv:ManualMappingCuration',
                f"vince:B\tskos:exactMatch\tvultron:{_MISSING}\tsemapv:ManualMappingCuration",
                'vince:C\tskos:exactMatch\tvince:y"\tsemapv:ManualMappingCuration',
            ]
        ),
    )
    findings = mapping_set_drift(declared, tmp_path)
    # The quoted CURIE's prefix is '"vince', which no curie_map declares.
    assert [f.term for f in findings] == ['"vince:x', f"vultron:{_MISSING}"]


@pytest.mark.spec("VM-11-018")
def test_a_mapping_set_row_with_an_empty_subject_id_fails(
    tmp_path: Path, declared: frozenset[str], a_declared_term: str
) -> None:
    _plant(
        tmp_path,
        "vince/empty.sssom.tsv",
        _mapping_set(
            [
                f"\tskos:exactMatch\t{a_declared_term}\tsemapv:ManualMappingCuration"
            ]
        ),
    )
    findings = mapping_set_drift(declared, tmp_path)
    assert [(f.term, f.detail) for f in findings] == [
        ("(empty)", "the row has no subject_id")
    ]


@pytest.mark.spec("VM-11-015")
def test_a_syntax_fault_is_located_from_its_offset() -> None:
    """``BadSyntax.lines`` reads past the end of a file whose last statement
    lacks its ``.``; the offset into the parsed text does not."""
    fault = BadSyntax("", 7, "a\nb\nxyz", 6, "why")
    assert _bad_syntax_position(fault) == (3, 3)


@pytest.mark.spec("VM-11-015")
def test_a_fault_at_the_end_of_the_input_is_placed_after_the_last_text() -> (
    None
):
    """rdflib gives offset -1 for a fault at the end of the input; the
    position is just past the last non-blank character, never negative."""
    fault = BadSyntax("", 7, "a .\nb c d\n\n", -1, "why")
    assert _bad_syntax_position(fault) == (2, 6)


@pytest.mark.spec("VM-11-015")
def test_a_file_ending_without_its_dot_is_named_at_its_end(
    tmp_path: Path,
) -> None:
    _plant(
        tmp_path, "blank-end.ttl", _PREFIXES + "vultron:A rdfs:label 'a'\n\n"
    )
    with pytest.raises(MetadataLoadErrors) as raised:
        parse_ontology(tmp_path)
    assert [(f.line, f.column) for f in raised.value.failures] == [(3, 25)]


@pytest.mark.spec("VM-11-015")
def test_a_fault_rdflib_crashes_on_is_named_with_the_other_files(
    tmp_path: Path,
) -> None:
    """rdflib raises IndexError or AttributeError, not BadSyntax, for some
    bad input; the check still names every failing file (EH-07-001)."""
    _plant(tmp_path, "no-newline.ttl", _PREFIXES + "vultron:A rdfs:label 'a'")
    _plant(tmp_path, "variable.ttl", _PREFIXES + "vultron:A rdfs:label ?x .\n")
    _plant(tmp_path, "bad.ttl", _PREFIXES + "vultron:A rdfs:label\n")
    with pytest.raises(MetadataLoadErrors) as raised:
        parse_ontology(tmp_path)
    assert {f.path for f in raised.value.failures} == {
        "ontology/no-newline.ttl",
        "ontology/variable.ttl",
        "ontology/bad.ttl",
    }


@pytest.mark.spec("VM-11-015")
def test_a_syntax_fault_without_an_offset_falls_back_to_its_line_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fault = BadSyntax("", 4, "a", 0, "why")
    monkeypatch.delattr(fault, "_i")
    assert _bad_syntax_position(fault) == (5, None)


@pytest.mark.spec("VM-11-015")
def test_a_fault_after_non_ascii_text_is_named_at_its_line(
    tmp_path: Path,
) -> None:
    """rdflib's offset counts characters, not the bytes it keeps."""
    accented = "".join(
        f"vultron:A{n} rdfs:label '{'é' * 30}' .\n" for n in range(3)
    )
    _plant(
        tmp_path,
        "accented.ttl",
        _PREFIXES + accented + "vultron:B rdfs:label 1 2 .\n",
    )
    with pytest.raises(MetadataLoadErrors) as raised:
        parse_ontology(tmp_path)
    assert [(f.line, f.column) for f in raised.value.failures] == [(6, 24)]


@pytest.mark.spec("VM-11-015")
def test_a_turtle_file_with_a_byte_order_mark_parses(tmp_path: Path) -> None:
    _plant(
        tmp_path,
        "bom.ttl",
        "\ufeff" + _PREFIXES + "vultron:A rdfs:label 'a' .\n",
    )
    assert len(next(iter(parse_ontology(tmp_path).values()))) == 1


@pytest.mark.spec("VM-11-016")
def test_a_hand_written_file_naming_a_near_miss_or_datatype_fails(
    tmp_path: Path, declared: frozenset[str], a_declared_term: str
) -> None:
    near_http = f"http://certcc.github.io/Vultron/ns#{_MISSING}"
    near_slash = f"{ONTOLOGY_IRI}/{_MISSING}"
    _plant(
        tmp_path,
        "hand.ttl",
        _PREFIXES
        + "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        + f"<{a_declared_term}> rdfs:seeAlso <{near_http}>, <{near_slash}> .\n"
        + f"<{a_declared_term}> rdfs:comment 'v'^^vultron:{_MISSING}Type .\n"
        + f"<urn:x> owl:imports <{ONTOLOGY_IRI}>, <{ONTOLOGY_IRI}/ontology/wire-terms> .\n",
    )
    findings = hand_written_drift(parse_ontology(tmp_path), declared, tmp_path)
    assert {f.term for f in findings} == {
        near_http,
        near_slash,
        str(VULTRON[f"{_MISSING}Type"]),
    }


@pytest.mark.spec("VM-11-016")
def test_only_a_declared_ontology_iri_is_exempt(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    """An ``owl:imports`` may name the ontology, a generated layer, or a
    layer a file declares; a mistyped layer or a wrong-case namespace
    fails."""
    curated = f"{ONTOLOGY_IRI}/ontology/curated"
    typo = f"{ONTOLOGY_IRI}/ontology/wire-term"
    wrong_case = f"https://certcc.github.io/vultron/ns#{_MISSING}"
    _plant(
        tmp_path,
        "curated.ttl",
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        f"<{curated}> a owl:Ontology ;\n"
        f"    owl:imports <{GENERATED_LAYERS[0].iri}>, <{typo}> ;\n"
        f"    rdfs:seeAlso <{wrong_case}> .\n",
    )
    _plant(
        tmp_path,
        "importer.ttl",
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        f"<urn:x> owl:imports <{curated}> .\n",
    )
    findings = hand_written_drift(parse_ontology(tmp_path), declared, tmp_path)
    assert [(f.location, f.term) for f in findings] == [
        ("ontology/curated.ttl", typo),
        ("ontology/curated.ttl", wrong_case),
    ]
    assert "declared ontology IRI" in findings[0].detail


@pytest.mark.spec("VM-11-017")
def test_a_hand_written_file_redeclaring_a_generated_term_fails(
    tmp_path: Path, declared: frozenset[str], a_declared_term: str
) -> None:
    """ADR-0238: a hand-written layer declares no term a generated layer
    declares; it only relates them."""
    _plant(
        tmp_path,
        "hand.ttl",
        _PREFIXES + f"<{a_declared_term}> a rdfs:Class .\n",
    )
    findings = hand_written_drift(parse_ontology(tmp_path), declared, tmp_path)
    assert [f.term for f in findings] == [a_declared_term]
    assert "VM-11-017" in findings[0].detail


@pytest.mark.spec("VM-11-018")
def test_a_mapping_set_naming_an_http_near_miss_fails(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    near = f"http://certcc.github.io/Vultron/ns#{_MISSING}"
    _plant(
        tmp_path,
        "vince/near.sssom.tsv",
        _mapping_set(
            [
                f"vince:Case\tskos:exactMatch\t{near}\tsemapv:ManualMappingCuration"
            ]
        ),
    )
    assert [f.term for f in mapping_set_drift(declared, tmp_path)] == [near]


@pytest.mark.spec("VM-11-018")
def test_a_mapping_set_with_a_byte_order_mark_reads_its_metadata(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    _plant(
        tmp_path,
        "vince/bom.sssom.tsv",
        "\ufeff"
        + _mapping_set(
            [
                f"vince:Gone\tskos:exactMatch\tvultron:{_MISSING}\tsemapv:ManualMappingCuration"
            ]
        ),
    )
    findings = mapping_set_drift(declared, tmp_path)
    assert [(f.location, f.term) for f in findings] == [
        ("ontology/vince/bom.sssom.tsv:6", f"vultron:{_MISSING}")
    ]


@pytest.mark.spec("VM-11-018")
def test_a_directory_named_like_a_mapping_set_is_not_read(
    tmp_path: Path, declared: frozenset[str]
) -> None:
    (tmp_path / "ontology" / "vince" / "odd.tsv").mkdir(parents=True)
    assert mapping_set_files(tmp_path) == []
    assert mapping_set_drift(declared, tmp_path) == []


@pytest.mark.spec("VM-11-018")
@pytest.mark.parametrize(
    ("metadata", "detail"),
    [
        ("# - a list\n", "not a YAML mapping"),
        (
            "# curie_map:\n#   vultron: http://www.cert.org/ns/vultron#\n",
            "binds 'vultron'",
        ),
    ],
    ids=["metadata-not-a-mapping", "vultron-prefix-rebound"],
)
def test_a_mapping_set_whose_metadata_would_hide_its_terms_is_refused(
    tmp_path: Path, declared: frozenset[str], metadata: str, detail: str
) -> None:
    _plant(
        tmp_path,
        "vince/meta.sssom.tsv",
        _mapping_set(
            [
                f"vince:Gone\tskos:exactMatch\tvultron:{_MISSING}\tsemapv:ManualMappingCuration"
            ],
            curie_map=metadata,
        ),
    )
    with pytest.raises(MetadataLoadErrors) as raised:
        mapping_set_drift(declared, tmp_path)
    assert detail in raised.value.failures[0].detail
