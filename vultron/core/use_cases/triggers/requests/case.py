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

"""Core trigger requests for the case verbs."""

from pydantic import Field, model_validator

from vultron.core.behaviors.act_inputs import declare_seeds
from vultron.core.behaviors.act_keys import ATTRIBUTED_TO, OBJECT_ID
from vultron.core.models.base import NonEmptyString
from vultron.core.models.public_state_basis import PublicStateBasis
from vultron.core.models.use_case_result import (
    ActivityResult,
    CaseResult,
    NoteResult,
    StatusResult,
    SyncLogEntryResult,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.request_bodies import (
    AcceptCaseContentOfferRequest,
    AddNoteToCaseRequest,
    AddObjectToCaseRequest,
    AddOnBehalfStatusRequest,
    AddProductStatusRequest,
    AddReportToCaseRequest,
    CaseTriggerRequest,
    CreateCaseRequest,
    LeaveCaseRequest,
    OfferCaseReferenceToCaseRequest,
    OfferProductToParticipantRequest,
    OfferProductUpdateRequest,
    OfferVulnerabilityItemToCaseRequest,
    OfferVulnerabilityItemUpdateRequest,
    ParticipantStatusBody,
    ReinstateParticipantRequest,
    RejectCaseContentOfferRequest,
    RemoveParticipantRequest,
    SetStubSummaryRequest,
    SyncLogEntryRequest,
)
from vultron.core.use_cases.triggers.requests._base import TriggerRequest


class EngageCaseTriggerRequest(
    TriggerRequest[ActivityResult], CaseTriggerRequest
):
    pass


class DeferCaseTriggerRequest(
    TriggerRequest[ActivityResult], CaseTriggerRequest
):
    pass


class LeaveCaseTriggerRequest(
    TriggerRequest[ActivityResult], LeaveCaseRequest
):
    """Trigger request for an actor to send Leave(VulnerabilityCase).

    Routes ``Leave(VulnerabilityCase)`` to the Case Actor inbox so the
    Case Actor can commit a ``close_case`` ledger entry and broadcast it
    to all participants (ADR-0050).  The ``leave-case`` route's body is
    ``LeaveCaseRequest`` (TRIG-13-001).
    """


class RemoveParticipantTriggerRequest(
    TriggerRequest[ActivityResult], RemoveParticipantRequest
):
    """Trigger request for the Case Owner to remove an actor (CM-31-004).

    Sends ``Remove(<Actor>, origin=<case>)`` to the CASE_MANAGER only
    (ADR-0199).  The ``remove-participant`` route's body is
    ``RemoveParticipantRequest``.
    """


class ReinstateParticipantTriggerRequest(
    TriggerRequest[ActivityResult], ReinstateParticipantRequest
):
    """Trigger request for the Case Owner to reinstate an actor (CM-31-011).

    Sends ``Add(<Actor>, target=<case>)`` to the CASE_MANAGER only
    (ADR-0199).  The ``reinstate-participant`` route's body is
    ``ReinstateParticipantRequest``.
    """


class AddNoteToCaseTriggerRequest(
    TriggerRequest[NoteResult], AddNoteToCaseRequest
):
    """Trigger request for adding a note to a case."""


class CreateCaseTriggerRequest(TriggerRequest[CaseResult], CreateCaseRequest):
    """Trigger request to create a new VulnerabilityCase.

    The actor creates a local case and emits a CreateCaseActivity queued in
    the outbox for delivery to the one actor ``to`` names, if any
    (OX-08-005, ADR-0232).
    """


class AddObjectToCaseTriggerRequest(
    TriggerRequest[ActivityResult], AddObjectToCaseRequest
):
    """Trigger request to attach an existing AS2 object to a case.

    The object must already exist in the actor's datalayer.  The use case
    will read it by ``object_id`` and queue an ``Add(object)[target=VulnerabilityCase]``
    activity in the actor's outbox.  Type-specific wrappers (e.g.,
    ``AddReportToCaseTriggerRequest``) extend this with additional
    type-validation before delegating here.
    """


class AddReportToCaseTriggerRequest(
    TriggerRequest[ActivityResult], AddReportToCaseRequest
):
    """Trigger request to link a report to an existing case."""


# The report is the object the request adds, so the add-object tree's
# ``/object_id`` is seeded from ``report_id`` too (BT-25-007).
declare_seeds(AddReportToCaseTriggerRequest, {OBJECT_ID: "report_id"})


class AddParticipantStatusTriggerRequest(
    TriggerRequest[StatusResult], ParticipantStatusBody
):
    """Trigger request to send a ParticipantStatus update to the case.

    The actor self-reports their current RM/VF/D/PXA state to the Case Manager.
    Emits an Add(ParticipantStatus, target=<participant>/statuses) activity.  The
    demo ``notify-*`` routes build this from their ``CaseTriggerRequest``-shaped
    bodies; no client supplies the state fields directly.
    """

    rm_state: RM | None = None
    vf_state: CS_vf | None = None
    d_state: CS_d | None = None
    pxa_state: CS_pxa | None = None
    #: The status an earlier step of the same demo verb stored and sent.  It
    #: is not on the actor's record until the CASE_MANAGER records it
    #: (RSH-08-003), so this step is validated as the one after it.
    follows_status_id: NonEmptyString | None = None
    #: Why the status's embedded case status raises P, X or A, each basis
    #: linking its evidence (SDO-03-011, RSH-07-008).  It rides on that
    #: case status, so it needs a ``pxa_state``.
    public_state_basis: list[PublicStateBasis] = Field(default_factory=list)

    @model_validator(mode="after")
    def _basis_needs_a_public_state(
        self,
    ) -> AddParticipantStatusTriggerRequest:
        """Refuse bases with no ``pxa_state``: no case status carries them."""
        if self.public_state_basis and self.pxa_state is None:
            raise ValueError(
                "public_state_basis needs a pxa_state: the bases ride on the"
                " status's embedded case status (SDO-03-011)"
            )
        return self


class AddOnBehalfStatusTriggerRequest(
    TriggerRequest[StatusResult], AddOnBehalfStatusRequest
):
    """On-behalf v→V / d→D assertion by Case Manager or Case Owner.

    ``actor_id`` is the asserting actor (must hold CASE_MANAGER or CASE_OWNER);
    the body model carries ``target_actor_id`` (the vendor/deployer whose
    awareness is being recorded) and refuses ``CS_vf.VF`` (f→F), which is
    always self-declared by the Vendor role holder.

    Per ADR-0121, PRM-06-003/004/005.
    """


class SyncLogEntryTriggerRequest(
    TriggerRequest[SyncLogEntryResult], SyncLogEntryRequest
):
    """Trigger request for the demo-only ``sync-log-entry`` verb.

    Commits a canonical ``CaseLedgerEntry`` for ``case_id`` through the BT
    commit path as the case's CASE_MANAGER and fans it out to every
    participant (SYNC-02-001, SYNC-02-003; TRIG-10-004).

    ``committing_actor_id`` is the actor the commit runs as: the case's
    CASE_MANAGER, or the requester when the case names no authority.  The
    driving adapter resolves it and checks this container hosts it
    (``committing_actor_id`` in the demo routes), because the runner needs
    it before the tree runs and the use case reads no store (BT-25-009,
    ADR-0032).  It is not a body field.
    """

    committing_actor_id: NonEmptyString


class SetStubSummaryTriggerRequest(
    TriggerRequest[StatusResult], SetStubSummaryRequest
):
    """Trigger request for the demo-only ``set-stub-summary`` verb.

    Seeds ``stub_summary`` on the requesting CASE_MANAGER's copy of the
    case, which the stub Invite is built from (CM-17-010, MV-10-001, #4165);
    any other actor is refused (PCR-03-002).
    """


class OfferVulnerabilityItemToCaseTriggerRequest(
    TriggerRequest[ActivityResult], OfferVulnerabilityItemToCaseRequest
):
    """Trigger request for a participant to offer a new item (CM-34-001)."""


class OfferCaseReferenceToCaseTriggerRequest(
    TriggerRequest[ActivityResult], OfferCaseReferenceToCaseRequest
):
    """Trigger request for a participant to offer a new reference (CM-34-003)."""


# The body's ``attributed_to`` is the publisher of the referenced resource
# (CM-05-030), which the tree reads from ``offered_fields``; it is not the
# act's ``attributedTo``, so the same-named act key is withheld.
declare_seeds(OfferCaseReferenceToCaseTriggerRequest, {ATTRIBUTED_TO: None})


class OfferVulnerabilityItemUpdateTriggerRequest(
    TriggerRequest[ActivityResult], OfferVulnerabilityItemUpdateRequest
):
    """Trigger request for a participant to offer an item update (CM-34-002)."""


class OfferProductToParticipantTriggerRequest(
    TriggerRequest[ActivityResult], OfferProductToParticipantRequest
):
    """Trigger request for a participant to offer a new product (CM-36-005)."""


class OfferProductUpdateTriggerRequest(
    TriggerRequest[ActivityResult], OfferProductUpdateRequest
):
    """Trigger request for a participant to offer a product update (CM-36-005)."""


class AddProductStatusTriggerRequest(
    TriggerRequest[ActivityResult], AddProductStatusRequest
):
    """Trigger request for an author to state a product status (CM-37-007)."""


class AcceptCaseContentOfferTriggerRequest(
    TriggerRequest[ActivityResult], AcceptCaseContentOfferRequest
):
    """Trigger request for the CASE_MANAGER to admit a content offer (CM-34-004)."""


class RejectCaseContentOfferTriggerRequest(
    TriggerRequest[ActivityResult], RejectCaseContentOfferRequest
):
    """Trigger request for the CASE_MANAGER to decline a content offer (CM-34-004)."""
