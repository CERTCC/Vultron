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
"""Core capability declarations for ``case_management``.

Each class declares one named capability's blackboard contract as typed
ports (BT-18-012).  Its simulation node, in
``vultron.demo.fuzzer.case_management``,
subclasses the declaration rather than restating it (BT-18-021).
"""

from __future__ import annotations

from typing import Final

from py_trees.ports import PortInformation

from vultron.core.behaviors.call_out.capability import (
    EvaluatorCapability,
)

#: Blackboard key the admission decision's *no* reason is written to.  The
#: decline record reads it, so the capability names its own key and another
#: call-out point's refusal never overwrites it (ADR-0183, CP-06-004).
CASE_PROPOSAL_DECLINE_REASON_KEY: Final[str] = "case_proposal_decline_reason"


class EvaluateCaseProposalCapability(EvaluatorCapability):
    """Decide whether to admit an inbound ``Create(CaseProposal)``.

    *No* is a decision: the proposal is declined for good, and its reason is
    recorded on the decline record and sent as the ``Reject``'s ``summary``
    (CP-06-004).  A backend that cannot reach its policy service answers
    *error*, never *no*, so the proposal stays in holding (ADR-0183).

    Blackboard contract (BT-18-001):
      Input keys:  (none — evaluates the proposal from the caller's DataLayer)
      Output keys: evaluate_case_proposal_verdict: str  (yes only)
      Refusal keys: case_proposal_decline_reason: str  (no only)
    """

    REFUSAL_REASON_KEY = CASE_PROPOSAL_DECLINE_REASON_KEY

    OUTPUT_PORTS = {
        "evaluate_case_proposal_verdict": PortInformation(
            data_type=str, required=True
        ),
    }


class AdmitCaseContentOfferCapability(EvaluatorCapability):
    """Decide whether to admit a participant's content offer at once (CM-34-010).

    The CASE_MANAGER's own policy for an offer of a new vulnerability item,
    a new case reference, an item update, or a new product or product update
    (CM-36-005).  *Yes* admits the offer with no
    further input; *no* leaves it held for the CASE_MANAGER to decide through
    its triggers, which is the default (ADR-0187).  The admission it opens
    still refuses an offer that is not admissible (``require_admissible``).

    Blackboard contract (BT-18-001):
      Input keys:  (none — reads the received offer from the DataLayer)
      Output keys: (none — the verdict is the decision)
      Refusal keys: call_out_refusal_reason: str  (no only)
    """


class LiftPublicStateEvidenceCapability(EvaluatorCapability):
    """Decide whether a status's public-state evidence becomes case references.

    The Case Owner's choice, which it may delegate to the CASE_MANAGER and
    set as a default policy (CM-34-012).  *Yes* adds every evidence
    reference of the received status's bases that the case does not hold
    yet, each as the CASE_MANAGER's own ``Add(CaseReference)``; this
    codebase's default (CM-34-013).  *No* leaves the evidence on the
    recorded status only, where a participant may still offer it as a case
    reference (CM-34-003).

    Blackboard contract (BT-18-001):
      Input keys:  (none — reads the received status from the DataLayer)
      Output keys: (none — the verdict is the decision)
      Refusal keys: call_out_refusal_reason: str  (no only)
    """


__all__ = [
    "CASE_PROPOSAL_DECLINE_REASON_KEY",
    "AdmitCaseContentOfferCapability",
    "EvaluateCaseProposalCapability",
    "LiftPublicStateEvidenceCapability",
]
