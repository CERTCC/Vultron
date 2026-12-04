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

"""The inputs of a case created from a proposal.

A ``Create(CaseProposal)`` carries the initial ``Offer(VulnerabilityReport)``
inline (CP-01-008).  The proposer and the CASE_MANAGER are two roles of the
one coordinating function that received the report, so the CSAF document on
that Offer's report is the initial report reaching it, not a document on
another activity (ADR-0184, CSAF-02-001, CSAF-02-002).

A new case's inputs have two sources, and a proposal picks one whole:

- the proposal's ``caseInputs``, when it carries them: the proposer has
  spoken for every input, so the CASE_MANAGER reads no CSAF document and
  refills nothing from one (CP-01-024);
- else the CSAF document on the carried Offer's report, by the one mapping
  :func:`~vultron.core.services.report_case_inputs.case_inputs_from_claims`
  (CP-01-025).

Both pass through one date step,
:func:`~vultron.core.services.report_case_inputs.case_inputs_from_proposal`,
measured against the act's instant: the CASE_MANAGER judges every date when
it builds the case, and the receiver's receipt time travels on no message
(CP-01-023, CSAF-03-001).

:class:`ResolveReportCaseInputsNode` resolves the inputs ahead of
``CreateCaseFromProposalNode``, which builds the case from its result;
:class:`LogCaseInputClaimOutcomesNode` logs, after the case exists, what
became of each value of a document this CASE_MANAGER read itself
(CSAF-04-012).  Nothing stores those outcomes (CSAF-04-014).  Both run only
on the new-case arm, so a proposal that resolves to an existing case changes
nothing from its inputs (CSAF-02-002, EP-04-029).
"""

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models._helpers import embargo_authored_times
from vultron.core.models.activity_ids import derived_object_id
from vultron.core.models.actor import CoreActor
from vultron.core.models.case_proposal import ProposedCaseInputs
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.report_claims import (
    ClaimOutcome,
    ClaimsReading,
    claim_text,
)
from vultron.core.services.report_case_inputs import (
    ReportCaseInputs,
    StatedReportFields,
    case_inputs_from_claims,
    case_inputs_from_proposal,
    filling_reading,
)
from vultron.core.services.report_case_proposal import owner_vendor

#: Blackboard key for the resolved :class:`ReportCaseInputs`.
REPORT_CASE_INPUTS_KEY = "report_case_inputs"


def csaf_proposed_embargo_id(proposal_id: str) -> str:
    """The id of the embargo a proposal's CSAF disclosure date proposes.

    Derived from the proposal, so a redelivery names the same event
    (EP-04-012).
    """
    return derived_object_id(f"{proposal_id}#csaf-proposed-embargo")


class ResolveReportCaseInputsNode(
    ReceivedRequestInputMixin, DataLayerActionWithPorts
):
    """Resolve a new case's inputs: the proposal's, else its CSAF report's.

    Writes the :class:`ReportCaseInputs` to ``report_case_inputs`` for
    ``CreateCaseFromProposalNode``.  *proposed*, the proposal's
    ``caseInputs``, is taken whole when given, and no document is read
    (CP-01-024); otherwise the first ``csaf_vulnerability_report`` reading
    fills them (CP-01-025), the products named under the Case Owner's
    ``name`` included when it holds VENDOR (:meth:`_owner_vendor`,
    ADR-0220).  Either way the disclosure date is judged at the act's
    instant (CP-01-023).  When the carried Offer has no ``proposedEmbargo``
    and the inputs give a proposed end, that end becomes the sender's
    proposal the embargo resolution reads
    (``sender_proposed_embargo_duration`` and ``sender_proposed_embargo``),
    so it competes with the owner's actor default like any sender proposal
    (CSAF-03-001, EP-04-003).

    With neither, it writes the report's own name and summary and reads no
    clock.  It writes nothing to the store.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
    }

    OUTPUT_PORTS: dict[str, PortInformation] = {
        REPORT_CASE_INPUTS_KEY: PortInformation(
            data_type=ReportCaseInputs, required=True
        ),
        "sender_proposed_embargo_duration": PortInformation(
            data_type=object, required=False
        ),
        "sender_proposed_embargo": PortInformation(
            data_type=object, required=False
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **{
                key: f"/{key}"
                for key in (
                    REPORT_CASE_INPUTS_KEY,
                    "sender_proposed_embargo_duration",
                    "sender_proposed_embargo",
                )
            },
        }

    def __init__(
        self,
        *,
        report_id: str | None,
        proposal_id: str,
        readings: Sequence[ClaimsReading],
        stated: StatedReportFields,
        proposed: ProposedCaseInputs | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._report_id = report_id
        self._proposal_id = proposal_id
        self._reading = filling_reading(readings)
        self._stated = stated
        self._proposed = proposed

    def _owner_vendor(self) -> str | None:
        """The Case Owner's vendor name, read from the received proposal.

        Its inline profile's ``name`` when the roles it states hold VENDOR,
        else ``None`` (ADR-0220): the profile is the one source of what the
        Case Owner says of itself (CP-01-016), as for its actor default.
        """
        received = self._received
        if not isinstance(received, CreateCaseProposalReceivedEvent):
            return None
        profile = received.proposer_profile
        return owner_vendor(
            profile.name if isinstance(profile, CoreActor) else None,
            received.proposer_case_roles,
        )

    def update(self) -> Status:
        # The caller passes no readings with *proposed* (CP-01-024); given
        # both, the stated inputs win and the reading is ignored.
        if self._proposed is None and self._reading is None:
            self._set_output(
                REPORT_CASE_INPUTS_KEY,
                ReportCaseInputs.from_stated(self._stated),
            )
            return Status.SUCCESS
        received_at = self._require_act_instant()
        if self._proposed is not None:
            inputs = case_inputs_from_proposal(
                self._proposed,
                reference_time=received_at,
                proposed_embargo_end=self._stated.proposed_embargo_end,
            )
            source = "the proposal's caseInputs (CP-01-024)"
        else:
            assert self._reading is not None
            inputs = case_inputs_from_claims(
                self._reading.claims,
                reference_time=received_at,
                stated=self._stated,
                owner_vendor=self._owner_vendor(),
            )
            source = (
                f"{self._reading.document_format} document"
                f" '{self._reading.document_id}' (CSAF-02-001, CP-01-025)"
            )
        self._set_output(REPORT_CASE_INPUTS_KEY, inputs)
        self._propose_csaf_embargo(inputs, received_at)
        self.logger.info(
            "%s: proposal '%s' fills its new case from %s:"
            " name %s, summary %s, P/X/A %s/%s/%s, %d item(s),"
            " %d reference(s), %d Case Owner product(s), proposed embargo"
            " end %s",
            self.name,
            self._proposal_id,
            source,
            "set" if inputs.name else "unset",
            "set" if inputs.summary else "unset",
            inputs.public,
            inputs.exploit_public,
            inputs.attacks_observed,
            len(inputs.proposed_items),
            len(inputs.reference_links),
            len(inputs.owner_products),
            (
                inputs.proposed_embargo_end.isoformat()
                if inputs.proposed_embargo_end
                else None
            ),
        )
        return Status.SUCCESS

    def _propose_csaf_embargo(
        self, inputs: ReportCaseInputs, received_at: datetime
    ) -> None:
        """Seed the disclosure date's embargo end as the sender's proposal.

        Only when the Offer proposed none (CSAF-03-001) and the case may
        start under an embargo (EP-04-020).  Its subject is the report until
        the case exists (EP-04-009).
        """
        end = inputs.proposed_embargo_end
        if (
            self._stated.proposed_embargo_end is not None
            or end is None
            or not inputs.embargo_eligible
            or self._report_id is None
        ):
            return
        self._set_output("sender_proposed_embargo_duration", end - received_at)
        self._set_output(
            "sender_proposed_embargo",
            EmbargoEvent(
                id_=csaf_proposed_embargo_id(self._proposal_id),
                end_time=end,
                context=self._report_id,
                **embargo_authored_times(received_at),
            ),
        )


def log_claim_outcomes(
    logger: logging.Logger,
    node_name: str,
    reading: ClaimsReading,
    outcomes: Mapping[str, ClaimOutcome],
    *,
    where: str,
) -> None:
    """Log at INFO each outcome of *reading*'s values, with its value.

    One line per outcome, naming the document and *where* (CSAF-04-012).
    The side that turns the document into case data calls it: the report
    receiver for its proposal's ``caseInputs``, the CASE_MANAGER for a
    document it read itself.  An outcome for a path the document does not
    state is a mapping fault, logged at WARNING: a log line never fails the
    act that writes it.
    """
    values = reading.claims.stated_values()
    document = f"document '{reading.document_id}'"
    for path, outcome in outcomes.items():
        if path not in values:
            logger.warning(
                "%s: outcome %s names '%s', which %s does not state"
                " (CSAF-04-012)",
                node_name,
                outcome.value,
                path,
                document,
            )
            continue
        logger.info(
            "%s: %s '%s' = %s of %s %s (CSAF-04-012)",
            node_name,
            outcome.value,
            path,
            claim_text(values[path]),
            document,
            where,
        )


class LogCaseInputClaimOutcomesNode(
    ReceivedRequestInputMixin, DataLayerActionWithPorts
):
    """Log at INFO what became of each value of the document that filled a case.

    Runs after ``CreateCaseFromProposalNode``, on the new-case arm only, so a
    proposal that resolves to an existing case logs nothing (CSAF-02-002).
    When the reading that filled the case is this CASE_MANAGER's own (the
    proposal carried no ``caseInputs``, CP-01-025), each value of the
    ``report_case_inputs`` outcomes is logged, applied or overridden by a
    Vultron field, with the value, the case and the received activity and
    its sender (CSAF-04-012).  A value the case did not use stays display
    only and is not logged again: receipt logged it (CSAF-04-011).

    A proposal that carries ``caseInputs`` gives no reading, since its
    CASE_MANAGER reads no document (CP-01-028), so this logs nothing.  It
    writes nothing to the store (CSAF-04-014).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        REPORT_CASE_INPUTS_KEY: PortInformation(
            data_type=ReportCaseInputs, required=True
        ),
        "case_id": PortInformation(data_type=str, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            REPORT_CASE_INPUTS_KEY: f"/{REPORT_CASE_INPUTS_KEY}",
            "case_id": "/case_id",
        }

    def __init__(
        self,
        *,
        readings: Sequence[ClaimsReading],
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._filling = filling_reading(readings)

    def update(self) -> Status:
        if self._filling is None:
            return Status.SUCCESS
        inputs: ReportCaseInputs = self.get_input(REPORT_CASE_INPUTS_KEY)
        if not inputs.filled_from_document:
            return Status.SUCCESS
        case_id: str = self.get_input("case_id")
        log_claim_outcomes(
            self.logger,
            self.name,
            self._filling,
            inputs.outcomes,
            where=(
                f"for case '{case_id}' from activity"
                f" '{self._received_request_id()}', actor"
                f" '{self._received_sender_id()}'"
            ),
        )
        return Status.SUCCESS


__all__ = [
    "LogCaseInputClaimOutcomesNode",
    "REPORT_CASE_INPUTS_KEY",
    "ResolveReportCaseInputsNode",
    "csaf_proposed_embargo_id",
    "log_claim_outcomes",
    "filling_reading",
]
