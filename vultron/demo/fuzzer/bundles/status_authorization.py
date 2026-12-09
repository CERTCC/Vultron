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
"""STOCHASTIC call-out bundle for the status authorization domain (BT-23).

Provides the simulation-layer :data:`STATUS_AUTHORIZATION_STOCHASTIC` singleton.
The bundle dataclass and DETERMINISTIC default are core concerns
(``vultron.core.behaviors.call_out.bundles.status_authorization``) and are
re-exported here for backward-compatible import paths.

The evidence verification call-out wires its named fuzzer node,
``VerifyPublicStateEvidence`` (p=0.90), whose DETERMINISTIC ceiling is the
core default that answers verified (BT-23-002, RSH-07-010).

Unlike the report-management domains, the status adoption gate (ADR-0046,
ADR-0166) is production-only and has **no named simulator fuzzer nodes** to
wire.  The gate is an approval-style Evaluator call-out, so the STOCHASTIC
singleton uses the generic ``AlmostAlwaysSucceed`` (p=0.90) ``WeightedBehavior``
from ``vultron.demo.fuzzer.base`` — matching the p=0.90 convention used by the
other Evaluator call-outs (report credibility/validity) and occasionally
exercising the reject/block path during fuzz runs.  The DETERMINISTIC ceiling of
p=0.90 is ``AlwaysSucceed`` (BT-23-002).
"""

from __future__ import annotations

import py_trees

from vultron.core.behaviors.call_out.bundles.status_authorization import (
    STATUS_AUTHORIZATION_DETERMINISTIC,
    STATUS_AUTHORIZATION_PERMISSIVE,
    StatusAuthorizationCallOutBundle,
)
from vultron.demo.fuzzer.base import AlmostAlwaysSucceed
from vultron.demo.fuzzer.status_authorization import (
    VerifyPublicStateEvidence,
)


def _stochastic_verify_public_state_evidence(
    name: str,
) -> py_trees.behaviour.Behaviour:
    return VerifyPublicStateEvidence(name)


def _stochastic_status_adoption_gate(
    name: str,
) -> py_trees.behaviour.Behaviour:
    return AlmostAlwaysSucceed(name)


STATUS_AUTHORIZATION_STOCHASTIC = StatusAuthorizationCallOutBundle(
    verify_public_state_evidence_factory=_stochastic_verify_public_state_evidence,
    status_adoption_gate_factory=_stochastic_status_adoption_gate,
)
"""Stochastic bundle: the evidence verification uses VerifyPublicStateEvidence
and the adoption gate AlmostAlwaysSucceed, both p=0.90."""

__all__ = [
    "StatusAuthorizationCallOutBundle",
    "STATUS_AUTHORIZATION_DETERMINISTIC",
    "STATUS_AUTHORIZATION_PERMISSIVE",
    "STATUS_AUTHORIZATION_STOCHASTIC",
]
