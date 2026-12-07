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
"""The case-scoped RM shorthands `RD` and `RA` (MSM-01-004, MSM-01-005).

`RD` (Report/Case Deferred) has the semantic type `DEFER_CASE` and travels
as `Ignore(VulnerabilityCase)`; `RA` (Report/Case Accepted) has the semantic
type `ENGAGE_CASE` and travels as `Join(VulnerabilityCase)`.  Each test
checks both halves: the registry names the shorthand on that semantic type
alone, and the RM factory's activity has that wire form and is classified
back to that semantic type, received as delivered.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest

from test.support.objects import authored_at
from test.support.received import received_event
from vultron.core.models.events import MessageSemantics
from vultron.semantic_registry import (
    SEMANTIC_REGISTRY,
    find_matching_semantics,
)
from vultron.semantic_registry._occasion import ProtocolShorthand
from vultron.wire.as2.factories.case.rm import (
    rm_defer_case_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

_CASE_ID = "https://example.org/cases/case-01"
_ACTOR_ID = "https://example.org/actors/vendor"
_CASE_MANAGER_ID = "https://example.org/actors/case-actor"

_Factory = Callable[..., as_Activity]


def _semantics_naming(shorthand: ProtocolShorthand) -> set[MessageSemantics]:
    """Every semantic type with an occasion that carries *shorthand*."""
    return {
        entry.semantics
        for entry in SEMANTIC_REGISTRY
        for occasion in entry.occasions
        if occasion.shorthand is shorthand
    }


def _built(factory: _Factory) -> as_Activity:
    at: datetime = authored_at()
    kwargs: dict[str, Any] = {
        "actor": _ACTOR_ID,
        "to": [_CASE_MANAGER_ID],
        "context": _CASE_ID,
        "at": at,
    }
    return factory(_CASE_ID, **kwargs)


@pytest.mark.parametrize(
    ("shorthand", "semantics", "factory", "wire_type"),
    [
        pytest.param(
            ProtocolShorthand.RD,
            MessageSemantics.DEFER_CASE,
            rm_defer_case_activity,
            "Ignore",
            id="RD",
            marks=pytest.mark.spec("MSM-01-004"),
        ),
        pytest.param(
            ProtocolShorthand.RA,
            MessageSemantics.ENGAGE_CASE,
            rm_engage_case_activity,
            "Join",
            id="RA",
            marks=pytest.mark.spec("MSM-01-005"),
        ),
    ],
)
class TestCaseScopedRmShorthands:
    def test_the_shorthand_has_that_semantic_type_only(
        self,
        shorthand: ProtocolShorthand,
        semantics: MessageSemantics,
        factory: _Factory,
        wire_type: str,
    ) -> None:
        assert _semantics_naming(shorthand) == {semantics}

    def test_its_wire_form_is_the_verb_over_the_case(
        self,
        shorthand: ProtocolShorthand,
        semantics: MessageSemantics,
        factory: _Factory,
        wire_type: str,
    ) -> None:
        body = _built(factory).model_dump(
            by_alias=True, mode="json", exclude_none=True
        )

        assert body["type"] == wire_type
        assert body["object"]["type"] == "VulnerabilityCase"
        assert body["object"]["id"] == _CASE_ID

    def test_the_wire_form_is_received_as_that_semantic_type(
        self,
        shorthand: ProtocolShorthand,
        semantics: MessageSemantics,
        factory: _Factory,
        wire_type: str,
    ) -> None:
        activity = _built(factory)

        assert find_matching_semantics(activity) is semantics
        assert received_event(activity).semantic_type is semantics
