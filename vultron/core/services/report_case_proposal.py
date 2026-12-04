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

"""The report receiver's case proposal, converted from what it received.

A report receiver asks a CASE_MANAGER to create a case by sending it a
``CaseProposal`` (CP-01).  :func:`case_proposal_from_report` is the one
conversion that builds it: from the stored report, the Offer that brought it
and the readings of the CSAF documents on the report.  When the first
``csaf_vulnerability_report`` reading fills case inputs, the proposal states
them as ``caseInputs`` (CP-01-022, CP-01-026), by
:func:`~vultron.core.services.report_case_inputs.proposed_case_inputs_from_claims`:
the earliest disclosure date as the document states it, and no P
(CP-01-023, CP-01-027).  The CASE_MANAGER judges the date when it builds the
case, which may be well after this receipt.

The result is a core object (ARCH-01-001): the receiver may change it before
its adapter renders and sends it, and nothing here reads a clock or the
store (ADR-0176).  :func:`used_claims` names the claimed values the
conversion used, read again from the report and its readings when a reader
needs them (CSAF-04-015); nothing stores them (CSAF-04-014).
"""

from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from vultron.core.models._helpers import authored_times
from vultron.core.models.actor import CoreActor
from vultron.core.models.case_proposal import CaseProposal
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_claims import ClaimOutcome, ClaimsReading
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.report_case_inputs import (
    StatedReportFields,
    filling_reading,
    proposed_case_inputs_from_claims,
    proposed_claim_outcomes,
)
from vultron.enums.roles import CVDRole


class ConvertedCaseProposal(BaseModel):
    """A receiver's proposal and what its conversion used.

    Fields:
        proposal: The ``CaseProposal`` to send, ``caseInputs`` filled when a
            reading fills them.
        reading: The reading that filled ``caseInputs``; ``None`` when none
            did.
    """

    model_config = ConfigDict(frozen=True)

    proposal: CaseProposal
    reading: ClaimsReading | None = None


def case_proposal_from_report(
    report: VulnerabilityReport,
    *,
    proposer_id: str,
    case_actor_id: str,
    readings: Sequence[ClaimsReading] = (),
    offer_id: str | None = None,
    proposer_case_roles: Sequence[CVDRole] = (),
    proposer_name: str | None = None,
    at: datetime,
) -> ConvertedCaseProposal:
    """Convert a received *report* into the proposal its receiver sends.

    Args:
        report: The report the case is to be created around, carried inline
            (CP-01-004).
        proposer_id: The report receiver, the proposal's ``attributedTo``
            (CP-01-003).
        case_actor_id: The CASE_MANAGER the proposal is addressed to
            (CP-01-005, CP-04-003).
        readings: The readings of the CSAF documents attached to *report*;
            only the first ``csaf_vulnerability_report`` one fills
            ``caseInputs`` (CSAF-02-001).
        offer_id: The ``Offer(VulnerabilityReport)`` that brought *report*,
            named in ``inReplyTo`` (CP-01-007); the adapter carries it whole
            when its store holds it (CP-01-008).
        proposer_case_roles: The receiver's own ``default_case_roles``
            (CP-01-013).
        proposer_name: The receiver's own ``name``.  When it holds VENDOR,
            the products the document names under that vendor name, and the
            reporter's statuses of them, are ``caseInputs`` too
            (:func:`owner_vendor`, ADR-0220).
        at: The act's instant, the proposal's author time (ADR-0176).

    The report's own name and summary beat the document's (CSAF-02-003);
    with no reading that fills case inputs the proposal states none, and the
    CASE_MANAGER starts the case from the report (CP-01-026).
    """
    reading = filling_reading(readings)
    proposal = CaseProposal(
        attributed_to=proposer_id,
        object_=report,
        target=case_actor_id,
        in_reply_to=offer_id,
        proposer_case_roles=list(proposer_case_roles),
        case_inputs=(
            proposed_case_inputs_from_claims(
                reading.claims,
                stated=_stated(report),
                owner_vendor=owner_vendor(proposer_name, proposer_case_roles),
            )
            if reading is not None
            else None
        ),
        **authored_times(at),
    )
    return ConvertedCaseProposal(proposal=proposal, reading=reading)


def receiver_name(dl: CasePersistence, actor_id: str) -> str | None:
    """The receiving actor's ``name``, which a vendor name is compared with.

    Compared by CSAF-04-007's signal and by the receiver's conversion of a
    report into the case inputs of its own products (ADR-0220); ``None``
    when its record names none.
    """
    actor = dl.read(actor_id)
    return actor.name if isinstance(actor, CoreActor) else None


def owner_vendor(
    name: str | None, case_roles: Sequence[CVDRole]
) -> str | None:
    """The vendor name a Case Owner's products are named under, if any.

    The Case Owner's own ``name`` when it holds VENDOR, the comparison
    CSAF-04-007 already makes; ``None`` when it is no vendor or names
    itself nothing, so no product becomes its own (ADR-0220).
    """
    return name if name and CVDRole.VENDOR in case_roles else None


def _stated(report: VulnerabilityReport) -> StatedReportFields:
    """What *report* states for the values a document can fill."""
    return StatedReportFields(name=report.name, summary=report.summary)


def used_claims(
    report: VulnerabilityReport,
    readings: Sequence[ClaimsReading],
    *,
    owner_vendor: str | None = None,
) -> tuple[ClaimsReading | None, dict[str, ClaimOutcome]]:
    """The reading the conversion fills ``caseInputs`` from, and its outcomes.

    The outcomes of the values :func:`case_proposal_from_report` takes
    from that reading (CSAF-04-012); ``(None, {})`` when no reading fills
    case inputs.  Pure, so a reader can compute them again from the stored
    report at any time (CSAF-04-015).  *owner_vendor* is the one the
    conversion used (:func:`owner_vendor`).
    """
    reading = filling_reading(readings)
    if reading is None:
        return None, {}
    return reading, proposed_claim_outcomes(
        reading.claims, stated=_stated(report), owner_vendor=owner_vendor
    )


__all__ = [
    "ConvertedCaseProposal",
    "case_proposal_from_report",
    "owner_vendor",
    "receiver_name",
    "used_claims",
]
