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

"""The ``Create(CaseProposal)`` envelope carries its proposer inline (CP-01-010).

The CASE_MANAGER reads the CASE_OWNER's actor default only from the profile
the Create carries as its ``actor``.  These tests pin the three parse-edge
refusals, the extractor handing that profile to core, and the factory that
builds the envelope on the sending side.
"""

from datetime import timedelta
from typing import Any

import pytest

from test.support.objects import authored_at, make
from vultron.core.models.actor import CoreActor, VultronOrganization
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.errors import VultronActivityConstructionError
from vultron.semantic_registry import extract_event
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories.case import create_case_proposal_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal

_VENDOR = "https://example.org/actors/vendor"
_OTHER = "https://example.org/actors/other"
_CASE_ACTOR = "https://example.org/actors/case-actor"
_REPORT = "https://example.org/reports/r-001"
_PUBLISHED = "2026-03-04T05:06:07+00:00"


def _policy(actor_id: str) -> dict[str, Any]:
    return {
        "type": "EmbargoPolicy",
        "published": _PUBLISHED,
        "id": f"{actor_id}/embargo-policy",
        "attributedTo": actor_id,
        "preferredDuration": "P45D",
    }


def _body(actor: object, attributed_to: str = _VENDOR) -> dict[str, Any]:
    return {
        "type": "Create",
        "id": "https://example.org/activities/create-proposal-1",
        "actor": actor,
        "published": _PUBLISHED,
        "to": [_CASE_ACTOR],
        "object": {
            "type": "CaseProposal",
            "published": _PUBLISHED,
            "id": "https://example.org/proposals/p-001",
            "attributedTo": attributed_to,
            "object": _REPORT,
            "target": _CASE_ACTOR,
        },
    }


def _profile(
    actor_id: str = _VENDOR, policy_of: str | None = None
) -> dict[str, Any]:
    profile: dict[str, Any] = {"type": "Organization", "id": actor_id}
    if policy_of is not None:
        profile["embargoPolicy"] = _policy(policy_of)
    return profile


@pytest.mark.spec("CP-01-010")
def test_an_inline_profile_with_its_own_policy_parses() -> None:
    activity = parse_activity(_body(_profile(policy_of=_VENDOR)))

    assert isinstance(activity.actor, CoreActor)
    assert activity.actor.embargo_policy is not None
    assert activity.actor.embargo_policy.preferred_duration == timedelta(
        days=45
    )


@pytest.mark.spec("CP-01-015")
def test_an_actor_named_by_a_link_is_refused() -> None:
    with pytest.raises(
        VultronParseValidationError, match=r"(?s)Link reference.*CP-01-015"
    ):
        parse_activity(_body({"type": "Link", "href": _VENDOR}))


@pytest.mark.spec("CP-01-009")
def test_the_proposers_bare_id_parses_for_the_inbox_to_dereference() -> None:
    """A bare id naming the proposer is the profile by reference."""
    activity = parse_activity(_body(_VENDOR))

    assert activity.actor == _VENDOR


@pytest.mark.spec("CP-01-009")
@pytest.mark.spec("CP-01-015")
def test_a_bare_id_naming_someone_else_is_refused() -> None:
    with pytest.raises(
        VultronParseValidationError, match=r"(?s)attributedTo.*CP-01-015"
    ):
        parse_activity(_body(_OTHER))


@pytest.mark.spec("CP-01-009")
def test_the_extractor_hands_the_proposers_bare_id_to_core() -> None:
    """Core gets the normalised id, for the inbox to dereference."""
    event = extract_event(parse_activity(_body(f"{_VENDOR}/")))

    assert getattr(event, "proposer_profile", None) == _VENDOR


@pytest.mark.spec("CP-01-010")
@pytest.mark.parametrize("actor_type", ["Object", "Actor"])
def test_an_inline_non_profile_object_is_refused_as_not_a_profile(
    actor_type: str,
) -> None:
    """An inline object that is not a Vultron actor is not a reference."""
    with pytest.raises(
        VultronParseValidationError, match="not an actor profile"
    ) as excinfo:
        parse_activity(_body({"type": actor_type, "id": _VENDOR}))

    assert "reference" not in str(excinfo.value)


@pytest.mark.spec("CP-01-010")
def test_an_untyped_inline_actor_is_refused_as_not_a_profile() -> None:
    """``{"id": ...}`` is not the proposer's full profile."""
    with pytest.raises(VultronParseValidationError, match="no actor type"):
        parse_activity(_body({"id": _VENDOR}))


@pytest.mark.spec("CP-01-010")
def test_a_profile_that_is_not_the_proposers_is_refused() -> None:
    with pytest.raises(VultronParseValidationError, match="attributedTo"):
        parse_activity(_body(_profile(_OTHER, policy_of=_OTHER)))


@pytest.mark.spec("CP-01-010")
@pytest.mark.spec("EP-01-001")
def test_a_profile_carrying_another_actors_policy_is_refused() -> None:
    with pytest.raises(
        VultronParseValidationError, match=r"embargoPolicy\.attributedTo"
    ):
        parse_activity(_body(_profile(policy_of=_OTHER)))


@pytest.mark.spec("CP-01-010")
def test_a_create_of_something_else_may_name_its_actor_by_uri() -> None:
    """Only the CaseProposal envelope needs the inline profile."""
    body = _body(_VENDOR)
    body["object"] = {
        "type": "Note",
        "published": _PUBLISHED,
        "id": "https://example.org/notes/n-1",
        "content": "hello",
    }

    assert parse_activity(body).actor is not None


@pytest.mark.spec("CP-01-010")
def test_the_extractor_hands_the_inline_profile_to_core() -> None:
    activity = parse_activity(_body(_profile(policy_of=_VENDOR)))

    event = extract_event(activity)

    profile = getattr(event, "proposer_profile", None)
    assert isinstance(profile, CoreActor)
    assert profile.id_ == _VENDOR
    assert profile.embargo_policy is not None
    assert profile.embargo_policy.attributed_to == _VENDOR


def _proposal(attributed_to: str = _VENDOR) -> as_CaseProposal:
    return make(
        as_CaseProposal,
        id_="https://example.org/proposals/p-002",
        attributed_to=attributed_to,
        object_=_REPORT,
        target=_CASE_ACTOR,
    )


@pytest.mark.spec("CP-01-010")
def test_the_factory_carries_the_senders_profile_inline() -> None:
    profile = make(
        VultronOrganization,
        id_=_VENDOR,
        embargo_policy=make(
            EmbargoPolicy,
            attributed_to=_VENDOR,
            preferred_duration=timedelta(days=30),
        ),
    )

    activity = create_case_proposal_activity(
        actor=profile, proposal=_proposal(), to=[_CASE_ACTOR], at=authored_at()
    )

    assert activity.actor == profile


@pytest.mark.spec("CP-01-010")
def test_the_factory_refuses_a_profile_that_is_not_the_proposers() -> None:
    with pytest.raises(VultronActivityConstructionError, match="CP-01-010"):
        create_case_proposal_activity(
            actor=make(VultronOrganization, id_=_OTHER),
            proposal=_proposal(),
            to=[_CASE_ACTOR],
            at=authored_at(),
        )


@pytest.mark.spec("CP-01-010")
def test_the_extractor_refuses_an_actor_that_is_neither_form() -> None:
    """An activity that reached the extractor without the parse edge's check
    is refused there too, so core always gets a profile or an id."""
    activity = parse_activity(_body(_profile(policy_of=_VENDOR)))
    bypassed = activity.model_copy(update={"actor": as_Link(href=_VENDOR)})

    with pytest.raises(VultronParseValidationError, match="neither"):
        extract_event(bypassed)
