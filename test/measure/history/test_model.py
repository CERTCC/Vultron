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

"""The event record refuses a missing or misplaced field (CEH-03-001 to CEH-03-010)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.rm import RM
from vultron.measure.history import (
    RM_EVENT_KINDS,
    CaseEvent,
    EventKind,
    EventScope,
    GapLabel,
)

_AT = datetime(2026, 1, 1, tzinfo=UTC)


def _fields(**overrides: Any) -> dict[str, Any]:
    """A valid participant event's fields, with *overrides* applied."""
    fields: dict[str, Any] = {
        "kind": EventKind.REPORT_RECEIVED,
        "participant": "https://example.org/actors/vendor",
        "semantic_type": MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        "log_index": 3,
        "committed_at": _AT,
    }
    fields.update(overrides)
    return fields


@pytest.mark.spec("CEH-03-001")
@pytest.mark.parametrize(
    "missing", ["kind", "semantic_type", "log_index", "committed_at"]
)
def test_a_record_missing_a_required_field_is_refused(missing: str) -> None:
    fields = _fields()
    del fields[missing]
    with pytest.raises(ValidationError):
        CaseEvent(**fields)


@pytest.mark.spec("CEH-03-002")
def test_the_kind_comes_from_a_closed_enumeration() -> None:
    with pytest.raises(ValidationError):
        CaseEvent(**_fields(kind="report_reopened"))
    assert CaseEvent(**_fields(kind=CSEvent.V)).kind is CSEvent.V


@pytest.mark.spec("CEH-03-002")
@pytest.mark.spec("CEH-04-002")
def test_every_report_management_state_entered_has_a_kind() -> None:
    assert set(RM_EVENT_KINDS) == set(RM) - {RM.START}
    assert len(set(RM_EVENT_KINDS.values())) == len(RM_EVENT_KINDS)


@pytest.mark.spec("CEH-03-003")
def test_a_participant_event_names_its_participant() -> None:
    with pytest.raises(ValidationError, match="name its participant"):
        CaseEvent(**_fields(participant=None))
    event = CaseEvent(**_fields())
    assert event.scope is EventScope.PARTICIPANT
    assert event.participant == "https://example.org/actors/vendor"


@pytest.mark.spec("CEH-03-004")
def test_a_case_event_records_the_case_rather_than_a_participant() -> None:
    with pytest.raises(ValidationError, match="must not name a participant"):
        CaseEvent(**_fields(kind=CSEvent.P))
    event = CaseEvent(**_fields(kind=CSEvent.P, participant=None))
    assert event.scope is EventScope.CASE
    assert event.model_dump()["scope"] == "case"


@pytest.mark.spec("CEH-03-005")
@pytest.mark.spec("CEH-03-006")
@pytest.mark.spec("CEH-03-009")
def test_the_record_carries_index_stamp_and_semantic_type() -> None:
    event = CaseEvent(**_fields())
    assert event.log_index == 3
    assert event.committed_at == _AT
    assert (
        event.semantic_type
        is MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT
    )
    with pytest.raises(ValidationError):
        CaseEvent(**_fields(log_index=-1))
    with pytest.raises(ValidationError):
        CaseEvent(**_fields(semantic_type="not_a_semantic_type"))


@pytest.mark.spec("CEH-03-007")
@pytest.mark.spec("CEH-03-008")
def test_the_claimed_time_is_its_own_field_and_may_be_absent() -> None:
    claimed = datetime(2025, 12, 31, tzinfo=UTC)
    assert CaseEvent(**_fields(claimed_at=claimed)).claimed_at == claimed
    assert CaseEvent(**_fields()).claimed_at is None


@pytest.mark.spec("CEH-03-010")
def test_gap_labels_come_from_a_closed_enumeration_once_each() -> None:
    event = CaseEvent(**_fields(gaps=[GapLabel.SEATED_AT_CREATION]))
    assert event.gaps == [GapLabel.SEATED_AT_CREATION]
    with pytest.raises(ValidationError):
        CaseEvent(**_fields(gaps=["stamped_by_magic"]))
    with pytest.raises(ValidationError, match="listed twice"):
        CaseEvent(
            **_fields(
                gaps=[GapLabel.SEATED_AT_CREATION, GapLabel.SEATED_AT_CREATION]
            )
        )


@pytest.mark.spec("CEH-04-009")
def test_a_consent_event_must_name_its_embargo() -> None:
    with pytest.raises(ValidationError, match="name its embargo"):
        CaseEvent(**_fields(kind=EventKind.CONSENT_AGREED))
    with pytest.raises(ValidationError, match="names no embargo"):
        CaseEvent(**_fields(embargo_id="urn:uuid:embargo-1"))


@pytest.mark.spec("CEH-04-006")
def test_an_embargo_exit_says_whether_it_reached_its_end_time() -> None:
    exit_fields = _fields(
        kind=EventKind.EMBARGO_EXIT,
        participant=None,
        embargo_id="urn:uuid:embargo-1",
    )
    assert not CaseEvent(**exit_fields).ended_at_end_time
    assert CaseEvent(
        **exit_fields, exit_cause={"kind": "END_TIME_REACHED"}
    ).ended_at_end_time
    assert not CaseEvent(
        **exit_fields, exit_cause={"kind": "FIX_DEPLOYED"}
    ).ended_at_end_time


@pytest.mark.spec("CEH-04-007")
def test_only_an_embargo_exit_carries_a_cause() -> None:
    with pytest.raises(ValidationError, match="only an embargo exit"):
        CaseEvent(**_fields(exit_cause={"kind": "OTHER"}))


def test_only_an_embargo_start_replaces_an_embargo() -> None:
    with pytest.raises(ValidationError, match="only an embargo start"):
        CaseEvent(**_fields(replaces_embargo_id="urn:uuid:embargo-0"))


@pytest.mark.spec("CEH-04-024")
def test_a_proposal_belongs_to_the_case_and_names_its_proposer() -> None:
    proposed = _fields(
        kind=EventKind.EMBARGO_PROPOSED,
        participant=None,
        semantic_type=MessageSemantics.INVITE_TO_EMBARGO_ON_CASE,
        embargo_id="urn:uuid:embargo-2",
    )
    with pytest.raises(ValidationError, match="name its proposer"):
        CaseEvent(**proposed)
    event = CaseEvent(**proposed, proposer="https://example.org/actors/x")
    assert event.scope is EventScope.CASE
    with pytest.raises(ValidationError, match="name its embargo"):
        CaseEvent(
            **{**proposed, "embargo_id": None},
            proposer="https://example.org/actors/x",
        )
    with pytest.raises(ValidationError, match="only a proposal"):
        CaseEvent(**_fields(proposer="https://example.org/actors/x"))


@pytest.mark.spec("CEH-04-025")
@pytest.mark.parametrize(
    "kind", [EventKind.EMBARGO_REJECTED, EventKind.EMBARGO_CANCELLED]
)
def test_a_closed_proposal_belongs_to_the_case_and_names_who_closed_it(
    kind: EventKind,
) -> None:
    closed = _fields(
        kind=kind,
        participant=None,
        semantic_type=MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE,
        embargo_id="urn:uuid:embargo-2",
    )
    with pytest.raises(ValidationError, match="whose entry closed it"):
        CaseEvent(**closed)
    event = CaseEvent(**closed, closed_by="https://example.org/actors/x")
    assert event.scope is EventScope.CASE
    with pytest.raises(ValidationError, match="name its embargo"):
        CaseEvent(
            **{**closed, "embargo_id": None},
            closed_by="https://example.org/actors/x",
        )
    with pytest.raises(ValidationError, match="names who closed it"):
        CaseEvent(**_fields(closed_by="https://example.org/actors/x"))


@pytest.mark.spec("CEH-04-026")
@pytest.mark.spec("CEH-04-027")
def test_only_a_proposal_or_a_start_carries_an_end_time() -> None:
    case_fields = {"participant": None, "embargo_id": "urn:uuid:embargo-2"}
    start = CaseEvent(
        **_fields(kind=EventKind.EMBARGO_START, **case_fields), end_time=_AT
    )
    assert start.end_time == _AT
    assert (
        CaseEvent(
            **_fields(kind=EventKind.EMBARGO_START, **case_fields)
        ).end_time
        is None
    )
    with pytest.raises(ValidationError, match="carries an end time"):
        CaseEvent(
            **_fields(kind=EventKind.EMBARGO_EXIT, **case_fields),
            end_time=_AT,
        )


@pytest.mark.spec("CEH-04-026")
def test_only_a_proposal_carries_a_ledger_position() -> None:
    position = LedgerPosition(log_index=4, entry_hash="hash-4")
    case_fields = {"participant": None, "embargo_id": "urn:uuid:embargo-2"}
    proposal = CaseEvent(
        **_fields(kind=EventKind.EMBARGO_PROPOSED, **case_fields),
        proposer="https://example.org/actors/x",
        ledger_position=position,
    )
    assert proposal.ledger_position == position
    assert proposal.model_dump(mode="json")["ledger_position"] == {
        "log_index": 4,
        "entry_hash": "hash-4",
    }
    with pytest.raises(ValidationError, match="carries a ledger position"):
        CaseEvent(
            **_fields(kind=EventKind.EMBARGO_START, **case_fields),
            ledger_position=position,
        )


@pytest.mark.spec("CEH-04-017")
def test_an_invitation_carries_its_rsvp_deadline_and_only_it_may() -> None:
    invited = _fields(
        kind=EventKind.CONSENT_INVITED, embargo_id="urn:uuid:embargo-1"
    )
    with pytest.raises(ValidationError, match="carry its RSVP deadline"):
        CaseEvent(**invited)
    event = CaseEvent(**invited, rsvp_deadline=_AT)
    assert event.rsvp_deadline == _AT
    with pytest.raises(ValidationError, match="only an invitation"):
        CaseEvent(**_fields(rsvp_deadline=_AT))


@pytest.mark.spec("CEH-04-018")
def test_the_case_close_belongs_to_the_case() -> None:
    event = CaseEvent(
        **_fields(
            kind=EventKind.CASE_CLOSED,
            participant=None,
            semantic_type=MessageSemantics.CLOSE_CASE,
        )
    )
    assert event.scope is EventScope.CASE
    with pytest.raises(ValidationError, match="must not name a participant"):
        CaseEvent(**_fields(kind=EventKind.CASE_CLOSED))
