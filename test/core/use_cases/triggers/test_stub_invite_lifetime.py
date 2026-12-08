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
"""The lifetime of a stub Invite: deadline, expiry, re-invite, re-issue (#4049).

CM-11-014, CM-11-039, CM-11-040 (a deadline; expiry closes the Invite and writes no participant
state), CM-11-015 (re-invite on the same record), CM-11-016 (re-issue when the
active embargo changes) and ASK-03-008 (expiry is stale: a late reply is honoured).  The
trigger-side tests for the same requirements are in
``test_case_joining_trigger.py``.
"""

import dataclasses
from contextlib import nullcontext
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest

from test.core.use_cases.received.actor.test_case_joining_replies import (
    route_received,
)
from test.core.use_cases.received.conftest import (
    seed_store_owner_as_case_manager,
)
from test.core.use_cases.triggers.conftest import ActorStore
from test.core.use_cases.triggers.embargo.conftest import (
    _build_active_embargo_case,
)
from test.core.use_cases.triggers.test_case_joining_trigger import (
    _case_with_invitee_record,
    _hold_case_owner,
    _invites_to,
    _participant_of,
    _send_stub_invite,
)
from test.support.act_clock import clock_at
from test.support.act_runner import FixedClock, run_in_act, run_tree
from test.support.case_preview import in_force_embargo, wire_preview
from test.support.clock_decisions import run_end_time_check
from test.support.embargo_register import (
    activate,
    propose,
    register,
    reject,
    retime,
    terminate as terminate_register,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID as CASE_KEY
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.stub_invite_lifetime import (
    RecordedStubInvite,
    current_preview_embargo_end,
    outstanding_stale_stubs,
    recorded_stub_invites,
    replacement_for,
    stub_invite_expired,
)
from vultron.core.behaviors.embargo.decided_entries import EmbargoDecision
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_preview import preview_embargo_id
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.actor import (
    InviteActorToCaseReceivedEvent,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.protocol_pair import (
    INVITE_ACTOR_TO_CASE_EXPIRY,
    INVITE_ACTOR_TO_CASE_REPLY_TYPES,
    AskExpiry,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.actor.invite import (
    InviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.embargo import SvcTerminateEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    TerminateEmbargoTriggerRequest,
)
from vultron.wire.as2.factories import (
    rm_invite_to_case_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Invite,
    as_Reject,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent


def _deadline(invite: dict[str, Any]) -> datetime:
    assert invite.get("endTime") is not None, "stub Invite has no deadline"
    return datetime.fromisoformat(invite["endTime"])


def _answer(
    dl: SqliteDataLayer,
    reply: type[as_Accept | as_Reject],
    *,
    manager_id: str,
    invitee_id: str,
    invite_id: str,
) -> HandlerResult:
    invite = dl.read(invite_id)
    assert isinstance(invite, as_Invite)
    return route_received(
        dl,
        make(
            reply,
            actor=invitee_id,
            to=[manager_id],
            object_=invite,
            in_reply_to=invite_id,
        ),
        receiving_actor_id=manager_id,
    )


def _plain_case(dl: SqliteDataLayer, manager_id: str) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=manager_id,
        name="Lifetime",
        content="Content",
        stub_summary="Lifetime summary",
    )
    seed_store_owner_as_case_manager(dl, case)
    dl.create(case)
    return case


def _terminate(
    dl: SqliteDataLayer,
    owner_id: str,
    case_id: str,
    at: datetime | None = None,
) -> None:
    """End the embargo as *owner_id*, in an act at *at* (the wall clock).

    A pinned *at* pins the clock with it, so the termination entry is
    stamped at the instant its timestamp checks judge (ADR-0176)."""
    with clock_at(at) if at is not None else nullcontext():
        run_in_act(
            SvcTerminateEmbargoUseCase(
                dl,
                TerminateEmbargoTriggerRequest(
                    actor_id=owner_id, case_id=case_id
                ),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=FixedClock(at) if at is not None else SystemClock(),
            )
        )


@pytest.mark.spec("CM-11-014")
def test_deadline_is_the_configured_window_after_published(
    actor_store: ActorStore,
) -> None:
    """With no embargo the deadline is ``published`` + ``default_rsvp_window``."""
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = _plain_case(dl, manager.id_)

    invite = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    published = datetime.fromisoformat(invite["published"])
    assert _deadline(invite) - published == timedelta(days=7)


@pytest.mark.spec("CM-11-014")
def test_deadline_is_capped_at_the_end_of_the_embargo_it_carries(
    actor_store: ActorStore,
) -> None:
    """An active embargo ending before the window caps the deadline (EP-07-006)."""
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = make(
        VulnerabilityCase,
        attributed_to=manager.id_,
        name="Short embargo",
        content="Content",
        stub_summary="Short embargo summary",
    )
    embargo = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo/e1",
        content="Active embargo",
        context=case.id_,
        end_time=days_from_now(2),
    )
    dl.create(embargo)
    activate(case, embargo)
    seed_store_owner_as_case_manager(dl, case)
    dl.create(case)

    invite = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    assert _deadline(invite) == embargo.end_time


@pytest.mark.spec("CM-11-014")
@pytest.mark.spec("CM-17-002")
def test_a_revise_stub_deadline_is_capped_by_the_embargo_in_force(
    actor_store: ActorStore,
) -> None:
    """In EM REVISE the stub's embargo in force caps its deadline.

    The open revision is not the stub's embargo (CM-17-014), so its later end
    plays no part in the cap.
    """
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = make(
        VulnerabilityCase,
        attributed_to=manager.id_,
        name="Revised embargo",
        content="Content",
        stub_summary="Revised embargo summary",
    )
    in_force = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo/e1",
        content="Embargo in force",
        context=case.id_,
        end_time=days_from_now(2),
    )
    revision = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo/e2",
        content="Revision",
        context=case.id_,
        end_time=days_from_now(30),
    )
    dl.create(in_force)
    dl.create(revision)
    activate(case, in_force)
    propose(case, revision)
    assert case.em_state == EM.REVISE
    seed_store_owner_as_case_manager(dl, case)
    dl.create(case)

    invite = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    shown = in_force_embargo(wire_preview(invite))
    assert shown is not None
    assert shown["id"] == in_force.id_
    assert _deadline(invite) == in_force.end_time


@pytest.mark.spec("ASK-03-008")
def test_stub_invite_is_a_stale_expiry_ask_closed_by_accept_and_reject() -> (
    None
):
    """The ask kind is declared next to the embargo one (ASK-03-001/002)."""
    assert INVITE_ACTOR_TO_CASE_EXPIRY is AskExpiry.STALE
    assert {
        "accept_invite_actor_to_case",
        "reject_invite_actor_to_case",
    } == INVITE_ACTOR_TO_CASE_REPLY_TYPES


def _expire_then_terminate(
    dl: SqliteDataLayer,
    invite: dict[str, Any],
    owner_id: str,
    case_id: str,
    after_deadline: timedelta,
) -> None:
    """End the embargo in an act *after_deadline* past the stub's deadline."""
    _terminate(dl, owner_id, case_id, at=_deadline(invite) + after_deadline)


@pytest.mark.spec("CM-11-040")
@pytest.mark.spec("CM-11-039")
def test_expiry_writes_nothing_and_a_late_accept_still_joins(
    actor_store: ActorStore,
) -> None:
    """Expiry only stops the wait: the record is untouched and a late Accept joins."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    invite = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    before = _participant_of(dl, case.id_, invitee.id_)
    assert before.joined is False

    _expire_then_terminate(
        dl, invite, owner.id_, case.id_, timedelta(seconds=1)
    )

    after = _participant_of(dl, case.id_, invitee.id_)
    assert after.model_dump() == before.model_dump()
    assert [row.state for row in after.embargo_consents] == [
        EmbargoConsentState.INVITED
    ]
    assert [i.id_ for i in _invites_to(dl, invitee.id_)] == [invite["id"]]

    late = _answer(
        dl,
        as_Accept,
        manager_id=owner.id_,
        invitee_id=invitee.id_,
        invite_id=invite["id"],
    )
    assert late.disposition is HandlerDisposition.APPLIED, late.reason
    assert _participant_of(dl, case.id_, invitee.id_).joined is True


@pytest.mark.spec("CM-11-040")
def test_a_late_reject_closes_the_record_as_a_live_one_would(
    actor_store: ActorStore,
) -> None:
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = _plain_case(dl, manager.id_)
    invite = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    late = _answer(
        dl,
        as_Reject,
        manager_id=manager.id_,
        invitee_id=invitee.id_,
        invite_id=invite["id"],
    )

    assert late.disposition is HandlerDisposition.APPLIED, late.reason
    assert _participant_of(dl, case.id_, invitee.id_).rm_closed


@pytest.mark.spec("CM-11-039")
@pytest.mark.parametrize(
    ("offset", "reissued"),
    [(timedelta(0), False), (-timedelta(microseconds=1), True)],
    ids=["at-the-deadline-is-expired", "one-instant-before-is-live"],
)
def test_the_deadline_itself_is_expired(
    actor_store: ActorStore,
    offset: timedelta,
    reissued: bool,
) -> None:
    """The embargo Invite's boundary: ``now == end_time`` has expired.

    An expired stub is not outstanding, so the embargo change re-issues
    nothing; one an instant before the deadline is still outstanding.
    """
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    invite = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)

    _expire_then_terminate(dl, invite, owner.id_, case.id_, offset)

    assert (len(_invites_to(dl, invitee.id_)) == 2) is reissued


@pytest.mark.spec("CM-11-042")
@pytest.mark.spec("CM-11-015")
def test_reinvite_replaces_the_earlier_stub_on_the_same_record(
    actor_store: ActorStore,
) -> None:
    """The fresh Invite names the earlier one; only the fresh one can be accepted."""
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = _plain_case(dl, manager.id_)
    first = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)
    assert first.get("inReplyTo") is None
    record_id = _participant_of(dl, case.id_, invitee.id_).id_

    second = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    assert second["id"] != first["id"]
    assert second["inReplyTo"] == first["id"]
    assert _participant_of(dl, case.id_, invitee.id_).id_ == record_id
    assert _deadline(second) >= _deadline(first)
    after = dl.read_case(case.id_)
    assert after is not None
    assert list(after.case_participants).count(record_id) == 1
    old = _answer(
        dl,
        as_Accept,
        manager_id=manager.id_,
        invitee_id=invitee.id_,
        invite_id=first["id"],
    )
    assert old.disposition is HandlerDisposition.REFUSED
    assert old.reason is not None
    assert second["id"] in old.reason
    new = _answer(
        dl,
        as_Accept,
        manager_id=manager.id_,
        invitee_id=invitee.id_,
        invite_id=second["id"],
    )
    assert new.disposition is HandlerDisposition.APPLIED


@pytest.mark.spec("CM-11-042")
@pytest.mark.spec("CM-11-044")
def test_in_reply_to_on_a_stub_invite_survives_parse_and_extraction(
    actor_store: ActorStore,
) -> None:
    """``inReplyTo`` is the standard AS2 property: the wire parser keeps it, the
    sealed body carries it, the Invite is still matched as a stub Invite, and
    the extracted event carries the superseded Invite's id."""
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = _plain_case(dl, manager.id_)
    first = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)
    second = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    parsed = parse_activity(second)
    event = received_event(parsed, at=dl)

    assert parsed.in_reply_to == first["id"]
    assert event.semantic_type is MessageSemantics.INVITE_ACTOR_TO_CASE
    assert event.in_reply_to == first["id"]
    stored = dl.read(second["id"])
    assert isinstance(stored, as_Invite)
    assert stored.in_reply_to == first["id"]


@pytest.mark.spec("CM-11-046")
@pytest.mark.spec("CM-11-015")
def test_a_reject_of_the_replaced_stub_is_honoured(
    actor_store: ActorStore,
) -> None:
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = _plain_case(dl, manager.id_)
    first = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)
    _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    old = _answer(
        dl,
        as_Reject,
        manager_id=manager.id_,
        invitee_id=invitee.id_,
        invite_id=first["id"],
    )

    assert old.disposition is HandlerDisposition.APPLIED, old.reason
    assert _participant_of(dl, case.id_, invitee.id_).rm_closed


@pytest.mark.spec("CM-11-043")
def test_manager_refuses_a_reinvite_of_a_closed_participant(
    actor_store: ActorStore,
) -> None:
    """The CASE_MANAGER's own tree refuses it too, with nothing queued."""
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case, _ = _case_with_invitee_record(
        dl, manager.id_, invitee.id_, RM.CLOSED
    )
    _hold_case_owner(dl, case.id_, manager.id_)
    # The Case Owner's own Invite, as it arrives (CM-17-007); the trigger
    # would refuse it before sending, so it is built here.
    stored_case = dl.read_case(case.id_)
    assert stored_case is not None
    owner_invite = rm_invite_to_case_activity(
        invitee,
        case=stored_case,
        roles=["vendor"],
        actor=manager.id_,
        to=[manager.id_],
        at=authored_at(),
    )
    event = received_event(owner_invite, at=dl).model_copy(
        update={"receiving_actor_id": manager.id_}
    )
    assert isinstance(event, InviteActorToCaseReceivedEvent)
    before = set(dl.outbox_list())

    result = run_in_act(
        InviteActorToCaseReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason is not None
    assert "RM.CLOSED" in result.reason
    assert set(dl.outbox_list()) == before


@pytest.mark.spec("CM-11-016")
def test_an_expired_unanswered_stub_is_not_reissued_on_an_embargo_change(
    actor_store: ActorStore,
) -> None:
    """Only an outstanding stub (unanswered, not expired) is re-issued."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    _terminate(
        dl, owner.id_, case.id_, at=_deadline(original) + timedelta(seconds=1)
    )

    assert [i.id_ for i in _invites_to(dl, invitee.id_)] == [original["id"]]


@pytest.mark.spec("CM-11-016")
def test_a_joined_invitee_is_not_reissued_on_an_embargo_change(
    actor_store: ActorStore,
) -> None:
    """An invitee that accepted has answered; nothing is re-issued to it."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    accepted = _answer(
        dl,
        as_Accept,
        manager_id=owner.id_,
        invitee_id=invitee.id_,
        invite_id=original["id"],
    )
    assert accepted.disposition is HandlerDisposition.APPLIED

    _terminate(dl, owner.id_, case.id_)

    # Joining sent the invitee its full-case Invite (CM-11-010), whose
    # object is the whole case (ADR-0205); no stub Invite was re-issued.
    stub_invites = [
        i
        for i in _invites_to(dl, invitee.id_)
        if getattr(i.object_, "preview", None) is not None
    ]
    assert [i.id_ for i in stub_invites] == [original["id"]]


@pytest.mark.spec("CM-11-044")
@pytest.mark.spec("CM-11-016")
def test_a_replacement_carries_a_new_deadline_and_current_terms_and_roles(
    actor_store: ActorStore,
) -> None:
    """The replacement keeps the roles, restamps the deadline, names the old."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    assert in_force_embargo(wire_preview(original)) is not None
    roster_before = dl.read_case(case.id_)
    assert roster_before is not None

    _terminate(dl, owner.id_, case.id_)

    (replacement,) = [
        i for i in _invites_to(dl, invitee.id_) if i.id_ != original["id"]
    ]
    assert replacement.in_reply_to == original["id"]
    assert replacement.roles == original["roles"]
    assert replacement.end_time is not None
    assert replacement.end_time >= _deadline(original)
    assert (
        getattr(
            getattr(replacement.object_, "preview", None),
            "active_embargo",
            None,
        )
        is None
    )
    # One record throughout; the re-issue wrote no participant state.
    after = dl.read_case(case.id_)
    assert after is not None
    assert (
        after.actor_participant_index == roster_before.actor_participant_index
    )


@pytest.mark.spec("SYNC-18-002")
@pytest.mark.spec("CM-11-016")
def test_each_replacement_states_the_tail_after_the_previous_ones_entries(
    actor_store: ActorStore,
) -> None:
    """Each replacement is built at its turn, so it states the tail then.

    Two stubs are re-issued by one termination: each replacement's
    ``ledgerPosition`` names the entry just before its own (SYNC-18-002),
    not the tail before the act.
    """
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    first, _ = actor_store("Vendor Two")
    second, _ = actor_store("Vendor Three")
    for actor in (finder, first, second):
        dl.create(actor)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    stubs = {
        _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)["id"]
        for invitee in (first, second)
    }

    _terminate(dl, owner.id_, case.id_)

    replacements = [
        entry
        for entry in ledger_entries(dl, case.id_)
        if entry.semantic_type == "invite_actor_to_case"
        and entry.payload_snapshot.get("inReplyTo") in stubs
    ]
    assert len(replacements) == 2
    assert [
        entry.payload_snapshot["ledgerPosition"]["logIndex"]
        for entry in replacements
    ] == [entry.log_index - 1 for entry in replacements]


@pytest.mark.spec("CLP-07-015")
@pytest.mark.spec("CM-11-016")
def test_a_termination_whose_stub_re_issue_fails_is_not_kept(
    actor_store: ActorStore,
) -> None:
    """An act and the re-issue it makes due succeed or fail as one.

    The termination and the replacement stub run in one transaction
    (ADR-0146): when the replacement's commit fails, the embargo is still in
    force, and no replacement is stored, queued or committed.  Nothing is
    left for a later run, and the stub is not stale (CM-11-016).
    """
    from test.support.ledger import fail_commits
    from vultron.core.behaviors.case.stub_invite_lifetime import (
        outstanding_stale_stubs,
    )
    from vultron.core.models._helpers import now_utc
    from vultron.core.models.case_ledger_entry import CaseLedgerEntry
    from vultron.errors import VultronBTInternalError

    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    entries_before = {e.id_ for e in dl.list_objects("CaseLedgerEntry")}
    outbox_before = list(dl.outbox_list())

    with pytest.MonkeyPatch.context() as mp:
        failed = fail_commits(
            mp,
            when=lambda kw: kw["semantic_type"] == "invite_actor_to_case",
        )
        with pytest.raises(
            VultronBTInternalError, match="VultronLedgerCommitRefusedError"
        ):
            _terminate(dl, owner.id_, case.id_)
    (replacement_id,) = failed

    stored = dl.read_case(case.id_)
    assert stored is not None
    assert stored.active_embargo_id == case.active_embargo_id
    assert dl.read(replacement_id) is None
    assert list(dl.outbox_list()) == outbox_before
    assert {
        e.id_
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
    } == entries_before
    assert outstanding_stale_stubs(dl, stored, owner.id_, now_utc()) == []


@pytest.mark.spec("CM-11-016")
def test_a_received_embargo_removal_re_issues_the_outstanding_stub(
    actor_store: ActorStore,
) -> None:
    """The same re-issue runs when the owner's termination ``Update(EmbargoEvent)`` arrives."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    assert case.active_embargo_id is not None
    embargo = dl.read(case.active_embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)

    result = route_received(
        dl,
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=case.id_,
            actor=owner.id_,
            to=[owner.id_],
            at=authored_at(),
        ),
        receiving_actor_id=owner.id_,
        trigger_activity=TriggerActivityAdapter(dl),
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    (replacement,) = [
        i for i in _invites_to(dl, invitee.id_) if i.id_ != original["id"]
    ]
    assert replacement.in_reply_to == original["id"]


@pytest.mark.spec("CM-11-014")
def test_a_re_issued_stub_uses_the_managers_configured_rsvp_window(
    actor_store: ActorStore,
) -> None:
    """The replacement's deadline follows the configured window, not the default."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    assert case.active_embargo_id is not None
    embargo = dl.read(case.active_embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)
    window = timedelta(days=2)
    config = ActorConfig(
        min_rsvp_window=timedelta(hours=1), default_rsvp_window=window
    )

    result = route_received(
        dl,
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=case.id_,
            actor=owner.id_,
            to=[owner.id_],
            at=authored_at(),
        ),
        receiving_actor_id=owner.id_,
        trigger_activity=TriggerActivityAdapter(dl),
        actor_config=config,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    (replacement,) = [
        i for i in _invites_to(dl, invitee.id_) if i.id_ != original["id"]
    ]
    assert replacement.published is not None
    assert replacement.end_time is not None
    assert replacement.end_time - replacement.published == window


@pytest.mark.spec("CM-11-016")
def test_an_open_revision_proposal_re_issues_nothing(
    actor_store: ActorStore,
) -> None:
    """While EM is REVISE no stub is stale: only the answer that decides it is."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    stored = dl.read_case(case.id_)
    assert stored is not None
    assert outstanding_stale_stubs(dl, stored, owner.id_, now_utc()) == []

    propose(stored, f"{case.id_}/embargo/revision")
    assert stored.em_state == EM.REVISE
    assert outstanding_stale_stubs(dl, stored, owner.id_, now_utc()) == []

    terminate_register(stored)
    assert stored.em_state == EM.EXITED
    assert len(outstanding_stale_stubs(dl, stored, owner.id_, now_utc())) == 1


def _send_stub_invite_during_revision(
    actor_store: ActorStore,
) -> tuple[Any, Any, Any, VulnerabilityCase, str, dict[str, Any]]:
    """Send a stub Invite while a revision of the embargo in force is open.

    Returns ``(owner, invitee, dl, case, revision_id, invite)`` with *case* the
    CASE_MANAGER's stored copy, in EM ``REVISE``.
    """
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    built, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    case = dl.read_case(built.id_)
    assert case is not None
    revision = make(
        as_EmbargoEvent, context=case.id_, end_time=days_from_now(90)
    )
    dl.create(revision)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    assert case.em_state == EM.REVISE
    in_force = case.active_embargo_id

    invite = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)

    # The stub carries the embargo in force, not the open revision (CM-17-002, CM-17-014).
    shown = in_force_embargo(wire_preview(invite))
    assert shown is not None
    assert shown["id"] == in_force
    stored = dl.read_case(case.id_)
    assert stored is not None
    return owner, invitee, dl, stored, revision.id_, invite


def _run_reissue(
    dl: SqliteDataLayer, case_id: str, owner_id: str
) -> BTExecutionResult:
    """Run the CASE_MANAGER's re-issue node once; return the BT result."""
    from vultron.core.behaviors.case.nodes.stub_reissue import (
        ReissueStubInvitesNode,
    )

    return run_tree(
        BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        ),
        tree=with_act_keys(ReissueStubInvitesNode(), {CASE_KEY: case_id}),
        actor_id=owner_id,
    )


@pytest.mark.spec("CM-11-016")
@pytest.mark.spec("CM-17-002")
def test_a_rejected_revision_does_not_reissue_a_stub_sent_in_revise(
    actor_store: ActorStore,
) -> None:
    """Rejecting the revision leaves the stub's terms in force.

    A stub sent in EM REVISE already carried the embargo in force, so when the
    owner rejects the revision nothing it carried changed: it is not stale and
    is not re-issued (CM-11-016).
    """
    owner, invitee, dl, case, revision_id, invite = (
        _send_stub_invite_during_revision(actor_store)
    )

    reject(case, revision_id)
    dl.save(case)
    assert case.em_state == EM.ACTIVE

    assert outstanding_stale_stubs(dl, case, owner.id_, now_utc()) == []
    assert _run_reissue(dl, case.id_, owner.id_).status.name == "SUCCESS"
    assert [i.id_ for i in _invites_to(dl, invitee.id_)] == [invite["id"]]


@pytest.mark.spec("CM-11-016")
@pytest.mark.spec("CM-17-002")
def test_an_activated_revision_reissues_a_stub_sent_in_revise(
    actor_store: ActorStore,
) -> None:
    """Activating the revision changes the embargo in force: re-issue the stub.

    The replacement names the stub it supersedes and carries the revision,
    now the embargo in force (CM-11-016).
    """
    owner, invitee, dl, case, revision_id, invite = (
        _send_stub_invite_during_revision(actor_store)
    )

    activate(case, revision_id)
    dl.save(case)
    assert case.em_state == EM.ACTIVE
    assert case.active_embargo_id == revision_id

    (stale,) = outstanding_stale_stubs(dl, case, owner.id_, now_utc())
    assert stale.invite_id == invite["id"]
    assert _run_reissue(dl, case.id_, owner.id_).status.name == "SUCCESS"
    (replacement,) = [
        i for i in _invites_to(dl, invitee.id_) if i.id_ != invite["id"]
    ]
    assert replacement.in_reply_to == invite["id"]
    carried = preview_embargo_id(getattr(replacement.object_, "preview", None))
    assert carried == revision_id


@pytest.mark.spec("CM-11-016")
@pytest.mark.spec("OX-06-002")
def test_a_failed_replacement_waits_while_a_later_revision_is_open(
    actor_store: ActorStore,
) -> None:
    """A replacement whose commit failed leaves nothing, so a run in EM
    REVISE re-issues nothing: no stub is stale while a proposal is open.

    The failed replacement was built, queued and committed in one
    transaction (ADR-0146), so the invitee's newest stub is still the
    original.  The revision opened after it holds the re-issue back until
    the answer that settles the embargo in force (CM-11-016); the run
    commits, queues and stores nothing.
    """
    from test.support.ledger import fail_commits
    from vultron.core.models.case_ledger_entry import CaseLedgerEntry

    owner, invitee, dl, case, revision_id, invite = (
        _send_stub_invite_during_revision(actor_store)
    )
    activate(case, revision_id)
    dl.save(case)
    with pytest.MonkeyPatch.context() as mp:
        failed = fail_commits(
            mp,
            when=lambda kw: kw["semantic_type"] == "invite_actor_to_case",
        )
        result = _run_reissue(dl, case.id_, owner.id_)
    assert result.internal_error, result
    (replacement_id,) = failed
    assert dl.read(replacement_id) is None
    assert replacement_id not in dl.outbox_list()

    stored = dl.read_case(case.id_)
    assert stored is not None
    later = make(
        as_EmbargoEvent, context=case.id_, end_time=days_from_now(120)
    )
    dl.create(later)
    propose(stored, later)
    dl.save(stored)
    write_consent_rows(dl, stored)
    assert stored.em_state == EM.REVISE
    assert stored.active_embargo_id == revision_id

    assert _run_reissue(dl, case.id_, owner.id_).status.name == "SUCCESS"

    assert [
        e.log_object_id
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry) and e.log_object_id == replacement_id
    ] == []
    assert replacement_id not in dl.outbox_list()
    assert [
        i.id_ for i in _invites_to(dl, invitee.id_) if i.id_ != invite["id"]
    ] == []


@pytest.mark.spec("CM-11-045")
def test_accept_of_a_superseded_stub_names_the_replacement_and_it_can_be_accepted(
    actor_store: ActorStore,
) -> None:
    """The old Invite is refused naming the new one; the new one joins."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    _terminate(dl, owner.id_, case.id_)
    (replacement,) = [
        i for i in _invites_to(dl, invitee.id_) if i.id_ != original["id"]
    ]

    refused = _answer(
        dl,
        as_Accept,
        manager_id=owner.id_,
        invitee_id=invitee.id_,
        invite_id=original["id"],
    )
    assert refused.disposition is HandlerDisposition.REFUSED
    assert refused.reason is not None
    assert replacement.id_ in refused.reason

    accepted = _answer(
        dl,
        as_Accept,
        manager_id=owner.id_,
        invitee_id=invitee.id_,
        invite_id=replacement.id_,
    )
    assert accepted.disposition is HandlerDisposition.APPLIED


def test_recorded_stub_invites_lists_only_this_managers_stubs_for_the_case(
    actor_store: ActorStore,
) -> None:
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = _plain_case(dl, manager.id_)
    sent = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    mine = recorded_stub_invites(dl, case.id_, manager.id_)
    assert [s.invite_id for s in mine] == [sent["id"]]
    assert recorded_stub_invites(dl, case.id_, "https://example.org/x") == []
    assert (
        recorded_stub_invites(dl, "https://example.org/other", manager.id_)
        == []
    )


def _stub(
    invite_id: str,
    *,
    minutes: int,
    in_reply_to: str | None = None,
    end_time: datetime | None = None,
) -> RecordedStubInvite:
    return RecordedStubInvite(
        invite_id=invite_id,
        invitee_id="https://example.org/actors/v",
        case_id="https://example.org/cases/c",
        published=now_utc().replace(year=2026, month=1, day=1)
        + timedelta(minutes=minutes),
        end_time=end_time,
        in_reply_to=in_reply_to,
        embargo_id=None,
        roles=("VENDOR",),
        attributed_to=None,
    )


class TestReplacementFor:
    """Which stub supersedes which (CM-11-016)."""

    def test_current_stub_has_no_replacement(self) -> None:
        a = _stub("a", minutes=0)
        assert replacement_for(a, [a]) is None

    def test_replacement_that_names_the_stub_supersedes_it(self) -> None:
        a = _stub("a", minutes=0)
        b = _stub("b", minutes=1, in_reply_to="a")
        assert replacement_for(a, [a, b]) == b
        assert replacement_for(b, [a, b]) is None

    def test_an_older_stub_left_live_by_a_reinvite_is_superseded_too(
        self,
    ) -> None:
        a = _stub("a", minutes=0)
        b = _stub("b", minutes=1)  # re-invite: names nothing
        c = _stub("c", minutes=2, in_reply_to="b")  # embargo change
        assert replacement_for(a, [a, b, c]) == c
        assert replacement_for(b, [a, b, c]) == c

    def test_the_newest_replacement_wins(self) -> None:
        a = _stub("a", minutes=0)
        b = _stub("b", minutes=1, in_reply_to="a")
        c = _stub("c", minutes=2, in_reply_to="b")
        assert replacement_for(a, [a, b, c]) == c


class TestExpired:
    def test_no_deadline_never_expires(self) -> None:
        assert not stub_invite_expired(_stub("a", minutes=0), now_utc())

    def test_deadline_is_expired_at_the_instant_it_arrives(self) -> None:
        deadline = now_utc()
        stub = _stub("a", minutes=0, end_time=deadline)
        assert stub_invite_expired(stub, deadline)
        assert not stub_invite_expired(stub, deadline - timedelta(seconds=1))


@pytest.mark.spec("CM-11-016")
@pytest.mark.spec("CLP-10-025")
def test_the_end_time_decision_commits_the_reissued_stub_invite_last(
    actor_store: ActorStore,
) -> None:
    """The end-time clock decision commits one CASE_MANAGER entry per AS2
    activity: the ``Update``, the ``Add(CaseStatus)``, then the stub
    ``Invite`` re-issued with the ended embargo's terms gone."""
    owner, dl = actor_store("Vendor Owner")
    finder, _ = actor_store("Finder")
    invitee, _ = actor_store("Vendor Two")
    dl.create(finder)
    dl.create(invitee)
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    original = _send_stub_invite(dl, owner.id_, case.id_, invitee.id_)
    # The embargo's end time passes while the stub is still outstanding.
    case = dl.read_case(case.id_)
    assert case is not None
    assert case.active_embargo_id is not None
    retime(dl, case.id_, case.active_embargo_id, now_utc())
    before = {e.id_ for e in ledger_entries(dl, case.id_)}

    run_end_time_check(dl, case.id_, owner.id_)

    added = [e for e in ledger_entries(dl, case.id_) if e.id_ not in before]
    assert [e.payload_snapshot["type"] for e in added] == [
        "Update",
        "Add",
        "Invite",
    ]
    assert all(e.payload_snapshot["actor"] == owner.id_ for e in added)
    assert added[-1].payload_snapshot["inReplyTo"] == original["id"]


class _Built(Exception):
    """Stops the re-issue once the build's inputs are captured."""


@pytest.mark.spec("CM-11-044")
@pytest.mark.spec("CM-24-020")
@pytest.mark.parametrize(
    ("asker", "credited"),
    [
        ("https://example.org/actors/owner", True),
        ("https://example.org/actors/manager", False),
    ],
    ids=["delegated", "self-asked"],
)
def test_a_re_issue_credits_the_asker_and_names_the_stub_it_supersedes(
    monkeypatch: pytest.MonkeyPatch, asker: str, credited: bool
) -> None:
    """A replacement continues the thread of stub Invites (CM-11-044).

    It credits whoever asked for the stub it replaces, carrying out what that
    stub carried out, and on the wire names the stub it supersedes.  A stub
    the CASE_MANAGER asked for itself credits no one (CM-24-021).
    """
    from vultron.core.behaviors.case.nodes import stub_reissue

    captured: dict[str, Any] = {}

    def _capture(**kwargs: Any) -> tuple[str, str]:
        captured.update(kwargs)
        raise _Built

    monkeypatch.setattr(stub_reissue, "build_stub_invite", _capture)
    node = stub_reissue.ReissueStubInvitesNode()
    # The node reads its case from /case_id when it ticks (BTND-01-008);
    # this test calls the build step directly, so it sets the case read.
    node.case_id = "https://example.org/cases/c"
    node.actor_id = "https://example.org/actors/manager"
    node.trigger_activity_factory = object()  # type: ignore[assignment]
    node._require_act_instant = now_utc
    stale = dataclasses.replace(
        _stub(
            "https://example.org/invites/stale",
            minutes=0,
            in_reply_to="https://example.org/activities/request",
        ),
        attributed_to=asker,
    )

    # The row decision is not under test; the build runs at the entry's turn.
    monkeypatch.setattr(
        node,
        "_invitee_row_decision",
        lambda *_a: EmbargoDecision(case_id=node.case_id, act=None, rows=()),
    )
    monkeypatch.setattr(
        stub_reissue, "stub_invite_rsvp_stamp", lambda *_a: MagicMock()
    )
    (sent,) = node._reissue(MagicMock(), MagicMock(), stale, None)
    assert sent.commit is not None

    with pytest.raises(_Built):
        sent.commit.build()

    assert captured["in_reply_to"] == "https://example.org/invites/stale"
    authorship = captured["authorship"]
    if credited:
        assert authorship.attributed_to == asker
        assert (
            authorship.in_reply_to == "https://example.org/activities/request"
        )
    else:
        assert authorship.attributed_to is None
        assert authorship.in_reply_to is None


@pytest.mark.spec("CM-11-014")
def test_the_deadline_cap_reads_the_registered_embargo_in_force() -> None:
    """The cap is the end of the embargo the stub carries, read from the
    register (ADR-0202); a case with no embargo in force has no cap."""
    case_id = "https://example.org/cases/deadline-cap"
    embargo = make(EmbargoEvent, context=case_id, end_time=days_from_now(3))
    case = make(
        VulnerabilityCase,
        id_=case_id,
        attributed_to="https://example.org/actors/owner",
        embargo_register=register(active=embargo),
    )

    assert current_preview_embargo_end(case) == embargo.end_time
    bare = make(
        VulnerabilityCase,
        id_=case_id,
        attributed_to="https://example.org/actors/owner",
    )
    assert current_preview_embargo_end(bare) is None
