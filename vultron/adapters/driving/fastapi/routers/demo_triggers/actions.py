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

"""Demo trigger actions: puppeteer an actor through a step its BT would take.

Each POST is a thin wrapper: it validates the HTTP body, builds the verb's
core request and hands it to
:func:`~vultron.adapters.driving.fastapi.trigger_runner.run_trigger`.
"""

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    status,
)

from vultron.adapters.driving.fastapi.case_reference import require_case_id
from vultron.adapters.driving.fastapi.deps import (
    get_trigger_dispatcher,
    get_trigger_dl,
    outbox_store,
)
from vultron.adapters.driving.fastapi.errors import domain_error_translation
from vultron.adapters.driving.fastapi.routers.demo_triggers.case_authority import (
    committing_actor_id,
)
from vultron.adapters.driving.fastapi.routers.demo_triggers.vf_ladder import (
    vf_steps_to,
)
from vultron.adapters.driving.fastapi.trigger_runner import run_trigger
from vultron.core.models.use_case_result import (
    NoteResult,
    StatusResult,
    SyncLogEntryResult,
)
from vultron.core.ports.datalayer import DataLayer
from vultron.core.ports.trigger_dispatcher import TriggerDispatcher
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.use_cases.triggers.request_bodies import (
    AddNoteToCaseRequest,
    NotifyFixDeployedRequest,
    NotifyFixReadyRequest,
    NotifyPublishedRequest,
    SetStubSummaryRequest,
    SyncLogEntryRequest,
)
from vultron.core.use_cases.triggers.requests import (
    AddNoteToCaseTriggerRequest,
    AddParticipantStatusTriggerRequest,
    SetStubSummaryTriggerRequest,
    SyncLogEntryTriggerRequest,
)
from vultron.errors import VultronCanonicalEntryError

router = APIRouter(prefix="/actors", tags=["Demo Triggers"])


@router.post(
    "/{actor_id}/demo/add-note-to-case",
    status_code=status.HTTP_202_ACCEPTED,
    summary="[Demo] Create a Note and add it to a case.",
    description=(
        "Demo-only convenience wrapper. "
        "Creates a Note object, adds it to the actor's local copy of the "
        "case, and queues one Add(Note), which names the case as its "
        "target and carries the note inline, in the actor's outbox for "
        "delivery to the case's CASE_MANAGER. "
        "In a production deployment the actor's own BT would handle this "
        "step autonomously. Use the general ``add-object-to-case`` trigger "
        "at ``/trigger/`` when the Note already exists. "
        "Only available in ``RunMode.PROTOTYPE``. "
        "Spec: TRIG-09-001, TRIG-10-003."
    ),
    operation_id="actors_demo_add_note_to_case",
    response_model=NoteResult,
)
def demo_add_note_to_case(
    actor_id: str,
    body: AddNoteToCaseRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> NoteResult:
    """Create a Note and add it to a case (demo scaffold).

    Implements:
        TRIG-09-001, TRIG-09-004, TRIG-10-003,
        TRIG-01-002, HTTP-03-005, TRIG-02-006,
        TRIG-03-001, TRIG-03-002, TRIG-04-001, TRIG-06-001, TRIG-06-002,
        TRIG-12-001
    """
    return run_trigger(
        AddNoteToCaseTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            note_name=body.note_name,
            note_content=body.note_content,
            in_reply_to=body.in_reply_to,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/demo/notify-fix-ready",
    status_code=status.HTTP_202_ACCEPTED,
    summary="[Demo] Report that the actor's fix is ready (VFd).",
    description=(
        "Demo-only scaffold. "
        "Self-reports VFD state VFd (fix ready, not yet deployed) "
        "to the Case Manager via Add(ParticipantStatus, target=<participant>/statuses). "
        "Only available in ``RunMode.PROTOTYPE``. "
        "Spec: DEMOMA-07-001."
    ),
    operation_id="actors_demo_notify_fix_ready",
    response_model=StatusResult,
)
def demo_notify_fix_ready(
    actor_id: str,
    body: NotifyFixReadyRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> StatusResult:
    """Report that the actor has a fix ready (demo scaffold).

    Implements: DEMOMA-07-001, TRIG-09-001, TRIG-09-004, TRIG-02-003, TRIG-03-001,
        TRIG-06-001, TRIG-12-001.
    """
    # VF hypercube: vf → Vf → VF, one adjacent hop per protocol step.  The
    # verb sends only the hops the actor still needs (an invited vendor is
    # already at Vf, #5125), each as its own trigger run validated by
    # ValidateTriggerTransitionsNode, and the response is the last hop's
    # status.  No hop is on the actor's record until the CASE_MANAGER records
    # it (RSH-08-003), so each later hop is validated as following the one
    # before.  The ladder is read for the case's full id, so the case is
    # resolved here, before ``run_trigger`` would (ADR-0032).
    with domain_error_translation():
        case_id = require_case_id(body.case_id, actor_dl, actor_id)
        steps = vf_steps_to(
            outbox_store(actor_dl),
            actor_id=actor_id,
            case_id=case_id,
            target=CS_vf.VF,
        )
    if not steps:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The actor's fix is already ready (VF): nothing to send.",
        )
    follows: str | None = None
    for step in steps:
        result = run_trigger(
            AddParticipantStatusTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                vf_state=step,
                follows_status_id=follows,
                tracking_ids=body.tracking_ids,
            ),
            dispatcher=dispatcher,
            dl=actor_dl,
            background_tasks=background_tasks,
        )
        follows = result.status_id
    return result


@router.post(
    "/{actor_id}/demo/notify-fix-deployed",
    status_code=status.HTTP_202_ACCEPTED,
    summary="[Demo] Report that the actor's fix is deployed (VFD).",
    description=(
        "Demo-only scaffold. "
        "Self-reports VFD state VFD (fix deployed) "
        "to the Case Manager via Add(ParticipantStatus, target=<participant>/statuses). "
        "Only available in ``RunMode.PROTOTYPE``. "
        "Spec: DEMOMA-07-001."
    ),
    operation_id="actors_demo_notify_fix_deployed",
    response_model=StatusResult,
)
def demo_notify_fix_deployed(
    actor_id: str,
    body: NotifyFixDeployedRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> StatusResult:
    """Report that the actor has deployed a fix (demo scaffold).

    Implements: DEMOMA-07-001, TRIG-09-001, TRIG-09-004, TRIG-02-003, TRIG-03-001,
        TRIG-06-001, TRIG-12-001.
    """
    return run_trigger(
        AddParticipantStatusTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            d_state=CS_d.D,
            tracking_ids=body.tracking_ids,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/demo/notify-published",
    status_code=status.HTTP_202_ACCEPTED,
    summary="[Demo] Report that the vulnerability has been publicly disclosed.",
    description=(
        "Demo-only scaffold. "
        "Self-reports VFD=VFD and PXA=Pxa (public aware) "
        "to the Case Manager via Add(ParticipantStatus, target=<participant>/statuses). "
        "``public_state_basis`` links the evidence for the claim (RSH-07-008); "
        "a non-owner's claim with none is recorded but not adopted (RSH-07-010). "
        "Only available in ``RunMode.PROTOTYPE``. "
        "Spec: DEMOMA-07-001."
    ),
    operation_id="actors_demo_notify_published",
    response_model=StatusResult,
)
def demo_notify_published(
    actor_id: str,
    body: NotifyPublishedRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> StatusResult:
    """Report that the vulnerability is publicly disclosed (demo scaffold).

    Implements: DEMOMA-07-001, TRIG-09-001, TRIG-09-004, TRIG-02-003, TRIG-03-001,
        TRIG-06-001, TRIG-12-001.
    """
    return run_trigger(
        AddParticipantStatusTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            pxa_state=CS_pxa.Pxa,
            tracking_ids=body.tracking_ids,
            public_state_basis=body.public_state_basis,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/demo/sync-log-entry",
    status_code=status.HTTP_202_ACCEPTED,
    summary="[Demo] Commit a case ledger entry and fan it out to participants.",
    description=(
        "Demo-only trigger. Commits a ``CaseLedgerEntry`` for the "
        "given case via the canonical BT commit path and queues an "
        "``Add(CaseLedgerEntry)`` per participant for fan-out delivery. "
        "Uses ``Announce(VulnerabilityCase)`` as the canonical payload type. "
        "Only available in ``RunMode.PROTOTYPE``. "
        "Spec: TRIG-09-001, SYNC-02-001, SYNC-02-003."
    ),
    operation_id="actors_demo_sync_log_entry",
    response_model=SyncLogEntryResult,
)
def demo_sync_log_entry(
    actor_id: str,
    body: SyncLogEntryRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> SyncLogEntryResult:
    """Commit a case ledger entry and fan it out (demo scaffold, BT-06-006 compliant).

    Runs :class:`~vultron.core.use_cases.triggers.sync_log_entry.SvcSyncLogEntryUseCase`
    through the trigger dispatcher: the commit tree executes as the case's
    CASE_MANAGER with a canonical ``Announce(VulnerabilityCase)`` payload so the
    entry passes canonical validation (CLP-07), committed under the
    registry's label for that payload, ``announce_vulnerability_case``
    (ADR-0140).

    Implements:
        TRIG-09-001, TRIG-09-004, TRIG-02-006, TRIG-03-001, TRIG-10-004,
        TRIG-06-001, TRIG-06-002, SYNC-02-001, SYNC-02-003, TRIG-12-001
    """
    try:
        with domain_error_translation():
            committer = committing_actor_id(
                actor_id, body.case_id, body.object_id, actor_dl
            )
        return run_trigger(
            SyncLogEntryTriggerRequest(
                actor_id=actor_id,
                case_id=body.case_id,
                object_id=body.object_id,
                committing_actor_id=committer,
            ),
            dispatcher=dispatcher,
            dl=actor_dl,
            background_tasks=background_tasks,
        )
    except VultronCanonicalEntryError:
        # The commit did not persist.  An unhosted CASE_MANAGER is refused
        # here, at the edge, before any tree runs, and the ledger-authority
        # guard raises rather than declining (CLP-10-014, ADR-0109).  Kept as the
        # 500 this route has always answered; ``domain_error_translation()``
        # has no mapping for it because it is neither a client fault nor a
        # state conflict.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Log entry commit did not persist.",
        ) from None


@router.post(
    "/{actor_id}/demo/set-stub-summary",
    status_code=status.HTTP_202_ACCEPTED,
    summary="[Demo] Seed stub_summary on the CASE_MANAGER's copy of a case.",
    description=(
        "Demo-only scaffold. "
        "Seeds ``stub_summary`` on the CASE_MANAGER's copy of the case, "
        "which the stub Invite is built from (CM-17-010, MV-10-001, #4165). "
        "An actor that is not the case's CASE_MANAGER is refused with 422 "
        "(PCR-03-002). "
        "Only available in ``RunMode.PROTOTYPE``."
    ),
    operation_id="actors_demo_set_stub_summary",
    response_model=StatusResult,
)
def demo_set_stub_summary(
    actor_id: str,
    body: SetStubSummaryRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> StatusResult:
    """Seed stub_summary on the CASE_MANAGER's copy of a case (demo scaffold).

    Call this as the CASE_MANAGER before an ``invite-actor-to-case`` to
    satisfy the stub-Invite precondition (CM-17-010, MV-10-001).

    Implements: CM-17-010, MV-10-001, PCR-03-002, TRIG-03-001, TRIG-09-001,
    TRIG-09-004.
    """
    return run_trigger(
        SetStubSummaryTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            stub_summary=body.stub_summary,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )
