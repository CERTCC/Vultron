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
"""An object built without an id takes a full-URI one (OID-01-001).

``test_new_object_id.py`` checks the minter itself.  This module checks that
what the codebase builds takes its id from it: every class in the wire
``VOCABULARY`` and the core ``CORE_VOCABULARY``, built with no ``id_``, has
a full-URI id (minted, or derived from its content); and every activity the trigger port
builds, sealed for the outbox, carries a full-URI ``id`` on itself and on
every object it embeds, at any depth.
"""

import json
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import pytest
from pydantic import BaseModel

from test.adapters.driven.trigger_activity_adapter.test_sealed_body_audit import (
    RECIPES,
    _World,
)
from test.support.core_vocab import (
    REQUIRED_CONTENT,
    import_all_core_models,
    minimal_kwargs,
)
from test.support.objects import make
from vultron.core.models.registry import CORE_VOCABULARY
from vultron.wire.as2.vocab.base.registry import VOCABULARY

import_all_core_models()

#: A URI scheme (RFC 3986 § 3.1).
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*")


def _is_full_uri(value: object) -> bool:
    """Whether *value* is an absolute URI: a scheme, and for ``http(s)`` an
    authority, for ``urn`` a namespace and its specific string."""
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    if not _SCHEME.fullmatch(parts.scheme) or ":" not in value:
        return False
    if parts.scheme in {"http", "https"}:
        return bool(parts.netloc)
    if parts.scheme == "urn":
        nid, _, nss = parts.path.partition(":")
        return bool(nid) and bool(nss)
    return bool(parts.path or parts.netloc)


@pytest.mark.parametrize(
    "value",
    [
        "2196cbb2-fb6f-407c-b473-1ed8ae806578",
        "activities/1",
        "/activities/1",
        "https:///no-host",
        "urn:uuid",
        "",
    ],
)
def test_the_check_refuses_a_bare_or_relative_id(value: str) -> None:
    assert not _is_full_uri(value)


def _vocabulary() -> list[Any]:
    entries = [
        pytest.param(cls, id=f"{registry}:{name}")
        for registry, vocabulary in (
            ("wire", VOCABULARY),
            ("core", CORE_VOCABULARY),
        )
        for name, cls in sorted(vocabulary.items())
        if "id_" in cls.model_fields
    ]
    assert entries, "no vocabulary entry carries an id"
    return entries


def _build(cls: type[BaseModel]) -> BaseModel:
    """*cls* built from its least required fields, with no ``id_``."""
    kwargs = minimal_kwargs(cls)
    kwargs.update(REQUIRED_CONTENT.get(cls.__name__, {}))
    kwargs.pop("id_", None)
    return make(cls, **kwargs)


@pytest.mark.spec("OID-01-001")
@pytest.mark.parametrize("cls", _vocabulary())
def test_an_object_built_without_an_id_takes_a_full_uri(
    cls: type[BaseModel],
) -> None:
    id_ = getattr(_build(cls), "id_", None)

    assert _is_full_uri(id_), f"{cls.__name__} took the id {id_!r}"


def _ids(value: object, path: str = "body") -> Iterator[tuple[str, object]]:
    """Every ``id`` an object or activity in *value* carries, with its path."""
    if isinstance(value, dict):
        if "id" in value:
            yield path, value["id"]
        for key, inner in value.items():
            yield from _ids(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from _ids(inner, f"{path}[{index}]")


@pytest.fixture
def world() -> Iterator[_World]:
    world = _World()
    yield world
    world.close()


@pytest.mark.spec("OID-01-001")
@pytest.mark.parametrize("method", sorted(RECIPES))
def test_every_id_in_a_sealed_activity_is_a_full_uri(
    world: _World, method: str
) -> None:
    result: Any = RECIPES[method](world)
    activity_id = result[0] if isinstance(result, tuple) else result
    _store, sealed = world.sealed_by(activity_id)
    body: dict[str, Any] = json.loads(sealed.body)

    ids = list(_ids(body))
    assert ("body", activity_id) in ids
    bad = [(path, id_) for path, id_ in ids if not _is_full_uri(id_)]
    assert not bad, f"{method} sealed ids not in full URI form: {bad}"
