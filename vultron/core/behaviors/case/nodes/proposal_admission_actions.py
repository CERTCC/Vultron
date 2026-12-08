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


"""Action nodes for the ``CaseProposal`` admission decision (CP-05-002).

Three durable writes, and the ordering among them is the whole safety argument:

- :class:`RecordProposalAdmissionNode` stamps "this proposal began the accept
  path" *before* the case is created, which is the only proposal-keyed evidence
  available during the window where a case exists but no ``Accept`` has been
  emitted yet.
- :class:`RecordProposalDeclineNode` persists the refusal *before* the ``Reject``
  is queued, so a failed emit cannot fall through into an accept.
- :class:`EmitRejectCaseProposalNode` queues the ``Reject`` and then stamps the
  decline record with its id, which is what makes a repeated refusal idempotent.

Spec: ``specs/case-proposal.yaml`` CP-05-002, CP-05-004, CP-05-005, CP-05-006.
"""

import logging
from typing import cast

from py_trees.common import Status
from py_trees.ports import PortInformation
from pydantic import ValidationError

from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.case_proposal_admission import (
    CaseProposalAdmissionRecord,
)
from vultron.core.models.case_proposal_decline import (
    CaseProposalDeclineRecord,
)
from vultron.core.ports.datalayer import DataLayer
from vultron.errors import VultronValidationError, VultronWiringError

logger = logging.getLogger(__name__)

#: The input port the admission decline reads the call-out's *no* reason on.
_DECLINE_REASON_PORT = "decline_reason"


class RecordProposalAdmissionNode(DataLayerActionWithPorts):
    """Stamp "this proposal was accepted", ahead of case resolution.

    The first step of the accept flow.  It runs in the same ``ActTransaction``
    as the case, the queued ``Accept`` and ``Create`` and every creation entry
    (ADR-0146), so the record is stored exactly when the accept committed: a
    failed delivery rolls it back with the rest.  It is the proposal-keyed
    evidence that this proposal was answered.  The only other evidence would be
    report-keyed, and a report-keyed answer is not trustworthy here:
    ``report_id`` comes from the report the *sender* embedded, so two proposals
    can name one report and a report-keyed guard would report "already
    answered" for a proposal the service never saw.

    It is what lets :class:`CheckProposalAlreadyAnsweredNode` answer from an
    indexed single-row read instead of scanning every stored ``Accept``.

    Idempotent: a record that already exists is left alone, so a redelivery of
    an accepted proposal does not disturb it.

    Writes ``admission_record_was_prior`` to the blackboard: ``True`` when the
    record was already stored, that is, an earlier delivery of this proposal
    began the accept path.  ``LoadExistingCaseNode`` reads it, because after
    this node runs the record itself no longer tells it whether the proposal
    is a redelivery (CP-05-006).

    On the accept path FAILURE is the safe direction — this node runs before any
    write, so failing here aborts the Sequence with nothing to undo. It therefore
    keeps the ordinary ``_require_datalayer_and_actor`` convention rather than
    raising the way the refusal-arm nodes do.

    Spec: CP-05-002, CP-05-005, CP-05-006.
    """

    def __init__(
        self,
        proposal_id: str,
        proposer_uri: str,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._proposal_id = proposal_id
        self._proposer_uri = proposer_uri

    OUTPUT_PORTS: dict[str, PortInformation] = {
        "admission_record_was_prior": PortInformation(
            data_type=bool, required=True
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"admission_record_was_prior": "/admission_record_was_prior"}

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None

        record_id = CaseProposalAdmissionRecord.build_id(self._proposal_id)
        if self.datalayer.read(record_id) is not None:
            logger.debug(
                "%s: admission record for '%s' already present",
                self.name,
                self._proposal_id,
            )
            self._set_output("admission_record_was_prior", True)
            return Status.SUCCESS

        # Only the record's own validation is a refusal: its ids come from
        # the received proposal.  A store fault in ``create`` leaves the
        # tree (BTND-09-004).
        try:
            record = CaseProposalAdmissionRecord(
                proposal_id=self._proposal_id,
                case_actor_id=self.actor_id,
                proposer_uri=self._proposer_uri,
            )
        except ValidationError as exc:
            self.feedback_message = (
                f"could not record admission of '{self._proposal_id}': {exc}"
            )
            logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE
        self.datalayer.create(record)
        logger.info(
            "%s: recorded admission of proposal '%s'",
            self.name,
            self._proposal_id,
        )
        self._set_output("admission_record_was_prior", False)
        return Status.SUCCESS


class RecordProposalDeclineNode(DataLayerActionWithPorts):
    """Persist the decline decision ahead of the ``Reject`` it answers with.

    The record and the ``Reject`` run in one ``RefusalActTransaction``, so
    they commit together or not at all, and a failure fails the tree rather
    than letting the Selector try the accept arm.  The ``Reject`` reads its
    reason from the record, so the record is written first.

    Idempotent — a record that already exists is left as it is, so the original
    decision (and its reason) survives redelivery.

    **Failing to record raises rather than returning FAILURE.** By the time this
    node runs the policy has already refused, so if the record cannot be
    written the tree must fail outright, never admit. This is the same reason
    ``CheckProposalAlreadyAnsweredNode`` does not catch its store errors.

    That applies to a **missing DataLayer or actor_id** too, not only to a
    rejected write. ``DataLayerAction._require_datalayer_and_actor`` returns
    FAILURE, which is the right answer on the accept path and the wrong one here,
    so this node checks the same preconditions and raises instead. Relying on
    some later node to fail the Sequence would make this gate's safety depend on
    an unrelated node's guards — exactly the coupling
    ``notes/bt-pitfalls.md`` § "A Refusal Arm in a Selector Fails Toward
    'Admit'" warns against.

    Every decline states its reason, which the record stores and the
    ``Reject`` carries as its ``summary`` (CP-06-004).  The arm gives exactly
    one of two sources.  The closed-case arm passes its fixed *reason*.  The
    admission arm passes *reason_key*, the blackboard key its call-out seam
    writes the backend's *no* reason to earlier in the same run (ADR-0183).
    A decline whose key holds no reason raises, so a FAILURE that was not a
    *no* can never become a reasonless permanent decline.

    Attributes:
        recorded_reason: The reason the decline record states, set when the
            node returns SUCCESS; ``None`` otherwise.  The use case reads it
            to state the reason in its ``REFUSED`` verdict.

    Raises:
        VultronWiringError: At build, when neither or both of *reason* and
            *reason_key* are given; at tick, when *reason_key* holds no
            reason.  Both are composition faults, so ``BTBridge`` reports
            the run as an internal error and nothing is recorded.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        _DECLINE_REASON_PORT: PortInformation(data_type=str, required=False),
    }

    def __init__(
        self,
        proposal_id: str,
        proposer_uri: str,
        reason: str | None = None,
        reason_key: str | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        if (reason is None) == (reason_key is None):
            raise VultronWiringError(
                f"{self.name}: a decline states its reason as a fixed reason"
                " or the key a call-out seam writes it to, exactly one of"
                f" the two; got reason={reason!r}, reason_key={reason_key!r}"
            )
        self._proposal_id = proposal_id
        self._proposer_uri = proposer_uri
        self._reason = reason
        self._reason_key = reason_key
        self.recorded_reason: str | None = None

    def initialise(self) -> None:
        super().initialise()
        self.recorded_reason = None

    def _instance_port_remappings(self) -> dict[str, str]:
        if self._reason_key is None:
            return {}
        return {_DECLINE_REASON_PORT: f"/{self._reason_key}"}

    def _decline_reason(self) -> str:
        """The reason this decline states; raise when there is none."""
        if self._reason is not None:
            return self._reason
        reason = self._try_get_input(_DECLINE_REASON_PORT)
        if not isinstance(reason, str) or not reason:
            raise VultronWiringError(
                f"{self.name}: no decline reason for '{self._proposal_id}';"
                " the admission decision did not answer no, so the decline"
                " cannot be recorded; failing the tree rather than admitting"
                " or declining (ADR-0183)"
            )
        return reason

    def update(self) -> Status:
        if self.datalayer is None or self.actor_id is None:
            raise RuntimeError(
                f"{self.name}: no DataLayer or actor_id, so the decline of"
                f" '{self._proposal_id}' cannot be recorded and the refusal"
                f" cannot be made terminal; failing the tree rather than"
                f" admitting"
            )

        record_id = CaseProposalDeclineRecord.build_id(self._proposal_id)
        existing = self.datalayer.read(record_id)
        if existing is not None:
            logger.debug(
                "%s: decline record for '%s' already present",
                self.name,
                self._proposal_id,
            )
            if isinstance(existing, CaseProposalDeclineRecord):
                self.recorded_reason = existing.reason
            return Status.SUCCESS

        reason = self._decline_reason()
        # Construction is inside the guarded region with the write: a
        # ValidationError on a malformed URI is as much a failure to record the
        # decline as a rejected insert, and both must raise (see the docstring).
        # ValidationError subclasses ValueError in Pydantic v2, so one clause
        # covers both.
        try:
            record = CaseProposalDeclineRecord(
                proposal_id=self._proposal_id,
                case_actor_id=self.actor_id,
                proposer_uri=self._proposer_uri,
                reason=reason,
            )
            self.datalayer.create(record)
        except ValueError as exc:
            raise RuntimeError(
                f"{self.name}: could not record the decline of"
                f" '{self._proposal_id}', so the refusal cannot be made"
                f" terminal; failing the tree rather than admitting: {exc}"
            ) from exc
        logger.info(
            "%s: recorded decline of proposal '%s': %s",
            self.name,
            self._proposal_id,
            reason,
        )
        self.recorded_reason = reason
        return Status.SUCCESS


class EmitRejectCaseProposalNode(
    ReceivedRequestInputMixin, _EmitSingleActivityBase
):
    """Emit ``Reject(CaseProposal)`` through the shared outbox seam.

    CP-05-004: when the case actor service declines a proposal it MUST send
    ``Reject(CaseProposal)`` with the proposal as ``object_``.  This codebase
    embeds it inline (CP-05-009) so the report receiver has full context without
    a second round-trip (AKM-03-003).  The Reject names the received
    ``Create(CaseProposal)`` in ``in_reply_to``, read from the ``/activity``
    run key (RF-08-001); a run with none raises ``VultronWiringError``.

    The node writes no case state and creates no participants.  It is reachable
    only from the two decline acts (the admission decline and the closed-case
    decline), which run ahead of ``ResolveCaseIdSelector`` and are guarded so
    they cannot be entered once the proposal was accepted — a
    Reject emitted for an accepted proposal would tell the receiver "declined"
    while this store held its case with committed ledger entries, the
    canonical/replica divergence CLP-10-009 exists to prevent.

    Unlike its sibling ``EmitAcceptCaseProposalNode``, this node routes through
    ``_EmitSingleActivityBase`` rather than calling ``outbox_append`` in its own
    ``update()`` (OX-14-001).  That is where the outstanding-ask hook will live
    (ASK-04-008), and a Reject is precisely what *closes* the receiver's proposal.
    Migrating the Accept node to the same seam is #2881's remaining work.
    """

    def __init__(
        self,
        proposal_id: str,
        proposer_uri: str,
        proposal_dict: dict | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._proposal_id = proposal_id
        self._proposer_uri = proposer_uri
        self._proposal_dict = proposal_dict

    def _call_factory(self) -> tuple[str, str]:
        assert self.trigger_activity_factory is not None
        assert self.actor_id is not None
        assert self.datalayer is not None
        if self._proposal_dict is None:
            # A bare URI would be unreadable to the receiver (AKM-03-003), and
            # there is no inline proposal to fall back on, so refuse loudly
            # rather than sending a Reject the receiver cannot interpret.
            raise VultronValidationError(
                f"{self.name}: no wire proposal available for"
                f" '{self._proposal_id}'; cannot build an inline Reject"
            )
        # The decline act writes its record first, in the same transaction, so
        # the Reject reads the reason the decision gave from that record.
        record = self.datalayer.read(
            CaseProposalDeclineRecord.build_id(self._proposal_id)
        )
        reason = getattr(record, "reason", None)
        return self.trigger_activity_factory.reject_case_proposal(
            actor=self.actor_id,
            proposal=self._proposal_dict,
            to=[self._proposer_uri],
            summary=reason,
            in_reply_to=self._require_received_request_id(),
            at=self._require_act_instant(),
        )

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        # Stamp the decline record with what was actually queued, in the same
        # transaction: the record names the Reject that answered the proposal.
        assert self.datalayer is not None
        record_id = CaseProposalDeclineRecord.build_id(self._proposal_id)
        record = self.datalayer.read(record_id)
        if record is None:
            # The decline act writes the record before this node runs, so its
            # absence means the ordering was broken.  Raise so the act rolls
            # back: a Reject with no record must not be kept (CLP-07-015).
            raise RuntimeError(
                f"{self.name}: queued Reject '{activity_id}' for proposal"
                f" '{self._proposal_id}' but found no decline record to stamp"
            )
        cast(DataLayer, self.datalayer).save(
            cast(CaseProposalDeclineRecord, record).model_copy(
                update={"reject_activity_id": activity_id}
            )
        )
        logger.info(
            "%s: Declined proposal '%s' — queued Reject '%s' to outbox "
            "for report receiver '%s'",
            self.name,
            self._proposal_id,
            activity_id,
            self._proposer_uri,
        )


__all__ = [
    "RecordProposalAdmissionNode",
    "RecordProposalDeclineNode",
    "EmitRejectCaseProposalNode",
]
