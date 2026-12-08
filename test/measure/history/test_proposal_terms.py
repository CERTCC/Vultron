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

"""What the history records of a proposal's terms and of how it was closed.

The terms check (ADR-0230) judges each proposal and each Case Owner decision
on one by the proposal's end time, against the embargo in force and any other
open proposal, from the proposer's view.  These hand-built ledgers check that
the history carries every date and answer it reads (CEH-04-025 to
CEH-04-027).
"""

from datetime import datetime
from typing import Any

import pytest

from test.measure.history.builders import (
    CASE,
    CM,
    EMBARGO,
    EMBARGO_2,
    EMBARGO_3,
    EMBARGO_END,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    consent,
    embargo,
    ended_embargo,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.measure.history import CaseEvent, EventKind, derive_case

EMBARGO_4 = "urn:uuid:embargo-4"

_FIRST_END = "2026-02-01T00:00:00+00:00"
_REVISION_END = "2026-04-01T00:00:00+00:00"

_CLOSED = (EventKind.EMBARGO_REJECTED, EventKind.EMBARGO_CANCELLED)


def _propose(
    ledger: Ledger,
    embargo_id: str,
    proposer: str = REPORTER,
    end_time: str = EMBARGO_END,
    **activity_fields: Any,
) -> int:
    """*proposer*'s ``Invite(EmbargoEvent)`` proposing *embargo_id*."""
    return ledger.add(
        "invite_to_embargo_on_case",
        "Invite",
        proposer,
        embargo(embargo_id, end_time),
        **activity_fields,
    )


def _invite_of(embargo_id: str) -> dict[str, object]:
    """The proposal's Invite, as a ``Reject`` or ``Undo`` of it carries it."""
    return {
        "id": f"urn:uuid:invite-{embargo_id}",
        "type": "Invite",
        "object": embargo(embargo_id),
    }


def _reject(ledger: Ledger, actor: str, embargo_id: str, **fields: Any) -> int:
    """*actor*'s ``Update(EmbargoEvent{status: REJECTED})`` (ADR-0199)."""
    return ledger.add(
        "reject_embargo_proposal_on_case",
        "Update",
        actor,
        {**embargo(embargo_id), "status": "REJECTED"},
        **fields,
    )


def _closed(events: list[CaseEvent]) -> list[tuple[EventKind, int, str, str]]:
    return [
        (EventKind(e.kind), e.log_index, e.embargo_id or "", e.closed_by or "")
        for e in events
        if e.kind in _CLOSED
    ]


# ---------------------------------------------------------------------------
# A proposal leaving PROPOSED with no embargo put in force (CEH-04-025)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-025")
def test_each_rejected_and_cancelled_proposal_is_one_event() -> None:
    """The Case Owner's rejection, and the CASE_MANAGER's ``Undo`` and
    ``Reject`` of a proposal's Invite (EMB-16-001), each close one entry;
    a relayed copy of any of them finds it closed and is no event."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    _propose(ledger, EMBARGO_3, proposer=CM)
    _propose(ledger, EMBARGO_4)
    rejected = _reject(ledger, OWNER, EMBARGO_2)
    _reject(ledger, CM, EMBARGO_2, attributedTo=OWNER)
    undone = ledger.add(
        "undo_invite_to_embargo_on_case", "Undo", CM, _invite_of(EMBARGO_3)
    )
    ledger.add(
        "undo_invite_to_embargo_on_case", "Undo", CM, _invite_of(EMBARGO_3)
    )
    abandoned = ledger.add(
        "reject_invite_to_embargo_on_case", "Reject", CM, _invite_of(EMBARGO_4)
    )
    ledger.add(
        "reject_invite_to_embargo_on_case", "Reject", CM, _invite_of(EMBARGO_4)
    )
    history, reached = derive_case(ledger.case_ledger())
    assert _closed(history.events) == [
        (EventKind.EMBARGO_REJECTED, rejected, EMBARGO_2, OWNER),
        (EventKind.EMBARGO_CANCELLED, undone, EMBARGO_3, CM),
        (EventKind.EMBARGO_CANCELLED, abandoned, EMBARGO_4, CM),
    ]
    closing = [e for e in history.events if e.kind in _CLOSED]
    assert all(e.participant is None for e in closing)
    assert closing[0].semantic_type is (
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE
    )
    assert reached.embargo_register == {
        EMBARGO: EmbargoRegisterStatus.ACTIVE,
        EMBARGO_2: EmbargoRegisterStatus.REJECTED,
        EMBARGO_3: EmbargoRegisterStatus.CANCELLED,
        EMBARGO_4: EmbargoRegisterStatus.CANCELLED,
    }


@pytest.mark.spec("CEH-04-025")
def test_the_case_managers_reject_of_an_invite_is_no_consent_answer() -> None:
    """The CASE_MANAGER relays and never answers (EMB-16-001): its
    ``Reject`` of a proposal's Invite cancels the proposal and leaves its
    own consent row as it stood."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    ledger.add(
        "create_embargo_consent",
        "Create",
        CM,
        consent(CM, "UNINVITED", EMBARGO_2),
    )
    ledger.add(
        "reject_invite_to_embargo_on_case", "Reject", CM, _invite_of(EMBARGO_2)
    )
    history = ledger.history()
    assert history.of_kind(EventKind.CONSENT_DECLINED) == []
    assert [e.kind for e in history.of_kind(*_CLOSED)] == [
        EventKind.EMBARGO_CANCELLED
    ]


@pytest.mark.spec("CEH-04-025")
def test_a_participants_reject_of_its_invite_is_its_answer_not_a_close() -> (
    None
):
    """Only the CASE_MANAGER's ``Reject`` of the Invite cancels the
    proposal; a participant's declines it for itself (CEH-04-008)."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    declined = ledger.answer(OWNER, EMBARGO_2, accept=False)
    history, reached = derive_case(ledger.case_ledger())
    assert _closed(history.events) == []
    assert [
        (e.participant, e.log_index)
        for e in history.of_kind(EventKind.CONSENT_DECLINED)
    ] == [(OWNER, declined)]
    assert (
        reached.embargo_register[EMBARGO_2] is EmbargoRegisterStatus.PROPOSED
    )


@pytest.mark.spec("CEH-04-025")
def test_a_delegated_rejection_names_the_actor_it_was_done_for() -> None:
    """The CASE_MANAGER's rejection sent for the Case Owner names it in
    ``attributedTo`` (CM-24-002), so the event names the owner."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    rejected = _reject(ledger, CM, EMBARGO_2, attributedTo=OWNER)
    assert _closed(ledger.history().events) == [
        (EventKind.EMBARGO_REJECTED, rejected, EMBARGO_2, OWNER)
    ]


@pytest.mark.spec("CEH-04-025")
def test_a_termination_cancels_each_open_proposal_after_its_exit() -> None:
    """EP-08-004: the termination closes every open revision in the same
    step, so each is one cancellation at the termination's entry."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    _propose(ledger, EMBARGO_3, proposer=VENDOR)
    ended = ledger.add(
        "terminate_embargo_on_case",
        "Update",
        OWNER,
        ended_embargo(cause={"kind": "OTHER"}),
    )
    events = [e for e in ledger.history().events if e.log_index == ended]
    assert [(e.kind, e.embargo_id, e.closed_by) for e in events] == [
        (EventKind.EMBARGO_EXIT, EMBARGO, None),
        (EventKind.EMBARGO_CANCELLED, EMBARGO_2, OWNER),
        (EventKind.EMBARGO_CANCELLED, EMBARGO_3, OWNER),
    ]


@pytest.mark.spec("CEH-04-025")
def test_a_carried_register_closing_a_proposal_is_one_event() -> None:
    """A merge missing the rejection still holds the case the CASE_MANAGER
    carried after it; an entry the walk never saw proposed did not leave
    ``PROPOSED`` there, so it is none."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    carried = ledger.add(
        "announce_vulnerability_case",
        "Announce",
        CM,
        {
            "id": CASE,
            "type": "VulnerabilityCase",
            "embargoRegister": [
                {**embargo(), "status": "ACTIVE"},
                {**embargo(EMBARGO_2), "status": "REJECTED"},
                {**embargo(EMBARGO_3), "status": "CANCELLED"},
            ],
        },
    )
    assert _closed(ledger.history().events) == [
        (EventKind.EMBARGO_REJECTED, carried, EMBARGO_2, CM)
    ]


@pytest.mark.spec("CEH-04-025")
def test_a_closed_proposal_naming_no_actor_is_reported() -> None:
    """The entry still closes the proposal, so the reached register holds
    it closed, but the event cannot name who closed it."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger, EMBARGO_2)
    nameless = _reject(ledger, "", EMBARGO_2)
    history, reached = derive_case(ledger.case_ledger())
    assert _closed(history.events) == []
    assert [(u.log_index, u.reason) for u in history.unreadable_entries] == [
        (nameless, "an embargo_rejected names no actor")
    ]
    assert (
        reached.embargo_register[EMBARGO_2] is EmbargoRegisterStatus.REJECTED
    )


# ---------------------------------------------------------------------------
# The end times and the proposer's view (CEH-04-026, CEH-04-027)
# ---------------------------------------------------------------------------


def _position(log_index: int) -> dict[str, object]:
    """A ``ledgerPosition`` naming the hand-built entry at *log_index*."""
    return {"logIndex": log_index, "entryHash": f"hash-{log_index}"}


@pytest.mark.spec("CEH-04-026")
@pytest.mark.spec("CEH-04-027")
def test_a_first_proposal_and_a_revision_carry_their_terms_and_view() -> None:
    ledger = Ledger()
    ledger.genesis([], with_embargo=False)
    first = _propose(
        ledger,
        EMBARGO_2,
        end_time=_FIRST_END,
        ledgerPosition=_position(0),
    )
    started = ledger.add("activate_embargo_on_case", "Add", OWNER, EMBARGO_2)
    revision = _propose(
        ledger,
        EMBARGO_3,
        proposer=VENDOR,
        end_time=_REVISION_END,
        ledgerPosition=_position(first),
    )
    unplaced = _propose(ledger, EMBARGO_4, end_time=_REVISION_END)
    history = ledger.history()
    proposals = history.of_kind(EventKind.EMBARGO_PROPOSED)
    assert [
        (e.log_index, e.embargo_id, e.end_time, e.ledger_position)
        for e in proposals
    ] == [
        (
            first,
            EMBARGO_2,
            datetime.fromisoformat(_FIRST_END),
            LedgerPosition(log_index=0, entry_hash="hash-0"),
        ),
        (
            revision,
            EMBARGO_3,
            datetime.fromisoformat(_REVISION_END),
            LedgerPosition(log_index=first, entry_hash=f"hash-{first}"),
        ),
        (unplaced, EMBARGO_4, datetime.fromisoformat(_REVISION_END), None),
    ]
    # The proposal names no embargo to replace; only the activation does.
    assert all(e.replaces_embargo_id is None for e in proposals)
    (start,) = history.of_kind(EventKind.EMBARGO_START)
    assert (start.log_index, start.embargo_id, start.end_time) == (
        started,
        EMBARGO_2,
        datetime.fromisoformat(_FIRST_END),
    )
    assert history.unreadable_entries == []


@pytest.mark.spec("CEH-04-026")
def test_a_late_attributed_proposal_keeps_the_opening_entrys_view() -> None:
    """An opening Invite naming no proposer leaves the event to a later
    relay naming it; the relay's position is the CASE_MANAGER's view, so
    the event keeps the one the opening entry carried."""
    ledger = Ledger()
    ledger.standard_genesis()
    opening = _propose(
        ledger, EMBARGO_2, proposer="", ledgerPosition=_position(0)
    )
    relay = _propose(
        ledger,
        EMBARGO_2,
        proposer=CM,
        attributedTo=REPORTER,
        ledgerPosition=_position(opening),
    )
    (proposal,) = ledger.history().of_kind(EventKind.EMBARGO_PROPOSED)
    assert (proposal.log_index, proposal.proposer) == (relay, REPORTER)
    assert proposal.ledger_position == LedgerPosition(
        log_index=0, entry_hash="hash-0"
    )


@pytest.mark.spec("CEH-04-027")
def test_the_default_embargo_start_carries_its_end_time() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    (start,) = ledger.history().of_kind(EventKind.EMBARGO_START)
    assert start.end_time == datetime.fromisoformat(EMBARGO_END)


@pytest.mark.spec("CEH-04-027")
def test_a_start_whose_terms_the_ledger_never_stated_has_no_end_time() -> None:
    """An activation naming its embargo by id alone, in a merge missing the
    proposal, starts it with no end time to carry."""
    ledger = Ledger()
    ledger.genesis([], with_embargo=False)
    ledger.add("activate_embargo_on_case", "Add", OWNER, EMBARGO_2)
    (start,) = ledger.history().of_kind(EventKind.EMBARGO_START)
    assert (start.embargo_id, start.end_time) == (EMBARGO_2, None)


@pytest.mark.spec("CEH-04-026")
def test_a_proposal_whose_ledger_position_does_not_parse_is_reported() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    index = _propose(ledger, EMBARGO_2, ledgerPosition={"logIndex": "x"})
    history = ledger.history()
    (proposal,) = history.of_kind(EventKind.EMBARGO_PROPOSED)
    assert proposal.ledger_position is None
    assert [(u.log_index, u.reason) for u in history.unreadable_entries] == [
        (index, "an embargo proposal's ledger position does not parse")
    ]
