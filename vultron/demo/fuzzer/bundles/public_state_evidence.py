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

"""STOCHASTIC call-out bundle for lifting public-state evidence (CM-34-012).

Provides the simulation-layer :data:`PUBLIC_STATE_EVIDENCE_STOCHASTIC`
singleton, which wires the probabilistic ``LiftPublicStateEvidence`` fuzzer
node into the core-owned
:class:`~vultron.core.behaviors.call_out.bundles.public_state_evidence.PublicStateEvidenceCallOutBundle`.
The bundle dataclass and its core singletons are re-exported here, as the
other simulation bundles re-export theirs.

Ceiling/floor mapping for the DETERMINISTIC counterpart (BT-23-002):

- ``lift_evidence_factory`` — LiftPublicStateEvidence (p=0.90) →
  AlwaysSucceed
"""

from __future__ import annotations

import py_trees

from vultron.core.behaviors.call_out.bundles.public_state_evidence import (
    PUBLIC_STATE_EVIDENCE_DETERMINISTIC,
    PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS,
    PublicStateEvidenceCallOutBundle,
)
from vultron.demo.fuzzer.case_management import LiftPublicStateEvidence


def _stochastic_lift_evidence(name: str) -> py_trees.behaviour.Behaviour:
    return LiftPublicStateEvidence(name)


PUBLIC_STATE_EVIDENCE_STOCHASTIC = PublicStateEvidenceCallOutBundle(
    lift_evidence_factory=_stochastic_lift_evidence,
)
"""Stochastic bundle: evidence is lifted nine times in ten."""

__all__ = [
    "PUBLIC_STATE_EVIDENCE_DETERMINISTIC",
    "PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS",
    "PUBLIC_STATE_EVIDENCE_STOCHASTIC",
    "PublicStateEvidenceCallOutBundle",
]
