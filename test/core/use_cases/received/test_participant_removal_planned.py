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
"""Planned participant removal and reinstatement (ADR-0116, CM-31).

Goal tests planned under #2257.  Those still strict-``xfail`` name the issue
that implements them (``_TRACKED_BY``); the removal itself (CM-31-001,
CM-31-004 through CM-31-008) landed with #4080, the embargo-ending notices
(CM-31-009, CM-31-010) with #4083, reinstatement (CM-31-011, CM-31-012) with
#4081 and the invitation exclusion (CM-31-013) with #4084.  Every test starts
from a CASE_MANAGER store holding a case with the CASE_MANAGER, a Case Owner,
a joined vendor that is an ``AGREED`` row for the active embargo, and a
second joined vendor.

- CM-31-001, CM-31-015 to CM-31-017 — removal records the fact, keeps the
  record and its history, and makes the participant inert.
- CM-31-003, CM-31-020 — the case publishes a computed ``activeParticipants``
  that reads back.
- CM-31-004, CM-31-022 — only the Case Owner may remove, and never the manager
  or owner; a repeat removal is skipped.
- CM-31-005, CM-31-024, CM-31-025 — one ledger entry, under a canonical
  signature.
- CM-31-006, CM-31-027 — the CASE_MANAGER's ``Announce`` of the Owner's act to
  the removed participant, and the removal entry's fan-out reaches it.
- CM-31-007 — replicas apply the removal from its ledger entry.
- CM-31-008 — removal leaves embargo consent untouched.
- CM-31-009 — a removed signatory is told when the embargo is terminated.
- CM-31-010, CM-31-032 — a paused replica applies the CASE_MANAGER's
  embargo-ending notice and ignores one from a non-manager.
- CM-31-011, CM-31-036 — the Owner's ``Add(<Actor>)`` reinstates, and only
  reinstates.
- CM-31-012 — no ``Add(CaseParticipant)`` after a stub-Invite acceptance.
- CM-31-013 — a removed participant is not sent an embargo Invite.

Activities are routed the way the inbox routes them (``route_received``), so
a test keeps working when the implementation adds new semantics.  See
``notes/case-joining.md`` § "Removal and reinstatement".
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

import vultron
from test.core.behaviors.bt_harness import BTTestScenario
from test.core.use_cases.received.actor.test_case_joining_replies import (
    route_received,
)
from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
)
from test.support.embargo_register import activate, write_consent_rows
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make, with_times
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.case.nodes.announce_admitted_act import (
    EmitAnnounceAdmittedActNode,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.participant_status import (
    ParticipantStatus,
    RmDimension,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.actor.invite import (
    AcceptInviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    announce_admitted_act_activity,
    reinstate_participant_activity,
    remove_participant_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import (
    as_Organization,
    as_Service,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_ID = "https://example.org/cases/case-removal-1"
MANAGER = "https://example.org/actors/case-actor-removal"
OWNER = "https://example.org/actors/owner-removal"
VENDOR = "https://example.org/actors/vendor-removal"
OTHER = "https://example.org/actors/other-removal"
STRANGER = "https://example.org/actors/stranger-removal"
EMBARGO_ID = f"{CASE_ID}/embargo_events/active"
_ACCEPT_INVITE_RULE = AcceptInviteActorToCaseReceivedUseCase.sender_entitlement

# The issue implementing each CM-31 requirement (ADR-0116).
_TRACKED_BY = {
    # The non-manager half is the general RSH-08-003 replica gate.
    "RSH-08-003": 3814,
}


def _planned(spec_id: str) -> str:
    return (
        f"{spec_id}: ADR-0213 participant removal."
        f" Tracked by #{_TRACKED_BY[spec_id]}."
    )


@dataclass
class _RemovalCase:
    """A CASE_MANAGER store holding the case and its four participants."""

    dl: SqliteDataLayer
    case: as_VulnerabilityCase

    def read_case(self) -> as_VulnerabilityCase:
        case = self.dl.read(CASE_ID)
        assert isinstance(case, as_VulnerabilityCase)
        return case

    def participant(self, actor_id: str) -> CaseParticipant:
        participant = self.dl.read(_participant_id(actor_id))
        assert isinstance(participant, CaseParticipant)
        return participant

    def route(self, activity: as_Activity) -> HandlerResult:
        # A real sync port, so the ledger fan-out leaves its
        # ``Add(CaseLedgerEntry)`` activities in the store (CM-31-006).
        return route_received(
            self.dl,
            activity,
            receiving_actor_id=MANAGER,
            sync_port=SyncActivityAdapter(self.dl),
            trigger_activity=TriggerActivityAdapter(self.dl),
        )

    def remove(self, actor_id: str, *, by: str = OWNER) -> HandlerResult:
        return self.route(
            remove_participant_activity(
                actor_id,
                CASE_ID,
                actor=by,
                to=[MANAGER],
                at=authored_at(),
            )
        )

    def ledger(self) -> list[CaseLedgerEntry]:
        return [
            entry
            for entry in self.dl.list_objects("CaseLedgerEntry")
            if isinstance(entry, CaseLedgerEntry) and entry.context == CASE_ID
        ]

    def activities_to(self, type_: str, actor_id: str) -> list[Any]:
        """Activities of *type_* the manager authored and addressed to *actor_id*.

        A ledger ``Add(CaseLedgerEntry)`` is not counted as an ``Add``: it is
        replication, read through :meth:`ledger_adds_to`.
        """
        return [
            obj
            for obj in self._authored_to(type_, actor_id)
            if not (type_ == "Add" and self._is_ledger_add(obj))
        ]

    def ledger_adds_to(self, actor_id: str) -> list[Any]:
        """The ledger ``Add(CaseLedgerEntry)``\\ s the manager sent *actor_id*."""
        return [
            obj
            for obj in self._authored_to("Add", actor_id)
            if self._is_ledger_add(obj)
        ]

    def _authored_to(self, type_: str, actor_id: str) -> list[Any]:
        return [
            obj
            for obj in self.dl.list_objects(type_)
            if _as_id(getattr(obj, "actor", None)) == MANAGER
            and actor_id in [_as_id(t) for t in getattr(obj, "to", None) or []]
        ]

    def _is_ledger_add(self, activity: object) -> bool:
        entry = getattr(activity, "object_", None)
        return isinstance(entry, CaseLedgerEntry) or isinstance(
            self.dl.read(_as_id(entry) or ""), CaseLedgerEntry
        )

    def carried_case(self) -> as_VulnerabilityCase:
        """The stored case with its participant records carried inline.

        The shape a case goes on the wire in (``_case_for_wire``): the stored
        case holds participant references only, and ``activeParticipants``
        is derived from the records the case carries (CM-31-003).
        """
        case = self.read_case()
        ids = [_as_id(entry) for entry in case.case_participants]
        assert all(ids), ids
        records = [self.dl.read(i) for i in ids if i]
        assert all(isinstance(r, CaseParticipant) for r in records)
        return case.model_copy(update={"case_participants": records})

    def active_ids(self) -> set[str]:
        dumped = self.carried_case().model_dump(by_alias=True, mode="json")
        return {getattr(p, "id_", p) for p in dumped["activeParticipants"]}


def _participant_id(actor_id: str) -> str:
    return f"{CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}"


def _record(
    actor_id: str,
    roles: list[CVDRole],
    consent: EmbargoConsentState | None = EmbargoConsentState.AGREED,
    *,
    rm: RM | None = None,
) -> CaseParticipant:
    record = make(
        CaseParticipant,
        id_=_participant_id(actor_id),
        attributed_to=actor_id,
        context=CASE_ID,
        case_roles=roles,
        embargo_consents=(
            [EmbargoConsent(embargo_id=EMBARGO_ID, state=consent)]
            if consent is not None
            else []
        ),
    )
    if rm is None:
        return record
    status = make(
        ParticipantStatus,
        context=CASE_ID,
        attributed_to=actor_id,
        rm=RmDimension(state=rm),
        cvd_role=roles,
    )
    return record.model_copy(update={"participant_statuses": [status]})


def _seed(
    dl: SqliteDataLayer, *, vendor_rm: RM | None = None
) -> as_VulnerabilityCase:
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="CASE-REMOVAL",
        attributed_to=OWNER,
    )
    dl.create(make(as_Service, id_=MANAGER, context=CASE_ID))
    for actor_id in (OWNER, VENDOR, OTHER):
        dl.create(make(as_Organization, id_=actor_id))
    seed_case_manager_participant(dl, case, MANAGER)
    for actor_id, roles in (
        (OWNER, [CVDRole.CASE_OWNER, CVDRole.VENDOR]),
        (VENDOR, [CVDRole.VENDOR]),
        (OTHER, [CVDRole.VENDOR]),
    ):
        record = _record(
            actor_id, roles, rm=vendor_rm if actor_id == VENDOR else None
        )
        dl.create(record)
        case.case_participants.append(record.id_)
        case.actor_participant_index[actor_id] = record.id_
    embargo = make(
        as_EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(60),
    )
    dl.create(embargo)
    activate(case, embargo)
    dl.create(case)
    write_consent_rows(dl, case)
    return case


@pytest.fixture
def removal_case() -> _RemovalCase:
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER)
    return _RemovalCase(dl=dl, case=_seed(dl))


@pytest.mark.spec("CM-31-015")
def test_removal_keeps_the_record_on_the_roster(
    removal_case: _RemovalCase,
) -> None:
    """Removal withdraws entitlement; the record, and its index entry, stay."""
    result = removal_case.remove(VENDOR)

    assert result.disposition is HandlerDisposition.APPLIED
    case = removal_case.read_case()
    assert _participant_id(VENDOR) in [
        getattr(p, "id_", p) for p in case.case_participants
    ]
    assert case.actor_participant_index.get(VENDOR) == _participant_id(VENDOR)
    assert _participant_id(VENDOR) not in removal_case.active_ids()


@pytest.mark.spec("CM-31-016")
def test_removal_keeps_the_status_history_and_the_ledger() -> None:
    """Removal rewrites no history: the record's statuses and every earlier
    ledger entry stay as they were."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER)
    removal_case = _RemovalCase(dl=dl, case=_seed(dl, vendor_rm=RM.ACCEPTED))
    # An earlier entry for the ledger half to keep: another removal.
    assert removal_case.remove(OTHER).disposition is HandlerDisposition.APPLIED
    statuses = [
        status.model_dump(mode="json")
        for status in removal_case.participant(VENDOR).participant_statuses
    ]
    entries = {entry.id_ for entry in removal_case.ledger()}
    assert statuses
    assert entries

    result = removal_case.remove(VENDOR)

    assert result.disposition is HandlerDisposition.APPLIED
    assert removal_case.participant(VENDOR).removal_activity is not None
    assert [
        status.model_dump(mode="json")
        for status in removal_case.participant(VENDOR).participant_statuses
    ] == statuses
    assert entries < {entry.id_ for entry in removal_case.ledger()}


@pytest.mark.spec("CM-31-003")
@pytest.mark.spec("CM-31-020")
def test_case_publishes_active_participants_and_round_trips(
    removal_case: _RemovalCase,
) -> None:
    """``activeParticipants`` is computed, published, and read back cleanly.

    Every seeded vendor is active (joined and ``AGREED`` for the embargo); that a
    removed one leaves the view is CM-31-017's test.  The view is read from
    the case as it goes on the wire, carrying its participant records.
    """
    case = removal_case.carried_case()

    dumped = case.model_dump(by_alias=True, mode="json")
    assert "activeParticipants" in dumped
    active = removal_case.active_ids()
    assert {_participant_id(VENDOR), _participant_id(OTHER)} <= active
    assert (
        as_VulnerabilityCase.model_validate(
            with_times(as_VulnerabilityCase, dumped)
        )
        == case
    )
    assert (
        as_VulnerabilityCase.model_validate(
            with_times(as_VulnerabilityCase, case.model_dump(by_alias=True))
        )
        == case
    )


@pytest.mark.spec("CM-31-004")
@pytest.mark.parametrize(
    ("sender", "removed"),
    [
        pytest.param(OTHER, VENDOR, id="non-owner-sender"),
        pytest.param(OWNER, MANAGER, id="removes-the-case-manager"),
        pytest.param(OWNER, OWNER, id="removes-the-case-owner"),
    ],
)
def test_removal_is_refused_unless_the_owner_removes_a_removable_participant(
    removal_case: _RemovalCase, sender: str, removed: str
) -> None:
    """Only the Case Owner may remove, and never the manager or the owner."""
    result = removal_case.route(
        remove_participant_activity(
            removed,
            CASE_ID,
            actor=sender,
            to=[MANAGER],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED


@pytest.mark.spec("CM-31-004")
def test_removal_naming_no_participant_of_the_case_is_refused(
    removal_case: _RemovalCase,
) -> None:
    """A ``Remove`` naming an actor with no record on the case is refused."""
    removal_case.dl.create(_record(STRANGER, [CVDRole.VENDOR]))
    before = removal_case.read_case().case_participants

    result = removal_case.route(
        remove_participant_activity(
            STRANGER,
            CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert removal_case.read_case().case_participants == before


@pytest.mark.spec("CM-31-022")
def test_a_second_removal_is_skipped(removal_case: _RemovalCase) -> None:
    """Removing an already-removed participant is a no-op, reported as such."""
    assert removal_case.remove(VENDOR).disposition is (
        HandlerDisposition.APPLIED
    )
    # Today the first removal deletes the record, so the second is skipped
    # for the wrong reason; removal must keep it (CM-31-015).
    assert VENDOR in removal_case.read_case().actor_participant_index
    second = removal_case.remove(VENDOR)

    assert second.disposition is HandlerDisposition.SKIPPED


@pytest.mark.spec("CM-31-023")
def test_only_the_owners_removal_records_a_removal_fact() -> None:
    """The CASE_MANAGER never removes a participant on its own initiative.

    The removal fact is written only where the Case Owner's received
    ``Remove(<Actor>)``, or its ledger entry on a replica, is applied;
    no trigger or other tree calls ``CaseParticipant.record_removal``.
    """
    root = Path(vultron.__file__).parent
    callers = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if ".record_removal(" in path.read_text(encoding="utf-8")
    }

    assert callers == {
        "core/behaviors/case/nodes/case_participant_received.py",
        "core/behaviors/sync/nodes/participant_removal_effect.py",
    }


@pytest.mark.spec("CM-31-005")
@pytest.mark.spec("CM-31-025")
@pytest.mark.spec("CM-31-024")
def test_removal_is_one_canonical_ledger_entry_by_the_owner(
    removal_case: _RemovalCase,
) -> None:
    """The owner's received ``Remove`` is the single entry for the move."""
    from vultron.core.behaviors.sync.nodes.canonical_entry import (
        _CANONICAL_PAYLOAD_SIGNATURES,
    )

    assert ("Remove", "Actor") in _CANONICAL_PAYLOAD_SIGNATURES
    before = len(removal_case.ledger())

    removal_case.remove(VENDOR)

    added = removal_case.ledger()[before:]
    assert len(added) == 1, [e.semantic_type for e in added]
    assert added[0].payload_snapshot.get("actor") == OWNER


@pytest.mark.spec("CM-31-006")
def test_removed_participant_is_announced_the_owners_remove(
    removal_case: _RemovalCase,
) -> None:
    """The manager tells the removed party with ``Announce(<the Owner's
    Remove>)``, its own act (ADR-0199)."""
    removal_case.remove(VENDOR)

    (removal_entry,) = removal_case.ledger()
    (announce,) = removal_case.activities_to("Announce", VENDOR)
    assert _as_id(announce.object_) == removal_entry.log_object_id
    assert getattr(announce, "attributed_to", None) is None
    assert removal_case.activities_to("Remove", VENDOR) == []


@pytest.mark.spec("CM-31-027")
def test_removal_entry_fans_out_to_the_removed_participant(
    removal_case: _RemovalCase,
) -> None:
    """The removed party is sent the removal entry, its last one."""
    before = len(removal_case.ledger())
    removal_case.remove(VENDOR)
    added = removal_case.ledger()[before:]
    assert len(added) == 1

    announced = [
        _as_id(getattr(a, "object_", None))
        for a in removal_case.ledger_adds_to(VENDOR)
    ]
    assert added[0].id_ in announced


@pytest.mark.spec("CM-31-007")
def test_add_log_entry_tree_has_a_removal_replay_node() -> None:
    """A replica applies removal from the ledger entry, not the direct notice.

    Structural goal: the replay slot's node names carry ``Remove`` and
    ``Participant`` (for example ``IsRemoveCaseParticipantEventNode``); the
    implementation may rename it and update this test.
    """
    from vultron.core.behaviors.sync.add_log_entry_tree import (
        create_add_log_entry_tree,
    )

    names = [
        type(node).__name__
        for node in create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ).iterate()
    ]
    assert any("Remove" in n and "Participant" in n for n in names), names


@pytest.mark.spec("CM-31-008")
def test_removal_leaves_embargo_consent_untouched(
    removal_case: _RemovalCase,
) -> None:
    """A removed signatory stays bound by the embargo it accepted."""
    removal_case.remove(VENDOR)

    case = removal_case.read_case()
    assert VENDOR in case.actor_participant_index
    participant = removal_case.participant(VENDOR)
    assert participant.is_signatory(EMBARGO_ID)
    assert participant.consent_for(EMBARGO_ID) == EmbargoConsentState.AGREED


@pytest.mark.spec("CM-31-009")
def test_removed_signatory_is_sent_the_termination(
    removal_case: _RemovalCase,
) -> None:
    """Terminating the embargo announces the owner's Update to the removed signatory."""
    removal_case.remove(VENDOR)
    assert VENDOR in removal_case.read_case().actor_participant_index
    embargo = removal_case.dl.read(EMBARGO_ID)
    assert isinstance(embargo, as_EmbargoEvent)

    # The owner addresses its termination to the CASE_MANAGER (PCR-08-001);
    # an unaddressed copy is refused at the door (HP-01-005).
    result_act = terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=CASE_ID,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    result = removal_case.route(result_act)
    assert result.disposition is HandlerDisposition.APPLIED

    announced = [
        a
        for a in removal_case.activities_to("Announce", VENDOR)
        if _as_id(getattr(a, "in_reply_to", None)) == result_act.id_
    ]
    assert announced, (
        "no Announce of the termination Update reached the removed signatory"
    )


def _paused_replica_receives_ending_notice(
    sender: str,
) -> as_VulnerabilityCase:
    """The vendor's replica, paused at RM ``CLOSED``, receives a termination."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=VENDOR)
    _seed(dl, vendor_rm=RM.CLOSED)
    embargo = dl.read(EMBARGO_ID)
    assert isinstance(embargo, as_EmbargoEvent)

    # The CASE_MANAGER's Announce of its own termination Update (ADR-0203).
    ended_by = terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=CASE_ID,
        actor=MANAGER,
        at=authored_at(),
    )
    route_received(
        dl,
        announce_admitted_act_activity(
            ended_by,
            CASE_ID,
            actor=sender,
            to=[VENDOR],
            id_=EmitAnnounceAdmittedActNode.announce_id(ended_by.id_, VENDOR),
            at=authored_at(),
        ),
        receiving_actor_id=VENDOR,
    )

    case = dl.read(CASE_ID)
    assert isinstance(case, as_VulnerabilityCase)
    return case


@pytest.mark.spec("CM-31-010")
def test_paused_replica_applies_the_managers_ending_notice() -> None:
    """A paused replica takes the CASE_MANAGER's notice; nothing else reaches it.

    The sender check admits the CASE_MANAGER's notice at a replica (ADR-0115).
    It guards the CM-31-010 exception: the RSH-08-003 replica gate (#3814)
    must leave it applying.
    """
    case = _paused_replica_receives_ending_notice(MANAGER)

    assert case.active_embargo is None


@pytest.mark.spec("CM-31-032")
@pytest.mark.spec("EP-09-003")
def test_paused_replica_ignores_an_ending_notice_from_a_non_manager() -> None:
    """Only the CASE_MANAGER's notice moves a paused replica's embargo."""
    case = _paused_replica_receives_ending_notice(OTHER)

    assert case.active_embargo is not None


@pytest.mark.spec("CM-31-011")
def test_owner_add_reinstates_a_removed_participant(
    removal_case: _RemovalCase,
) -> None:
    """The owner's ``Add(<Actor>)`` reverses a removal."""
    removal_case.remove(VENDOR)

    result = removal_case.route(
        reinstate_participant_activity(
            VENDOR,
            CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert _participant_id(VENDOR) in removal_case.active_ids()


@pytest.mark.spec("CM-31-036")
def test_add_naming_a_participant_that_is_not_removed_is_refused(
    removal_case: _RemovalCase,
) -> None:
    """``Add`` only reinstates; it is not a way to seat a member."""
    result = removal_case.route(
        reinstate_participant_activity(
            OTHER,
            CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED


@pytest.mark.spec("CM-31-012")
def test_accept_invite_tree_emits_no_add_case_participant() -> None:
    """Replicas learn of a new member from the entries for each change."""
    from vultron.core.behaviors.case.accept_invite_tree import (
        create_accept_invite_actor_to_case_tree,
    )

    names = [
        type(node).__name__
        for node in create_accept_invite_actor_to_case_tree(
            case_id=CASE_ID,
            invitee_id=VENDOR,
            invite_id=f"{CASE_ID}/invitations/1",
            sender_rule=_ACCEPT_INVITE_RULE,
        ).iterate()
    ]
    assert "EmitAddCaseParticipantNode" not in names


@pytest.mark.spec("CM-31-013")
def test_removed_participant_is_not_invited_to_an_embargo_revision() -> None:
    """The embargo-Invite recipients exclude a removed participant."""
    from vultron.core.behaviors.embargo.nodes.relay import (
        CollectEmbargoInviteRecipientsNode,
    )

    scenario = BTTestScenario(MANAGER)
    removal = _RemovalCase(dl=scenario.dl, case=_seed(scenario.dl))
    removal.remove(VENDOR)
    assert VENDOR in removal.read_case().actor_participant_index

    _, captured = scenario.run_capturing(
        CollectEmbargoInviteRecipientsNode(case_id=CASE_ID),
        "/embargo_invite_recipients",
        embargo_proposer_id=OWNER,
    )

    recipients = cast(list[str], captured)
    assert OTHER in recipients
    assert VENDOR not in recipients
