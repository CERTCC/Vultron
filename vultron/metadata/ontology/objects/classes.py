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
"""Which core models are domain objects, their classes, and the fields the
object layer states (ADR-0238)."""

from __future__ import annotations

from collections.abc import Iterator

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from rdflib import URIRef

from vultron.core.models.base.core_object import CoreObject
from vultron.metadata.ontology.turtle import AS, VULTRON
from vultron.metadata.wire_context import sync
from vultron.metadata.wire_context.model_shape import full_form, qualified_name
from vultron.wire.as2.vocab.base.registry import declared_wire_type

#: Wire names that are JSON-LD keywords, not properties: the AS2 context
#: maps ``id`` and ``type`` to ``@id`` and ``@type``.
KEYWORDS = frozenset({"id", "type"})


def is_untyped(cls: type[BaseModel]) -> bool:
    """Whether *cls* is a nested value with no ``type`` of its own."""
    return all(
        sync.wire_name(name, info) != "type"
        for name, info in sync.serialized_fields(cls)
    )


def class_node(cls: type[BaseModel]) -> URIRef:
    """The ontology class of model *cls*.

    A wire ``type`` is a Vultron class when ``context.jsonld`` declares it,
    and otherwise the AS2 class, as a receiver resolves it.
    """
    cls = full_form(cls)
    value = declared_wire_type(cls)
    if value is not None:
        if value in sync.vultron_context_terms():
            return VULTRON[value]
        return AS[value]
    if cls.__module__.startswith(sync.CORE_MODELS_PACKAGE) and is_untyped(cls):
        return VULTRON[cls.__name__]
    return AS.Object


def domain_object_classes() -> dict[URIRef, type[BaseModel]]:
    """Each domain object's ontology class, mapped to its model.

    Raises:
        ValueError: When two untyped models share a class name, so would
            share one class; every such pair is named (EH-07-001).
    """
    found: dict[URIRef, list[type[BaseModel]]] = {}
    for cls in sync.wire_field_classes():
        if not cls.__module__.startswith(sync.CORE_MODELS_PACKAGE):
            continue
        node = class_node(cls)
        if node.startswith(str(VULTRON)):
            found.setdefault(node, []).append(cls)
    if shared := {n: c for n, c in found.items() if len(c) > 1}:
        listed = "; ".join(
            f"{node} by {', '.join(map(qualified_name, classes))}"
            for node, classes in sorted(shared.items())
        )
        raise ValueError(
            f"two core models would be one ontology class: {listed}."
            " Rename one, or give it a wire type."
        )
    return {node: classes[0] for node, classes in sorted(found.items())}


def as2_typed_core_models() -> dict[URIRef, list[type[BaseModel]]]:
    """Each AS2 class a core model's wire ``type`` names, mapped to those
    models (an actor is an ``as:Person``, ``as:Service``, ...).

    An abstract base whose class is ``as:Object`` is left out: the models
    built on it name their own AS2 class.
    """
    found: dict[URIRef, list[type[BaseModel]]] = {}
    for cls in sync.wire_field_classes():
        if not cls.__module__.startswith(sync.CORE_MODELS_PACKAGE):
            continue
        node = class_node(cls)
        if node.startswith(str(AS)) and node != AS.Object:
            found.setdefault(node, []).append(cls)
    return dict(sorted(found.items()))


def stated_fields(
    cls: type[BaseModel],
) -> Iterator[tuple[str, sync.WireField]]:
    """The fields of *cls* the layer states, by Python name.

    Every serialized field but ``id`` and ``type``, less the AS2 fields a
    :class:`CoreObject` subclass inherits unchanged.
    """
    inherited = CoreObject.model_fields if issubclass(cls, CoreObject) else {}
    for name, info in sync.serialized_fields(cls):
        if sync.wire_name(name, info) in KEYWORDS:
            continue
        parent = inherited.get(name)
        if (
            parent is not None
            and isinstance(info, FieldInfo)
            and info.annotation == parent.annotation
        ):
            continue
        yield name, info


__all__ = [
    "KEYWORDS",
    "as2_typed_core_models",
    "class_node",
    "domain_object_classes",
    "is_untyped",
    "stated_fields",
]
