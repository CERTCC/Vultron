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

Each class but one declares one named capability's blackboard contract as
typed ports (BT-18-012).  The exception is :class:`AdmitToCaseCapability`,
a base that declares no capability: it fixes the shape every admit-to-case
decision shares.  Its simulation node, in
``vultron.demo.fuzzer.case_management``,
subclasses the declaration rather than restating it (BT-18-021).
"""

from __future__ import annotations

from typing import Final

from py_trees.ports import PortInformation

from vultron.core.behaviors.call_out.answer import REFUSAL_REASON_KEY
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


class AdmitToCaseCapability(EvaluatorCapability):
    """The shared shape of a "should I admit this thing into the case?" decision.

    A base, not a capability: it names no call-out point of its own, so
    :func:`~vultron.core.behaviors.call_out.capabilities.capability_declarations`
    does not list it and no backend binds to it.  A declaration that asks
    the CASE_MANAGER whether to let a received thing, such as a
    participant's offer or claim, into the case subclasses it, and keeps its
    own name, docstring and blackboard contract (BT-18-001).

    The shape it fixes: an Evaluator whose verdict is the decision, so it
    declares no output ports, and whose *no* gives only its reason, at
    ``call_out_refusal_reason``, with no refusal ports (BT-18-007).  The
    backend reads the received thing from the caller's DataLayer.  What
    *no* leads to, and the default a bundle gives, are each subclass's own.
    """

    _is_shape_base = True

    @classmethod
    def _check_shape(cls) -> None:
        super()._check_shape()
        if cls.OUTPUT_PORTS or cls.REFUSAL_PORTS:
            raise TypeError(
                f"{cls.__name__} is an admit-to-case decision, whose verdict "
                "is the decision: it declares no output or refusal ports "
                "(BT-18-007)."
            )
        if cls.REFUSAL_REASON_KEY != REFUSAL_REASON_KEY:
            raise TypeError(
                f"{cls.__name__} is an admit-to-case decision, whose *no* "
                f"gives its reason at {REFUSAL_REASON_KEY!r} (BT-18-007)."
            )


class AdmitCaseContentOfferCapability(AdmitToCaseCapability):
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


__all__ = [
    "CASE_PROPOSAL_DECLINE_REASON_KEY",
    "AdmitCaseContentOfferCapability",
    "AdmitToCaseCapability",
    "EvaluateCaseProposalCapability",
]
