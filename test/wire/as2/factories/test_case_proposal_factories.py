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
"""The CASE_MANAGER's answers to a case proposal name the ``Create`` they answer.

``Accept(CaseProposal)`` and ``Reject(CaseProposal)`` carry the proposal, an
object and not an activity, so the answer cannot take ``inReplyTo`` from its
``object``.  The factories take the received ``Create(CaseProposal)``'s id,
and the classes refuse a body without one (RF-08-001, RF-08-002, RF-08-003).
"""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from test.support.objects import authored_at, make, with_times
from vultron.core.models.events.base import MessageSemantics
from vultron.semantic_registry import semantics_to_activity_class
from vultron.wire.as2.factories import (
    VultronActivityConstructionError,
    accept_case_proposal_activity,
    reject_case_proposal_activity,
)
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_MANAGER = "https://example.org/actors/case-actor"
_OWNER = "https://example.org/actors/vendor"
_CREATE = "https://example.org/activities/create-case-proposal-1"

#: Each answer's class is read from the registry, not imported, so the test
#: also pins the class each entry coerces stored rows to (AF-05-001).
_CLASSES = semantics_to_activity_class()
_FACTORIES = [
    pytest.param(
        accept_case_proposal_activity,
        _CLASSES[MessageSemantics.ACCEPT_CASE_PROPOSAL],
        id="accept",
    ),
    pytest.param(
        reject_case_proposal_activity,
        _CLASSES[MessageSemantics.REJECT_CASE_PROPOSAL],
        id="reject",
    ),
]


def _proposal() -> as_CaseProposal:
    return make(
        as_CaseProposal,
        attributed_to=_OWNER,
        object_=make(
            as_VulnerabilityReport,
            id_="https://example.org/reports/r-1",
            attributed_to="https://example.org/actors/finder",
        ),
        target=_MANAGER,
    )


@pytest.mark.spec("RF-08-001")
@pytest.mark.spec("CP-05-003")
@pytest.mark.spec("CP-05-004")
@pytest.mark.parametrize(("factory", "cls"), _FACTORIES)
def test_the_answer_names_the_create_it_answers(
    factory: Callable[..., Any], cls: type[Any]
) -> None:
    proposal = _proposal()

    answer = factory(
        _MANAGER, proposal, [_OWNER], in_reply_to=_CREATE, at=authored_at()
    )

    assert isinstance(answer, cls)
    assert answer.in_reply_to == _CREATE
    assert answer.object_.id_ == proposal.id_


@pytest.mark.spec("RF-08-003")
@pytest.mark.parametrize(("factory", "cls"), _FACTORIES)
def test_the_factory_refuses_an_empty_in_reply_to(
    factory: Callable[..., Any], cls: type[Any]
) -> None:
    with pytest.raises(VultronActivityConstructionError):
        factory(
            _MANAGER, _proposal(), [_OWNER], in_reply_to="", at=authored_at()
        )


@pytest.mark.spec("RF-08-002")
@pytest.mark.spec("RF-08-003")
@pytest.mark.parametrize(("factory", "cls"), _FACTORIES)
def test_the_class_refuses_a_body_without_in_reply_to(
    factory: Callable[..., Any], cls: type[Any]
) -> None:
    """The class, not the factory, holds the rule: a body read back or built
    any other way is refused for the missing field."""
    body = factory(
        _MANAGER, _proposal(), [_OWNER], in_reply_to=_CREATE, at=authored_at()
    ).model_dump(by_alias=True, mode="json")
    body.pop("inReplyTo")

    with pytest.raises(ValidationError) as exc_info:
        cls.model_validate(with_times(cls, body))

    assert [e["loc"] for e in exc_info.value.errors()] == [("inReplyTo",)]
