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
"""Embargo revision negotiation relays through the CASE_MANAGER (EP-09, ADR-0113).

A participant proposes a revision to the CASE_MANAGER only.  The CASE_MANAGER
moves the canonical case to ``EM.REVISE``, commits, then relays an
``Invite(EmbargoEvent)`` to every participant except the proposer.  A
participant that receives an Invite writes no case or consent state on receipt;
consent moves when the CASE_MANAGER commits its answer.  A revision Invite to a
signatory changes none of its existing consent rows.

The manager-side relay (EP-09-001, EP-09-002, EP-09-004) landed with #3913;
the participant side and the replay of every relay entry (EP-09-003,
EP-09-007) with #3915 (``test_embargo_relay_replay.py``, beside this file,
pins the replay across per-actor stores); the sole-recipient invitee
(EP-09-010) with #3963; the manager-authored RSVP deadline (CM-28-012,
CM-28-013) with #3961.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, cast

import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act, run_tree
from test.support.embargo_register import (
    activate,
    terminate,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.misrouted_invite import readdressed
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.nodes.proposer_port import (
    attributed_proposer_id,
)
from vultron.core.behaviors.status.nodes import ThreatTerminationBranchNode
from vultron.core.models.activity import VultronActivity
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent_semantic_types import (
    CREATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import (
    ThreatSignalCause,
    threat_signals_of,
)
from vultron.core.models.events.embargo import (
    InviteToEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.predicates.addressing import normalise_actor_id
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.core.use_cases.received.embargo import (
    InviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from .conftest import make_embargo_case_with_actor

MANAGER = "https://example.org/users/coord"
PROPOSER = "https://example.org/users/vendor"
OTHER_A = "https://example.org/users/vendor-a"
OTHER_B = "https://example.org/users/vendor-b"


def _active_case_with_revision(
    case_id: str,
    *,
    store_actor: str,
    participants: list[str],
    active: bool = True,
) -> tuple[SqliteDataLayer, as_EmbargoEvent]:
    """Case at ``EM.ACTIVE`` under embargo A, plus a proposed revision B.

    With ``active=False`` embargo A is stored but never enters the case's
    register, so the case stays at ``EM.NONE``.

    The store belongs to *store_actor*; the CASE_MANAGER role holder is
    ``MANAGER`` in every store so the role gate reads the same everywhere.
    """
    dl, _, case, embargo_a = make_embargo_case_with_actor(
        case_id,
        MANAGER,
        extra_participants=participants,
        case_manager_actor_id=MANAGER,
    )
    if store_actor != MANAGER:
        # The same case, replicated into a participant's own store.
        replica = SqliteDataLayer("sqlite:///:memory:", actor_id=store_actor)
        for obj_id in [
            case.id_,
            embargo_a.id_,
            *(str(p) for p in case.case_participants),
            *(str(p) for p in case.actor_participant_index.values()),
        ]:
            obj = dl.read(obj_id)
            if obj is not None and replica.read(obj_id) is None:
                replica.create(obj)
        dl = replica
    case_read = cast(VulnerabilityCase, dl.read(case_id))
    if active:
        activate(case_read, embargo_a)
        dl.save(case_read)
        write_consent_rows(dl, case_read)
    # Under an active embargo only a signatory is an active participant
    # (CM-10-004), and only an active participant's proposal is acted on
    # (ADR-0115), so the proposer is bound to embargo A.
    proposer_record_id = case_read.actor_participant_index.get(PROPOSER)
    if active and proposer_record_id is not None:
        proposer_record = cast(CaseParticipant, dl.read(proposer_record_id))
        proposer_record.sign_embargo(embargo_a.id_)
        dl.save(proposer_record)

    revision = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/revision",
        content="Longer terms",
        context=case_id,
        end_time=days_from_now(90),
    )
    dl.create(revision)
    return dl, revision


def _consent_of(
    dl: SqliteDataLayer, case_id: str, actor_id: str, embargo_id: str
) -> EmbargoConsentState | None:
    """*actor_id*'s consent row for *embargo_id*.

    ``None`` when this store's register holds no entry for the embargo, so no
    participant has a row for it (ADR-0122); a never-asked participant on an
    embargo the register holds is ``UNINVITED``.
    """
    case = cast(VulnerabilityCase, dl.read(case_id))
    if case.registered_embargo(embargo_id) is None:
        return None
    participant = cast(
        CaseParticipant, dl.read(case.actor_participant_index[actor_id])
    )
    return participant.consent_for(embargo_id)


def _active_id(dl: SqliteDataLayer, case_id: str) -> str:
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.active_embargo_id is not None
    return case.active_embargo_id


def _deliver(
    dl: SqliteDataLayer,
    activity: as_Invite,
    make_payload: Callable[..., Any],
    receiving_actor_id: str,
) -> HandlerResult:
    """Deliver *activity* into *dl* with the ports the inbox adapter injects.

    The CASE_MANAGER's commit renders the received activity through the wire
    render port and its relay constructs Invites through the trigger-activity
    port, so both are wired exactly as ``inbox_handler`` wires them.
    """
    dl.create(activity)
    event = make_payload(
        activity, receiving_actor_id=receiving_actor_id, at=dl
    )
    return run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )


@pytest.mark.spec("EP-09-001")
@pytest.mark.spec("EMB-03-001")
def test_case_manager_moves_canonical_case_to_revise(
    make_payload: Callable[..., Any],
) -> None:
    """The Participant receiving EV is the CASE_MANAGER: ACTIVE → REVISE.

    "Emit EK" is discharged by the commit of the received EV and its
    ``Add(CaseLedgerEntry)``; no acknowledgement message is queued.
    """
    case_id = "https://example.org/cases/relay-revise"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER]
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/revision",
        at=authored_at(),
    )

    _deliver(dl, proposal, make_payload, receiving_actor_id=MANAGER)

    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.REVISE
    _assert_ek_discharged_by_commit(dl, case_id, proposal.id_)


@pytest.mark.spec("EP-09-002")
def test_case_manager_invites_every_participant_except_the_proposer(
    make_payload: Callable[..., Any],
) -> None:
    """One relayed Invite per non-proposer, actor=CASE_MANAGER, attributedTo=proposer."""
    case_id = "https://example.org/cases/relay-fanout"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/revision",
        at=authored_at(),
    )

    _deliver(dl, proposal, make_payload, receiving_actor_id=MANAGER)

    # The commit's Add(CaseLedgerEntry) fan-out shares the outbox;
    # only the Invites are the relay.
    relayed = [
        a
        for a in (cast(VultronActivity, dl.read(i)) for i in dl.outbox_list())
        if a.type_ == "Invite"
    ]
    recipients = sorted(r for a in relayed for r in (a.to or []))
    assert relayed, "no Invite was relayed"
    assert recipients == sorted([OTHER_A, OTHER_B])
    assert all(a.actor == MANAGER for a in relayed)
    assert all(a.attributed_to == PROPOSER for a in relayed)


@pytest.mark.spec("EP-09-003")
@pytest.mark.spec("EMB-15-001")
def test_participant_writes_no_consent_on_receipt_of_relayed_invite(
    make_payload: Callable[..., Any],
) -> None:
    """A relayed Invite is stored and answered; consent moves via the ledger."""
    case_id = "https://example.org/cases/relay-no-write"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=OTHER_A, participants=[PROPOSER, OTHER_A]
    )
    assert _consent_of(dl, case_id, OTHER_A, revision.id_) is None
    relayed = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=MANAGER,
        attributed_to=PROPOSER,
        to=[OTHER_A],
        id_=f"{case_id}/embargo_invites/other-a",
        at=authored_at(),
    )

    verdict = _deliver(dl, relayed, make_payload, receiving_actor_id=OTHER_A)

    assert verdict.disposition is HandlerDisposition.APPLIED
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.ACTIVE
    assert case.proposed_embargo_ids == []
    assert _consent_of(dl, case_id, OTHER_A, revision.id_) is None
    assert dl.read(relayed.id_) is not None, "the Invite was not stored"
    answers = _outbox_of_type(dl, "Accept")
    assert len(answers) == 1, "the invitee did not answer its Invite"
    assert answers[0].actor == OTHER_A
    assert answers[0].to == [MANAGER]


@pytest.mark.spec("EP-09-004")
def test_revision_invite_to_a_signatory_succeeds_and_changes_nothing(
    make_payload: Callable[..., Any],
) -> None:
    """A signatory is asked about the revision; its receiving side writes nothing."""
    case_id = "https://example.org/cases/relay-signatory"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=OTHER_A, participants=[PROPOSER, OTHER_A]
    )
    case = cast(VulnerabilityCase, dl.read(case_id))
    signatory = cast(
        CaseParticipant, dl.read(case.actor_participant_index[OTHER_A])
    )
    active_id = _active_id(dl, case_id)
    signatory.apply_pec_transition(
        active_id, PEC_Trigger.AGREE, entry_status=EmbargoRegisterStatus.ACTIVE
    )
    dl.save(signatory)
    relayed = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=MANAGER,
        attributed_to=PROPOSER,
        to=[OTHER_A],
        id_=f"{case_id}/embargo_invites/other-a",
        at=authored_at(),
    )

    verdict = _deliver(dl, relayed, make_payload, receiving_actor_id=OTHER_A)

    assert verdict.disposition is HandlerDisposition.APPLIED
    assert (
        _consent_of(dl, case_id, OTHER_A, active_id)
        == EmbargoConsentState.AGREED
    )
    assert _consent_of(dl, case_id, OTHER_A, revision.id_) is None


def _unbound_case(
    case_id: str, *, store_actor: str, participants: list[str]
) -> tuple[SqliteDataLayer, as_EmbargoEvent]:
    """Case at ``EM.NONE`` with no embargo, plus a first proposal."""
    dl, _ = _active_case_with_revision(
        case_id,
        store_actor=store_actor,
        participants=participants,
        active=False,
    )
    assert cast(VulnerabilityCase, dl.read(case_id)).em_state == EM.NONE
    first = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/first",
        content="First terms",
        context=case_id,
        end_time=days_from_now(45),
    )
    dl.create(first)
    return dl, first


def _deadline_of(
    dl: SqliteDataLayer, case_id: str, actor_id: str, embargo_id: str
) -> datetime | None:
    """The RSVP deadline on *actor_id*'s row for *embargo_id* (CM-28-013).

    ``None`` when the store's register holds no entry for the embargo.
    """
    case = cast(VulnerabilityCase, dl.read(case_id))
    if case.registered_embargo(embargo_id) is None:
        return None
    participant = cast(
        CaseParticipant, dl.read(case.actor_participant_index[actor_id])
    )
    return participant.rsvp_deadline_for(embargo_id)


def _outbox_of_type(dl: SqliteDataLayer, type_: str) -> list[VultronActivity]:
    return [
        a
        for a in (cast(VultronActivity, dl.read(i)) for i in dl.outbox_list())
        if a.type_ == type_
    ]


def _terminations(dl: SqliteDataLayer) -> list[VultronActivity]:
    """The termination ``Update`` activities sent (ADR-0203).

    The CASE_MANAGER's own ``Update`` is addressed to nobody, so each one
    counts as the ``Update`` the ``Announce`` to each recipient carries.
    """
    carried: dict[str, VultronActivity] = {}
    for a in _outbox_of_type(dl, "Announce"):
        act = a.object_
        if (
            getattr(act, "type_", None) == "Update"
            and getattr(getattr(act, "object_", None), "status", None)
            is EmbargoRegisterStatus.TERMINATED
        ):
            carried.setdefault(cast(str, getattr(act, "id_", None)), a)
    return list(carried.values())


def _relayed_invites(dl: SqliteDataLayer) -> list[VultronActivity]:
    return _outbox_of_type(dl, "Invite")


def _assert_ek_discharged_by_commit(
    dl: SqliteDataLayer, case_id: str, proposal_id: str
) -> None:
    """The proposal is committed and announced, and no ack is queued.

    "Emit EK" is discharged by the CASE_MANAGER's commit of the received
    proposal and its ``Add(CaseLedgerEntry)`` (EP-09-009). Call it on a
    case whose only other participant is the proposer, so no Invite is relayed.
    """
    committed = [
        e
        for e in _ledger_entries(dl, case_id)
        if e.log_object_id == proposal_id
    ]
    assert len(committed) == 1, "the received proposal is committed once"
    announced = [
        a.object_
        if isinstance(a.object_, str)
        else cast(CoreObject, a.object_).id_
        for a in _outbox_of_type(dl, "Add")
        if a.object_ is not None
    ]
    assert committed[0].id_ in announced, "the proposal's entry is announced"
    queued = {
        cast(VultronActivity, dl.read(i)).type_ for i in dl.outbox_list()
    }
    assert queued == {"Add"}, "no acknowledgement message is queued"


@pytest.mark.spec("EP-09-001")
@pytest.mark.spec("EMB-01-001")
def test_case_manager_moves_first_proposal_to_proposed(
    make_payload: Callable[..., Any],
) -> None:
    """The Participant receiving EP is the CASE_MANAGER: NONE → PROPOSED.

    "Emit EK" is discharged by the commit of the received EP and its
    ``Add(CaseLedgerEntry)``; no acknowledgement message is queued.
    """
    case_id = "https://example.org/cases/relay-first"
    dl, first = _unbound_case(
        case_id, store_actor=MANAGER, participants=[PROPOSER]
    )
    proposal = em_propose_embargo_activity(
        first,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/first",
        at=authored_at(),
    )

    _deliver(dl, proposal, make_payload, receiving_actor_id=MANAGER)

    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.PROPOSED
    _assert_ek_discharged_by_commit(dl, case_id, proposal.id_)


@pytest.mark.spec("CM-28-012")
def test_relayed_invites_carry_the_managers_rsvp_deadline(
    make_payload: Callable[..., Any],
) -> None:
    """Each relayed Invite has end_time = its own published + the window."""
    case_id = "https://example.org/cases/relay-deadline-wire"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/revision",
        at=authored_at(),
    )

    _deliver(dl, proposal, make_payload, receiving_actor_id=MANAGER)

    relayed = _relayed_invites(dl)
    assert relayed, "no Invite was relayed"
    for invite in relayed:
        assert invite.published is not None
        assert invite.end_time is not None
        # The default window; the revision ends far beyond it (EP-07-006).
        assert invite.end_time - invite.published == timedelta(days=7)


@pytest.mark.spec("CM-28-013")
def test_manager_stores_invitee_deadline_at_its_commit(
    make_payload: Callable[..., Any],
) -> None:
    """The invitee's deadline appears in the manager's store after the relay."""
    case_id = "https://example.org/cases/relay-deadline-store"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/revision",
        at=authored_at(),
    )

    _deliver(dl, proposal, make_payload, receiving_actor_id=MANAGER)

    relayed = [i for i in _relayed_invites(dl) if i.to == [OTHER_A]]
    assert len(relayed) == 1
    assert relayed[0].end_time is not None
    # The record takes exactly the deadline the Invite carried (CM-28-013).
    assert (
        _deadline_of(dl, case_id, OTHER_A, revision.id_) == relayed[0].end_time
    )


@pytest.mark.spec("CM-28-024")
@pytest.mark.spec("EP-09-003")
def test_participant_stores_no_deadline_on_receipt(
    make_payload: Callable[..., Any],
) -> None:
    """A relayed Invite is stored; the deadline arrives by replay, not receipt."""
    case_id = "https://example.org/cases/relay-deadline-replica"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=OTHER_A, participants=[PROPOSER, OTHER_A]
    )
    relayed = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=MANAGER,
        attributed_to=PROPOSER,
        to=[OTHER_A],
        id_=f"{case_id}/embargo_invites/other-a",
        at=authored_at(),
    )

    _deliver(dl, relayed, make_payload, receiving_actor_id=OTHER_A)

    assert _deadline_of(dl, case_id, OTHER_A, revision.id_) is None


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("EP-09-026")
def test_invite_with_several_recipients_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The invitee is the sole ``to`` recipient; several is a misrouting."""
    case_id = "https://example.org/cases/relay-two-recipients"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=OTHER_A, participants=[PROPOSER, OTHER_A, OTHER_B]
    )
    invite = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=MANAGER,
        attributed_to=PROPOSER,
        to=[OTHER_A],
        id_=f"{case_id}/embargo_invites/pair",
        at=authored_at(),
    )
    # No factory builds an Invite to several actors (EP-09-010).
    invite = readdressed(invite, [OTHER_A, OTHER_B])

    result = _deliver(dl, invite, make_payload, receiving_actor_id=OTHER_A)

    assert result.disposition is HandlerDisposition.REFUSED
    reason = (result.reason or "").lower()
    assert "names 2 'to' recipients" in reason, "the refusal names the count"


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("EP-09-026")
def test_invite_with_no_recipient_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """No ``to`` recipient means no invitee; refuse rather than guess."""
    case_id = "https://example.org/cases/relay-no-recipient"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=OTHER_A, participants=[PROPOSER, OTHER_A]
    )
    invite = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=MANAGER,
        attributed_to=PROPOSER,
        to=[OTHER_A],
        id_=f"{case_id}/embargo_invites/nobody",
        at=authored_at(),
    )
    # Its target still names an invitee, so it matches the embargo Invite
    # pattern and reaches the recipient check (VAM-05-005, EP-09-026).
    invite = readdressed(invite, [])

    result = _deliver(dl, invite, make_payload, receiving_actor_id=OTHER_A)

    assert result.disposition is HandlerDisposition.REFUSED
    reason = (result.reason or "").lower()
    assert "names 0 'to' recipients" in reason, "the refusal names the count"


@pytest.mark.spec("EP-09-009")
def test_no_embargo_acknowledgement_message_exists() -> None:
    """The CASE_MANAGER's commit is the EK; no ack semantic or pattern exists."""
    from vultron.core.models.events.base import MessageSemantics
    from vultron.wire.as2.extractor import _instances

    ack_semantics = [
        m.name
        for m in MessageSemantics
        if "ACK" in m.name and "EMBARGO" in m.name
    ]
    assert ack_semantics == []
    ack_patterns = [
        name for name in dir(_instances) if "Ack" in name and "Embargo" in name
    ]
    assert ack_patterns == []


# ---------------------------------------------------------------------------
# The CASE_MANAGER's adjudication and relay, beyond the marker tests above
# (#3913: AC-1 through AC-3).
# ---------------------------------------------------------------------------


def _ledger_entries(
    dl: SqliteDataLayer, case_id: str
) -> list[CaseLedgerEntry]:
    entries = [
        cast(CaseLedgerEntry, e)
        for e in dl.list_objects("CaseLedgerEntry")
        if cast(CaseLedgerEntry, e).context == case_id
    ]
    return sorted(entries, key=lambda e: e.log_index)


def _participant_of(
    dl: SqliteDataLayer, case_id: str, actor_id: str
) -> CaseParticipant:
    case = cast(VulnerabilityCase, dl.read(case_id))
    return cast(
        CaseParticipant, dl.read(case.actor_participant_index[actor_id])
    )


def _proposer_of(
    event: InviteToEmbargoOnCaseReceivedEvent, dl: SqliteDataLayer
) -> str:
    """The proposer the received Invite tree publishes for *event*."""
    attributed_to = event.activity.attributed_to
    assert event.context_id is not None
    return attributed_proposer_id(
        dl,
        sender_id=event.actor_id,
        attributed_to=(
            normalise_actor_id(attributed_to) if attributed_to else None
        ),
        case_id=event.context_id,
        activity_id=event.activity_id,
    )


def _proposal(
    revision: EmbargoEvent,
    case_id: str,
    *,
    actor: str = PROPOSER,
    **kwargs: Any,
) -> as_Invite:
    return em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=actor,
        to=[MANAGER],
        id_=kwargs.pop("id_", f"{case_id}/embargo_proposals/revision"),
        **kwargs,
        at=authored_at(),
    )


@pytest.mark.spec("EP-09-001")
@pytest.mark.spec("EMB-01-003")
@pytest.mark.spec("EP-09-020")
def test_counter_proposal_at_proposed_commits_without_a_transition(
    make_payload: Callable[..., Any],
) -> None:
    """A second EP while PROPOSED is recorded; EM stays PROPOSED."""
    case_id = "https://example.org/cases/relay-counter-proposed"
    dl, first = _unbound_case(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    _deliver(dl, _proposal(first, case_id), make_payload, MANAGER)
    assert cast(
        VulnerabilityCase, dl.read(case_id)
    ).current_status.em.state == (EM.PROPOSED)
    counter = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/counter",
        content="Counter terms",
        context=case_id,
        end_time=days_from_now(30),
    )
    dl.create(counter)
    entries_before = len(_ledger_entries(dl, case_id))

    verdict = _deliver(
        dl,
        _proposal(
            counter,
            case_id,
            actor=OTHER_A,
            id_=f"{case_id}/embargo_proposals/counter",
        ),
        make_payload,
        MANAGER,
    )

    assert verdict.disposition is HandlerDisposition.APPLIED
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.PROPOSED
    assert set(case.proposed_embargo_ids) >= {first.id_, counter.id_}
    assert len(_ledger_entries(dl, case_id)) > entries_before


@pytest.mark.spec("EP-09-001")
@pytest.mark.spec("EMB-03-002")
@pytest.mark.spec("EP-09-020")
def test_counter_revision_at_revise_commits_without_a_transition(
    make_payload: Callable[..., Any],
) -> None:
    """A second EV while REVISE is recorded; EM stays REVISE."""
    case_id = "https://example.org/cases/relay-counter-revise"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)
    assert cast(
        VulnerabilityCase, dl.read(case_id)
    ).current_status.em.state == (EM.REVISE)
    counter = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/counter",
        content="Counter revision",
        context=case_id,
        end_time=days_from_now(75),
    )
    dl.create(counter)
    # OTHER_A is bound to the active embargo, so its counter is admissible.
    other_a = _participant_of(dl, case_id, OTHER_A)
    other_a.sign_embargo(_active_id(dl, case_id))
    dl.save(other_a)

    verdict = _deliver(
        dl,
        _proposal(
            counter,
            case_id,
            actor=OTHER_A,
            id_=f"{case_id}/embargo_proposals/counter",
        ),
        make_payload,
        MANAGER,
    )

    assert verdict.disposition is HandlerDisposition.APPLIED
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.REVISE
    assert counter.id_ in case.proposed_embargo_ids
    # The counter went out to the participant that did not propose it.
    assert [
        a.to for a in _relayed_invites(dl) if a.attributed_to == OTHER_A
    ] == [[PROPOSER]]


@pytest.mark.spec("EP-09-001")
def test_an_exited_case_refuses_a_proposal_before_committing(
    make_payload: Callable[..., Any],
) -> None:
    """EXITED admits no proposal; the refusal leaves no canonical entry."""
    case_id = "https://example.org/cases/relay-exited"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    case = cast(VulnerabilityCase, dl.read(case_id))
    terminate(case)
    dl.save(case)

    verdict = _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert "EXITED" in (verdict.reason or "")
    assert _ledger_entries(dl, case_id) == []
    assert _relayed_invites(dl) == []
    assert cast(
        VulnerabilityCase, dl.read(case_id)
    ).current_status.em.state == (EM.EXITED)


@pytest.mark.spec("EP-09-001")
@pytest.mark.spec("EMB-03-003")
@pytest.mark.spec("EMB-03-004")
@pytest.mark.spec("EP-09-021")
def test_a_revision_of_a_public_case_is_refused_with_a_reject(
    make_payload: Callable[..., Any],
) -> None:
    """P/X/A set: the manager refuses the revision and the case stays ACTIVE.

    The CASE_MANAGER refuses a proposal on a public, exploited or attacked
    case (EP-09-021) with a ``Reject`` of it to the proposer, and adopts nothing: the
    revision enters no register step and no Invite is relayed.  EP-09-001
    is how the CASE_MANAGER topology realises EMB-03-004's refusal; the
    clause itself binds the participants a relayed Invite reaches, pinned in
    ``test_embargo_relay_replay.py``.  The proposal does not end the embargo
    either: the public, exploit or attack fact does, through the CS
    public-event cascade (``ThreatTerminationBranchNode``), whenever that
    fact becomes known — see ``test_a_racing_revision_is_refused_and_the_cascade_ends_the_embargo``.
    """
    case_id = "https://example.org/cases/relay-public"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    case = cast(VulnerabilityCase, dl.read(case_id))
    case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    dl.save(case)

    verdict = _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)

    assert verdict.disposition is HandlerDisposition.REFUSED
    # The refusal cites EMB-01-002: EMB-03-004 answers a revision with the
    # Reject of the Invite that EMB-01-002 requires for a proposal.
    assert "EMB-01-002" in (verdict.reason or "")
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.ACTIVE
    rejects = [
        a
        for a in (cast(VultronActivity, dl.read(i)) for i in dl.outbox_list())
        if a.type_ == "Reject"
    ]
    assert [a.to for a in rejects] == [[PROPOSER]]
    assert _relayed_invites(dl) == []


@pytest.mark.spec("EMB-03-003")
@pytest.mark.spec("EP-09-001")
@pytest.mark.parametrize("em_at_race", [EM.ACTIVE, EM.REVISE])
@pytest.mark.parametrize(
    "pxa_state",
    [CS_pxa.Pxa, CS_pxa.pXa, CS_pxa.pxA],
    ids=["public", "exploit", "attacks"],
)
def test_a_racing_revision_is_refused_and_the_cascade_ends_the_embargo(
    make_payload: Callable[..., Any], pxa_state: CS_pxa, em_at_race: EM
) -> None:
    """A revision that races the cascade is refused; the cascade ends the embargo.

    The CASE_MANAGER has recorded P, X or A but the public-event cascade has
    not torn the embargo down yet, so the case is still ``ACTIVE`` (or
    ``REVISE``, with an earlier revision open) when a revision arrives.
    The proposal is at most the occasion on which the CASE_MANAGER finds the
    case public: it is refused (EP-09-021) and ends nothing.  The embargo
    ends when the cascade runs, and its termination records the threat
    signal as its cause, not the proposal (EMB-03-003).
    """
    case_id = (
        f"https://example.org/cases/relay-race-{em_at_race.name}"
        f"-{pxa_state.name}"
    )
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    active_id = _active_id(dl, case_id)
    racing, racer = revision, PROPOSER
    if em_at_race is EM.REVISE:
        # An earlier revision, admitted before P/X/A, holds the case at
        # REVISE; the racing proposal is OTHER_A's counter-revision.
        _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)
        racing, racer = (
            make(
                as_EmbargoEvent,
                id_=f"{case_id}/embargo_events/counter",
                content="Counter revision",
                context=case_id,
                end_time=days_from_now(75),
            ),
            OTHER_A,
        )
        dl.create(racing)
        other_a = _participant_of(dl, case_id, OTHER_A)
        other_a.sign_embargo(active_id)
        dl.save(other_a)
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == em_at_race
    case.append_case_status(ACT_AT, pxa=pxa_state)
    dl.save(case)
    invites_before = len(_relayed_invites(dl))
    proposed_before = list(case.proposed_embargo_ids)
    assert proposed_before == (
        [revision.id_] if em_at_race is EM.REVISE else []
    )

    verdict = _deliver(
        dl,
        _proposal(
            racing,
            case_id,
            actor=racer,
            id_=f"{case_id}/embargo_proposals/racing",
        ),
        make_payload,
        MANAGER,
    )

    # The proposal path refuses and ends nothing.
    assert verdict.disposition is HandlerDisposition.REFUSED
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == em_at_race
    assert case.active_embargo_id == active_id
    assert case.registered_embargo(racing.id_) is None
    # An earlier open revision (at REVISE) is left open, not withdrawn.
    assert case.proposed_embargo_ids == proposed_before
    assert [a.to for a in _outbox_of_type(dl, "Reject")] == [[racer]]
    assert _terminations(dl) == []
    assert len(_relayed_invites(dl)) == invites_before

    # The cascade reacting to the recorded P/X/A status ends the embargo.
    result = run_tree(
        BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=ThreatTerminationBranchNode(
            status_obj=case.current_status, case_id=case_id
        ),
        actor_id=MANAGER,
    )

    assert result.status == Status.SUCCESS
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.EXITED
    assert case.active_embargo_id is None
    assert case.proposed_embargo_ids == []
    ended = case.registered_embargo(active_id)
    assert ended is not None
    assert ended.status is EmbargoRegisterStatus.TERMINATED
    recorded = ended.termination
    assert recorded is not None
    assert recorded.cause == ThreatSignalCause(
        signals=threat_signals_of(pxa_state)
    )
    # The refused revision never entered the register, even as the embargo
    # it would have revised ended.
    assert case.registered_embargo(racing.id_) is None
    assert len(_terminations(dl)) == 1


@pytest.mark.spec("EP-09-002")
@pytest.mark.spec("CLP-10-006")
def test_each_relayed_invite_is_committed_after_the_proposal(
    make_payload: Callable[..., Any],
) -> None:
    """One entry for the received proposal, then one per relayed Invite."""
    case_id = "https://example.org/cases/relay-commits"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )

    _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)

    everything = [e.semantic_type for e in _ledger_entries(dl, case_id)]
    # The proposal (the PROPOSE step), each participant's new row, then each
    # relayed Invite followed by its invitee's row (ADR-0124, CLP-07-021).
    invite, created, updated = (
        "invite_to_embargo_on_case",
        CREATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
        UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
    )
    rows = len(
        cast(VulnerabilityCase, dl.read(case_id)).actor_participant_index
    )
    assert everything == [
        invite,
        *[created] * rows,
        invite,
        updated,
        invite,
        updated,
    ]
    entries = [
        e
        for e in _ledger_entries(dl, case_id)
        if e.semantic_type == "invite_to_embargo_on_case"
    ]
    assert len(entries) == 3
    snapshots = [e.payload_snapshot for e in entries]
    assert snapshots[0]["actor"] == PROPOSER
    assert [s["actor"] for s in snapshots[1:]] == [MANAGER, MANAGER]
    assert {s["attributedTo"] for s in snapshots[1:]} == {PROPOSER}
    assert sorted(s["to"][0] for s in snapshots[1:]) == sorted(
        [OTHER_A, OTHER_B]
    )
    # The committed snapshot is the delivered body (VM-08-003).
    queued = {a.id_ for a in _relayed_invites(dl)}
    assert {s["id"] for s in snapshots[1:]} == queued


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CM-24-023")
def test_each_consent_row_entry_names_its_immediate_cause(
    make_payload: Callable[..., Any],
) -> None:
    """The proposal (A) causes the rows it creates and the relayed Invites
    (B), each naming A; each Invite causes its invitee's ``INVITED`` row (C),
    which names that Invite, not A (RF-08-005, ADR-0204)."""
    case_id = "https://example.org/cases/relay-rows-name-the-proposal"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    proposal = _proposal(revision, case_id)

    _deliver(dl, proposal, make_payload, MANAGER)

    entries = _ledger_entries(dl, case_id)
    created = [
        e.payload_snapshot
        for e in entries
        if e.semantic_type == CREATE_EMBARGO_CONSENT_SEMANTIC_TYPE
    ]
    updated = [
        e.payload_snapshot
        for e in entries
        if e.semantic_type == UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE
    ]
    relayed = {a.id_ for a in _relayed_invites(dl)}
    assert created
    assert updated
    assert relayed
    # Fan-out: A causes the created rows.
    assert {row["inReplyTo"] for row in created} == {proposal.id_}
    # Chain: each Invite B causes its INVITED row C.
    assert {row["inReplyTo"] for row in updated} == relayed


@pytest.mark.spec("EP-09-002")
@pytest.mark.spec("MSM-07-002")
@pytest.mark.spec("CM-18-003")
def test_invitees_move_to_invited_at_the_managers_commit(
    make_payload: Callable[..., Any],
) -> None:
    """AC-3: the invitee's INVITE is written where the manager commits the Invite."""
    case_id = "https://example.org/cases/relay-invited"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    for actor in (MANAGER, PROPOSER, OTHER_A, OTHER_B):
        assert _consent_of(dl, case_id, actor, revision.id_) is None

    verdict = _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)

    assert verdict.disposition is HandlerDisposition.APPLIED
    invited = EmbargoConsentState.INVITED
    assert _consent_of(dl, case_id, OTHER_A, revision.id_) == invited
    assert _consent_of(dl, case_id, OTHER_B, revision.id_) == invited
    # Neither the proposer nor the manager is asked (EP-09-002, ADR-0109) ...
    assert (
        _consent_of(dl, case_id, PROPOSER, revision.id_)
        != EmbargoConsentState.INVITED
    )
    # The manager holds only container roles, so it is never asked
    assert (
        _consent_of(dl, case_id, MANAGER, revision.id_)
        == EmbargoConsentState.UNINVITED
    )
    assert MANAGER not in {r for a in _relayed_invites(dl) for r in a.to or []}
    # ... and proposing terms is consenting to them (ADR-0093): the proposer's
    # row for the revision is AGREED, the manager's stays UNINVITED.
    assert (
        _consent_of(dl, case_id, PROPOSER, revision.id_)
        == EmbargoConsentState.AGREED
    )


@pytest.mark.spec("EP-09-004")
@pytest.mark.spec("EP-05-002")
def test_a_signatory_is_asked_but_keeps_its_state_at_the_manager(
    make_payload: Callable[..., Any],
) -> None:
    """The manager relays to a signatory, which keeps its AGREED row for the terms in force."""
    case_id = "https://example.org/cases/relay-signatory-manager"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    signatory = _participant_of(dl, case_id, OTHER_A)
    active_id = _active_id(dl, case_id)
    signatory.apply_pec_transition(
        active_id, PEC_Trigger.AGREE, entry_status=EmbargoRegisterStatus.ACTIVE
    )
    dl.save(signatory)

    verdict = _deliver(dl, _proposal(revision, case_id), make_payload, MANAGER)

    assert verdict.disposition is HandlerDisposition.APPLIED
    assert [a.to for a in _relayed_invites(dl)] == [[OTHER_A]]
    assert _participant_of(dl, case_id, OTHER_A).is_signatory(active_id)
    assert (
        _consent_of(dl, case_id, OTHER_A, revision.id_)
        == EmbargoConsentState.INVITED
    )


@pytest.mark.spec("CM-24-002")
def test_a_relayed_proposal_is_attributed_to_its_original_proposer(
    make_payload: Callable[..., Any],
) -> None:
    """A relayed Invite — sent by the CASE_MANAGER — names its proposer in ``attributedTo``."""
    case_id = "https://example.org/cases/relay-attributed"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )

    _deliver(
        dl,
        _proposal(revision, case_id, actor=MANAGER, attributed_to=PROPOSER),
        make_payload,
        MANAGER,
    )

    relayed = _relayed_invites(dl)
    assert sorted(r for a in relayed for r in (a.to or [])) == sorted(
        [OTHER_A, OTHER_B]
    )
    assert {a.attributed_to for a in relayed} == {PROPOSER}
    assert (
        _consent_of(dl, case_id, PROPOSER, revision.id_)
        == EmbargoConsentState.AGREED
    )


@pytest.mark.spec("CLP-10-017")
def test_the_manager_persists_the_proposed_embargo_from_the_message(
    make_payload: Callable[..., Any],
) -> None:
    """The inline EmbargoEvent becomes a record in the manager's store."""
    case_id = "https://example.org/cases/relay-persist"
    dl, _ = _unbound_case(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    fresh = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/fresh",
        content="Never seen here",
        context=case_id,
        end_time=days_from_now(45),
    )
    assert dl.read(fresh.id_) is None

    verdict = _deliver(dl, _proposal(fresh, case_id), make_payload, MANAGER)

    assert verdict.disposition is HandlerDisposition.APPLIED
    assert dl.read(fresh.id_) is not None
    assert [a.to for a in _relayed_invites(dl)] == [[OTHER_A]]


@pytest.mark.spec("BT-19-001")
def test_a_missing_trigger_port_is_a_wiring_fault_that_moves_no_state(
    make_payload: Callable[..., Any],
) -> None:
    """No factory, no relay — and the routing guard runs before the EM write."""
    case_id = "https://example.org/cases/relay-no-port"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    proposal = _proposal(revision, case_id)
    dl.create(proposal)
    event = make_payload(proposal, receiving_actor_id=MANAGER, at=dl)

    with pytest.raises(
        VultronBTInternalError, match="trigger_activity_factory"
    ):
        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

    assert cast(
        VulnerabilityCase, dl.read(case_id)
    ).current_status.em.state == (EM.ACTIVE)
    assert _relayed_invites(dl) == []
    # The received proposal's own entry commits in the act's transaction,
    # so the fault keeps it neither (CLP-07-015, ADR-0151).
    assert _ledger_entries(dl, case_id) == []


def test_an_invite_naming_no_embargo_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """Nothing to adjudicate or relay without the proposed terms."""
    case_id = "https://example.org/cases/relay-no-embargo"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    proposal = _proposal(revision, case_id)
    dl.create(proposal)
    event = make_payload(
        proposal, receiving_actor_id=MANAGER, at=dl
    ).model_copy(update={"object_": None})

    verdict = run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert "names no embargo" in (verdict.reason or "")
    assert _ledger_entries(dl, case_id) == []
    assert cast(
        VulnerabilityCase, dl.read(case_id)
    ).current_status.em.state == (EM.ACTIVE)


@pytest.mark.spec("PCR-08-010")
def test_a_participant_cannot_attribute_its_proposal_to_a_third_party(
    make_payload: Callable[..., Any],
) -> None:
    """Only the CASE_MANAGER relays; anyone else's attributedTo is ignored."""
    case_id = "https://example.org/cases/relay-spoof"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )

    _deliver(
        dl,
        _proposal(revision, case_id, actor=PROPOSER, attributed_to=OTHER_B),
        make_payload,
        MANAGER,
    )

    relayed = _relayed_invites(dl)
    # OTHER_B is invited like anyone else, and the sender is the proposer.
    assert sorted(r for a in relayed for r in (a.to or [])) == sorted(
        [OTHER_A, OTHER_B]
    )
    assert {a.attributed_to for a in relayed} == {PROPOSER}
    assert (
        _consent_of(dl, case_id, PROPOSER, revision.id_)
        == EmbargoConsentState.AGREED
    )
    assert (
        _consent_of(dl, case_id, OTHER_B, revision.id_)
        != EmbargoConsentState.AGREED
    )


@pytest.mark.spec("CLP-13-001")
@pytest.mark.spec("HP-01-003")
def test_a_redelivered_proposal_is_skipped_and_relays_nothing_twice(
    make_payload: Callable[..., Any],
) -> None:
    """The same Invite again commits no entry and sends no second round."""
    case_id = "https://example.org/cases/relay-redelivered"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    proposal = _proposal(revision, case_id)
    first = _deliver(dl, proposal, make_payload, MANAGER)
    assert first.disposition is HandlerDisposition.APPLIED
    entries_after_first = len(_ledger_entries(dl, case_id))
    invites_after_first = len(_relayed_invites(dl))

    event = make_payload(proposal, receiving_actor_id=MANAGER, at=dl)
    second = run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert second.disposition is HandlerDisposition.SKIPPED
    assert "already applied" in (second.reason or "")
    assert len(_ledger_entries(dl, case_id)) == entries_after_first
    assert len(_relayed_invites(dl)) == invites_after_first == 1


class _AdapterFailingOnSecondInvite(TriggerActivityAdapter):
    """A trigger-activity port whose second ``propose_embargo`` call raises."""

    def __init__(self, dl: SqliteDataLayer) -> None:
        super().__init__(dl)
        self.calls = 0

    def propose_embargo(
        self, *args: object, **kwargs: object
    ) -> tuple[str, str]:
        self.calls += 1
        if self.calls == 2:
            raise RuntimeError("factory down mid-relay")
        return super().propose_embargo(*args, **kwargs)  # type: ignore[arg-type]


def _assert_relay_kept_nothing(
    dl: SqliteDataLayer,
    case_id: str,
    revision_id: str,
    entries_before: list[str],
    outbox_before: list[str],
) -> None:
    """The received proposal kept nothing (CLP-07-015, ADR-0146, ADR-0151).

    No Invite or announcement is queued, no consent row exists for the
    revision, and no entry is new: the proposal's own entry commits in the
    same transaction as its consequences, so it is gone with them, and with
    it its ``PROPOSE`` step.  The idempotency latch is not written
    (ID-04-005).
    """
    assert _relayed_invites(dl) == []
    assert [e.id_ for e in _ledger_entries(dl, case_id)] == entries_before
    # Not even the Add(CaseLedgerEntry) the proposal's commit queued.
    assert list(dl.outbox_list()) == outbox_before
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.ACTIVE
    assert revision_id not in case.pending_embargo_proposal_index
    for actor_id in (OTHER_A, OTHER_B, PROPOSER):
        participant = _participant_of(dl, case_id, actor_id)
        assert participant.held_row(revision_id) is None


@pytest.mark.spec("CLP-07-015")
@pytest.mark.spec("BT-14-001")
@pytest.mark.spec("EP-09-002")
def test_a_received_proposal_whose_relay_faults_keeps_no_consequence(
    make_payload: Callable[..., Any],
) -> None:
    """A fault mid-fan-out undoes the whole received proposal.

    The first delivery raises while building the second Invite.  The
    proposal's own entry, the rows it creates, the relay and the manager's
    own consent are one act (ADR-0146, ADR-0151), so all of them are undone,
    and a redelivery is processed fresh, as if the first never arrived.
    """
    case_id = "https://example.org/cases/relay-partial"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    proposal = _proposal(revision, case_id)
    dl.create(proposal)
    event = make_payload(proposal, receiving_actor_id=MANAGER, at=dl)
    entries_before = [e.id_ for e in _ledger_entries(dl, case_id)]
    outbox_before = list(dl.outbox_list())
    adapter = _AdapterFailingOnSecondInvite(dl)

    with pytest.raises(VultronBTInternalError, match="mid-relay"):
        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=adapter,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

    assert adapter.calls == 2, "the fault came after the first Invite"
    _assert_relay_kept_nothing(
        dl, case_id, revision.id_, entries_before, outbox_before
    )

    # Nothing was kept, so a redelivery is a fresh act: the proposal is
    # committed, and relayed to each other participant.
    again = run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert again.disposition is HandlerDisposition.APPLIED, again.reason
    assert [
        e.semantic_type
        for e in _ledger_entries(dl, case_id)
        if e.id_ not in entries_before
    ].count("invite_to_embargo_on_case") == 1 + len((OTHER_A, OTHER_B))
    assert len(_relayed_invites(dl)) == len((OTHER_A, OTHER_B))
    # The act queues announcements, so the unchanged outbox above is no
    # vacuous check.
    assert len(dl.outbox_list()) > len(outbox_before) + len((OTHER_A, OTHER_B))
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.REVISE
    for actor_id in (OTHER_A, OTHER_B, PROPOSER):
        participant = _participant_of(dl, case_id, actor_id)
        assert participant.held_row(revision.id_) is not None


@pytest.mark.spec("CLP-07-015")
@pytest.mark.spec("EP-09-002")
@pytest.mark.spec("EP-09-022")
def test_a_received_proposal_whose_relay_commit_fails_keeps_no_consequence(
    make_payload: Callable[..., Any],
) -> None:
    """Each relayed Invite is queued, then committed (ADR-0119); when the
    first Invite's commit fails, the act keeps nothing: that Invite is not
    stored, queued or recorded, and no row is written (ADR-0146)."""
    from test.support.ledger import fail_commits
    from vultron.core.behaviors.sync import commit_tree

    case_id = "https://example.org/cases/relay-commit-fails"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    proposal = _proposal(revision, case_id)
    dl.create(proposal)
    event = make_payload(proposal, receiving_actor_id=MANAGER, at=dl)
    entries_before = [e.id_ for e in _ledger_entries(dl, case_id)]
    outbox_before = list(dl.outbox_list())

    with pytest.MonkeyPatch.context() as mp:
        failed = fail_commits(
            mp,
            commit_tree,
            when=lambda kw: kw["semantic_type"] == "invite_to_embargo_on_case",
        )
        with pytest.raises(VultronBTInternalError):
            run_in_act(
                InviteToEmbargoOnCaseReceivedUseCase(
                    dl,
                    event,
                    sync_port=SyncActivityAdapter(dl),
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                )
            )
    (first_invite,) = failed
    assert dl.read(first_invite) is None
    _assert_relay_kept_nothing(
        dl, case_id, revision.id_, entries_before, outbox_before
    )


@pytest.mark.spec("CM-24-002")
def test_attribution_without_a_local_case_falls_back_to_the_sender(
    make_payload: Callable[..., Any], caplog: pytest.LogCaptureFixture
) -> None:
    """No case to resolve the CASE_MANAGER from: the sender is the proposer.

    A store that does not hold the case cannot tell a relay from a spoof, and
    cannot run the manager arm either, so the value is only ever logged.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=OTHER_A)
    case_id = "https://example.org/cases/relay-unknown-case"
    revision = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/revision",
        context=case_id,
        end_time=days_from_now(90),
    )
    invite = _proposal(
        revision, case_id, actor=MANAGER, attributed_to=PROPOSER
    )
    event = make_payload(invite, receiving_actor_id=OTHER_A, at=dl)

    caplog.set_level("WARNING")
    assert _proposer_of(event, dl) == MANAGER
    assert any(
        "only the case's CASE_MANAGER relays" in r.message
        and "or holds no such case" in r.message
        and case_id in r.message
        for r in caplog.records
    )


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CM-24-002")
def test_a_slash_spelled_relay_attribution_names_the_stored_proposer(
    make_payload: Callable[..., Any],
) -> None:
    """``attributedTo`` is extracted without its trailing slash, so the
    proposer is the stored participant: its row is agreed, it is left out of
    the relay and the relays attribute it canonically."""
    case_id = "https://example.org/cases/relay-attributed-slash"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=MANAGER,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    invite = _proposal(
        revision, case_id, actor=MANAGER, attributed_to=PROPOSER + "/"
    )

    assert (
        _proposer_of(
            make_payload(invite, receiving_actor_id=MANAGER, at=dl), dl
        )
        == PROPOSER
    )
    _deliver(dl, invite, make_payload, MANAGER)

    relayed = _relayed_invites(dl)
    assert sorted(r for a in relayed for r in (a.to or [])) == sorted(
        [OTHER_A, OTHER_B]
    )
    assert {a.attributed_to for a in relayed} == {PROPOSER}
    assert (
        _consent_of(dl, case_id, PROPOSER, revision.id_)
        == EmbargoConsentState.AGREED
    )


def _add_second_manager(
    dl: SqliteDataLayer, case_id: str, second_holder: str
) -> None:
    """Grant ``CVDRole.CASE_MANAGER`` to *second_holder*'s stored record.

    Listed after the manager's — the window a role delegation opens (CM-33).
    A roster can no longer hold the manager under another spelling: its
    ``attributed_to`` is a ``NormalisedActorId`` (#5919).
    """
    holder = _participant_of(dl, case_id, second_holder)
    holder.add_role(CVDRole.CASE_MANAGER)
    dl.save(holder)


@pytest.mark.spec("PCR-08-010")
@pytest.mark.spec("ARCH-24-008")
@pytest.mark.parametrize(
    ("sender", "proposer"),
    [(MANAGER, PROPOSER), (OTHER_A, OTHER_A)],
    ids=["resolved-manager-relays", "second-holder-does-not"],
)
def test_only_the_resolved_manager_may_attribute_a_proposal(
    make_payload: Callable[..., Any], sender: str, proposer: str
) -> None:
    """Two holders of the role on the roster: the resolver's answer is the
    one authority whose ``attributedTo`` is honoured (ARCH-24-001,
    ARCH-24-006); the other holder's Invite is its own proposal."""
    case_id = "https://example.org/cases/relay-two-holders"
    dl, revision = _active_case_with_revision(
        case_id,
        store_actor=OTHER_B,
        participants=[PROPOSER, OTHER_A, OTHER_B],
    )
    _add_second_manager(dl, case_id, OTHER_A)
    case = cast(VulnerabilityCase, dl.read_case(case_id))
    assert resolve_case_manager_id(case, dl) == MANAGER
    invite = _proposal(revision, case_id, actor=sender, attributed_to=PROPOSER)

    assert (
        _proposer_of(
            make_payload(invite, receiving_actor_id=OTHER_B, at=dl), dl
        )
        == proposer
    )


@pytest.mark.spec("EP-09-032")
def test_a_proposal_repeating_pending_terms_registers_nothing(
    make_payload: Callable[..., Any],
) -> None:
    """A second proposal of the same end time, under new ids, is a duplicate.

    The participant's pending-assertion window only saves traffic; the
    CASE_MANAGER decides the repeat by its terms, so a repeat sent after the
    window closes still registers no second proposal and relays nothing.
    """
    case_id = "https://example.org/cases/relay-duplicate-terms"
    dl, revision = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    first = em_propose_embargo_activity(
        revision,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/first",
        at=authored_at(),
    )
    _deliver(dl, first, make_payload, receiving_actor_id=MANAGER)
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.proposed_embargo_ids == [revision.id_]
    register_before = len(case.embargo_register)
    outbox_before = set(dl.outbox_list())

    repeat_terms = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/repeat",
        content="Same end time, reworded",
        context=case_id,
        end_time=revision.end_time,
    )
    dl.create(repeat_terms)
    repeat = em_propose_embargo_activity(
        repeat_terms,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/repeat",
        at=authored_at(),
    )
    verdict = _deliver(dl, repeat, make_payload, receiving_actor_id=MANAGER)

    assert verdict.disposition is HandlerDisposition.SKIPPED
    assert "EP-09-032" in (verdict.reason or "")
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.proposed_embargo_ids == [revision.id_]
    assert len(case.embargo_register) == register_before
    assert set(dl.outbox_list()) == outbox_before


@pytest.mark.spec("EP-09-032")
def test_a_revision_repeating_the_embargo_in_force_registers_nothing(
    make_payload: Callable[..., Any],
) -> None:
    """A revision with the active embargo's end time, under new ids, is a duplicate.

    With no revision pending, a proposal of the terms already in force changes
    nothing, so the CASE_MANAGER registers no revision, leaves EM at
    ``ACTIVE`` and relays nothing.
    """
    case_id = "https://example.org/cases/relay-duplicate-in-force"
    dl, _ = _active_case_with_revision(
        case_id, store_actor=MANAGER, participants=[PROPOSER, OTHER_A]
    )
    in_force = cast(as_EmbargoEvent, dl.read(_active_id(dl, case_id)))
    case = cast(VulnerabilityCase, dl.read(case_id))
    register_before = len(case.embargo_register)
    outbox_before = set(dl.outbox_list())

    repeat_terms = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/repeat",
        content="The terms already in force",
        context=case_id,
        end_time=in_force.end_time,
    )
    dl.create(repeat_terms)
    repeat = em_propose_embargo_activity(
        repeat_terms,
        context=case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{case_id}/embargo_proposals/repeat",
        at=authored_at(),
    )
    verdict = _deliver(dl, repeat, make_payload, receiving_actor_id=MANAGER)

    assert verdict.disposition is HandlerDisposition.SKIPPED
    assert "EP-09-032" in (verdict.reason or "")
    case = cast(VulnerabilityCase, dl.read(case_id))
    assert case.current_status.em.state == EM.ACTIVE
    assert case.proposed_embargo_ids == []
    assert len(case.embargo_register) == register_before
    assert set(dl.outbox_list()) == outbox_before
