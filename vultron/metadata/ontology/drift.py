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
"""The drift check: the ontology names only terms the code declares (ADR-0238).

The generated layers declare every Vultron term
(:data:`~vultron.metadata.ontology.sync.GENERATED_LAYERS`).  Every other file
under ``ontology/`` is checked against that set:

- :func:`parse_ontology` parses every RDF file, and reports each one that
  does not parse as ``path:line`` (MS-17-001);
- :func:`hand_written_drift` reports each Vultron-namespace IRI that a file
  no layer generates names and no layer declares, and each generated term
  such a file declares again;
- :func:`mapping_set_drift` reports each Vultron term that a row of an
  outside system's SSSOM mapping set (``ontology/<system>/*.tsv``) names and
  no layer declares.

A check reports every finding, not the first (EH-07-001).  The declared
terms come from :func:`declared_vultron_terms`.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from rdflib import OWL, RDF, Graph, Literal, URIRef
from rdflib.exceptions import ParserError
from rdflib.plugins.parsers.notation3 import BadSyntax

from vultron.metadata.base import repo_root
from vultron.metadata.file_loading import (
    FailureCollector,
    MetadataLoadError,
    display_path,
    loads_yaml,
    read_utf8,
)
from vultron.metadata.ontology.layer import (
    ONTOLOGY_DIRECTORY,
    ONTOLOGY_IRI,
    declared_terms,
)
from vultron.metadata.ontology.sync import (
    CATALOG_PATH,
    ENTRY_PATH,
    GENERATED_LAYERS,
    build_layer_graphs,
)
from vultron.metadata.ontology.turtle import VULTRON

#: The suffixes of the RDF files under ``ontology/``.  Every one is Turtle:
#: the project writes only Turtle, and the pinned ActivityStreams copy
#: ``activitystreams2.owl`` is Turtle too, despite its suffix (ADR-0238).
RDF_SUFFIXES = (".ttl", ".owl")

#: The suffixes of the other RDF serializations.  The check does not read
#: them, so a file with one is reported as not parsed rather than skipped,
#: which would leave its terms unchecked.
OTHER_RDF_SUFFIXES = (
    ".jsonld",
    ".n3",
    ".nq",
    ".nt",
    ".owx",
    ".rdf",
    ".trig",
    ".trix",
)

#: The suffix of an SSSOM mapping set in its TSV form.
MAPPING_SET_SUFFIX = ".tsv"

#: The mapping-set columns that hold a term.  A row relates an outside term
#: (subject) to a Vultron term (object), but either one that is in the
#: Vultron namespace must be a declared term.
TERM_COLUMNS = ("subject_id", "object_id")

#: The prefixes SSSOM defines without a ``curie_map`` entry.  None of them
#: is the Vultron namespace.
SSSOM_BUILT_IN_PREFIXES = frozenset(
    {"linkml", "owl", "rdf", "rdfs", "semapv", "skos", "sssom", "xsd"}
)

#: The prefix a mapping set binds to the Vultron term namespace.
VULTRON_PREFIX = "vultron"

#: An IRI near the Vultron term namespace: either scheme, any case, under
#: ``…/ns``.  One that is neither in the term namespace nor a known ontology
#: IRI is most likely a mistyped term or layer, such as a ``curie_map``
#: entry without its ``#``.
_NEAR_VULTRON = re.compile(
    r"https?://certcc\.github\.io/Vultron/ns", re.IGNORECASE
)

#: What a hand-written file may not do to a term a generated layer declares.
_REDECLARED = (
    "a generated layer declares this term, and a hand-written file only"
    " relates generated terms, declaring none of them (ADR-0238)"
)


@dataclass(frozen=True)
class DriftFinding:
    """A Vultron term an ontology file names and no generated layer declares.

    Attributes:
        location: ``path`` or ``path:line``, repository-relative.
        term: The term as the file writes it.
        detail: Why the term is refused.
    """

    location: str
    term: str
    detail: str

    def __str__(self) -> str:
        return f"{self.location} — {self.term}: {self.detail}"


def generated_paths() -> frozenset[str]:
    """The repository-relative paths the write command generates."""
    return frozenset(
        {layer.path for layer in GENERATED_LAYERS} | {ENTRY_PATH, CATALOG_PATH}
    )


def is_vultron_term(term: str) -> bool:
    """Whether *term* is an IRI in the Vultron term namespace."""
    return term.startswith(str(VULTRON))


def declared_vultron_terms() -> frozenset[str]:
    """Every Vultron term the generated layers declare, built from the code.

    Built, not read from the committed layer files, so a stale file cannot
    hide a removed term; the in-sync check catches the stale file.
    """
    return frozenset(
        str(term)
        for graph in build_layer_graphs().values()
        for term in declared_terms(graph)
    )


def generated_ontology_iris() -> frozenset[str]:
    """The ontology's own IRI (``…/ns``) and each generated layer's."""
    return frozenset(
        {ONTOLOGY_IRI} | {str(layer.iri) for layer in GENERATED_LAYERS}
    )


def declared_ontology_iris(graphs: Iterable[Graph]) -> frozenset[str]:
    """The generated ontology IRIs, and each ``owl:Ontology`` *graphs*
    declare, such as a hand-written layer's own IRI."""
    return generated_ontology_iris() | {
        str(subject)
        for graph in graphs
        for subject in graph.subjects(RDF.type, OWL.Ontology)
        if isinstance(subject, URIRef)
    }


def term_problem(
    iri: str,
    known: frozenset[str] | set[str],
    ontologies: frozenset[str] | None = None,
) -> str | None:
    """Why the ontology may not name *iri*, or ``None`` when it may.

    Refused: a Vultron term no generated layer declares, and an IRI near the
    term namespace that is neither in it nor one of *ontologies* (by
    default :func:`generated_ontology_iris`).  An ontology IRI is not a
    term, and is allowed, as an ``owl:imports`` names it.
    """
    if is_vultron_term(iri):
        return None if iri in known else "no generated layer declares it"
    if iri in (
        generated_ontology_iris() if ontologies is None else ontologies
    ):
        return None
    if _NEAR_VULTRON.match(iri):
        return (
            f"it is near the Vultron term namespace {VULTRON} but is neither"
            " in it nor a declared ontology IRI"
        )
    return None


def rdf_files(root: Path | None = None) -> list[Path]:
    """Every RDF file under ``<root>/ontology/``, at any depth, sorted."""
    directory = (root or repo_root()) / ONTOLOGY_DIRECTORY
    suffixes = RDF_SUFFIXES + OTHER_RDF_SUFFIXES
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in suffixes
    )


def parse_turtle(path: Path, root: Path | None = None) -> Graph:
    """Parse the Turtle file *path*.

    Raises:
        MetadataLoadError: When the file is not UTF-8, not valid Turtle
            (located at ``path:line`` when the parser names the line), or
            has the suffix of another RDF serialization, which the check
            does not read.
    """
    shown = display_path(path, root)
    if path.suffix.lower() not in RDF_SUFFIXES:
        raise MetadataLoadError(
            f"the drift check reads only Turtle ({', '.join(RDF_SUFFIXES)}),"
            f" so the terms of a {path.suffix} file would go unchecked",
            path=shown,
        )
    # rdflib drops a byte-order mark from bytes only, not from text.
    text = read_utf8(path, shown).removeprefix("\ufeff")
    graph = Graph()
    try:
        graph.parse(data=text, format="turtle", publicID=path.as_uri())
    except BadSyntax as exc:
        raise MetadataLoadError(
            f"not valid Turtle: {exc}", path=shown, line=_bad_syntax_line(exc)
        ) from exc
    except (ValueError, ParserError) as exc:
        # rdflib raises these for a valid token with a bad value, such as
        # an invalid language tag, and names no line.
        raise MetadataLoadError(
            f"not valid Turtle: {exc}", path=shown
        ) from exc
    return graph


def _bad_syntax_line(exc: BadSyntax) -> int:
    """The 1-based line *exc* failed at.

    ``BadSyntax.lines`` miscounts a fault at the end of the input (a file
    whose last statement lacks its ``.`` reads two lines past its end), so
    the line is counted from the parsed text and the fault's offset in it,
    which the exception keeps only as private attributes.  The text is kept
    as UTF-8 bytes but the offset counts characters, so the text is decoded
    before it is cut.
    """
    text: object = getattr(exc, "_str", None)
    offset: object = getattr(exc, "_i", None)
    if isinstance(text, bytes) and isinstance(offset, int):
        decoded = text.decode("utf-8", errors="replace")
        return decoded[:offset].count("\n") + 1
    return exc.lines + 1


def parse_ontology(root: Path | None = None) -> dict[Path, Graph]:
    """Every RDF file under ``ontology/`` and its graph.

    Raises:
        MetadataLoadErrors: Naming every file that does not parse.
    """
    base = root or repo_root()
    graphs: dict[Path, Graph] = {}
    collector = FailureCollector()
    for path in rdf_files(base):
        with collector.attempt():
            graphs[path] = parse_turtle(path, base)
    collector.raise_if_any(summary="ontology file(s) that do not parse:")
    return graphs


def _named_iris(graph: Graph) -> set[str]:
    """Every IRI *graph* names: each IRI node, and each literal's datatype."""
    named: set[str] = set()
    for triple in graph:
        for node in triple:
            if isinstance(node, URIRef):
                named.add(str(node))
            elif isinstance(node, Literal) and node.datatype is not None:
                named.add(str(node.datatype))
    return named


def hand_written_drift(
    graphs: Mapping[Path, Graph],
    declared: Iterable[str],
    root: Path | None = None,
) -> list[DriftFinding]:
    """Each IRI a hand-written file names that :func:`term_problem` refuses,
    and each generated term the file declares again.

    A generated file is skipped: the in-sync check compares it with the code.
    """
    base = root or repo_root()
    generated = generated_paths()
    known = {str(term) for term in declared}
    ontologies = declared_ontology_iris(graphs.values())
    findings: list[DriftFinding] = []
    for path, graph in sorted(graphs.items()):
        shown = display_path(path, base)
        if shown in generated:
            continue
        problems = {
            iri: problem
            for iri in _named_iris(graph)
            if (problem := term_problem(iri, known, ontologies)) is not None
        }
        problems.update(
            (term, _REDECLARED)
            for term in map(str, declared_terms(graph))
            if term in known
        )
        findings.extend(
            DriftFinding(shown, iri, problem)
            for iri, problem in sorted(problems.items())
        )
    return findings


def mapping_set_files(root: Path | None = None) -> list[Path]:
    """Every SSSOM TSV mapping set under ``<root>/ontology/``, sorted."""
    directory = (root or repo_root()) / ONTOLOGY_DIRECTORY
    return sorted(
        path
        for path in directory.rglob(f"*{MAPPING_SET_SUFFIX}")
        if path.is_file()
    )


def _split_mapping_set(text: str) -> tuple[list[str], list[str]]:
    """The leading ``#`` metadata lines without their ``#``, and the rest."""
    lines = text.splitlines()
    count = next(
        (n for n, line in enumerate(lines) if not line.startswith("#")),
        len(lines),
    )
    return [line[1:] for line in lines[:count]], lines[count:]


def _curie_map(metadata: list[str], shown: str) -> dict[str, str]:
    """The ``curie_map`` of a mapping set's embedded YAML metadata.

    Raises:
        MetadataLoadError: When the metadata is not a YAML mapping, its
            ``curie_map`` is not a mapping of prefix to IRI, or it binds
            :data:`VULTRON_PREFIX` to another namespace, which would take
            every ``vultron:`` term out of the check.
    """
    loaded = loads_yaml("\n".join(metadata), Path(shown)) if metadata else None
    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        raise MetadataLoadError(
            "the mapping set's metadata is not a YAML mapping", path=shown
        )
    curie_map = loaded.get("curie_map", {})
    if not isinstance(curie_map, dict) or not all(
        isinstance(value, str) for value in curie_map.values()
    ):
        raise MetadataLoadError(
            "the metadata's curie_map is not a mapping of prefix to IRI",
            path=shown,
        )
    bound = curie_map.get(VULTRON_PREFIX, str(VULTRON))
    if bound != str(VULTRON):
        raise MetadataLoadError(
            f"the curie_map binds {VULTRON_PREFIX!r} to {bound}, not to the"
            f" Vultron term namespace {VULTRON}",
            path=shown,
        )
    return {str(prefix): value for prefix, value in curie_map.items()}


def _expand(term: str, curie_map: Mapping[str, str]) -> str | None:
    """*term* as an IRI, or ``None`` when its prefix is not declared.

    A built-in SSSOM prefix expands to itself: it is never the Vultron
    namespace, so the check needs only to know it is not one.
    """
    if term.startswith(("http://", "https://")):
        return term
    prefix, _, local = term.partition(":")
    if prefix in curie_map:
        return curie_map[prefix] + local
    if prefix in SSSOM_BUILT_IN_PREFIXES:
        return term
    return None


def _row_drift(
    row: Mapping[str, str | None],
    curie_map: Mapping[str, str],
    known: frozenset[str],
    location: str,
) -> list[DriftFinding]:
    """The findings of one mapping-set row."""
    findings: list[DriftFinding] = []
    for column in TERM_COLUMNS:
        term = (row.get(column) or "").strip()
        if not term:
            findings.append(
                DriftFinding(location, "(empty)", f"the row has no {column}")
            )
            continue
        iri = _expand(term, curie_map)
        if iri is None:
            findings.append(
                DriftFinding(
                    location,
                    term,
                    f"{column} uses a prefix the curie_map does not declare,"
                    " so whether it is a Vultron term cannot be told",
                )
            )
        elif (problem := term_problem(iri, known)) is not None:
            findings.append(
                DriftFinding(location, term, f"{column} {iri}: {problem}")
            )
    return findings


def _mapping_set_drift(
    path: Path, known: frozenset[str], root: Path
) -> list[DriftFinding]:
    """The findings of one mapping set.

    Raises:
        MetadataLoadError: When the file is not UTF-8, its metadata is not
            YAML, or it has no ``subject_id`` or ``object_id`` column.
    """
    shown = display_path(path, root)
    text = read_utf8(path, shown).removeprefix("\ufeff")
    metadata, body = _split_mapping_set(text)
    curie_map = _curie_map(metadata, shown)
    # SSSOM TSV does not quote, so a stray quote is data, not the start of a
    # field that would swallow the rows after it.
    reader = csv.DictReader(body, delimiter="\t", quoting=csv.QUOTE_NONE)
    missing = [c for c in TERM_COLUMNS if c not in (reader.fieldnames or ())]
    if missing:
        raise MetadataLoadError(
            "an SSSOM mapping set needs a subject_id and an object_id"
            f" column; it has no {' or '.join(missing)}",
            path=shown,
            line=len(metadata) + 1,
        )
    findings: list[DriftFinding] = []
    for row in reader:
        # reader.line_num counts the body's lines read so far, header included.
        location = f"{shown}:{len(metadata) + reader.line_num}"
        findings.extend(_row_drift(row, curie_map, known, location))
    return findings


def mapping_set_drift(
    declared: Iterable[str], root: Path | None = None
) -> list[DriftFinding]:
    """Each term a mapping set's row names that :func:`term_problem`
    refuses, and each term whose prefix the set does not declare.

    Raises:
        MetadataLoadErrors: Naming every mapping set that cannot be read.
    """
    base = root or repo_root()
    known = frozenset(str(term) for term in declared)
    findings: list[DriftFinding] = []
    collector = FailureCollector()
    for path in mapping_set_files(base):
        with collector.attempt():
            findings.extend(_mapping_set_drift(path, known, base))
    collector.raise_if_any(summary="SSSOM mapping set(s) that cannot be read:")
    return findings


__all__ = [
    "DriftFinding",
    "MAPPING_SET_SUFFIX",
    "OTHER_RDF_SUFFIXES",
    "RDF_SUFFIXES",
    "SSSOM_BUILT_IN_PREFIXES",
    "TERM_COLUMNS",
    "VULTRON_PREFIX",
    "declared_ontology_iris",
    "declared_vultron_terms",
    "generated_ontology_iris",
    "generated_paths",
    "hand_written_drift",
    "is_vultron_term",
    "mapping_set_drift",
    "mapping_set_files",
    "parse_ontology",
    "parse_turtle",
    "rdf_files",
    "term_problem",
]
