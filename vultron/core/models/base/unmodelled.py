#!/usr/bin/env python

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

"""The slot a core object keeps an object core does not model in.

:data:`UnmodelledObject` admits only a model another layer already built (an
AS2 ``Link``, a case stub), and :func:`unmodelled_object_fields` names the
fields that may hold one, so a reader rebuilding a stored row builds that
value as its own class first.  Split out of ``core_object`` (#7026);
``core_object`` re-exports both names.
"""

from typing import Annotated, TypeAlias, get_args, get_origin

from pydantic import BaseModel, PlainValidator, SerializeAsAny


def _require_built_object(value: object) -> BaseModel:
    """Admit *value* only if it is an object another layer already built."""
    if isinstance(value, BaseModel):
        return value
    raise ValueError(
        "an AS2 reference must be an embedded object or a non-blank IRI"
    )


#: An embedded object of a class core does not model (an AS2 ``Link``, a case
#: stub, a case reference), held as the wire layer built it.  Core cannot name
#: those classes (ARCH-01-001), yet the parse edge must keep one in a core
#: object until its placement check names the fault (MV-10-002, AKM-03-004).
#: Only a built model passes; a raw mapping must validate as a ``CoreObject``.
#: ``SerializeAsAny`` dumps it by its own class, not as a bare ``BaseModel``.
UnmodelledObject: TypeAlias = Annotated[
    SerializeAsAny[BaseModel], PlainValidator(_require_built_object)
]


def _holds_unmodelled_object(annotation: object) -> bool:
    """Return whether *annotation* admits an :data:`UnmodelledObject`."""
    if get_origin(annotation) is Annotated and any(
        isinstance(meta, PlainValidator) and meta.func is _require_built_object
        for meta in getattr(annotation, "__metadata__", ())
    ):
        return True
    return any(_holds_unmodelled_object(arg) for arg in get_args(annotation))


def unmodelled_object_fields(cls: type[BaseModel]) -> frozenset[str]:
    """Fields of *cls* that may hold an object core does not model.

    A reader that rebuilds a stored row must build such a value as its own
    class first: its stored mapping (a Link's ``href``, say) is not a
    ``CoreObject``, and the slot admits only a built model.
    """
    return frozenset(
        name
        for name, field in cls.model_fields.items()
        if _holds_unmodelled_object(field.annotation)
    )
