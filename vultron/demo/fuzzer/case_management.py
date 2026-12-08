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

"""Probabilistic fuzzer nodes for the Case Management workflow.

This module provides probabilistic stub ``py_trees`` behaviour nodes for
case-management call-out points: the admission decision a case actor service
makes on an inbound ``Create(CaseProposal)``, a CASE_MANAGER's choice to
admit a participant's content offer at once, and the Case Owner's choice to
lift a status's public-state evidence into the case's references.

Nodes are built on the probabilistic base types in
``vultron.demo.fuzzer.base`` and satisfy BT-16-003 and BT-16-007 (named
integration-point nodes with semantic docstrings) and BT-16-005 (automation-potential
categorization).

References
----------
- Spec: ``specs/case-proposal.yaml`` CP-05-002
- Spec: ``specs/case-management.yaml`` CM-34-010, CM-34-012
- Spec: ``specs/behavior-tree-integration.yaml`` BT-16-003, BT-16-005, BT-18-001
"""

from __future__ import annotations

from vultron.core.behaviors.call_out.capabilities.case_management import (
    AdmitCaseContentOfferCapability,
    EvaluateCaseProposalCapability,
    LiftPublicStateEvidenceCapability,
)
from vultron.demo.fuzzer.base import AlmostAlwaysFail, AlmostAlwaysSucceed


class EvaluateCaseProposal(
    EvaluateCaseProposalCapability, AlmostAlwaysSucceed
):
    """Decide whether to admit an inbound ``Create(CaseProposal)``.

    Simulates :class:`EvaluateCaseProposalCapability`,
    whose ports are its blackboard contract (BT-18-021).

    Semantic function:
        Condition — a case actor service reviews a proposal and decides
        whether to open and manage a case for it (CP-05-002).  This is the
        only place admission policy lives: whether the proposing actor is
        recognised, whether it already holds more open cases than the service
        will carry, and whether the inline report is substantive enough to
        coordinate.  Modeled as almost always succeeding, because declining a
        proposal is the exceptional outcome for a service an actor was
        configured to trust.

    Input category: Human decision / policy evaluation.

    Success probability: 0.90 (``AlmostAlwaysSucceed``).

    Automation potential: **Medium** — allow-list and open-case-count checks
    are fully automatable; judging whether a report is substantive enough to
    warrant a coordinated case typically needs human review.
    """


class AdmitCaseContentOffer(AdmitCaseContentOfferCapability, AlmostAlwaysFail):
    """Decide whether to admit a participant's content offer at once.

    Simulates :class:`AdmitCaseContentOfferCapability`,
    whose ports are its blackboard contract (BT-18-021).

    Semantic function:
        Condition — a CASE_MANAGER's deployment decides whether to admit an
        offered vulnerability item, case reference, product or update with
        no review (CM-34-010, CM-36-005).  Modeled as almost always failing, because the
        default asks: most deployments review what participants claim about
        a case, and only some trust their participants' identifiers and
        references enough to skip it.

    Input category: Human decision / policy evaluation.

    Success probability: 0.10 (``AlmostAlwaysFail``).

    Automation potential: **High** — a trust list of participants, or of
    identifier systems such as ``CVE``, decides most offers; the rest need
    human review.
    """


class LiftPublicStateEvidence(
    LiftPublicStateEvidenceCapability, AlmostAlwaysSucceed
):
    """Decide whether a status's public-state evidence becomes case references.

    Simulates :class:`LiftPublicStateEvidenceCapability`,
    whose ports are its blackboard contract (BT-18-021).

    Semantic function:
        Condition — the Case Owner, or the CASE_MANAGER it delegates to,
        decides whether the evidence a participant links to a P, X or A
        claim becomes the case's own references (CM-34-012).  Modeled as
        almost always succeeding, because the links are participants'
        observations the case usually wants to keep, and this codebase's
        default adds them (CM-34-013).

    Input category: Human decision / policy evaluation.

    Success probability: 0.90 (``AlmostAlwaysSucceed``).

    Automation potential: **High** — most links are advisories, posts or
    exploit records a case cites as they are; a Case Owner that reviews
    evidence first answers by hand.
    """


__all__ = [
    "AdmitCaseContentOffer",
    "EvaluateCaseProposal",
    "LiftPublicStateEvidence",
]
