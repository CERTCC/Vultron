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

"""
CaseProposal action nodes for the slimmed receive-report tree.

The report receiver proposes a case in steps, so it may change the
proposal between the conversion and the send (CP-01-026):

- :class:`ConvertReportToCaseProposalNode` converts the received report into
  the core ``CaseProposal``
  (:func:`~vultron.core.services.report_case_proposal.case_proposal_from_report`),
  its ``caseInputs`` filled from the first ``csaf_vulnerability_report``
  reading;
- :class:`ProposeReportCaseToActorNode` hands that proposal to the adapter,
  which renders and sends it as ``Create(CaseProposal)`` (ADR-0041).

The receiver stores no record of what the conversion took from the document
(CSAF-04-014): :class:`ConvertReportToCaseProposalNode` logs each value it
applied or overrode (CSAF-04-012).

Both run from a ``report_id`` without a ``VulnerabilityCase`` in the
DataLayer.  The CaseActor's identity comes from
:func:`~vultron.core.behaviors.case.case_actor_identity.case_actor_identity`:
the container's identity, not a per-case one derived from the report
(#1872).
"""

from collections.abc import Sequence

from py_trees.common import Status
from pydantic import ValidationError

from vultron.config import get_config
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import REPORT_ID
from vultron.core.behaviors.case.case_actor_identity import (
    case_actor_identity,
)
from vultron.core.behaviors.case.nodes.proposal_case_inputs import (
    log_claim_outcomes,
)
from vultron.core.behaviors.case.offer_provenance import find_offer_for_report
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.node_logger import fail_with_fault
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.case_proposal import CaseProposal
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_claims import ClaimsReading
from vultron.core.services.report_case_proposal import (
    case_proposal_from_report,
    owner_vendor,
    receiver_name,
    used_claims,
)
from vultron.errors import (
    VultronOwnRecordMissingError,
    VultronRefusalError,
)

#: Blackboard key for the receiver's core ``CaseProposal``, written by
#: :class:`ConvertReportToCaseProposalNode` and sent by
#: :class:`ProposeReportCaseToActorNode`.  A node between them may replace
#: it with a changed copy (CP-01-026).
CASE_PROPOSAL_KEY = "case_proposal"


class _ReceivedReportNode(DataLayerActionWithPorts):
    """A receiver node that reads the report the act names (``report_id``)."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(REPORT_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(REPORT_ID)

    def __init__(
        self,
        readings: Sequence[ClaimsReading] = (),
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._readings = list(readings)

    def _held_report(self, report_id: str) -> VulnerabilityReport:
        """The report *report_id* as this store holds it.

        Raises:
            VultronOwnRecordMissingError: when it is not held as a report; an earlier
                node of the run stored it (#6922).
        """
        assert self.datalayer is not None
        report = self.datalayer.read(report_id)
        if not isinstance(report, VulnerabilityReport):
            raise VultronOwnRecordMissingError(
                "VulnerabilityReport", report_id
            )
        return report


class ConvertReportToCaseProposalNode(
    ReceivedRequestInputMixin, _ReceivedReportNode
):
    """Convert the received report into the receiver's ``CaseProposal``.

    Reads the report the act names (``report_id``) from this store, and the
    Offer that brought it from this store's offer record (CP-01-007).  The
    proposal is addressed to the container's CaseActor,
    ``{ActorConfig.case_actor_service_url}/actors/case-actor`` (CP-04-003,
    CP-04-005), and states this actor's ``default_case_roles`` (CFG-07-002),
    which the CASE_MANAGER seats it with alongside ``CASE_OWNER`` (CP-01-011,
    CP-01-013, CP-09-007, ADR-0133).  When the first
    ``csaf_vulnerability_report`` of *readings* fills case inputs, the
    proposal carries them as ``caseInputs`` (CP-01-026), and each value the
    conversion applied or overrode is logged at INFO (CSAF-04-012).  A node
    that changes the proposal before the send makes the owner's own change,
    which the log does not follow.

    Writes the proposal to ``case_proposal`` and nothing to the store.
    Returns ``FAILURE`` when the DataLayer or ``actor_id`` is unavailable,
    ``case_actor_service_url`` is not configured.  A report that is not held
    raises ``VultronOwnRecordMissingError``: an earlier node of the received
    run stores it, so the miss is this actor's own (#6922).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_ReceivedReportNode.INPUT_PORTS,
    }

    OUTPUT_PORTS: dict[str, PortInformation] = {
        CASE_PROPOSAL_KEY: PortInformation(
            data_type=CaseProposal, required=True
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            CASE_PROPOSAL_KEY: f"/{CASE_PROPOSAL_KEY}",
            **super()._domain_port_remappings(),
        }

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        report_id = act_value(self, REPORT_ID, str)
        case_actor_id = case_actor_identity()
        if case_actor_id is None:
            return fail_with_fault(
                self,
                "case_actor_service_url is not configured"
                " (set VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL)",
            )
        roles = get_config().actor.default_case_roles
        name = receiver_name(self.datalayer, self.actor_id)
        vendor = owner_vendor(name, roles)
        try:
            report = self._held_report(report_id)
            converted = case_proposal_from_report(
                report,
                proposer_id=self.actor_id,
                case_actor_id=case_actor_id,
                readings=self._readings,
                # CP-01-007: this store has the OfferRecord because this
                # actor received the Offer; the CaseActor's store never will.
                offer_id=find_offer_for_report(self.datalayer, report_id),
                # CP-01-013, ADR-0133: this actor's own roles, which the
                # CASE_MANAGER cannot read from its own configuration.
                proposer_case_roles=roles,
                # ADR-0220: its products, when it is a vendor, are those the
                # document names under its own name.
                proposer_name=name,
                at=self._require_act_instant(),
            )
        except (VultronRefusalError, ValidationError) as exc:
            # ValidationError: the report does not make a valid proposal.
            return fail_with_fault(
                self,
                f"cannot convert report '{report_id}' into a proposal, which"
                f" carries it whole (CP-01-004): {exc}",
            )
        self._set_output(CASE_PROPOSAL_KEY, converted.proposal)
        reading, outcomes = used_claims(
            report, self._readings, owner_vendor=vendor
        )
        if reading is not None:
            log_claim_outcomes(
                self.logger,
                self.name,
                reading,
                outcomes,
                where=self._outcome_context(report_id, converted.proposal.id_),
            )
        self.logger.info(
            "%s: converted report '%s' into proposal '%s' for case-actor"
            " '%s', %s",
            self.name,
            report_id,
            converted.proposal.id_,
            case_actor_id,
            (
                f"caseInputs from document '{converted.reading.document_id}'"
                " (CP-01-026)"
                if converted.reading is not None
                else "with no caseInputs"
            ),
        )
        return Status.SUCCESS

    def _outcome_context(self, report_id: str, proposal_id: str) -> str:
        """The report, proposal and, in a received run, the Offer and its
        sender that an outcome line names (SL-01)."""
        context = f"on report '{report_id}', taken by proposal '{proposal_id}'"
        activity_id = self._received_request_id()
        if activity_id is not None:
            context += (
                f" for activity '{activity_id}', actor"
                f" '{self._received_sender_id()}'"
            )
        return context


class ProposeReportCaseToActorNode(_EmitSingleActivityBase):
    """Send the receiver's ``CaseProposal`` as ``Create(CaseProposal)``.

    Used by the slimmed ``receive_report_case_tree`` (ADR-0041): it needs no
    ``VulnerabilityCase``.  It sends the proposal on ``case_proposal``, as
    :class:`ConvertReportToCaseProposalNode` built it or as a node between
    them changed it, to the CaseActor the proposal names as its ``target``
    (CP-04-001, CP-04-002).  The adapter renders it, carrying the Offer
    whole when its store holds it (CP-01-008).

    Returns ``FAILURE`` when:

    - DataLayer, ``actor_id``, or ``trigger_activity_factory`` is unavailable.
    - ``trigger_activity_factory.create_case_proposal()`` refuses the
      proposal (a ``VultronRefusalError``).  Any other error leaves the tree
      (BTND-09-004).

    Per specs/case-proposal.yaml CP-04-001, CP-04-002 and ADR-0041.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_EmitSingleActivityBase.INPUT_PORTS,
        CASE_PROPOSAL_KEY: PortInformation(
            data_type=CaseProposal, required=True
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {CASE_PROPOSAL_KEY: f"/{CASE_PROPOSAL_KEY}"}

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        if (f := self._require_factory()) is not None:
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return f

        assert self.trigger_activity_factory is not None
        proposal: CaseProposal = self.get_input(CASE_PROPOSAL_KEY)
        try:
            activity_id, _ = (
                self.trigger_activity_factory.create_case_proposal(
                    proposal, at=self._require_act_instant()
                )
            )
            # Route through the shared emit seam (OX-14-001, ASK-04-008).
            self._emit_through_seam(activity_id, "")
        except VultronRefusalError as exc:
            self.feedback_message = f"create_case_proposal failed: {exc}"
            self.logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        self.logger.info(
            "%s: queued Create(CaseProposal) '%s' to outbox"
            " for case-actor '%s' (report '%s')",
            self.name,
            activity_id,
            proposal.target,
            getattr(proposal.object_, "id_", proposal.object_),
        )
        return Status.SUCCESS
