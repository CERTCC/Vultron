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
"""The JSON-LD term a Vultron property declaration gets (VM-10-010).

:func:`value_kind` is the kind of each value a property holds, and
:func:`_term_definition` the context document's term for it.  The ontology's
wire-term layer reads :func:`value_kind` too (ADR-0238).
:mod:`vultron.metadata.wire_context.sync` re-exports both.
"""

from __future__ import annotations

from vultron.core.models.base import (
    PropertyValueKind,
    VultronPropertyDeclaration,
)

#: The JSON-LD keywords a term definition is written with.  Named once
#: here, in a context-document writer, so a reader of a context (the
#: ontology's AS2 term reader) names them without spelling them (MV-11-002).
ID_KEYWORD = "@id"
TYPE_KEYWORD = "@type"

#: The keyword a scalar kind's term carries, and its value (VM-10-010).
_SCALAR_TYPES: dict[PropertyValueKind, str] = {
    PropertyValueKind.IRI: ID_KEYWORD,
    PropertyValueKind.JSON: "@json",
}

#: The container a container kind's term carries (VM-10-010).
_CONTAINERS: dict[PropertyValueKind, str] = {
    PropertyValueKind.LIST: "@list",
    PropertyValueKind.SET: "@set",
    PropertyValueKind.INDEX: "@index",
}


def value_kind(declaration: VultronPropertyDeclaration) -> PropertyValueKind:
    """The kind of each value a Vultron property holds.

    A container's values are its items; any other kind is its own value
    kind.  A set of IRIs holds IRIs, and a JSON literal holds JSON.  The
    context document types a term by it (VM-10-010), and the ontology's
    wire-term layer chooses a property's OWL kind by it (ADR-0238).
    """
    if declaration.kind in _CONTAINERS:
        return declaration.items
    return declaration.kind


def _term_definition(
    name: str, declaration: VultronPropertyDeclaration
) -> str | dict[str, str]:
    """The JSON-LD term for property *name*, typed as AS2 types its own.

    A plain value needs no typing, so its term is the bare ``vultron:<name>``
    IRI; any other kind is an expanded term definition: ``"@type"`` for an
    IRI or verbatim-JSON value (or a container of IRIs), ``"@container"`` for
    a list, set or index map.
    """
    iri = f"vultron:{name}"
    kind = declaration.kind
    term: dict[str, str] = {ID_KEYWORD: iri}
    if (values := value_kind(declaration)) in _SCALAR_TYPES:
        term[TYPE_KEYWORD] = _SCALAR_TYPES[values]
    if kind in _CONTAINERS:
        term["@container"] = _CONTAINERS[kind]
    return iri if len(term) == 1 else term
