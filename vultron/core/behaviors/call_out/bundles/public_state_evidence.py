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

"""Call-out backend bundle for lifting public-state evidence (CM-34-012).

Provides :class:`PublicStateEvidenceCallOutBundle` and two pre-built core
singletons:

- :data:`PUBLIC_STATE_EVIDENCE_DETERMINISTIC` — the default: the evidence
  references of a received status's bases become case references
  (``AlwaysSucceed``, CM-34-013).
- :data:`PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS` — a Case Owner's choice to
  keep the evidence on the recorded status only (``AlwaysFail``).

The matching STOCHASTIC singleton lives in the simulation layer
(:data:`vultron.demo.fuzzer.bundles.public_state_evidence.PUBLIC_STATE_EVIDENCE_STOCHASTIC`).

Whether evidence becomes case references is the Case Owner's choice, which
it may delegate to the CASE_MANAGER and set as a default policy
(CM-34-012, ADR-0226).  This codebase's default adds them, so the field
defaults to the ceiling.  The gate is not security-significant (BT-23-012):
it adds case references, never a case state or an embargo consequence.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from vultron.core.behaviors.call_out.bundles.base import CallOutBundle
from vultron.core.behaviors.call_out.capabilities.case_management import (
    LiftPublicStateEvidenceCapability,
)
from vultron.core.behaviors.call_out.nodes import (
    always_fail_as,
    always_succeed_as,
)
from vultron.core.behaviors.call_out.protocol import CallOutBackendFactory


@dataclass(frozen=True)
class PublicStateEvidenceCallOutBundle(CallOutBundle):
    """Call-out backend bundle for lifting a status's public-state evidence.

    The one field maps to the lift branch of
    :func:`~vultron.core.behaviors.status.nodes.basis_evidence.lift_basis_evidence`:
    ``lift_evidence_factory`` answers *yes* to add the evidence as case
    references and *no* to keep it on the recorded status only.
    """

    lift_evidence_factory: CallOutBackendFactory = field(
        default=always_succeed_as(LiftPublicStateEvidenceCapability)
    )
    """LiftPublicStateEvidence (Evaluator): the ceiling, AlwaysSucceed (lift).

    This codebase's default policy adds the evidence (CM-34-013).
    """


PUBLIC_STATE_EVIDENCE_DETERMINISTIC = PublicStateEvidenceCallOutBundle()
"""Deterministic bundle: every new evidence reference is lifted (CM-34-013)."""

PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS = PublicStateEvidenceCallOutBundle(
    lift_evidence_factory=always_fail_as(LiftPublicStateEvidenceCapability),
)
"""Keep-on-status bundle: no evidence becomes a case reference (CM-34-012).

A Case Owner that reviews evidence before the case cites it chooses it.
"""

__all__ = [
    "PUBLIC_STATE_EVIDENCE_DETERMINISTIC",
    "PUBLIC_STATE_EVIDENCE_KEPT_ON_STATUS",
    "PublicStateEvidenceCallOutBundle",
]
