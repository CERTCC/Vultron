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
"""The Case Owner's case-changing triggers, built over its own store.

Shared by the :class:`LedgerNetwork` tests that run an Owner that is not
the CASE_MANAGER: each builder takes the store the trigger runs on and the
case id, and returns the trigger ready for ``run_in_act``.  A *setup* puts
the network in the state a trigger needs before it runs.  ``case_file`` and
``new_bodies`` read what a trigger left behind: the Owner's copy of the case
and the sealed bodies it queued.
"""

import json
from collections.abc import Callable
from typing import Any, cast

from test.support.act_runner import run_in_act
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers._base import SvcBTTriggerBase
from vultron.core.use_cases.triggers.actor import (
    SvcInviteActorToCaseUseCase,
    SvcOfferCaseParticipantRoleUseCase,
)
from vultron.core.use_cases.triggers.case import (
    SvcAddObjectToCaseUseCase,
    SvcAddParticipantStatusUseCase,
    SvcAddReportToCaseUseCase,
    SvcDeferCaseUseCase,
    SvcEngageCaseUseCase,
    SvcReinstateParticipantUseCase,
    SvcRemoveParticipantUseCase,
    SvcSetStubSummaryUseCase,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcProposeEmbargoRevisionUseCase,
    SvcProposeEmbargoUseCase,
    SvcRejectEmbargoUseCase,
    SvcTerminateEmbargoUseCase,
)
from vultron.core.use_cases.triggers.note import SvcAddNoteToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    AddNoteToCaseTriggerRequest,
    AddObjectToCaseTriggerRequest,
    AddParticipantStatusTriggerRequest,
    AddReportToCaseTriggerRequest,
    DeferCaseTriggerRequest,
    EngageCaseTriggerRequest,
    InviteActorToCaseTriggerRequest,
    OfferCaseParticipantRoleTriggerRequest,
    ProposeEmbargoRevisionTriggerRequest,
    ProposeEmbargoTriggerRequest,
    ReinstateParticipantTriggerRequest,
    RejectEmbargoTriggerRequest,
    RemoveParticipantTriggerRequest,
    SetStubSummaryTriggerRequest,
    TerminateEmbargoTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)

#: The trigger an Owner runs against its own store, built from that store.
type OwnerTrigger = Callable[[SqliteDataLayer, str], SvcBTTriggerBase[Any]]

#: What the network needs before the Owner's trigger runs.
type Setup = Callable[[LedgerNetwork], None]

#: An actor the Owner invites, on no roster yet.
NEWCOMER = "https://example.org/users/newcomer"


def owner_network(case_id: str, em_state: EM = EM.ACTIVE) -> LedgerNetwork:
    """A network whose Owner store holds the Owner's own actor record.

    A trigger reads its executing actor from its own store; the network
    seeds only the replicated case file there.
    """
    net = LedgerNetwork(case_id, em_state=em_state)
    net.stores[OWNER].save(make(as_Service, id_=OWNER, name="Case Owner"))
    return net


def trigger_ports(dl: SqliteDataLayer) -> dict[str, Any]:
    """The ports a BT-backed trigger is built with, over *dl*."""
    return {
        "trigger_activity": TriggerActivityAdapter(dl),
        "clock": SystemClock(),
        **use_case_ports(dl),
    }


def add_note(
    dl: SqliteDataLayer,
    case_id: str,
    *,
    actor: str = OWNER,
    name: str = "Workaround",
    content: str = "Is a workaround available?",
) -> SvcAddNoteToCaseUseCase:
    return SvcAddNoteToCaseUseCase(
        dl,
        AddNoteToCaseTriggerRequest(
            actor_id=actor,
            case_id=case_id,
            note_name=name,
            note_content=content,
        ),
        **trigger_ports(dl),
    )


def add_status(
    dl: SqliteDataLayer, case_id: str, *, actor: str = OWNER
) -> SvcAddParticipantStatusUseCase:
    return SvcAddParticipantStatusUseCase(
        dl,
        AddParticipantStatusTriggerRequest(
            actor_id=actor, case_id=case_id, rm_state=RM.RECEIVED
        ),
        **trigger_ports(dl),
    )


def add_report(
    dl: SqliteDataLayer,
    case_id: str,
    *,
    report: as_VulnerabilityReport | None = None,
) -> SvcAddReportToCaseUseCase:
    """The Owner's add-report trigger for *report*, which it saves first; a
    second report of the same flaw by default."""
    if report is None:
        report = make(
            as_VulnerabilityReport,
            name="Second report",
            content="Another path to the same flaw",
            attributed_to=OWNER,
        )
    dl.save(report)
    return SvcAddReportToCaseUseCase(
        dl,
        AddReportToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, report_id=report.id_
        ),
        **trigger_ports(dl),
    )


def remove_participant(
    dl: SqliteDataLayer, case_id: str, *, participant: str = BYSTANDER
) -> SvcRemoveParticipantUseCase:
    return SvcRemoveParticipantUseCase(
        dl,
        RemoveParticipantTriggerRequest(
            actor_id=OWNER, case_id=case_id, participant_actor_id=participant
        ),
        **trigger_ports(dl),
    )


def revise_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcProposeEmbargoRevisionUseCase:
    return SvcProposeEmbargoRevisionUseCase(
        dl,
        ProposeEmbargoRevisionTriggerRequest(
            actor_id=OWNER, case_id=case_id, end_time=days_from_now(30)
        ),
        **trigger_ports(dl),
    )


def terminate_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcTerminateEmbargoUseCase:
    return SvcTerminateEmbargoUseCase(
        dl,
        TerminateEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def set_stub_summary(
    dl: SqliteDataLayer, case_id: str
) -> SvcSetStubSummaryUseCase:
    return SvcSetStubSummaryUseCase(
        dl,
        SetStubSummaryTriggerRequest(
            actor_id=OWNER, case_id=case_id, stub_summary="A flaw in a widget"
        ),
        **trigger_ports(dl),
    )


def propose_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcProposeEmbargoUseCase:
    return SvcProposeEmbargoUseCase(
        dl,
        ProposeEmbargoTriggerRequest(
            actor_id=OWNER, case_id=case_id, end_time=days_from_now(45)
        ),
        **trigger_ports(dl),
    )


def accept_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcAcceptEmbargoUseCase:
    return SvcAcceptEmbargoUseCase(
        dl,
        AcceptEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def reject_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcRejectEmbargoUseCase:
    return SvcRejectEmbargoUseCase(
        dl,
        RejectEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def invite_actor(
    dl: SqliteDataLayer, case_id: str
) -> SvcInviteActorToCaseUseCase:
    return SvcInviteActorToCaseUseCase(
        dl,
        InviteActorToCaseTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            invitee_id=NEWCOMER,
            roles=[CVDRole.VENDOR],
        ),
        **trigger_ports(dl),
    )


def reinstate_participant(
    dl: SqliteDataLayer, case_id: str
) -> SvcReinstateParticipantUseCase:
    return SvcReinstateParticipantUseCase(
        dl,
        ReinstateParticipantTriggerRequest(
            actor_id=OWNER, case_id=case_id, participant_actor_id=BYSTANDER
        ),
        **trigger_ports(dl),
    )


def add_object(dl: SqliteDataLayer, case_id: str) -> SvcAddObjectToCaseUseCase:
    note = make(
        as_Note,
        id_="https://example.org/notes/owner-add-object",
        content="Written by the Owner",
        attributed_to=OWNER,
        # A note belongs to the case it is added to (HP-08-007).
        context=case_id,
    )
    dl.create(note)
    return SvcAddObjectToCaseUseCase(
        dl,
        AddObjectToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, object_id=note.id_
        ),
        **trigger_ports(dl),
    )


def offer_participant_role(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferCaseParticipantRoleUseCase:
    return SvcOfferCaseParticipantRoleUseCase(
        dl,
        OfferCaseParticipantRoleTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            target_actor_id=BYSTANDER,
            role=CVDRole.COORDINATOR,
        ),
        trigger_activity=TriggerActivityAdapter(dl),
        clock=SystemClock(),
    )


def engage(dl: SqliteDataLayer, case_id: str) -> SvcEngageCaseUseCase:
    return SvcEngageCaseUseCase(
        dl,
        EngageCaseTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def defer(dl: SqliteDataLayer, case_id: str) -> SvcDeferCaseUseCase:
    return SvcDeferCaseUseCase(
        dl,
        DeferCaseTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def nothing(net: LedgerNetwork) -> None:
    """The seeded network is all the trigger needs."""


def proposer_revises(net: LedgerNetwork) -> None:
    """The proposer asks the CASE_MANAGER for shorter terms (EP-09-001), and
    the Owner's replica gets the ledger entry and its relayed Invite, so it
    holds the open revision it is the one to decide (EP-09-006)."""
    revision = make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/revision",
        content="Shorter terms",
        context=net.case_id,
        end_time=days_from_now(30),
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{net.case_id}/embargo_proposals/revision",
        at=authored_at(),
    )
    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(proposal)))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    for _type, delivered in net.deliver(MANAGER, to=OWNER):
        assert delivered.disposition is HandlerDisposition.APPLIED, (
            _type,
            delivered.reason,
        )
    assert net.case(OWNER).proposed_embargo_ids == [revision.id_]


def case_has_a_summary(net: LedgerNetwork) -> None:
    """Every copy of the case carries the summary an invitation preview
    must show (MV-10-001, CM-17-020)."""
    for dl in net.stores.values():
        case = cast(VulnerabilityCase, dl.read(net.case_id))
        case.stub_summary = "A flaw in a widget"
        dl.save(case)


def owner_validated(net: LedgerNetwork) -> None:
    """Every copy states the Owner at ``VALID``, so engage and defer are
    both open to it."""
    net.set_rm(OWNER, RM.VALID)


def bystander_removed(net: LedgerNetwork) -> None:
    """The Owner removed the bystander, and every replica applied the
    removal, so the bystander is one the Owner may reinstate (CM-31-036)."""
    owner_dl = net.stores[OWNER]
    owner_dl.save(make(as_Service, id_=OWNER, name="Case Owner"))
    run_in_act(remove_participant(owner_dl, net.case_id))
    delivered = net.deliver(OWNER, to=MANAGER)
    for replica in (OWNER, BYSTANDER):
        delivered.extend(net.deliver(MANAGER, to=replica))
    for _type, verdict in delivered:
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            _type,
            verdict.reason,
        )


def case_file(dl: SqliteDataLayer, case_id: str) -> dict[str, Any]:
    """The case and every record it names in *dl*, as stored."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    named = [
        case_id,
        *(str(p) for p in case.actor_participant_index.values()),
        *(entry.id_ for entry in case.embargo_register),
        *(str(_as_id(n)) for n in case.notes),
        *(str(_as_id(r)) for r in case.vulnerability_reports),
    ]
    records = {record_id: dl.read(record_id) for record_id in named}
    return {
        record_id: record.model_dump(mode="json")
        for record_id, record in records.items()
        if record is not None
    }


def new_bodies(dl: SqliteDataLayer, before: set[str]) -> list[dict[str, Any]]:
    """The sealed bodies of the outbox items *dl* queued since *before*."""
    bodies = []
    for activity_id in dl.outbox_list():
        if activity_id in before:
            continue
        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None, f"'{activity_id}' was never sealed"
        bodies.append(body)
    return bodies
