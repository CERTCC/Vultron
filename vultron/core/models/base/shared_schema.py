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

"""One compiled validator and serializer per model, shared by every field (ADR-0233).

pydantic-core lets a field typed as a model call that model's own compiled
validator and serializer (its "prebuilt" reuse), except for a model whose
compiled root is an ``after`` or ``wrap`` model validator, or a ``wrap``
model serializer.  For those it compiles a private copy of the model's whole
schema into every enclosing class, because reusing a root that wraps the
model's code under the enclosing class's own copy of the same wrapper would
run the wrapper twice.

:func:`shared_model_core_schema` is the ``__get_pydantic_core_schema__`` of
the two Vultron roots, :class:`~vultron.core.models.base.CoreRecord` and
``as_Base``.  It does two things:

- **When the model itself is built**, it places the model's schema behind a
  ``definition-ref`` root.  The reference validates and serializes exactly as
  the schema it points to, passing the validation state (union scoring,
  ``strict``, ``from_attributes``, context, error locations) straight through,
  but it is not a function root, so pydantic-core accepts the compiled model
  for reuse (ARCH-26-001, ARCH-26-002).
- **When a field is typed as a built model**, it returns a ``model`` schema
  with no wrapper and no serializer of its own, which pydantic-core resolves
  to the model's own compiled validator and serializer.  The wrapper runs
  once, inside the model's own code (ARCH-26-003).  The field's JSON schema is
  the model's own, generated from the model's schema (ADR-0181).  A model
  not yet built (``defer_build``, #6958) is built first, so the order in
  which classes are first used does not decide whether they share.

A subclass that overrides ``__get_pydantic_core_schema__`` keeps the sharing
by returning ``super().__get_pydantic_core_schema__(source, handler)``, which
is this hook.  Returning ``handler(source)`` alone is pydantic's own path, so
the class's own schema and every field typed as it compile a copy again.

The hook relies on pydantic behaviour that is not public API, which a
pydantic upgrade must re-check (ADR-0233):

- pydantic-core reuses a complete class's ``__pydantic_validator__`` and
  ``__pydantic_serializer__`` for a ``model`` schema naming it, and refuses
  only a function root (``prebuilt.rs``);
- a ``definition-ref`` carrying metadata is kept, not inlined, when pydantic
  cleans a schema;
- ``pydantic_js_functions`` metadata replaces a node's JSON schema;
- ``model_rebuild(_parent_namespace_depth=0)`` resolves names from the
  namespace stored at class creation.
"""

from contextvars import ContextVar
from typing import Any, cast

from pydantic import BaseModel, GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, core_schema

#: Metadata key on the ``definition-ref`` root of a model whose schema the
#: hook placed behind a reference.  Its presence also keeps pydantic from
#: inlining that reference when it cleans the schema.
SHARED_ROOT_KEY = "vultron_shared_model_root"

#: The classes whose own schema is being generated in this context, so a
#: field typed as one of them (a cycle) is not built again from within.
_BUILDING: ContextVar[frozenset[type[BaseModel]]] = ContextVar(
    "_BUILDING", default=frozenset()
)

#: Root schema types pydantic-core refuses to reuse a compiled model under.
FUNCTION_ROOTS = frozenset({"function-after", "function-wrap"})


def blocks_reuse(schema: CoreSchema) -> bool:
    """Whether pydantic-core would refuse to reuse a model compiled from *schema*.

    True for an ``after`` or ``wrap`` model-validator root, and for a ``model``
    root carrying a ``wrap`` model serializer.
    """
    if schema["type"] in FUNCTION_ROOTS:
        return True
    serialization = cast(dict[str, Any], schema).get("serialization")
    return bool(serialization) and serialization.get("type") == "function-wrap"


def shared_root_ref(cls: type[BaseModel]) -> str | None:
    """The model reference behind *cls*'s shared root, or ``None``.

    ``None`` when *cls* is not built, or when its compiled root is one
    pydantic-core reuses without help (it then shares natively).
    """
    if not cls.__dict__.get("__pydantic_complete__"):
        return None
    own = cls.__dict__.get("__pydantic_core_schema__")
    if not isinstance(own, dict) or own.get("type") != "definitions":
        return None
    root = own["schema"]
    if root.get("type") != "definition-ref":
        return None
    if not root.get("metadata", {}).get(SHARED_ROOT_KEY):
        return None
    return root["schema_ref"]


#: Schema types that wrap one inner schema under ``schema``: model validators
#: around a ``model`` node, and around its ``model-fields``.
_FUNCTION_WRAPPERS = frozenset(
    {"function-after", "function-before", "function-wrap"}
)


def _unwrap(schema: dict[str, Any]) -> dict[str, Any]:
    """*schema* under its function wrappers and its default."""
    while schema.get("type") in _FUNCTION_WRAPPERS or schema.get("type") == (
        "default"
    ):
        schema = schema["schema"]
    return schema


def _is_tag(schema: dict[str, Any]) -> bool:
    """Whether *schema* is one pydantic reads discriminator values from.

    That is a ``Literal``, ``None``, or a union of them, under any function
    wrappers and a default: the shapes pydantic's discriminated-union
    inference accepts.  None of them holds a reference.
    """
    schema = _unwrap(schema)
    if schema.get("type") in ("literal", "none"):
        return True
    if schema.get("type") == "union":
        return all(
            _is_tag(choice[0] if isinstance(choice, tuple) else choice)
            for choice in schema["choices"]
        )
    return False


def _tag_fields(own: dict[str, Any], ref: str) -> dict[str, Any]:
    """The fields of the model *ref* names in *own* that can discriminate.

    A discriminated union reads each member's discriminator values from the
    member's ``model-fields`` schema, so the field schema keeps the fields
    that can be one (:func:`_is_tag`).  Such a schema holds no reference, so
    carrying it pulls none of the model's definitions into the enclosing
    class.
    """
    definitions = {d["ref"]: d for d in own["definitions"] if "ref" in d}
    model = _unwrap(definitions[ref])
    fields = _unwrap(model["schema"]) if model.get("type") == "model" else {}
    if fields.get("type") != "model-fields":
        return {}
    return {
        name: field
        for name, field in fields["fields"].items()
        if _is_tag(field["schema"])
    }


def _refuse_unshared(value: object, *_: object) -> object:
    """Refuse a field schema compiled without its model's own code.

    pydantic-core compiles the inner schema of :func:`_field_schema` only when
    it builds without reusing compiled models (``model_rebuild(force=True)``,
    unpickling a validator).  The inner schema carries only the discriminator
    fields, so it would validate and dump the model wrongly; refusing makes
    that loud.
    """
    raise RuntimeError(
        "a field typed as a shared Vultron model was compiled without the "
        "model's own validator (ADR-0233); rebuild without force=True"
    )


class _OwnJsonSchema:
    """A field's JSON schema: the model's own, its definitions then its reference.

    A class rather than a closure, so a validator holding it still pickles.
    """

    def __init__(self, cls: type[BaseModel]) -> None:
        self.cls = cls

    def __call__(
        self, _schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return handler(cast(CoreSchema, self.cls.__pydantic_core_schema__))


def _field_schema(cls: type[BaseModel], ref: str) -> CoreSchema:
    """A field schema that resolves to *cls*'s own compiled code.

    pydantic-core reuses a built model's validator and serializer for a
    ``model`` schema naming it before it reads the inner schema, so the inner
    schema is never compiled, and the model's own wrappers run once, inside
    its own code.  The inner schema keeps only what pydantic reads without
    compiling: the fields a discriminated union reads its tags from.  The
    JSON schema is the model's own, and the reference keeps one entry for
    several fields of the type.
    """
    own = cast(dict[str, Any], cls.__pydantic_core_schema__)
    inner = core_schema.with_info_before_validator_function(
        _refuse_unshared,
        core_schema.model_fields_schema(_tag_fields(own, ref)),
        serialization=core_schema.plain_serializer_function_ser_schema(
            _refuse_unshared, info_arg=True
        ),
    )
    return core_schema.model_schema(
        cls,
        inner,
        ref=ref,
        metadata={"pydantic_js_functions": [_OwnJsonSchema(cls)]},
    )


def _build_for_field(cls: type[BaseModel]) -> None:
    """Build *cls*, not yet built, so a field typed as it can share its code.

    A class with ``defer_build`` (#6958) is built the first time it is used;
    a field typed as it is such a use.  A class that cannot be built yet (an
    unresolved forward reference) stays unbuilt, and the field compiles a
    copy as pydantic does.  A class whose own build is in progress is left
    to pydantic, which resolves the cycle by reference.
    """
    if cls in _BUILDING.get():
        return
    # Depth 0: resolve names from the namespace stored at class creation,
    # not from this module's frame.
    cls.model_rebuild(raise_errors=False, _parent_namespace_depth=0)


def _own_schema(
    cls: type[BaseModel], handler: GetCoreSchemaHandler
) -> CoreSchema:
    """*cls*'s own schema, behind a reusable root when pydantic would refuse it."""
    building = _BUILDING.get()
    token = _BUILDING.set(building | {cls})
    try:
        schema = handler(cls)
    finally:
        _BUILDING.reset(token)
    ref = cast(dict[str, Any], schema).get("ref")
    if ref is None or not blocks_reuse(schema):
        return schema
    root = core_schema.definition_reference_schema(
        ref, metadata={SHARED_ROOT_KEY: True}
    )
    return core_schema.definitions_schema(root, [schema])


def shared_model_core_schema(
    cls: type[BaseModel], source: object, handler: GetCoreSchemaHandler
) -> CoreSchema:
    """``__get_pydantic_core_schema__`` sharing *cls*'s compiled code (ADR-0233).

    A schema asked for with no enclosing field is *cls*'s own build (or a
    ``TypeAdapter`` of it); one asked for within a field is the field's.
    Never calls ``BaseModel.__get_pydantic_core_schema__``, which is
    deprecated since pydantic 2.11 and warns.
    """
    if source is not cls:
        return handler(source)
    in_field = handler.field_name is not None
    if in_field and not cls.__dict__.get("__pydantic_complete__"):
        _build_for_field(cls)
    ref = shared_root_ref(cls)
    if ref is not None:
        return _field_schema(cls, ref)
    if cls.__dict__.get("__pydantic_complete__"):
        return handler(source)
    return _own_schema(cls, handler)
