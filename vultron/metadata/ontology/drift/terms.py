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
"""The Vultron terms and ontology IRIs the drift check allows (ADR-0238)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from rdflib import OWL, RDF, Graph, URIRef

from vultron.metadata.ontology.layer import ONTOLOGY_IRI, declared_terms
from vultron.metadata.ontology.sync import (
    CATALOG_PATH,
    ENTRY_PATH,
    GENERATED_LAYERS,
    build_layer_graphs,
)
from vultron.metadata.ontology.turtle import VULTRON

#: An IRI near the Vultron term namespace: either scheme, any case, under
#: ``…/ns``.  One that is neither in the term namespace nor a known ontology
#: IRI is most likely a mistyped term or layer, such as a ``curie_map``
#: entry without its ``#``.
_NEAR_VULTRON = re.compile(
    r"https?://certcc\.github\.io/Vultron/ns", re.IGNORECASE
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


__all__ = [
    "DriftFinding",
    "declared_ontology_iris",
    "declared_vultron_terms",
    "generated_ontology_iris",
    "generated_paths",
    "is_vultron_term",
    "term_problem",
]
