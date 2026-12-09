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

"""Probabilistic fuzzer nodes for the received-side status authorization.

This module provides the probabilistic stub ``py_trees`` behaviour node for
the status-authorization call-out point a capability declares: the check
that a non-owner's public-state evidence supports its P, X or A claim.

Nodes are built on the probabilistic base types in
``vultron.demo.fuzzer.base`` and satisfy BT-16-003 and BT-16-007 (named
integration-point nodes with semantic docstrings) and BT-16-005
(automation-potential categorization).

References
----------
- Spec: ``specs/received-status-handling.yaml`` RSH-07-009, RSH-07-010
- Spec: ``specs/behavior-tree-integration.yaml`` BT-16-003, BT-16-005, BT-18-001
"""

from __future__ import annotations

from vultron.core.behaviors.call_out.capabilities.status_authorization import (
    VerifyPublicStateEvidenceCapability,
)
from vultron.demo.fuzzer.base import AlmostAlwaysSucceed


class VerifyPublicStateEvidence(
    VerifyPublicStateEvidenceCapability, AlmostAlwaysSucceed
):
    """Decide whether a received status's public-state evidence supports it.

    Simulates :class:`VerifyPublicStateEvidenceCapability`,
    whose ports are its blackboard contract (BT-18-021).

    Semantic function:
        Condition — the CASE_MANAGER checks that the evidence a non-owner
        links for a newly claimed P, X or A shows the claim is true, such as
        an advisory page that names the vul, not a search engine's home page
        (RSH-07-009).  Modeled as almost always succeeding, because a
        participant that links evidence usually links evidence of what it
        saw, and the prototype's default answers verified (RSH-07-010).

    Input category: Human decision / evidence review.

    Success probability: 0.90 (``AlmostAlwaysSucceed``).

    Automation potential: **Medium** — fetching each link and matching its
    content to the vul's identifiers is automatable; judging a page that
    neither names nor clearly omits the vul needs human review.
    """


__all__ = ["VerifyPublicStateEvidence"]
