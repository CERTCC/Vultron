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
  no layer generates names and no layer declares;
- :func:`mapping_set_drift` reports each Vultron term that a row of an
  outside system's SSSOM mapping set (``ontology/<system>/*.tsv``) names and
  no layer declares.

A check reports every finding, not the first (EH-07-001).  The declared
terms are built from the code, not read from the committed layer files, so a
stale layer file cannot hide a removed term; the in-sync check catches the
stale file itself.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.plugins.parsers.notation3 import BadSyntax

from vultron.metadata.base import repo_root
from vultron.metadata.file_loading import (
    FailureCollector,
    MetadataLoadError,
    display_path,
    loads_yaml,
    read_utf8,
)
from vultron.metadata.ontology.layer import ONTOLOGY_DIRECTORY, ONTOLOGY_IRI
from vultron.metadata.ontology.sync import (
    CATALOG_PATH,
    ENTRY_PATH,
    GENERATED_LAYERS,
)
from vultron.metadata.ontology.turtle import VULTRON

#: The suffixes of the RDF files under ``ontology/``.  Every one is Turtle:
#: the project writes only Turtle, and the pinned ActivityStreams copy
#: ``activitystreams2.owl`` is Turtle too, despite its suffix (ADR-0238).
RDF_SUFFIXES = (".ttl", ".owl")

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


def rdf_files(root: Path | None = None) -> list[Path]:
    """Every RDF file under ``<root>/ontology/``, at any depth, sorted."""
    directory = (root or repo_root()) / ONTOLOGY_DIRECTORY
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.suffix in RDF_SUFFIXES
    )


def parse_turtle(path: Path, root: Path | None = None) -> Graph:
    """Parse the Turtle file *path*.

    Raises:
        MetadataLoadError: When the file is not UTF-8 or not valid Turtle,
            located at ``path:line`` when the parser names the line.
    """
    shown = display_path(path, root)
    text = read_utf8(path, shown)
    graph = Graph()
    try:
        graph.parse(data=text, format="turtle", publicID=path.as_uri())
    except BadSyntax as exc:
        raise MetadataLoadError(
            f"not valid Turtle: {exc}", path=shown, line=_bad_syntax_line(exc)
        ) from exc
    return graph


def _bad_syntax_line(exc: BadSyntax) -> int:
    """The 1-based line *exc* failed at.

    ``BadSyntax.lines`` miscounts a fault at the end of the input (a file
    whose last statement lacks its ``.`` reads two lines past its end), so
    the line is counted from the parsed text and the fault's offset in it,
    which the exception keeps only as private attributes (the text as
    UTF-8 bytes).
    """
    text: object = getattr(exc, "_str", None)
    offset: object = getattr(exc, "_i", None)
    if isinstance(text, bytes) and isinstance(offset, int):
        return text[:offset].count(b"\n") + 1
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


def hand_written_drift(
    graphs: Mapping[Path, Graph],
    declared: Iterable[URIRef],
    root: Path | None = None,
) -> list[DriftFinding]:
    """Each Vultron-namespace IRI a hand-written file names, in any triple
    position, that no generated layer declares.

    A generated file is skipped: the in-sync check compares it with the code.
    """
    base = root or repo_root()
    generated = generated_paths()
    known = set(declared)
    findings: list[DriftFinding] = []
    for path, graph in sorted(graphs.items()):
        shown = display_path(path, base)
        if shown in generated:
            continue
        named = {
            node
            for triple in graph
            for node in triple
            if isinstance(node, URIRef) and is_vultron_term(node)
        }
        findings.extend(
            DriftFinding(shown, str(term), "no generated layer declares it")
            for term in sorted(named - known)
        )
    return findings


def mapping_set_files(root: Path | None = None) -> list[Path]:
    """Every SSSOM TSV mapping set under ``<root>/ontology/``, sorted."""
    directory = (root or repo_root()) / ONTOLOGY_DIRECTORY
    return sorted(directory.rglob(f"*{MAPPING_SET_SUFFIX}"))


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
        MetadataLoadError: When the metadata is not YAML, or its
            ``curie_map`` is not a mapping of prefix to IRI.
    """
    loaded = loads_yaml("\n".join(metadata), Path(shown)) if metadata else {}
    curie_map = loaded.get("curie_map", {}) if isinstance(loaded, dict) else {}
    if not isinstance(curie_map, dict) or not all(
        isinstance(value, str) for value in curie_map.values()
    ):
        raise MetadataLoadError(
            "the metadata's curie_map is not a mapping of prefix to IRI",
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
    known: set[str],
    location: str,
) -> list[DriftFinding]:
    """The findings of one mapping-set row."""
    findings: list[DriftFinding] = []
    for column in TERM_COLUMNS:
        term = (row.get(column) or "").strip()
        if not term:
            if column == "object_id":
                findings.append(
                    DriftFinding(
                        location, "(empty)", "the row has no object_id"
                    )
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
        elif is_vultron_term(iri):
            if iri not in known:
                findings.append(
                    DriftFinding(
                        location,
                        term,
                        f"{column} {iri} is a Vultron term no generated layer"
                        " declares",
                    )
                )
        elif iri.startswith(ONTOLOGY_IRI):
            findings.append(
                DriftFinding(
                    location,
                    term,
                    f"{column} {iri} is under the Vultron namespace's base but"
                    f" not in the term namespace {VULTRON}",
                )
            )
    return findings


def _mapping_set_drift(
    path: Path, known: set[str], root: Path
) -> list[DriftFinding]:
    """The findings of one mapping set.

    Raises:
        MetadataLoadError: When the file is not UTF-8, its metadata is not
            YAML, or it has no ``object_id`` column.
    """
    shown = display_path(path, root)
    metadata, body = _split_mapping_set(read_utf8(path, shown))
    curie_map = _curie_map(metadata, shown)
    reader = csv.DictReader(body, delimiter="\t")
    if "object_id" not in (reader.fieldnames or ()):
        raise MetadataLoadError(
            "an SSSOM mapping set needs an object_id column",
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
    declared: Iterable[URIRef], root: Path | None = None
) -> list[DriftFinding]:
    """Each Vultron term a mapping set's row names that no generated layer
    declares, and each term whose prefix the set does not declare.

    Raises:
        MetadataLoadErrors: Naming every mapping set that cannot be read.
    """
    base = root or repo_root()
    known = {str(term) for term in declared}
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
    "RDF_SUFFIXES",
    "SSSOM_BUILT_IN_PREFIXES",
    "TERM_COLUMNS",
    "generated_paths",
    "hand_written_drift",
    "is_vultron_term",
    "mapping_set_drift",
    "mapping_set_files",
    "parse_ontology",
    "parse_turtle",
    "rdf_files",
]
