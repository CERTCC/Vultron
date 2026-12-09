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
"""The CASE_MANAGER's ``Announce`` of the act that ended or shortened an embargo.

ADR-0203, EMB-19, CM-31-009: when the active embargo is terminated, the
CASE_MANAGER sends ``Announce(<the termination Update>)`` to every active
participant and every signatory it no longer fans the ledger out to —
removed (CM-31-001), or at RM ``CLOSED`` (CM-23-004).  CM-31-030: a revision
that ends no later is announced as the act that activated it, to those
signatories alone.  CM-31-010: a paused replica applies the announced act
when the CASE_MANAGER sent it, and ignores it from anyone else; an active
replica reports ``SKIPPED``; replaying the ledger entry later changes
nothing.

The CASE_MANAGER's store holds the manager, a Case Owner, and five vendors:

- ``REMOVED`` — signatory, removed by the owner in the test;
- ``DEPARTED`` — signatory at RM ``CLOSED`` (it left, CM-23);
- ``ACTIVE`` — signatory, still reached by the ledger;
- ``DECLINER`` — joined, declined the embargo;
- ``INVITEE`` — accepted the embargo but never joined the case.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, cast

import py_trees
import pytest
from py_trees.common import Status

from test.core.use_cases.received.actor.test_case_joining_replies import (
    route_received,
)
from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
)
from test.support import embargo_register
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act, run_tree
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make, with_times
from test.support.owner_decision import (
    SEEDED_PROPOSAL_ID,
    index_seeded_proposals,
)
from test.support.received import received_event
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.announce_admitted_act import (
    EmitAnnounceAdmittedActNode,
)
from vultron.core.behaviors.embargo.nodes.ending_notice import (
    EmbargoEndingKind,
    embargo_ending_notice,
    embargo_ending_notice_nodes,
)
from vultron.core.behaviors.embargo.nodes.ending_notice_replica import (
    ApplyAnnouncedEmbargoRevisionNode,
)
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.behaviors.sync.add_log_entry_tree import (
    create_add_log_entry_tree,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.behaviors.sync.nodes.participant_removal_effect import (
    REINSTATE_CASE_PARTICIPANT_SEMANTIC_TYPE,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    EndTimeReachedCause,
    FixReadyCause,
    OtherCause,
    TerminationCause,
    ThreatSignal,
    ThreatSignalTermination,
)
from vultron.core.models.events.embargo import (
    AnnounceEmbargoActivationReceivedEvent,
)
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.participant_status import (
    ParticipantStatus,
    RmDimension,
)
from vultron.core.models.type_terms import type_terms
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.participants.recipients import (
    awaits_embargo_ending_notice,
    embargo_end_recipients,
    embargo_ending_notice_recipients,
    ledger_stream_paused,
)
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.services.embargo_lifecycle.results import (
    EmbargoLifecycleResult,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.core.use_cases.triggers.embargo import SvcTerminateEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    TerminateEmbargoTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronBTInternalError,
    VultronValidationError,
    VultronWiringError,
)
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    add_log_entry_activity,
    announce_admitted_act_activity,
    em_propose_embargo_activity,
    reinstate_participant_activity,
    reject_embargo_proposal_activity,
    remove_participant_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
    as_Update,
)
from vultron.wire.as2.vocab.base.objects.actors import (
    as_Organization,
    as_Service,
)
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_ID = "https://example.org/cases/case-ending-notice"
MANAGER = "https://example.org/actors/case-actor-ending"
OWNER = "https://example.org/actors/owner-ending"
REMOVED = "https://example.org/actors/removed-ending"
DEPARTED = "https://example.org/actors/departed-ending"
ACTIVE = "https://example.org/actors/active-ending"
DECLINER = "https://example.org/actors/decliner-ending"
INVITEE = "https://example.org/actors/invitee-ending"
EMBARGO_ID = f"{CASE_ID}/embargo_events/active"
REVISION_ID = f"{CASE_ID}/embargo_events/revision"

_VENDORS = (REMOVED, DEPARTED, ACTIVE, DECLINER, INVITEE)


def _participant_id(actor_id: str) -> str:
    return f"{CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}"


def _record(actor_id: str, roles: list[CVDRole]) -> CaseParticipant:
    consent = (
        EmbargoConsentState.DECLINED
        if actor_id == DECLINER
        else EmbargoConsentState.AGREED
    )
    record = make(
        CaseParticipant,
        id_=_participant_id(actor_id),
        attributed_to=actor_id,
        context=CASE_ID,
        case_roles=roles,
        joined=actor_id != INVITEE,
        embargo_consents=[
            EmbargoConsent(embargo_id=EMBARGO_ID, state=consent)
        ],
    )
    if actor_id != DEPARTED:
        return record
    closed = make(
        ParticipantStatus,
        context=CASE_ID,
        attributed_to=actor_id,
        rm=RmDimension(state=RM.CLOSED),
        cvd_role=roles,
    )
    return record.model_copy(update={"participant_statuses": [closed]})


def _seed(dl: SqliteDataLayer, *, end_in_days: int = 60) -> None:
    """Seed *dl* with the case, its roster and its active embargo."""
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="CASE-ENDING-NOTICE",
        attributed_to=OWNER,
    )
    dl.create(make(as_Service, id_=MANAGER, context=CASE_ID))
    for actor_id in (OWNER, *_VENDORS):
        dl.create(make(as_Organization, id_=actor_id))
    seed_case_manager_participant(dl, case, MANAGER)
    for actor_id in (OWNER, *_VENDORS):
        roles = [CVDRole.VENDOR]
        if actor_id == OWNER:
            roles = [CVDRole.CASE_OWNER, CVDRole.VENDOR]
        record = _record(actor_id, roles)
        dl.create(record)
        case.case_participants.append(record.id_)
        case.actor_participant_index[actor_id] = record.id_
    embargo = make(
        as_EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(end_in_days),
    )
    dl.create(embargo)
    # The register holds the embargo the store holds, so a termination
    # Update carrying it changes no term (ADR-0199).
    embargo_register.activate(case, embargo)
    dl.create(case)
    # A proposal writes an UNINVITED row for every participant (ADR-0122); the
    # register helper above only touches the case, so backfill the rows here.
    embargo_register.write_consent_rows(dl, case)


def _embargo(
    dl: SqliteDataLayer, embargo_id: str = EMBARGO_ID
) -> as_EmbargoEvent:
    embargo = dl.read(embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)
    return embargo


def _expire(dl: SqliteDataLayer) -> None:
    """Move the embargo in force's end time into the past."""
    embargo_register.retime(dl, CASE_ID, EMBARGO_ID, days_from_now(-1))


class _Manager:
    """The CASE_MANAGER's store, after the owner removed ``REMOVED``."""

    def __init__(self, *, end_in_days: int = 60) -> None:
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER)
        _seed(self.dl, end_in_days=end_in_days)
        removal = self.route(
            remove_participant_activity(
                REMOVED,
                CASE_ID,
                actor=OWNER,
                to=[MANAGER],
                at=authored_at(),
            )
        )
        assert removal.disposition is HandlerDisposition.APPLIED

    def route(self, activity: as_Activity) -> HandlerResult:
        # The request a delegated notice names in inReplyTo (CM-24-020).
        self.last_routed_id = activity.id_
        return route_received(
            self.dl,
            activity,
            receiving_actor_id=MANAGER,
            sync_port=SyncActivityAdapter(self.dl),
            trigger_activity=TriggerActivityAdapter(self.dl),
        )

    def notices(self, type_: str, embargo_id: str) -> dict[str, list[Any]]:
        """The manager's *type_* activities naming *embargo_id*, by recipient."""
        found: dict[str, list[Any]] = {}
        for obj in self.dl.list_objects(type_):
            if _as_id(getattr(obj, "actor", None)) != MANAGER:
                continue
            if _as_id(getattr(obj, "object_", None)) != embargo_id:
                continue
            for recipient in getattr(obj, "to", None) or []:
                found.setdefault(cast(str, _as_id(recipient)), []).append(obj)
        return found

    def announces(self) -> dict[str, list[Any]]:
        """The manager's ``Announce`` activities, keyed by the act each carries."""
        found: dict[str, list[Any]] = {}
        for obj in self.dl.list_objects("Announce"):
            if _as_id(getattr(obj, "actor", None)) != MANAGER:
                continue
            act_id = _as_id(getattr(obj, "object_", None))
            found.setdefault(cast(str, act_id), []).append(obj)
        return found

    def announce_of(self, act_id: str) -> VultronActivity:
        """An ``Announce`` of *act_id*, after checking every one is a DM.

        Each recipient gets its own ``Announce``, addressed to it alone in
        ``to`` (no ``cc``, ``bto`` or ``bcc``), under an id derived from the
        act and that recipient; the first, in recipient order, is returned.
        """
        sent = self.announces()[act_id]
        assert sent
        recipients: list[str] = []
        for announce in sent:
            (to,) = announce.to
            recipient = cast(str, _as_id(to))
            assert not announce.cc
            assert not announce.bto
            assert not announce.bcc
            assert announce.id_ == EmitAnnounceAdmittedActNode.announce_id(
                act_id, recipient
            )
            recipients.append(recipient)
        assert len(set(recipients)) == len(recipients)
        return min(sent, key=lambda a: cast(str, _as_id(a.to[0])))

    def announced_to(self, act_id: str) -> set[str]:
        sent = self.announces().get(act_id, [])
        return {cast(str, _as_id(t)) for a in sent for t in a.to or []}

    def committed_terminations(self) -> list[str]:
        """The ledgered termination ``Update`` ids, in commit order."""
        return [
            entry.log_object_id
            for entry in sorted(
                (
                    e
                    for e in self.dl.list_objects("CaseLedgerEntry")
                    if isinstance(e, CaseLedgerEntry)
                    and e.context == CASE_ID
                    and e.semantic_type == "terminate_embargo_on_case"
                ),
                key=lambda e: e.log_index,
            )
        ]

    def ledger_object_ids(self) -> set[str]:
        return {
            entry.log_object_id
            for entry in self.dl.list_objects("CaseLedgerEntry")
            if isinstance(entry, CaseLedgerEntry) and entry.context == CASE_ID
        }

    def terminate_as_owner(self) -> None:
        result = self.route(
            terminate_embargo_activity(
                _embargo(self.dl),
                EmbargoTermination.other(),
                context=CASE_ID,
                actor=OWNER,
                to=[MANAGER],
                at=authored_at(),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

    def stage_revision(self, *, end_in_days: int) -> as_EmbargoEvent:
        revision = make(
            as_EmbargoEvent,
            id_=REVISION_ID,
            context=CASE_ID,
            end_time=days_from_now(end_in_days),
        )
        self.dl.create(revision)
        case = self.dl.read(CASE_ID)
        assert isinstance(case, as_VulnerabilityCase)
        embargo_register.propose(case, revision)
        self.dl.save(case)
        embargo_register.write_consent_rows(self.dl, case)
        return revision


def _unreached_signatories() -> set[str]:
    return {REMOVED, DEPARTED}


# ---------------------------------------------------------------------------
# AC-1, AC-3: termination
# ---------------------------------------------------------------------------


#: Everyone the embargo may have bound: the active participants other than
#: the CASE_MANAGER, and the unreached signatories (EMB-19-003, CM-31-009).
_TOLD_OF_THE_END = {OWNER, ACTIVE, DECLINER, REMOVED, DEPARTED}


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("EMB-19-001")
@pytest.mark.spec("EMB-19-003")
@pytest.mark.spec("EMB-19-004")
@pytest.mark.spec("VP-13-019")
def test_owner_termination_announces_to_each_unreached_signatory() -> None:
    """One ``Announce(<the owner's Update>)`` reaches everyone it may have bound.

    The owner's ledgered ``Update`` travels inline exactly as it was
    received (SIG-01-004), and the ``Announce`` names it in ``inReplyTo``.
    It is delivery, not a record, and there is no separate direct copy.
    """
    manager = _Manager()
    before = manager.ledger_object_ids()

    manager.terminate_as_owner()

    ended_by = manager.last_routed_id
    announce = manager.announce_of(ended_by)
    assert manager.announced_to(ended_by) == _TOLD_OF_THE_END
    assert MANAGER not in manager.announced_to(ended_by)
    assert _as_id(announce.in_reply_to) == ended_by
    body = read_sealed_body_dict(manager.dl, announce.id_)
    assert body is not None
    assert body["object"]["id"] == ended_by
    assert body["object"]["actor"] == OWNER
    # Delivery, not a record: the notice is never ledgered.
    assert announce.id_ not in manager.ledger_object_ids()
    assert announce.id_ in manager.dl.outbox_list()
    # The termination itself is the one new entry, and nothing else is sent.
    assert len(manager.ledger_object_ids() - before) == 1
    assert manager.notices("Update", EMBARGO_ID) == {}


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("EMB-13-005")
def test_the_ending_notice_carries_the_cause_the_manager_records() -> None:
    """The announced ``Update`` carries the cause the CASE_MANAGER records."""
    manager = _Manager()
    cause = FixReadyCause(vendors=[ACTIVE])

    result = manager.route(
        terminate_embargo_activity(
            _embargo(manager.dl),
            EmbargoTermination(cause=cause),
            context=CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED
    recorded = cast(
        as_VulnerabilityCase, manager.dl.read(CASE_ID)
    ).embargo_termination
    assert recorded is not None
    assert recorded.cause == cause
    announce = manager.announce_of(manager.last_routed_id)
    body = read_sealed_body_dict(manager.dl, announce.id_)
    assert body is not None
    carried = EmbargoTermination.model_validate(
        body["object"]["object"]["termination"]
    )
    assert carried.cause == cause


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("CM-23-004")
def test_termination_notifies_nobody_who_is_not_bound_or_is_reached() -> None:
    """A never-joined invitee is told nothing; the CASE_MANAGER neither."""
    manager = _Manager()

    manager.terminate_as_owner()

    told = manager.announced_to(manager.last_routed_id)
    assert INVITEE not in told
    assert MANAGER not in told


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("CM-24-002")
@pytest.mark.spec("EMB-04-002")
def test_owner_ej_after_disclosure_announces_the_managers_update() -> None:
    """The owner's EJ of a revision after P/X/A ends the embargo (EMB-04-002).

    That path runs the shared terminate tree from a received ``Update``;
    the ``Announce`` carries the CASE_MANAGER's own ledgered termination
    ``Update``, not the owner's rejection.
    """
    manager = _Manager()
    revision = manager.stage_revision(end_in_days=30)
    case = manager.dl.read(CASE_ID)
    assert isinstance(case, as_VulnerabilityCase)
    case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    manager.dl.save(case)
    invite = em_propose_embargo_activity(
        revision,
        context=CASE_ID,
        actor=MANAGER,
        to=[OWNER],
        id_=f"{CASE_ID}/embargo_invites/owner-revision-ej",
        at=authored_at(),
    )
    manager.dl.create(invite)
    index_seeded_proposals(manager.dl, CASE_ID)

    # The owner's rejection of the proposal for the case is its own activity
    # (ADR-0122); after disclosure it ends the embargo (EMB-04-002).
    result = manager.route(
        reject_embargo_proposal_activity(
            revision,
            in_reply_to=SEEDED_PROPOSAL_ID,
            context=CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED
    ended = manager.dl.read(CASE_ID)
    assert isinstance(ended, as_VulnerabilityCase)
    assert ended.active_embargo_id is None
    (ended_by,) = manager.committed_terminations()
    assert ended_by != manager.last_routed_id
    manager.announce_of(ended_by)
    assert manager.announced_to(ended_by) == _TOLD_OF_THE_END
    assert manager.last_routed_id not in manager.announces()


def _cascade_terminate(manager: _Manager) -> None:
    """Run the shared terminate tree as the P/X/A cascade does."""
    sync_port = SyncActivityAdapter(manager.dl)
    result = run_tree(
        BTBridge(
            datalayer=manager.dl,
            trigger_activity=TriggerActivityAdapter(manager.dl),
            sync_port=sync_port,
            wire_render_port=As2WireRenderAdapter(),
        ),
        tree=terminate_embargo_bt(
            case_id=CASE_ID,
            result_out={},
            termination=ThreatSignalTermination(signals=[ThreatSignal.P]),
        ),
        actor_id=MANAGER,
        sync_port=sync_port,
    )
    assert result.status == Status.SUCCESS, result.feedback_message


def _trigger_terminate(manager: _Manager) -> None:
    """The CASE_MANAGER terminates the embargo through its trigger."""
    run_in_act(
        SvcTerminateEmbargoUseCase(
            manager.dl,
            TerminateEmbargoTriggerRequest(actor_id=MANAGER, case_id=CASE_ID),
            trigger_activity=TriggerActivityAdapter(manager.dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(manager.dl),
            clock=SystemClock(),
        )
    )


def _expiry_terminate(manager: _Manager) -> None:
    """The owner's late ``Update`` finds the end time passed (EMB-13-003).

    The CASE_MANAGER's own end-time check ends the embargo first.
    """
    _expire(manager.dl)
    manager.terminate_as_owner()


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("EMB-19-001")
@pytest.mark.spec("EMB-19-003")
@pytest.mark.parametrize(
    "terminate",
    [
        pytest.param(_cascade_terminate, id="pxa-cascade"),
        pytest.param(_trigger_terminate, id="trigger"),
        pytest.param(_expiry_terminate, id="end-time"),
    ],
)
def test_case_manager_termination_announces_its_own_update(
    terminate: Callable[[_Manager], None],
) -> None:
    """A termination the CASE_MANAGER makes is announced as its own ``Update``.

    The ``Update`` is addressed to nobody: every replica learns of it from
    the entry (EP-09-007).  The ``Announce`` embeds it from the body the
    outbox sealed, its author's proof included, and reaches everyone the
    embargo may have bound, the end time included (ADR-0203).
    """
    manager = _Manager()

    terminate(manager)

    case = manager.dl.read(CASE_ID)
    assert isinstance(case, as_VulnerabilityCase)
    assert case.active_embargo_id is None
    # A late owner Update is ledgered too, ending nothing (CLP-02-013).
    (ended_by,) = [
        act_id
        for act_id in manager.committed_terminations()
        if _as_id(getattr(manager.dl.read(act_id), "actor", None)) == MANAGER
    ]
    update = manager.dl.read(ended_by)
    assert not getattr(update, "to", None)
    assert ended_by not in manager.dl.outbox_list()
    announce = manager.announce_of(ended_by)
    assert manager.announced_to(ended_by) == _TOLD_OF_THE_END
    sealed = read_sealed_body_dict(manager.dl, ended_by)
    body = read_sealed_body_dict(manager.dl, announce.id_)
    assert sealed is not None
    assert body is not None
    assert body["object"] == sealed
    assert announce.id_ not in manager.ledger_object_ids()


# ---------------------------------------------------------------------------
# AC-2: revisions
# ---------------------------------------------------------------------------


def _activate_by_owner_decision(
    manager: _Manager, revision: as_EmbargoEvent
) -> None:
    # The owner's Update(EmbargoEvent{status: ACTIVE}) is the one activation
    # path (ADR-0122); the revision must be an open proposal first.
    invite = em_propose_embargo_activity(
        revision,
        context=CASE_ID,
        actor=MANAGER,
        to=[OWNER],
        id_=f"{CASE_ID}/embargo_invites/owner-revision",
        at=authored_at(),
    )
    manager.dl.create(invite)
    index_seeded_proposals(manager.dl, CASE_ID)
    result = manager.route(
        activate_embargo_activity(
            revision,
            in_reply_to=SEEDED_PROPOSAL_ID,
            context=CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )
    assert result.disposition is HandlerDisposition.APPLIED


_ACTIVATIONS = [
    pytest.param(_activate_by_owner_decision, id="owner-activates-embargo"),
]


@pytest.mark.spec("CM-31-030")
@pytest.mark.spec("EP-05-001")
@pytest.mark.spec("CM-24-020")
@pytest.mark.parametrize("activate", _ACTIVATIONS)
def test_shorter_revision_is_announced_to_each_unreached_signatory(
    activate: Callable[[_Manager, Any], None],
) -> None:
    """A revision ending sooner is announced as the owner's activating ``Update``.

    Only the unreached signatories are told: an active participant learns
    of the revision from the ledger entry (CM-31-030, ADR-0203).
    """
    manager = _Manager()
    revision = manager.stage_revision(end_in_days=30)

    activate(manager, revision)

    case = manager.dl.read(CASE_ID)
    assert isinstance(case, as_VulnerabilityCase)
    assert case.active_embargo_id == REVISION_ID
    activated_by = manager.last_routed_id
    announce = manager.announce_of(activated_by)
    assert manager.announced_to(activated_by) == _unreached_signatories()
    assert _as_id(announce.in_reply_to) == activated_by
    assert getattr(announce, "attributed_to", None) is None
    assert announce.id_ not in manager.ledger_object_ids()


class _OwnActivation(py_trees.behaviour.Behaviour):
    """Stand-in for the CASE_MANAGER's own activation commit (``act_of``).

    It puts *revision* in force, holds the CASE_MANAGER's ``Update`` that
    activated it, and reports it in ``committed_activity_ids`` as the
    commit node does; *commits* ``False`` reports nothing committed.
    """

    def __init__(
        self, dl: SqliteDataLayer, revision: as_EmbargoEvent, *, commits: bool
    ) -> None:
        super().__init__(name="OwnActivation")
        self._dl = dl
        self._revision = revision
        self._commits = commits
        self.committed_activity_ids: list[str] = []
        self.activation = activate_embargo_activity(
            revision,
            in_reply_to=SEEDED_PROPOSAL_ID,
            context=CASE_ID,
            actor=MANAGER,
            at=authored_at(),
        )

    def update(self) -> Status:
        case = cast(as_VulnerabilityCase, self._dl.read(CASE_ID))
        embargo_register.activate(case, self._revision)
        self._dl.save(case)
        self._dl.create(self.activation)
        if self._commits:
            self.committed_activity_ids = [self.activation.id_]
        return Status.SUCCESS


def _run_own_activation(
    manager: _Manager, *, commits: bool
) -> tuple[_OwnActivation, Any]:
    """Bracket the CASE_MANAGER's own activation of a 30-day revision."""
    activation = _OwnActivation(
        manager.dl, manager.stage_revision(end_in_days=30), commits=commits
    )
    capture, notices = embargo_ending_notice_nodes(
        CASE_ID, act_of=cast(Any, activation)
    )
    result = run_tree(
        BTBridge(
            datalayer=manager.dl,
            trigger_activity=TriggerActivityAdapter(manager.dl),
            sync_port=SyncActivityAdapter(manager.dl),
            wire_render_port=As2WireRenderAdapter(),
        ),
        tree=py_trees.composites.Sequence(
            name="OwnActivationBT",
            memory=False,
            children=[capture, activation, notices],
        ),
        actor_id=MANAGER,
    )
    return activation, result


@pytest.mark.spec("CM-31-030")
def test_the_managers_own_shorter_revision_is_announced_as_its_own_update() -> (
    None
):
    """``act_of``: an owner that is its own CASE_MANAGER announces its own act.

    The trigger path commits the CASE_MANAGER's ``Update``; the notice
    carries that act, not a received one (ADR-0203).
    """
    manager = _Manager()

    activation, result = _run_own_activation(manager, commits=True)
    assert result.status == Status.SUCCESS, result.feedback_message

    act_id = activation.activation.id_
    announce = manager.announce_of(act_id)
    assert manager.announced_to(act_id) == _unreached_signatories()
    assert _as_id(announce.in_reply_to) == act_id


@pytest.mark.spec("BT-14-001")
def test_a_notice_owed_for_an_act_that_committed_nothing_is_a_wiring_fault() -> (
    None
):
    """``act_of`` that committed no act leaves the notice nothing to carry."""
    manager = _Manager()

    _, result = _run_own_activation(manager, commits=False)

    assert result.internal_error
    assert "committed no act" in result.feedback_message
    assert manager.announces().get(REVISION_ID) is None


@pytest.mark.spec("CM-31-030")
@pytest.mark.spec("EP-05-001")
@pytest.mark.parametrize("activate", _ACTIVATIONS)
def test_longer_revision_sends_nothing(
    activate: Callable[[_Manager, Any], None],
) -> None:
    """A revision ending later binds nobody who did not agree: no notice."""
    manager = _Manager()
    revision = manager.stage_revision(end_in_days=90)

    activate(manager, revision)

    assert manager.last_routed_id not in manager.announces()


_CASE_CONTENT_TYPES = frozenset(
    {
        "VulnerabilityCase",
        "VulnerabilityReport",
        "Note",
        "CaseParticipant",
        "CaseStatus",
        "ParticipantStatus",
        "CaseLedgerEntry",
    }
)


def _typed_objects(value: object) -> list[str]:
    """Every ``type`` carried by an inline object anywhere in *value*.

    A type list counts as its own type, the first term (VM-03-005).
    """
    if isinstance(value, dict):
        found = list(type_terms(value.get("type"))[:1])
        for key, item in value.items():
            # An object's proof is its author's signature (SIG-01-005).
            if key != "proof":
                found.extend(_typed_objects(item))
        return found
    if isinstance(value, list):
        return [t for item in value for t in _typed_objects(item)]
    return []


def _end_the_embargo(manager: _Manager) -> str:
    manager.terminate_as_owner()
    return EMBARGO_ID


def _shorten_the_embargo(manager: _Manager) -> str:
    _activate_by_owner_decision(
        manager, manager.stage_revision(end_in_days=30)
    )
    return REVISION_ID


@pytest.mark.spec("CM-31-031")
@pytest.mark.parametrize(
    "end",
    [
        pytest.param(_end_the_embargo, id="termination"),
        pytest.param(_shorten_the_embargo, id="shorter-revision"),
    ],
)
def test_an_ending_notice_carries_no_other_case_content(
    end: Callable[[_Manager], str],
) -> None:
    """A notice carries the announced act, and the act carries the embargo alone.

    Read from the sealed body the outbox delivers (OX-07-001).
    """
    manager = _Manager()

    embargo_id = end(manager)

    announce = manager.announce_of(manager.last_routed_id)
    body = read_sealed_body_dict(manager.dl, announce.id_)
    assert body is not None
    assert not body.get("cc")
    assert not body.get("bto")
    act = body["object"]
    assert _as_id(act["object"]) == embargo_id
    # Each proof is its author's signature, not carried case content.
    carried = _typed_objects(
        {
            key: value
            for key, value in act.items()
            if key not in ("type", "proof")
        }
    )
    assert carried == ["EmbargoEvent"], carried
    assert not _CASE_CONTENT_TYPES & set(carried)


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("CM-31-030")
def test_embargo_ending_notice_decision() -> None:
    """The one decision every path shares: terminated, shortened, or nothing."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER)
    # One clock read per distinct end: two reads either side of a second
    # boundary would make the tie a one-second difference.
    later, sooner = days_from_now(60), days_from_now(30)
    for embargo_id, end_time in (
        ("a", later),
        ("same", later),
        ("short", sooner),
    ):
        dl.create(
            make(
                as_EmbargoEvent,
                id_=f"{CASE_ID}/e/{embargo_id}",
                context=CASE_ID,
                end_time=end_time,
            )
        )
    a, same, short = (f"{CASE_ID}/e/{i}" for i in ("a", "same", "short"))

    assert embargo_ending_notice(dl, before=None, after=a) is None
    assert embargo_ending_notice(dl, before=a, after=a) is None
    terminated = embargo_ending_notice(dl, before=a, after=None)
    assert terminated is not None
    assert terminated.kind is EmbargoEndingKind.TERMINATED
    assert terminated.notice_embargo_id == a
    shortened = embargo_ending_notice(dl, before=a, after=short)
    assert shortened is not None
    assert shortened.kind is EmbargoEndingKind.SHORTENED
    assert (shortened.ended_embargo_id, shortened.notice_embargo_id) == (
        a,
        short,
    )
    # Equal terms are contained: the EP-05-003 carry-over arm.
    tie = embargo_ending_notice(dl, before=a, after=same)
    assert tie is not None
    assert tie.kind is EmbargoEndingKind.SHORTENED
    assert embargo_ending_notice(dl, before=short, after=a) is None


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("CM-10-007")
def test_notice_recipients_are_the_joined_unreached_signatories() -> None:
    manager = _Manager()
    case = manager.dl.read(CASE_ID)
    assert isinstance(case, as_VulnerabilityCase)

    recipients = embargo_ending_notice_recipients(
        case, manager.dl, EMBARGO_ID, excluding={MANAGER}
    )

    assert set(recipients) == _unreached_signatories()
    assert (
        embargo_ending_notice_recipients(case, manager.dl, REVISION_ID) == []
    )


@pytest.mark.spec("EMB-19-003")
@pytest.mark.spec("CM-10-007")
def test_end_recipients_are_the_active_participants_and_unreached_signatories() -> (
    None
):
    """The end's audience, read off the case as the termination left it."""
    manager = _Manager()
    manager.terminate_as_owner()
    case = manager.dl.read(CASE_ID)
    assert isinstance(case, as_VulnerabilityCase)

    recipients = embargo_end_recipients(
        case, manager.dl, EMBARGO_ID, excluding={MANAGER}
    )

    assert set(recipients) == _TOLD_OF_THE_END
    assert len(recipients) == len(set(recipients))
    assert recipients == [
        a for a in case.actor_participant_index if a in set(recipients)
    ]


# ---------------------------------------------------------------------------
# AC-4, AC-5: the paused replica
# ---------------------------------------------------------------------------


class _Replica:
    """*actor_id*'s own replica, as it stands once its stream is paused."""

    def __init__(
        self, actor_id: str, *, removed: bool = True, end_in_days: int = 60
    ) -> None:
        self.actor_id = actor_id
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        _seed(self.dl, end_in_days=end_in_days)
        if removed:
            self._set_removal(f"{CASE_ID}/removals/{actor_id[-12:]}")

    def _set_removal(self, removal_activity: str | None) -> None:
        record = self.record()
        record.removal_activity = removal_activity
        self.dl.save(record)

    def record(self) -> CaseParticipant:
        record = self.dl.read(_participant_id(self.actor_id))
        assert isinstance(record, CaseParticipant)
        return record

    def case(self) -> as_VulnerabilityCase:
        case = self.dl.read(CASE_ID)
        assert isinstance(case, as_VulnerabilityCase)
        return case

    def receive(self, activity: as_Activity) -> HandlerResult:
        return route_received(
            self.dl, activity, receiving_actor_id=self.actor_id
        )

    def embargo_state(self) -> tuple[Any, ...]:
        case = self.case()
        return (
            case.current_status.em.state,
            case.active_embargo_id,
            tuple(case.proposed_embargo_ids),
            len(case.case_statuses),
            tuple(
                (row.embargo_id, row.state)
                for row in self.record().embargo_consents
            ),
        )


def _announced(
    act: as_Activity, *, to: str, sender: str = MANAGER
) -> as_Announce:
    """*sender*'s ``Announce(<act>)`` to *to*, its id derived from *act*."""
    return announce_admitted_act_activity(
        act,
        CASE_ID,
        actor=sender,
        to=[to],
        id_=EmitAnnounceAdmittedActNode.announce_id(act.id_, to),
        at=authored_at(),
    )


def _manager_update(dl: SqliteDataLayer) -> as_Update:
    """The CASE_MANAGER's own termination ``Update``, addressed to nobody."""
    return terminate_embargo_activity(
        _embargo(dl),
        EmbargoTermination.other(),
        context=CASE_ID,
        actor=MANAGER,
        at=authored_at(),
    )


def _termination_from(
    sender: str, dl: SqliteDataLayer, to: str
) -> as_Announce:
    """*sender*'s ``Announce`` of the CASE_MANAGER's termination ``Update``."""
    return _announced(_manager_update(dl), to=to, sender=sender)


@pytest.mark.spec("CM-31-010")
@pytest.mark.spec("EMB-18-001")
@pytest.mark.parametrize(
    ("actor_id", "removed"),
    [
        pytest.param(REMOVED, True, id="removed"),
        pytest.param(DEPARTED, False, id="departed"),
    ],
)
def test_paused_replica_applies_the_managers_termination(
    actor_id: str, removed: bool
) -> None:
    replica = _Replica(actor_id, removed=removed)
    assert ledger_stream_paused(replica.case(), replica.dl, actor_id)

    announce = _termination_from(MANAGER, replica.dl, actor_id)
    result = replica.receive(announce)

    assert result.disposition is HandlerDisposition.APPLIED
    case = replica.case()
    assert case.active_embargo_id is None
    assert case.current_status.em.state == EM.EXITED
    # Stored as a replica copying the entry stores it (EMB-13-016).
    assert case.embargo_termination == EmbargoTermination.other().stated()
    # The teardown is the CASE_MANAGER's act: a replica re-announces
    # nothing (BT-17-008, EMB-19-001).
    assert replica.dl.outbox_list() == []


@pytest.mark.spec("EMB-19-001")
@pytest.mark.spec("BT-17-008")
@pytest.mark.spec("RSH-08-003")
@pytest.mark.spec("VP-17-002")
@pytest.mark.spec("VP-17-003")
@pytest.mark.spec("HP-01-014")
def test_active_replica_takes_a_termination_from_the_ledger_not_the_announce() -> (
    None
):
    """An active replica's stream is not paused, so it writes nothing (#3814).

    ``AwaitsEmbargoEndingNoticeNode`` refuses, so the replica keeps its
    active embargo and takes the teardown from the
    ``terminate_embargo_on_case`` ledger entry (RSH-08-003, CM-31-010).  It
    reports ``SKIPPED`` and sends nothing.
    """
    replica = _Replica(ACTIVE, removed=False)
    before = replica.embargo_state()

    result = route_received(
        replica.dl,
        _termination_from(MANAGER, replica.dl, ACTIVE),
        receiving_actor_id=ACTIVE,
        sync_port=SyncActivityAdapter(replica.dl),
        trigger_activity=TriggerActivityAdapter(replica.dl),
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert replica.case().active_embargo_id is not None
    assert replica.embargo_state() == before
    assert replica.dl.outbox_list() == []


@pytest.mark.spec("CM-31-032")
@pytest.mark.spec("PCR-03-001")
def test_paused_replica_ignores_a_termination_from_a_non_manager() -> None:
    replica = _Replica(REMOVED)
    before = replica.embargo_state()

    result = replica.receive(_termination_from(OWNER, replica.dl, REMOVED))

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.embargo_state() == before


def _shorter_revision_announced_by(
    sender: str, replica: _Replica, *, end_in_days: int = 30
) -> HandlerResult:
    revision = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        end_time=days_from_now(end_in_days),
    )
    # The inbox ingress stores no inline object (IO-03-004), so the apply
    # node stores the inline embargo when it is still missing (EMB-18-003).
    return replica.receive(_announced_activation(revision, sender, replica))


def _announced_activation(
    revision: as_EmbargoEvent,
    sender: str,
    replica: _Replica,
    *,
    at: datetime | None = None,
) -> as_Announce:
    """*sender*'s ``Announce`` of the owner's activation of *revision* at *at*."""
    activation = activate_embargo_activity(
        revision,
        in_reply_to=SEEDED_PROPOSAL_ID,
        context=CASE_ID,
        actor=OWNER,
        to=[MANAGER],
        at=at or authored_at(),
    )
    return _announced(activation, to=replica.actor_id, sender=sender)


@pytest.mark.spec("VP-05-003")
@pytest.mark.spec("CM-31-010")
def test_paused_replica_starts_a_shorter_revision_when_the_owner_accepted_it() -> (
    None
):
    """The revision starts as the announced activation states (#6985).

    The owner's activation carries the revision starting at its own
    instant, a day after the revision was proposed.
    """
    replica = _Replica(REMOVED)
    proposed_at = authored_at() - timedelta(days=1)
    revision = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        start_time=proposed_at,
        end_time=days_from_now(30),
    )
    accepted_at = proposed_at + timedelta(days=1)

    result = replica.receive(
        _announced_activation(revision, MANAGER, replica, at=accepted_at)
    )

    assert result.disposition is HandlerDisposition.APPLIED
    active = replica.case().active_embargo
    assert active is not None
    assert active.id_ == REVISION_ID
    assert active.start_time == accepted_at
    # The held record starts with its register entry (VP-05-003).
    held = replica.dl.read(REVISION_ID)
    assert isinstance(held, as_EmbargoEvent)
    assert held.start_time == accepted_at


def _bare_revision_node(received: object) -> ApplyAnnouncedEmbargoRevisionNode:
    """The revision node holding *received* as its ``/activity``."""
    node = ApplyAnnouncedEmbargoRevisionNode.__new__(
        ApplyAnnouncedEmbargoRevisionNode
    )
    py_trees.behaviour.Behaviour.__init__(
        node, name=ApplyAnnouncedEmbargoRevisionNode.__name__
    )
    node._received = received
    node.embargo_id = REVISION_ID
    return node


@pytest.mark.spec("CLP-15-008")
@pytest.mark.spec("VP-05-003")
def test_an_announced_activation_with_no_published_states_no_start() -> None:
    """With no ``published`` on the announced act, the moment of
    acceptance is unknown, and the node does not read a clock for it."""
    replica = _Replica(REMOVED)
    revision = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        end_time=days_from_now(30),
    )
    event = received_event(_announced_activation(revision, MANAGER, replica))
    assert isinstance(event, AnnounceEmbargoActivationReceivedEvent)
    act = event.announced_act
    assert _bare_revision_node(event)._announced_start() == act.published
    unpublished = event.model_copy(
        update={"object_": act.model_copy(update={"published": None})}
    )

    with pytest.raises(VultronValidationError, match="CLP-15-008"):
        _bare_revision_node(unpublished)._announced_start()


@pytest.mark.spec("ARCH-15-001")
def test_the_revision_node_with_no_received_notice_raises() -> None:
    """The node reads the revision's start from the received notice on
    ``/activity``; with none there the tree is miswired, a fault."""
    with pytest.raises(VultronWiringError, match="ARCH-15-001"):
        _bare_revision_node(None)._announced_start()


@pytest.mark.spec("VP-05-003")
@pytest.mark.spec("VAM-05-008")
def test_paused_replica_starts_an_unstarted_revision_at_its_activation() -> (
    None
):
    """An announced activation whose revision states no start is applied.

    The revision starts at the activation's ``published``, as the
    CASE_MANAGER and every ledger replica start it (VAM-05-008).
    """
    replica = _Replica(REMOVED)
    accepted_at = authored_at() - timedelta(hours=3)
    revision = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        end_time=days_from_now(30),
    )
    activation = activate_embargo_activity(
        revision,
        in_reply_to=SEEDED_PROPOSAL_ID,
        context=CASE_ID,
        actor=OWNER,
        to=[MANAGER],
        at=accepted_at,
    )
    assert isinstance(activation.object_, as_EmbargoEvent)
    unstarted = activation.model_copy(
        update={
            "object_": activation.object_.model_copy(
                update={"start_time": None}
            )
        }
    )

    result = replica.receive(
        _announced(unstarted, to=replica.actor_id, sender=MANAGER)
    )

    assert result.disposition is HandlerDisposition.APPLIED
    active = replica.case().active_embargo
    assert active is not None
    assert active.id_ == REVISION_ID
    assert active.start_time == accepted_at
    held = replica.dl.read(REVISION_ID)
    assert isinstance(held, as_EmbargoEvent)
    assert held.start_time == accepted_at


@pytest.mark.spec("CM-31-010")
@pytest.mark.spec("EMB-18-001")
@pytest.mark.spec("EP-05-001")
def test_paused_replica_applies_the_managers_shorter_revision() -> None:
    replica = _Replica(REMOVED)

    result = _shorter_revision_announced_by(MANAGER, replica)

    assert result.disposition is HandlerDisposition.APPLIED
    case = replica.case()
    assert case.active_embargo_id == REVISION_ID
    assert case.current_status.em.state == EM.ACTIVE
    # Carried over by containment, as at the CASE_MANAGER (EP-05-001).
    assert replica.record().is_signatory(REVISION_ID)


@pytest.mark.spec("CM-31-010")
@pytest.mark.spec("SYNC-19-001")
@pytest.mark.spec("CM-31-042")
def test_paused_replica_ignores_an_update_of_the_superseded_embargo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stale ``Update`` naming the replaced embargo changes nothing.

    Only a named revision the replica has not activated is adopted ahead of
    the teardown; one the register already holds as ``SUPERSEDED`` is not
    in force and is never re-activated, not even attempted (ADR-0122).
    """
    replica = _Replica(REMOVED)
    _shorter_revision_announced_by(MANAGER, replica)
    before = replica.embargo_state()
    activations: list[str] = []
    activate = EmbargoLifecycle.activate_embargo

    def _spy(self: EmbargoLifecycle, **kwargs: Any) -> EmbargoLifecycleResult:
        activations.append(kwargs["embargo_id"])
        return activate(self, **kwargs)

    monkeypatch.setattr(EmbargoLifecycle, "activate_embargo", _spy)

    replica.receive(_termination_from(MANAGER, replica.dl, REMOVED))

    assert activations == []
    assert replica.embargo_state() == before
    assert replica.case().active_embargo_id == REVISION_ID


def _termination_of(embargo: as_EmbargoEvent, *, to: str) -> as_Announce:
    return _announced(
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=CASE_ID,
            actor=MANAGER,
            at=authored_at(),
        ),
        to=to,
    )


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("CM-31-030")
@pytest.mark.spec("SYNC-19-001")
def test_paused_replica_ends_a_longer_revision_it_was_not_told_of() -> None:
    """An ``Update`` ending a longer revision ends it, though no Announce was owed.

    CM-31-030 owes a paused signatory no notice of a longer revision, so its
    ``Update`` is the first the replica hears of it; the replica adopts and
    terminates it, and a late ``Announce`` of it changes nothing.
    """
    replica = _Replica(REMOVED)
    longer = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        end_time=days_from_now(90),
    )

    result = replica.receive(_termination_of(longer, to=REMOVED))

    assert result.disposition is HandlerDisposition.APPLIED
    case = replica.case()
    assert case.active_embargo_id is None
    assert case.current_status.em.state == EM.EXITED
    assert [(e.id_, e.status) for e in case.embargo_register] == [
        (EMBARGO_ID, EmbargoRegisterStatus.SUPERSEDED),
        (REVISION_ID, EmbargoRegisterStatus.TERMINATED),
    ]
    after = replica.embargo_state()

    _shorter_revision_announced_by(MANAGER, replica, end_in_days=90)

    assert replica.embargo_state() == after


@pytest.mark.spec("VP-05-003")
@pytest.mark.spec("CM-31-042")
def test_paused_replica_starts_an_adopted_revision_as_the_notice_states() -> (
    None
):
    """A revision adopted from its termination notice starts as it says.

    The paused replica never saw the activation, so it copies the start of
    the CASE_MANAGER's record of the revision, which the notice carries
    (#6985).
    """
    replica = _Replica(REMOVED)
    accepted_at = authored_at() - timedelta(hours=6)
    proposed = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        start_time=accepted_at - timedelta(days=1),
        end_time=days_from_now(90),
    )
    # The replica holds the revision as proposed, before it was paused.
    case = replica.case()
    embargo_register.propose(case, proposed)
    replica.dl.save(proposed)
    replica.dl.save(case)
    embargo_register.write_consent_rows(replica.dl, case)
    in_force = proposed.with_register_state(
        EmbargoRegisterStatus.ACTIVE, start_time=accepted_at
    )

    result = replica.receive(_termination_of(in_force, to=REMOVED))

    assert result.disposition is HandlerDisposition.APPLIED
    ended = replica.case().registered_embargo(REVISION_ID)
    assert ended is not None
    assert ended.status is EmbargoRegisterStatus.TERMINATED
    assert ended.start_time == accepted_at
    # The proposal's record the replica held now starts as its entry does.
    held = replica.dl.read(REVISION_ID)
    assert isinstance(held, as_EmbargoEvent)
    assert held.start_time == accepted_at


def test_paused_replica_refuses_to_adopt_a_revision_that_states_no_start() -> (
    None
):
    """With no start to copy, the moment of acceptance is unknown: refused.

    The replica's embargo state is left as it was (VP-05-003, #6985).
    """
    replica = _Replica(REMOVED)
    before = replica.embargo_state()
    unstarted = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        start_time=None,
        end_time=days_from_now(90),
    )

    result = replica.receive(_termination_of(unstarted, to=REMOVED))

    assert result.disposition is HandlerDisposition.REFUSED
    assert "states no start" in (result.reason or "")
    assert replica.embargo_state() == before


def _ended_revision(
    cause: TerminationCause, *, end_in_days: int, to: str = REMOVED
) -> as_Announce:
    """The ``Announce`` of the ``Update`` ending a revision ending in *end_in_days*."""
    revision = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context=CASE_ID,
        end_time=days_from_now(end_in_days),
    )
    return _announced(
        terminate_embargo_activity(
            revision,
            EmbargoTermination(cause=cause),
            context=CASE_ID,
            actor=MANAGER,
            at=authored_at(),
        ),
        to=to,
    )


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("EMB-18-003")
@pytest.mark.spec("SYNC-19-001")
@pytest.mark.parametrize(
    "cause", [OtherCause(), EndTimeReachedCause()], ids=["early", "end-time"]
)
def test_paused_replica_ends_an_expired_revision_it_has_not_activated(
    cause: TerminationCause,
) -> None:
    """An expiry ``Update`` of an unseen, expired revision ends it (#5900).

    The replica's own embargo (60 days out) has not reached its end time,
    but the revision the ``Update`` names has: the claim is judged against
    the revision's own end time, so an early end and the end time end the
    same.
    """
    replica = _Replica(REMOVED)

    update = _ended_revision(cause, end_in_days=-1)
    result = replica.receive(update)

    assert result.disposition is HandlerDisposition.APPLIED
    case = replica.case()
    assert case.active_embargo_id is None
    assert case.current_status.em.state == EM.EXITED
    assert [(e.id_, e.status) for e in case.embargo_register] == [
        (EMBARGO_ID, EmbargoRegisterStatus.SUPERSEDED),
        (REVISION_ID, EmbargoRegisterStatus.TERMINATED),
    ]
    assert case.embargo_termination is not None
    # Stored as the entry carrying the Update records it (EMB-13-016).
    assert case.embargo_termination == EmbargoTermination(cause=cause).stated()


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("EMB-13-008")
def test_paused_replica_refuses_an_early_expiry_update_of_a_revision() -> None:
    """An ``END_TIME_REACHED`` before the revision's own end time is refused."""
    replica = _Replica(REMOVED)
    before = replica.embargo_state()

    result = replica.receive(
        _ended_revision(EndTimeReachedCause(), end_in_days=30)
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("EMB-13-008")
@pytest.mark.spec("CLP-10-006")
def test_paused_replica_refuses_expiry_of_a_longer_revision() -> None:
    """An expired embargo in force does not make a longer revision's expiry timely.

    The replica's own embargo has passed its end time, but the revision the
    ``Remove`` names has not: the claim is judged against the revision, so
    it is refused before anything is written, the revision not even stored.
    """
    replica = _Replica(REMOVED, end_in_days=-1)
    before = replica.embargo_state()

    result = replica.receive(
        _ended_revision(EndTimeReachedCause(), end_in_days=30)
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.dl.read(REVISION_ID) is None
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("EMB-18-004")
def test_paused_replica_refuses_an_expiry_update_of_another_case() -> None:
    """An ``END_TIME_REACHED`` naming another case's revision is refused.

    The timing guard reads the named revision with the adoption's case
    check (EMB-18-004), so the refusal comes before anything is written.
    """
    replica = _Replica(REMOVED)
    before = replica.embargo_state()
    foreign = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context="https://example.org/cases/another-case",
        end_time=days_from_now(-1),
    )

    result = replica.receive(
        _announced(
            terminate_embargo_activity(
                foreign,
                EmbargoTermination(cause=EndTimeReachedCause()),
                context=CASE_ID,
                actor=MANAGER,
                at=authored_at(),
            ),
            to=REMOVED,
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.dl.read(REVISION_ID) is None
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("EMB-18-004")
def test_paused_replica_refuses_a_ended_revision_of_another_case() -> None:
    """An ``Update`` whose inline revision is another case's adopts nothing."""
    replica = _Replica(REMOVED)
    before = replica.embargo_state()
    foreign = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context="https://example.org/cases/another-case",
        end_time=days_from_now(30),
    )

    result = replica.receive(_termination_of(foreign, to=REMOVED))

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.dl.read(REVISION_ID) is None
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-042")
@pytest.mark.spec("CM-31-033")
def test_redelivered_termination_after_the_embargo_ended_changes_nothing() -> (
    None
):
    """With no embargo in force, a repeated ``Update`` adopts nothing."""
    replica = _Replica(REMOVED)
    replica.receive(_termination_from(MANAGER, replica.dl, REMOVED))
    before = replica.embargo_state()
    assert before[0] == EM.EXITED

    result = replica.receive(_termination_from(MANAGER, replica.dl, REMOVED))

    assert result.disposition is HandlerDisposition.SKIPPED
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-032")
@pytest.mark.spec("PCR-03-001")
def test_paused_replica_ignores_a_revision_from_a_non_manager() -> None:
    replica = _Replica(REMOVED)
    before = replica.embargo_state()

    result = _shorter_revision_announced_by(OWNER, replica)

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-010")
@pytest.mark.spec("RSH-08-003")
def test_active_replica_takes_a_revision_from_the_ledger_not_the_announce() -> (
    None
):
    replica = _Replica(ACTIVE, removed=False)
    assert not ledger_stream_paused(replica.case(), replica.dl, ACTIVE)
    before = replica.embargo_state()

    result = _shorter_revision_announced_by(MANAGER, replica)

    assert result.disposition is HandlerDisposition.SKIPPED
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-010")
def test_paused_replica_ignores_an_announced_longer_revision() -> None:
    replica = _Replica(REMOVED)
    before = replica.embargo_state()

    result = _shorter_revision_announced_by(MANAGER, replica, end_in_days=90)

    assert result.disposition is HandlerDisposition.SKIPPED
    assert replica.embargo_state() == before


def _entry_event(
    activity: as_Activity,
    *,
    semantic_type: str,
    log_index: int,
    prev_log_hash: str,
    to: str,
) -> tuple[AddLogEntryReceivedEvent, CaseLedgerEntry]:
    """The CASE_MANAGER's announcement to *to* of the entry for *activity*.

    The fan-out names its recipient in ``to`` (SYNC-09-002), so the replica's
    addressee door admits it (HP-01-005).

    Returns the event and the entry, so the next entry can chain to it, as
    the backfill delivers them once the gap closed.
    """
    entry = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=activity.id_,
            semantic_type=semantic_type,
            payload_snapshot=activity.model_dump(
                by_alias=True, mode="json", exclude_none=True
            ),
            prev_log_hash=prev_log_hash,
            received_at=ACT_AT,
        )
    )
    wire_entry = as_CaseLedgerEntry.model_validate(
        with_times(as_CaseLedgerEntry, entry.model_dump(mode="json"))
    )
    announce = add_log_entry_activity(
        entry=wire_entry, actor=MANAGER, to=[to], at=authored_at()
    )
    event = cast(AddLogEntryReceivedEvent, received_event(announce))
    event.activity = make(
        VultronActivity,
        id_=event.activity_id,
        type_="Add",
        actor=MANAGER,
        to=[to],
        object_=entry,
    )
    return event, entry


def _replay(replica: _Replica, event: AddLogEntryReceivedEvent) -> None:
    result = run_tree(
        BTBridge(datalayer=replica.dl),
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=replica.actor_id,
        activity=event,
        sync_port=SyncActivityAdapter(replica.dl),
    )
    assert result.status == Status.SUCCESS, result.feedback_message


@pytest.mark.spec("CM-31-033")
@pytest.mark.spec("CM-31-011")
def test_replaying_the_termination_after_reinstatement_changes_nothing() -> (
    None
):
    """AC-5: the notice and its ledger entry are idempotent across channels.

    The removed signatory applies the termination notice.  The Case Owner
    then reinstates it: the replica replays the Owner's ``Add(<Actor>)``
    entry (``ApplyReinstateCaseParticipantFromLedgerNode``, CM-31-011), which
    makes it active again, and then the termination's own entry.  That
    replay changes nothing further.
    """
    replica = _Replica(REMOVED)
    ended_by = _manager_update(replica.dl)
    notice = replica.receive(_announced(ended_by, to=REMOVED))
    assert notice.disposition is HandlerDisposition.APPLIED
    reinstatement, reinstatement_entry = _entry_event(
        reinstate_participant_activity(
            REMOVED,
            CASE_ID,
            actor=OWNER,
            context=CASE_ID,
            at=authored_at(),
        ),
        semantic_type=REINSTATE_CASE_PARTICIPANT_SEMANTIC_TYPE,
        log_index=0,
        prev_log_hash=replica.case().genesis_hash,
        to=replica.actor_id,
    )
    _replay(replica, reinstatement)
    assert not replica.record().removed
    assert not ledger_stream_paused(replica.case(), replica.dl, REMOVED)
    after_notice = replica.embargo_state()

    # The entry carries the same act the notice announced.
    termination, _ = _entry_event(
        ended_by,
        semantic_type="terminate_embargo_on_case",
        log_index=1,
        prev_log_hash=reinstatement_entry.entry_hash,
        to=replica.actor_id,
    )
    _replay(replica, termination)

    # Both entries were accepted onto the replica's chain, so the
    # termination really was replayed, not dropped.
    assert {
        entry.log_index
        for entry in replica.dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry) and entry.context == CASE_ID
    } == {0, 1}
    assert replica.embargo_state() == after_notice
    assert after_notice[:2] == (EM.EXITED, None)


@pytest.mark.spec("HP-01-014")
@pytest.mark.spec("HP-01-003")
@pytest.mark.spec("RSH-08-003")
def test_active_replica_skips_the_announced_termination() -> None:
    """AC-2a: a replica that applied the end from the ledger skips the notice.

    It is an intended recipient with nothing left to change, so the
    ``Announce`` reports ``SKIPPED``, never ``APPLIED`` and never
    ``REFUSED`` (HP-01-003).
    """
    replica = _Replica(ACTIVE, removed=False)
    ended_by = _manager_update(replica.dl)
    entry, _ = _entry_event(
        ended_by,
        semantic_type="terminate_embargo_on_case",
        log_index=0,
        prev_log_hash=replica.case().genesis_hash,
        to=replica.actor_id,
    )
    _replay(replica, entry)
    after_ledger = replica.embargo_state()
    assert after_ledger[:2] == (EM.EXITED, None)

    result = replica.receive(_announced(ended_by, to=ACTIVE))

    assert result.disposition is HandlerDisposition.SKIPPED
    assert replica.embargo_state() == after_ledger
    assert replica.dl.outbox_list() == []


@pytest.mark.spec("CM-31-010")
@pytest.mark.spec("EMB-18-003")
def test_paused_replica_refuses_an_announced_embargo_of_another_case() -> None:
    """An inline embargo whose context is another case is not stored."""
    replica = _Replica(REMOVED)
    before = replica.embargo_state()
    foreign = make(
        as_EmbargoEvent,
        id_=REVISION_ID,
        context="https://example.org/cases/another-case",
        end_time=days_from_now(30),
    )

    result = replica.receive(_announced_activation(foreign, MANAGER, replica))

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.dl.read(REVISION_ID) is None
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-010")
@pytest.mark.spec("CM-10-005")
def test_withheld_replica_does_not_apply_an_announced_revision() -> None:
    """A withheld replica is owed no notice, so it applies no Announce.

    It is paused, but it is bound by no embargo in force, so an
    announcement reaching it must not activate the embargo it names.
    """
    replica = _Replica(DECLINER, removed=False)
    assert ledger_stream_paused(replica.case(), replica.dl, DECLINER)
    assert not awaits_embargo_ending_notice(
        replica.case(), replica.dl, DECLINER
    )
    before = replica.embargo_state()

    result = _shorter_revision_announced_by(MANAGER, replica)

    assert result.disposition is HandlerDisposition.SKIPPED
    assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-010")
def test_paused_replica_refuses_a_stored_embargo_of_another_case() -> None:
    """The case check covers an id the replica already holds, not only inline."""
    replica = _Replica(REMOVED)
    replica.dl.create(
        make(
            as_EmbargoEvent,
            id_=REVISION_ID,
            context="https://example.org/cases/another-case",
            end_time=days_from_now(30),
        )
    )
    before = replica.embargo_state()

    result = _shorter_revision_announced_by(MANAGER, replica)

    assert result.disposition is HandlerDisposition.REFUSED
    assert replica.embargo_state() == before


_CASE_REPORT = "https://example.org/reports/ending-notice-report"


@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EP-04-009")
@pytest.mark.parametrize(
    ("held_context", "disposition"),
    [
        pytest.param(_CASE_REPORT, HandlerDisposition.APPLIED, id="own"),
        pytest.param(
            "https://example.org/reports/another-report",
            HandlerDisposition.REFUSED,
            id="another",
        ),
    ],
)
def test_paused_replica_checks_a_stored_revision_about_a_report(
    held_context: str, disposition: HandlerDisposition
) -> None:
    """A held record about one of the stored case's reports is the case's."""
    replica = _Replica(REMOVED)
    replica.dl.save(
        replica.case().model_copy(
            update={"vulnerability_reports": [_CASE_REPORT]}
        )
    )
    replica.dl.create(
        make(
            as_EmbargoEvent,
            id_=REVISION_ID,
            context=held_context,
            end_time=days_from_now(30),
        )
    )
    before = replica.embargo_state()

    result = _shorter_revision_announced_by(MANAGER, replica)

    assert result.disposition is disposition
    if disposition is HandlerDisposition.APPLIED:
        assert replica.case().active_embargo_id == REVISION_ID
    else:
        assert replica.embargo_state() == before


@pytest.mark.spec("CM-31-009")
@pytest.mark.spec("BT-14-001")
def test_owed_notice_without_a_trigger_factory_is_an_internal_fault() -> None:
    """A notice owed but unbuildable is a wiring fault, not a silent skip."""
    manager = _Manager()

    with pytest.raises(VultronBTInternalError):
        route_received(
            manager.dl,
            terminate_embargo_activity(
                _embargo(manager.dl),
                EmbargoTermination.other(),
                context=CASE_ID,
                actor=OWNER,
                to=[MANAGER],
                at=authored_at(),
            ),
            receiving_actor_id=MANAGER,
            sync_port=SyncActivityAdapter(manager.dl),
            trigger_activity=None,
        )
