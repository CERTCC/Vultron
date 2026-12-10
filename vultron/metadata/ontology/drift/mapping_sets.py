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
"""The drift check over the SSSOM TSV mapping sets of outside systems: each
names only declared Vultron terms (ADR-0238)."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from pathlib import Path

from vultron.metadata.base import repo_root
from vultron.metadata.file_loading import (
    FailureCollector,
    MetadataLoadError,
    display_path,
    loads_yaml,
    read_utf8,
)
from vultron.metadata.ontology.drift.terms import DriftFinding, term_problem
from vultron.metadata.ontology.layer import ONTOLOGY_DIRECTORY
from vultron.metadata.ontology.turtle import VULTRON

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
    "MAPPING_SET_SUFFIX",
    "SSSOM_BUILT_IN_PREFIXES",
    "TERM_COLUMNS",
    "VULTRON_PREFIX",
    "mapping_set_drift",
    "mapping_set_files",
]
