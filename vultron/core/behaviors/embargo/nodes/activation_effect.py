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

"""Ledger replay of the case owner's embargo decisions (RSH-08-004).

The CASE_MANAGER commits the owner's ``Update(EmbargoEvent{status: ACTIVE})``
and ``Update(EmbargoEvent{status: REJECTED})`` (ADR-0199, EP-09-005) and applies
them to the canonical case.  :class:`ApplyEmbargoActivationFromLedgerNode`
and :class:`ApplyEmbargoProposalRejectionFromLedgerNode` apply the same
decision on a participant replica from the committed entry, so the replica's
embargo register follows the CASE_MANAGER's without the activity reaching the
replica directly (PCR-03-001).

The activation copies (ADR-0124, CM-23-016): the activation entry is the
whole ``ACTIVATE`` register step, the ``SUPERSEDE`` of the embargo in force
included, and the owner's agreement it states, applied through the one apply
function the CASE_MANAGER uses.  Each ``CARRY_OVER`` row is its own
CASE_MANAGER ``Update(EmbargoConsent)`` entry, which the consent slot copies.
The rejection copies the same way: the rejection entry is the whole
``REJECT`` step.  When the owner rejects the last revision after disclosure,
the CASE_MANAGER's own ``Update`` entry follows it with the ``TERMINATE``
step (EMB-04-002, MSM-07-032), and the teardown slot copies that one.
"""

from __future__ import annotations

from datetime import UTC, datetime

from py_trees.common import Status

from vultron.core.behaviors.helpers import LatchedId
from vultron.core.behaviors.sync.nodes._helpers import _extract_id_from_field
from vultron.core.behaviors.sync.nodes.embargo_copy_effect import (
    ApplyEmbargoChangeFromLedgerNode,
)
from vultron.core.behaviors.sync.nodes.event_conditions import (
    _SingleSemanticTypeNode,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.embargo_apply import (
    EmbargoCaseFile,
    EmbargoChange,
    RegisterStep,
    RegisterStepKind,
)
from vultron.core.models.embargo_consent_move import owner_agreement
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.base import MessageSemantics
from vultron.core.services.carried_embargo import (
    carried_entry_embargo,
    start_held_embargo,
)
from vultron.errors import (
    VultronRefusalError,
    VultronValidationError,
)

#: Ledger ``semantic_type`` of the case owner's committed activation.
EMBARGO_ACTIVATION_SEMANTIC_TYPE = (
    MessageSemantics.ACTIVATE_EMBARGO_ON_CASE.value
)

#: Ledger ``semantic_type`` of the case owner's committed rejection.
EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE = (
    MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE.value
)


class IsActivateEmbargoEventNode(_SingleSemanticTypeNode):
    """Precondition: this entry is the owner's activation of an embargo.

    Used in the ``EmbargoActivation`` slot of ``AddLogEntryReceivedBT``.

    Per RSH-08-004, BTND-08-001, SYNC-12-001.
    """

    matched_semantic_type = EMBARGO_ACTIVATION_SEMANTIC_TYPE


class IsRejectEmbargoProposalEventNode(_SingleSemanticTypeNode):
    """Precondition: this entry is the owner's rejection of a proposal.

    Used in the ``EmbargoProposalRejection`` slot of
    ``AddLogEntryReceivedBT``.

    Per RSH-08-004, BTND-08-001, SYNC-12-001.
    """

    matched_semantic_type = EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE


def _published_as_sent(value: object) -> datetime:
    """The instant a payload's ``published`` names, at the offset it was sent.

    Kept at its own offset (CS-13-005), as the CASE_MANAGER's copy of the
    received activation is; a naive value is read as UTC, as
    :func:`~vultron.core.models._helpers.parse_published` reads it.

    Raises:
        VultronValidationError: the value is absent or not a readable time
            (CLP-07-011).
    """
    if isinstance(value, datetime):
        sent = value
    elif isinstance(value, str) and value:
        try:
            sent = datetime.fromisoformat(value)
        except ValueError as exc:
            raise VultronValidationError(
                f"the activation's published is not a readable time: {value!r}"
                " (CLP-07-011)"
            ) from exc
    else:
        raise VultronValidationError(
            "the activation carries no readable published (CLP-07-011)"
        )
    return sent if sent.utcoffset() is not None else sent.replace(tzinfo=UTC)


class ApplyEmbargoActivationFromLedgerNode(ApplyEmbargoChangeFromLedgerNode):
    """Copy the owner's activation onto the replica (EM → ACTIVE or REVISE).

    The entry's ``object`` names the embargo.  The change is the
    ``ACTIVATE`` step (with the ``SUPERSEDE`` of the embargo in force),
    starting the embargo at the activation's ``published`` (VP-05-003), then
    the owner's ``AGREED`` row the activation states, decided from the case
    file as the step leaves it, exactly as the CASE_MANAGER decided it
    (:func:`~vultron.core.models.embargo_consent_move.owner_agreement`).  No
    carry-over is computed here: each is its own entry (EP-05-003).

    The embargo's record is stored from the copy the entry carries when this
    replica does not hold it, once the step has applied (EMB-18-003); a bare
    id it does not hold, or a copy that belongs to another case, fails.
    An embargo already activated is in place, so a re-delivered entry changes
    nothing.  An entry naming an embargo that is not an open proposal here
    is refused and its Announce held (ADR-0124); one that names no embargo
    fails, so it is not persisted (SYNC-12-004).  SUCCESS with nothing
    written when the replica holds no copy of the case (Regime 2, ADR-0087).
    """

    #: The embargo and start this tick's activation names, once read.
    _started_embargo_id: LatchedId = LatchedId("the activated embargo")
    _started_at: datetime | None = None

    def update(self) -> Status:
        self._started_embargo_id = None
        self._started_at = None
        # The register entry this activates names an embargo this store must
        # hold (EMB-18-003).  The entry carries it inline: check it here,
        # store it once the step has applied, so a refused entry stores
        # nothing.
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        entry = self._get_entry()
        pending: EmbargoEvent | None = None
        held_case = self._resolve_case_replica(entry.context) is not None
        if held_case:
            try:
                pending = carried_entry_embargo(
                    self.datalayer,
                    entry.context,
                    entry.payload_snapshot.get("object"),
                )
            except VultronRefusalError as exc:
                self.feedback_message = f"{self.name}: {exc}"
                self.logger.warning("%s", self.feedback_message)
                return Status.FAILURE
        status = super().update()
        if status == Status.SUCCESS and pending is not None:
            # The Update carries the embargo with its status set; the held
            # record keeps its terms and start, not its status (ADR-0202).  A
            # save, so a record stored meanwhile is written over with the
            # same terms.
            self.datalayer.save(pending.with_register_state())
        if held_case and status == Status.SUCCESS and self._started_at:
            # The held record starts as the register entry now does, as the
            # CASE_MANAGER's does (VP-05-003).
            start_held_embargo(
                self.datalayer, self._started_embargo_id, self._started_at
            )
        return status

    def _change(self, entry: CaseLedgerEntry) -> EmbargoChange:
        embargo_id = _extract_id_from_field(
            entry.payload_snapshot.get("object")
        )
        if not embargo_id:
            raise VultronValidationError(
                "the activation names no EmbargoEvent"
            )
        # The embargo begins when the owner accepted it, the activation's
        # own ``published``, as the CASE_MANAGER read it (VP-05-003): at the
        # offset it was sent with, so every node stores one string for it
        # (CS-13-005, CS-13-007).
        accepted_at = _published_as_sent(
            entry.payload_snapshot.get("published")
        )
        self._started_embargo_id, self._started_at = embargo_id, accepted_at
        return RegisterStep(
            kind=RegisterStepKind.ACTIVATE,
            embargo=embargo_id,
            start_time=accepted_at,
        )

    def _stated_changes(
        self, entry: CaseLedgerEntry, after: EmbargoCaseFile
    ) -> list[EmbargoChange]:
        change = self._change(entry)
        assert isinstance(change, RegisterStep)
        agreement = owner_agreement(after, change.embargo_id)
        return [agreement] if agreement is not None else []


class ApplyEmbargoProposalRejectionFromLedgerNode(
    ApplyEmbargoChangeFromLedgerNode
):
    """Copy the owner's rejection onto the replica (ER / EJ).

    The entry's ``object`` names the proposal, and the entry is the whole
    ``REJECT`` register step: the proposal is rejected and EM derives from
    what is left (EP-08-001).  No consent changes, the owner's included
    (MSM-07-031).  A rejection already in place, so a re-delivered entry,
    changes nothing.

    The owner's rejection of the last revision after disclosure is copied
    the same way: the revision ends ``REJECTED`` and the prior terms stand
    until the CASE_MANAGER's ``Update`` entry that follows it carries the
    ``TERMINATE`` step (EMB-04-002, MSM-07-032), which the teardown slot
    copies.  A seeded replica already past both holds the revision
    ``REJECTED``, so the entry is in place and replay moves forward only
    (ADR-0114).

    An entry naming an embargo that is not an open proposal here is refused
    and its Announce held (ADR-0124); one that names no embargo fails, so it
    is not persisted (SYNC-12-001).  SUCCESS with nothing written when the
    replica holds no copy of the case (Regime 2, ADR-0087).
    """

    def _change(self, entry: CaseLedgerEntry) -> EmbargoChange:
        embargo_id = _extract_id_from_field(
            entry.payload_snapshot.get("object")
        )
        if not embargo_id:
            raise VultronValidationError("the rejection names no EmbargoEvent")
        return RegisterStep(kind=RegisterStepKind.REJECT, embargo=embargo_id)
