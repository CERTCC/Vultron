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
"""How a model is named and judged when its fields are read for the wire.

Shared by the JSON-LD context generator
(:mod:`vultron.metadata.wire_context.sync`) and the ontology's object layer
(:mod:`vultron.metadata.ontology.objects`), so both name a model, judge a
preview's loose form, and decide whether a model's fields are wire keys the
same way (CS-22-001).
"""

from __future__ import annotations

from pydantic import BaseModel


def qualified_name(cls: type) -> str:
    """*cls*'s module and qualified name, the key errors and orders use."""
    return f"{cls.__module__}.{cls.__qualname__}"


def full_form(cls: type[BaseModel]) -> type[BaseModel]:
    """The class a preview's loose form stands for, else *cls*.

    A loose form has its full class's fields and terms (ADR-0217), so it is
    judged as that class.
    """
    return getattr(cls, "full_form", None) or cls


def serializes_its_fields(cls: type[BaseModel]) -> bool:
    """Whether *cls*'s fields reach the wire as its own keys.

    A model with a plain whole-model serializer replaces its fields with one
    value: a case status's ``emState`` dimension serializes as the bare state
    name, so its ``state`` field is never a wire key.
    """
    serializers = cls.__pydantic_decorators__.model_serializers.values()
    return all(s.info.mode != "plain" for s in serializers)


__all__ = ["full_form", "qualified_name", "serializes_its_fields"]
