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
"""The drift check over the RDF files: each parses, and each hand-written
file names only declared terms (ADR-0238)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.exceptions import ParserError
from rdflib.plugins.parsers.notation3 import BadSyntax

from vultron.metadata.base import repo_root
from vultron.metadata.file_loading import (
    FailureCollector,
    MetadataLoadError,
    display_path,
    read_utf8,
)
from vultron.metadata.ontology.drift.terms import (
    DriftFinding,
    declared_ontology_iris,
    generated_paths,
    term_problem,
)
from vultron.metadata.ontology.layer import ONTOLOGY_DIRECTORY, declared_terms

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

#: What a hand-written file may not do to a term a generated layer declares.
_REDECLARED = (
    "a generated layer declares this term, and a hand-written file only"
    " relates generated terms, declaring none of them (VM-11-017)"
)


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
            (located at ``path:line:col`` when the parser names the position), or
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
        line, column = _bad_syntax_position(exc)
        raise MetadataLoadError(
            f"not valid Turtle: {exc}", path=shown, line=line, column=column
        ) from exc
    except (ValueError, ParserError) as exc:
        # rdflib raises these for a valid token with a bad value, such as
        # an invalid language tag, and names no line.
        raise MetadataLoadError(
            f"not valid Turtle: {exc}", path=shown
        ) from exc
    except (IndexError, AttributeError) as exc:
        # rdflib's Turtle parser crashes with these on some bad input, not
        # BadSyntax: a last statement with no ``.`` and no newline reads
        # past the text (IndexError), and a ``?x`` variable reaches N3-only
        # code (AttributeError).  The call is the parse alone, so the file
        # is named rather than the check stopping (VM-11-015, EH-07-001).
        raise MetadataLoadError(
            f"not valid Turtle: rdflib failed with {type(exc).__name__}: {exc}",
            path=shown,
        ) from exc
    return graph


def _bad_syntax_position(exc: BadSyntax) -> tuple[int, int | None]:
    """The 1-based line and column *exc* failed at.

    ``BadSyntax.lines`` miscounts a fault at the end of the input (a file
    whose last statement lacks its ``.`` reads two lines past its end), so
    the position is counted from the parsed text and the fault's offset in
    it, which the exception keeps only as private attributes.  The text is
    kept as UTF-8 bytes but the offset counts characters, so the text is
    decoded before it is cut.  A fault at the end of the input has offset
    ``-1``; it is placed just past the last non-blank character, where the
    missing token belongs.  Without the offset, only the line is known.
    """
    text: object = getattr(exc, "_str", None)
    offset: object = getattr(exc, "_i", None)
    if isinstance(text, bytes) and isinstance(offset, int):
        decoded = text.decode("utf-8", errors="replace")
        before = decoded.rstrip() if offset < 0 else decoded[:offset]
        return before.count("\n") + 1, len(before) - before.rfind("\n")
    return exc.lines + 1, None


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


__all__ = [
    "OTHER_RDF_SUFFIXES",
    "RDF_SUFFIXES",
    "hand_written_drift",
    "parse_ontology",
    "parse_turtle",
    "rdf_files",
]
