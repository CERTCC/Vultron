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
"""
Unit tests for vultron.wire.as2.factories.embargo.

Spec coverage:
- AF-01-002: Factory functions return plain AS2 base types.
- AF-01-003: Explicit, domain-typed parameters for protocol-significant fields.
- AF-04-001: Factory functions wrap ValidationError in
  VultronActivityConstructionError.
- AF-02-003: All factory functions re-exported from factories/__init__.py.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from pydantic import ValidationError

from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from test.support.signing import resigned
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    EndTimeReachedCause,
    FixDeployedCause,
    FixReadyCause,
    OtherCause,
    TerminationCause,
    ThreatSignal,
    ThreatSignalCause,
)
from vultron.core.models.received_activity_view import ReceivedActivityView
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories import (
    VultronActivityConstructionError,
    activate_embargo_activity,
    announce_embargo_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    em_reject_embargo_activity,
    em_undo_embargo_invite_activity,
    reject_embargo_proposal_activity,
    terminate_embargo_activity,
    withdraw_from_embargo_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Announce,
    as_Invite,
    as_Leave,
    as_Reject,
    as_Undo,
    as_Update,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_ACTOR_URI = "https://example.org/actors/alice"
_CASE_URI = "https://example.org/cases/case-001"
# The sending act's instant, which a deadline is measured from (ADR-0176).
_PUBLISHED = datetime.now(tz=UTC)


@pytest.fixture
def sample_embargo() -> as_EmbargoEvent:
    return make(as_EmbargoEvent, context=_CASE_URI, end_time=days_from_now(45))


@pytest.fixture
def sample_proposal(sample_embargo: EmbargoEvent) -> as_Invite:
    """EmProposeEmbargoActivity — used for Accept/Reject tests."""
    return em_propose_embargo_activity(
        embargo=sample_embargo,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=authored_at(),
    )


# ---------------------------------------------------------------------------
# em_propose_embargo_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-05-005")
@pytest.mark.spec("MSM-02-001")
def test_em_propose_embargo_returns_invite(
    sample_embargo: EmbargoEvent,
) -> None:
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=authored_at(),
    )
    assert isinstance(result, as_Invite)


def test_em_propose_embargo_object_is_embargo(
    sample_embargo: EmbargoEvent,
) -> None:
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.object_ == sample_embargo


def test_em_propose_embargo_context_is_set(
    sample_embargo: EmbargoEvent,
) -> None:
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.context == _CASE_URI


_INVITEE_URI = "https://example.org/actors/bob"


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("VAM-05-005")
def test_an_embargo_invite_names_its_invitee_in_target(
    sample_embargo: EmbargoEvent,
) -> None:
    """The Invite's ``target`` is the one actor it is addressed to (ADR-0205)."""
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        to=[_INVITEE_URI],
        at=authored_at(),
    )
    assert result.target == _INVITEE_URI
    assert result.to == [_INVITEE_URI]
    wire = result.model_dump(by_alias=True, exclude_none=True)
    assert wire["target"] == _INVITEE_URI


@pytest.mark.spec("EP-09-010")
def test_two_spellings_of_one_invitee_are_one_target(
    sample_embargo: EmbargoEvent,
) -> None:
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        to=[_INVITEE_URI, _INVITEE_URI + "/"],
        at=authored_at(),
    )
    assert result.target == _INVITEE_URI


def test_an_unaddressed_embargo_invite_has_no_target(
    sample_embargo: EmbargoEvent,
) -> None:
    result = em_propose_embargo_activity(
        embargo=sample_embargo, actor=_ACTOR_URI, at=authored_at()
    )
    assert result.target is None


@pytest.mark.spec("EP-09-010")
def test_an_embargo_invite_to_several_actors_is_refused(
    sample_embargo: EmbargoEvent,
) -> None:
    """An embargo Invite names one invitee, so it has one recipient."""
    with pytest.raises(VultronActivityConstructionError, match="names 2"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            actor=_ACTOR_URI,
            to=[_INVITEE_URI, "https://example.org/actors/carol"],
            at=authored_at(),
        )


def test_an_embargo_invite_target_is_not_the_callers_to_give(
    sample_embargo: EmbargoEvent,
) -> None:
    """``target`` is derived from ``to``, so the two cannot disagree."""
    with pytest.raises(VultronActivityConstructionError, match="target"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            actor=_ACTOR_URI,
            to=[_INVITEE_URI],
            target="https://example.org/actors/carol",
            at=authored_at(),
        )


def test_one_recipient_given_alone_or_as_an_object_is_the_target(
    sample_embargo: EmbargoEvent,
) -> None:
    """``to`` may name its recipient bare or as an object (AS2 allows both)."""
    from vultron.wire.as2.vocab.base.objects.actors import as_Person

    bare = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        to=_INVITEE_URI,
        at=authored_at(),
    )
    inline = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        to=[make(as_Person, id_=_INVITEE_URI)],
        at=authored_at(),
    )
    assert bare.target == _INVITEE_URI
    assert inline.target == _INVITEE_URI


@pytest.mark.spec("EP-09-010")
def test_an_invite_addressed_to_nobody_names_the_invitee_it_is_given(
    sample_embargo: EmbargoEvent,
) -> None:
    """The CASE_MANAGER's own ledgered proposal names it in ``target``."""
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.target == _ACTOR_URI
    assert result.to is None


def test_an_invitee_that_is_the_recipient_is_accepted(
    sample_embargo: EmbargoEvent,
) -> None:
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        to=[_INVITEE_URI],
        invitee=_INVITEE_URI + "/",
        at=authored_at(),
    )
    assert result.target == _INVITEE_URI


def test_an_invitee_other_than_the_recipient_is_refused(
    sample_embargo: EmbargoEvent,
) -> None:
    with pytest.raises(VultronActivityConstructionError, match="invitee"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            actor=_ACTOR_URI,
            to=[_INVITEE_URI],
            invitee="https://example.org/actors/carol",
            at=authored_at(),
        )


@pytest.mark.spec("AF-04-001")
def test_em_propose_embargo_invalid_raises(
    sample_embargo: EmbargoEvent,
) -> None:
    # No actor: the wire class's ValidationError is wrapped.
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        em_propose_embargo_activity(embargo=sample_embargo, at=authored_at())
    assert exc_info.value.__cause__ is not None


@pytest.mark.spec("VAM-01-016")
def test_em_propose_embargo_refuses_terms_by_uri() -> None:
    """This codebase sends the terms inline, though a received Invite may
    name them by URI (ADR-0123)."""
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        em_propose_embargo_activity(
            embargo="https://example.org/embargoes/1",  # type: ignore[arg-type]
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
            at=authored_at(),
        )
    assert "EmbargoEvent" in str(exc_info.value)


# ---------------------------------------------------------------------------
# em_propose_embargo_activity — RSVP deadline (AC-1, AC-4; issue #2211)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-28-001")
@pytest.mark.spec("CM-28-017")
def test_em_propose_embargo_rsvp_deadline_sets_end_time(
    sample_embargo: EmbargoEvent,
) -> None:
    """AC-1: rsvp_deadline is placed on activity-level end_time."""
    deadline = datetime.now(tz=UTC) + timedelta(days=5)
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        rsvp_deadline=deadline,
        at=_PUBLISHED,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
    )
    assert result.end_time == deadline


@pytest.mark.spec("CM-28-001")
@pytest.mark.spec("CM-28-017")
def test_em_propose_embargo_no_rsvp_deadline_end_time_is_none(
    sample_embargo: EmbargoEvent,
) -> None:
    """AC-7 (absent): no rsvp_deadline → end_time not set on activity."""
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.end_time is None


@pytest.mark.spec("EP-07-002")
def test_em_propose_embargo_rsvp_below_min_window_raises(
    sample_embargo: EmbargoEvent,
) -> None:
    """AC-4: deadline below minimum window raises VultronActivityConstructionError."""
    deadline = datetime.now(tz=UTC) + timedelta(hours=1)
    with pytest.raises(VultronActivityConstructionError, match="minimum"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            rsvp_deadline=deadline,
            at=_PUBLISHED,
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


@pytest.mark.spec("EP-07-002")
def test_em_propose_embargo_naive_deadline_raises(
    sample_embargo: EmbargoEvent,
) -> None:
    """AC-3 (outbound): naive rsvp_deadline raises VultronActivityConstructionError."""
    naive_deadline = datetime.now() + timedelta(days=5)  # noqa: DTZ005 — deliberately naive
    with pytest.raises(
        VultronActivityConstructionError, match="timezone-aware"
    ):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            rsvp_deadline=naive_deadline,
            at=_PUBLISHED,
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


@pytest.mark.spec("EP-07-002")
def test_em_propose_embargo_custom_min_window_respected(
    sample_embargo: EmbargoEvent,
) -> None:
    """AC-4: custom min_rsvp_window is enforced."""
    deadline = datetime.now(tz=UTC) + timedelta(hours=25)
    with pytest.raises(VultronActivityConstructionError, match="minimum"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            rsvp_deadline=deadline,
            at=_PUBLISHED,
            min_rsvp_window=timedelta(days=2),
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


@pytest.mark.spec("EP-07-002")
def test_em_propose_embargo_rsvp_deadline_overrides_caller_end_time(
    sample_embargo: EmbargoEvent,
) -> None:
    """rsvp_deadline is authoritative when both it and end_time are provided."""
    rsvp = datetime.now(tz=UTC) + timedelta(days=5)
    raw_end_time = datetime.now(tz=UTC) + timedelta(days=10)
    result = em_propose_embargo_activity(
        embargo=sample_embargo,
        rsvp_deadline=rsvp,
        at=_PUBLISHED,
        end_time=raw_end_time,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
    )
    assert result.end_time == rsvp


@pytest.mark.spec("EP-07-006")
def test_em_propose_embargo_deadline_after_embargo_end_raises() -> None:
    """The sender refuses a deadline the receiver would clamp down."""
    embargo = make(
        as_EmbargoEvent,
        context=_CASE_URI,
        end_time=datetime.now(tz=UTC) + timedelta(days=10),
    )
    with pytest.raises(VultronActivityConstructionError, match="EP-07-006"):
        em_propose_embargo_activity(
            embargo=embargo,
            rsvp_deadline=embargo.end_time + timedelta(seconds=1),
            at=_PUBLISHED,
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


@pytest.mark.spec("EP-07-002")
@pytest.mark.spec("EP-07-006")
def test_em_propose_embargo_minimum_is_remaining_embargo_when_shorter() -> (
    None
):
    """Two days left: a deadline at the embargo's end is not below minimum."""
    embargo = make(
        as_EmbargoEvent,
        context=_CASE_URI,
        end_time=datetime.now(tz=UTC) + timedelta(days=2),
    )
    result = em_propose_embargo_activity(
        embargo=embargo,
        rsvp_deadline=embargo.end_time,
        at=_PUBLISHED,
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
    )
    assert result.end_time == embargo.end_time


@pytest.mark.spec("EP-07-002")
def test_em_propose_embargo_minimum_measured_from_published(
    sample_embargo: EmbargoEvent,
) -> None:
    """The 72 h minimum runs from the invite's ``published`` time."""
    published = datetime.now(tz=UTC) + timedelta(days=1)
    with pytest.raises(VultronActivityConstructionError, match="minimum"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            rsvp_deadline=published + timedelta(hours=71),
            at=published,
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


@pytest.mark.spec("CS-13-002")
@pytest.mark.spec("EP-07-002")
def test_em_propose_embargo_published_is_the_act_instant(
    sample_embargo: EmbargoEvent,
) -> None:
    """The Invite's ``published`` is *at*, the instant its window runs from."""
    at = datetime.now(tz=UTC)
    invite = em_propose_embargo_activity(
        embargo=sample_embargo,
        rsvp_deadline=at + timedelta(days=5),
        actor=_ACTOR_URI,
        invitee=_ACTOR_URI,
        at=at,
    )
    assert invite.published == at


@pytest.mark.spec("EP-07-002")
@pytest.mark.spec("CS-13-001")
def test_em_propose_embargo_naive_published_datetime_is_read_as_utc(
    sample_embargo: EmbargoEvent,
) -> None:
    """A naive ``published`` datetime object is normalised at this edge.

    ``resolve_rsvp_deadline`` no longer guards its inputs (#3784), so the one
    input not read from a validated object is normalised here — the result
    is the EP-07-002 refusal, not a ``TypeError`` from comparing naive and
    aware values.
    """
    published = (datetime.now(tz=UTC) + timedelta(days=1)).replace(tzinfo=None)
    with pytest.raises(VultronActivityConstructionError, match="minimum"):
        em_propose_embargo_activity(
            embargo=sample_embargo,
            rsvp_deadline=published.replace(tzinfo=UTC) + timedelta(hours=71),
            at=published,
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


@pytest.mark.spec("EP-07-006")
def test_em_propose_embargo_naive_embargo_end_is_read_as_utc() -> None:
    """A naive embargo end is compared as UTC, not raised as ``TypeError``."""
    aware_end = datetime.now(tz=UTC) + timedelta(days=10)
    embargo = make(
        as_EmbargoEvent,
        context=_CASE_URI,
        end_time=aware_end.replace(tzinfo=None),
    )
    with pytest.raises(VultronActivityConstructionError, match="EP-07-006"):
        em_propose_embargo_activity(
            embargo=embargo,
            rsvp_deadline=aware_end + timedelta(seconds=1),
            at=_PUBLISHED,
            actor=_ACTOR_URI,
            invitee=_ACTOR_URI,
        )


# ---------------------------------------------------------------------------
# em_accept_embargo_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-05-006")
def test_em_accept_embargo_returns_accept(sample_proposal: as_Invite) -> None:
    result = em_accept_embargo_activity(
        proposal=sample_proposal, actor=_ACTOR_URI, at=authored_at()
    )
    assert isinstance(result, as_Accept)


def test_em_accept_embargo_object_is_proposal(
    sample_proposal: as_Invite,
) -> None:
    result = em_accept_embargo_activity(
        proposal=sample_proposal, actor=_ACTOR_URI, at=authored_at()
    )
    assert result.object_ == sample_proposal


def test_em_accept_embargo_context_is_set(sample_proposal: as_Invite) -> None:
    result = em_accept_embargo_activity(
        proposal=sample_proposal,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.context == _CASE_URI


@pytest.mark.spec("AF-04-001")
def test_em_accept_embargo_plain_invite_raises(
    sample_embargo: EmbargoEvent,
) -> None:
    """A plain as_Invite (not from em_propose_embargo_activity) must fail."""
    plain_invite = make(as_Invite, actor=_ACTOR_URI, object_=sample_embargo)
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        em_accept_embargo_activity(proposal=plain_invite, at=authored_at())
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# em_reject_embargo_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-05-007")
def test_em_reject_embargo_returns_reject(sample_proposal: as_Invite) -> None:
    result = em_reject_embargo_activity(
        proposal=sample_proposal, actor=_ACTOR_URI, at=authored_at()
    )
    assert isinstance(result, as_Reject)


def test_em_reject_embargo_object_is_proposal(
    sample_proposal: as_Invite,
) -> None:
    result = em_reject_embargo_activity(
        proposal=sample_proposal, actor=_ACTOR_URI, at=authored_at()
    )
    assert result.object_ == sample_proposal


def test_em_reject_embargo_context_is_set(sample_proposal: as_Invite) -> None:
    result = em_reject_embargo_activity(
        proposal=sample_proposal,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.context == _CASE_URI


@pytest.mark.spec("AF-04-001")
def test_em_reject_embargo_plain_invite_raises(
    sample_embargo: EmbargoEvent,
) -> None:
    plain_invite = make(as_Invite, actor=_ACTOR_URI, object_=sample_embargo)
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        em_reject_embargo_activity(proposal=plain_invite, at=authored_at())
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# em_undo_embargo_invite_activity — the CASE_MANAGER withdraws an Invite it
# sent (ADR-0152)
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-05-013")
def test_em_undo_embargo_invite_returns_undo_of_the_invite(
    sample_proposal: as_Invite,
) -> None:
    result = em_undo_embargo_invite_activity(
        invite=sample_proposal,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert isinstance(result, as_Undo)
    assert result.object_ == sample_proposal
    assert result.context == _CASE_URI


@pytest.mark.spec("AF-04-001")
def test_em_undo_embargo_invite_plain_invite_raises(
    sample_embargo: EmbargoEvent,
) -> None:
    plain_invite = make(as_Invite, actor=_ACTOR_URI, object_=sample_embargo)
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        em_undo_embargo_invite_activity(invite=plain_invite, at=authored_at())
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# activate_embargo_activity / reject_embargo_proposal_activity — the case
# owner's decision, Update(EmbargoEvent) setting its status (ADR-0199)
# ---------------------------------------------------------------------------

_OWNER_DECISIONS = [
    pytest.param(
        activate_embargo_activity,
        EmbargoRegisterStatus.ACTIVE,
        id="activate",
    ),
    pytest.param(
        reject_embargo_proposal_activity,
        EmbargoRegisterStatus.REJECTED,
        id="reject",
    ),
]

#: The proposer's own Invite each owner decision names (ADR-0199).
_PROPOSAL_URI = "https://example.org/cases/1/embargo_proposals/1"


@pytest.mark.spec("AF-01-002")
@pytest.mark.parametrize(("factory", "status"), _OWNER_DECISIONS)
def test_owner_decision_returns_an_update(
    factory: Callable[..., Any],
    status: EmbargoRegisterStatus,
    sample_embargo: EmbargoEvent,
) -> None:
    result = factory(
        embargo=sample_embargo,
        in_reply_to=_PROPOSAL_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert isinstance(result, as_Update)


@pytest.mark.spec("VAM-05-008")
@pytest.mark.spec("VAM-05-009")
@pytest.mark.parametrize(("factory", "status"), _OWNER_DECISIONS)
def test_owner_decision_object_is_the_embargo_with_its_status_set(
    factory: Callable[..., Any],
    status: EmbargoRegisterStatus,
    sample_embargo: EmbargoEvent,
) -> None:
    """The object is the EmbargoEvent, its terms kept and its status set.

    Never the Invite that proposed it (ADR-0199).
    """
    result = factory(
        embargo=sample_embargo,
        in_reply_to=_PROPOSAL_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.object_ == sample_embargo.with_register_state(status)
    assert result.object_.status is status
    assert not result.object_.changed_terms(sample_embargo)
    assert not isinstance(result.object_, as_Invite)


@pytest.mark.parametrize(("factory", "status"), _OWNER_DECISIONS)
def test_owner_decision_context_is_the_case(
    factory: Callable[..., Any],
    status: EmbargoRegisterStatus,
    sample_embargo: EmbargoEvent,
) -> None:
    result = factory(
        embargo=sample_embargo,
        in_reply_to=_PROPOSAL_URI,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.context == _CASE_URI
    assert result.target is None


@pytest.mark.spec("RF-08-001")
@pytest.mark.spec("RF-08-003")
@pytest.mark.parametrize(("factory", "status"), _OWNER_DECISIONS)
def test_owner_decision_names_the_proposal(
    factory: Callable[..., Any],
    status: EmbargoRegisterStatus,
    sample_embargo: EmbargoEvent,
) -> None:
    """``inReplyTo`` names the proposal's Invite, and is required (ADR-0199)."""
    result = factory(
        embargo=sample_embargo,
        in_reply_to=_PROPOSAL_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.in_reply_to == _PROPOSAL_URI
    with pytest.raises(VultronActivityConstructionError):
        factory(
            embargo=sample_embargo,
            in_reply_to="",
            actor=_ACTOR_URI,
            at=authored_at(),
        )


@pytest.mark.spec("AF-04-001")
@pytest.mark.parametrize(("factory", "status"), _OWNER_DECISIONS)
def test_owner_decision_invalid_raises(
    factory: Callable[..., Any], status: EmbargoRegisterStatus
) -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        factory(
            embargo="not-an-embargo",
            in_reply_to=_PROPOSAL_URI,
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# withdraw_from_embargo_activity — a signatory's withdrawal from the embargo
# in force, Leave(EmbargoEvent)[context=VulnerabilityCase] (MSM-07-010)
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("MSM-07-010")
def test_withdraw_from_embargo_is_a_leave_of_the_embargo(
    sample_embargo: EmbargoEvent,
) -> None:
    result = withdraw_from_embargo_activity(
        embargo=sample_embargo,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert isinstance(result, as_Leave)
    assert result.object_ == sample_embargo
    assert result.context == _CASE_URI


@pytest.mark.spec("AF-04-001")
def test_withdraw_from_embargo_invalid_raises() -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        withdraw_from_embargo_activity(
            embargo="not-an-embargo",  # type: ignore[arg-type]
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# announce_embargo_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-05-004")
def test_announce_embargo_returns_announce(
    sample_embargo: EmbargoEvent,
) -> None:
    result = announce_embargo_activity(
        embargo=sample_embargo, actor=_ACTOR_URI, at=authored_at()
    )
    assert isinstance(result, as_Announce)


def test_announce_embargo_object_is_embargo(
    sample_embargo: EmbargoEvent,
) -> None:
    result = announce_embargo_activity(
        embargo=sample_embargo, actor=_ACTOR_URI, at=authored_at()
    )
    assert result.object_ == sample_embargo


def test_announce_embargo_context_is_set(sample_embargo: EmbargoEvent) -> None:
    result = announce_embargo_activity(
        embargo=sample_embargo,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    assert result.context == _CASE_URI


@pytest.mark.spec("AF-04-001")
def test_announce_embargo_invalid_raises() -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        announce_embargo_activity(
            embargo="not-an-embargo",  # type: ignore[arg-type]
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# terminate_embargo_activity
# ---------------------------------------------------------------------------


def _terminate(
    sample_embargo: EmbargoEvent,
    cause: TerminationCause | None = None,
    **kwargs: Any,
) -> as_Update:
    return terminate_embargo_activity(
        sample_embargo,
        EmbargoTermination(cause=cause or OtherCause()),
        actor=_ACTOR_URI,
        at=authored_at(),
        **kwargs,
    )


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-05-003")
@pytest.mark.spec("MSM-02-007")
def test_terminate_embargo_returns_an_update(
    sample_embargo: EmbargoEvent,
) -> None:
    """The end is an Update of the embargo, never a Remove (ADR-0203)."""
    assert isinstance(_terminate(sample_embargo), as_Update)


@pytest.mark.spec("VAM-05-003")
def test_terminate_embargo_carries_the_embargo_terminated_with_its_terms(
    sample_embargo: EmbargoEvent,
) -> None:
    result = _terminate(sample_embargo)
    carried = cast(EmbargoEvent, result.object_)
    assert carried.status == EmbargoRegisterStatus.TERMINATED
    assert carried.changed_terms(sample_embargo) == ()


def test_terminate_embargo_names_the_case_in_context(
    sample_embargo: EmbargoEvent,
) -> None:
    """The case is the Update's ``context``; ``origin`` is no longer used."""
    result = _terminate(sample_embargo, context=_CASE_URI)
    assert result.context == _CASE_URI
    assert result.origin is None
    assert result.target is None


@pytest.mark.spec("EMB-13-010")
def test_terminate_embargo_names_itself_as_the_causing_act(
    sample_embargo: EmbargoEvent,
) -> None:
    """Unless the termination names another act, causedBy is the Update."""
    result = _terminate(sample_embargo)
    termination = cast(EmbargoEvent, result.object_).termination
    assert termination is not None
    assert termination.caused_by == result.id_


@pytest.mark.spec("EMB-13-010")
def test_terminate_embargo_keeps_a_causing_act_it_is_given(
    sample_embargo: EmbargoEvent,
) -> None:
    """A notice carrying a stored termination keeps its causedBy."""
    result = terminate_embargo_activity(
        sample_embargo,
        EmbargoTermination(cause=OtherCause(), caused_by="urn:uuid:ended-by"),
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    termination = cast(EmbargoEvent, result.object_).termination
    assert termination is not None
    assert termination.caused_by == "urn:uuid:ended-by"
    assert termination.caused_by != result.id_


@pytest.mark.spec("EMB-13-004")
@pytest.mark.parametrize(
    ("cause", "summary"),
    [
        (EndTimeReachedCause(), "The embargo reached its end time."),
        (
            ThreatSignalCause(signals=[ThreatSignal.P]),
            "The embargo ended early: the vulnerability is public, an"
            " exploit is public, or attacks have been observed.",
        ),
        (
            FixReadyCause(vendors=[_ACTOR_URI]),
            "The embargo ended early: enough vendors have a fix ready.",
        ),
        (
            FixDeployedCause(),
            "The embargo ended early: the fix is deployed.",
        ),
        (OtherCause(), "The embargo ended before its end time."),
    ],
    ids=[
        "end-time-reached",
        "threat-signal",
        "fix-ready",
        "fix-deployed",
        "other",
    ],
)
def test_terminate_embargo_summary_defaults_to_an_account_of_its_cause(
    sample_embargo: EmbargoEvent, cause: TerminationCause, summary: str
) -> None:
    result = _terminate(sample_embargo, cause=cause)
    termination = cast(EmbargoEvent, result.object_).termination
    assert termination is not None
    assert termination.summary == summary
    assert termination.cause == cause
    assert result.content is None


@pytest.mark.spec("EMB-13-004")
def test_terminate_embargo_summary_given_overrides_the_default(
    sample_embargo: EmbargoEvent,
) -> None:
    result = terminate_embargo_activity(
        sample_embargo,
        EmbargoTermination(cause=OtherCause(), summary="The vendor withdrew."),
        actor=_ACTOR_URI,
        at=authored_at(),
    )
    termination = cast(EmbargoEvent, result.object_).termination
    assert termination is not None
    assert termination.summary == "The vendor withdrew."


@pytest.mark.spec("AF-04-001")
def test_terminate_embargo_invalid_raises() -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        terminate_embargo_activity(
            "not-an-embargo",  # type: ignore[arg-type]
            EmbargoTermination.other(),
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# __init__.py re-exports (AF-02-003)
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-02-003")
def test_all_embargo_factories_importable_from_package() -> None:
    from vultron.wire.as2.factories import (  # noqa: F401
        activate_embargo_activity,
        announce_embargo_activity,
        em_accept_embargo_activity,
        em_propose_embargo_activity,
        em_reject_embargo_activity,
        reject_embargo_proposal_activity,
        terminate_embargo_activity,
    )


def _received(activity: as_Invite, **extra: Any) -> as_Invite:
    """*activity* as a receiver parses it from the body its sender sent.

    *extra* adds keys to that body, as a sender that names more than this
    receiver's vocabulary would.
    """
    body = resigned(delivered_body(activity), **extra)
    return cast(as_Invite, parse_activity(body))


@pytest.mark.spec("DL-06-004")
@pytest.mark.parametrize(
    "factory", [em_accept_embargo_activity, em_reject_embargo_activity]
)
def test_answer_embeds_the_invite_as_its_sender_sent_it(
    sample_proposal: as_Invite, factory: Callable[..., Any]
) -> None:
    """A received Invite, parsed from its archived body, is embedded as that
    body, verbatim: its RSVP deadline, its ``cc`` and a key no vocabulary
    names all survive into the answer (ADR-0149)."""
    end_time = "2031-02-03T04:05:06+00:00"
    received = _received(
        sample_proposal,
        endTime=end_time,
        cc=["https://example.org/actors/observer"],
        fooBar={"kept": True},
    )

    result = factory(
        proposal=received,
        context=_CASE_URI,
        actor=_ACTOR_URI,
        at=authored_at(),
    )

    assert result.object_.id_ == sample_proposal.id_
    assert not isinstance(sample_proposal.object_, str)
    assert result.object_.object_.id_ == sample_proposal.object_.id_
    # Dumped as the outbox seals an outbound body (OUTBOUND_DUMP_KWARGS).
    embedded = json.loads(
        result.model_dump_json(
            by_alias=True, exclude_none=True, serialize_as_any=True
        )
    )["object"]
    assert embedded == received.received_evidence
    assert embedded["endTime"] == end_time
    assert embedded["cc"] == ["https://example.org/actors/observer"]
    assert embedded["fooBar"] == {"kept": True}


@pytest.mark.spec("DL-06-004")
def test_answer_refuses_core_s_view_of_the_invite(
    sample_proposal: as_Invite,
) -> None:
    """A reply embeds what arrived, never a re-dump of core's view of it."""
    from vultron.semantic_registry import extract_received_activity

    view = ReceivedActivityView(
        extract_received_activity(_received(sample_proposal))
    )

    with pytest.raises(VultronActivityConstructionError):
        em_accept_embargo_activity(
            proposal=cast(as_Invite, view),
            context=_CASE_URI,
            actor=_ACTOR_URI,
            at=authored_at(),
        )


@pytest.mark.spec("AF-04-001")
@pytest.mark.parametrize(
    "factory", [em_accept_embargo_activity, em_reject_embargo_activity]
)
def test_answer_refuses_a_received_activity_that_is_not_an_embargo_invite(
    factory: Callable[..., Any],
) -> None:
    """A received activity of another shape fails validation, wrapped."""
    from vultron.wire.as2.factories import rm_invite_to_case_activity
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case_invite = rm_invite_to_case_activity(
        "https://example.org/actors/invitee",
        case=make(
            as_VulnerabilityCase,
            id_=_CASE_URI,
            name="A case",
            attributed_to="https://example.org/actors/owner",
            stub_summary="A case",
        ),
        actor=_ACTOR_URI,
        at=authored_at(),
    )

    with pytest.raises(VultronActivityConstructionError) as exc_info:
        factory(
            proposal=_received(case_invite),
            context=_CASE_URI,
            actor=_ACTOR_URI,
            at=authored_at(),
        )
    cause = exc_info.value.__cause__
    # as_answered's validation of the parsed Invite refused it.
    assert isinstance(cause, ValidationError)
    assert cause.title == "_EmProposeEmbargoActivity"
