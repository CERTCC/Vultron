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
"""Call-out bundle for the received-side status authorization domain (BT-23).

Provides :class:`StatusAuthorizationCallOutBundle` and the two pre-built core
singletons:

- :data:`STATUS_AUTHORIZATION_DETERMINISTIC` — conservative default; the
  adoption gate uses
  :class:`~vultron.core.behaviors.call_out.nodes.RequireCaseOwnerApprovalNode`
  (ADR-0076, RSH-07-001).
- :data:`STATUS_AUTHORIZATION_PERMISSIVE` — explicit override for demos and
  trusted-participant deployments; the adoption gate uses ``AlwaysSucceed``
  (RSH-07-003).

The matching STOCHASTIC singleton lives in the simulation layer
(:data:`vultron.demo.fuzzer.bundles.status_authorization.STATUS_AUTHORIZATION_STOCHASTIC`).

The two fields back the one authorization gate of the received-side
CaseStatus canonicalization model (ADR-0046, ADR-0166):

- ``verify_public_state_evidence_factory`` — the
  ``VerifyPublicStateEvidence`` Evaluator call-out, which runs after the
  presence rule and before the adoption call-out.  It decides whether the
  evidence a non-owner's new P, X or A claim links supports the claim; *no*
  declines the claim (RSH-07-009).  Every core bundle defaults it to
  answer verified, the prototype's placeholder for a real check
  (RSH-07-010).
- ``status_adoption_gate_factory`` — StatusAdoptionGate, the
  ``CaseOwnerApprovesStatusUpdate`` Evaluator call-out inside the
  ``StatusAdoptionGate`` Fallback in ``add_participant_status_tree``.  Decides
  whether a non-owner participant's reported CaseStatus is adopted as
  canonical (RSH-01).  It is asked only for a claim that links its
  evidence and whose evidence the verification call-out answers is
  verified: the gate declines any other first (RSH-07-009, RSH-07-010).
  Adopting a P, X or A value also authorizes the embargo teardown that
  value calls for, so no second gate asks again (ADR-0166).

Security-significant gate exception (ADR-0076): the gate controls unilateral
state change, so the DETERMINISTIC default MUST be ``RequireCaseOwnerApproval``
(most restrictive), not ``AlwaysSucceed``.  Permissive behavior requires an
explicit ``STATUS_AUTHORIZATION_PERMISSIVE`` override (RSH-07-003).

References
----------
- ADR-0025: ``docs/adr/0025-call-out-point-abstraction-layer.md``
- ADR-0046: ``docs/adr/0046-received-status-authorization.md``
- ADR-0076: ``docs/adr/0076-security-significant-gates-default-require-case-owner-approval.md``
- ADR-0166: ``docs/adr/0166-adopting-p-x-or-a-and-ending-the-embargo-are-one-authorized-step.md``
- Spec: ``specs/behavior-tree-integration.yaml`` BT-23;
  ``specs/received-status-handling.yaml`` RSH-01, RSH-07
- Notes: ``notes/received-status-authorization.md``,
  ``notes/call-out-configuration.md``
"""

from __future__ import annotations

from dataclasses import dataclass, field

from vultron.core.behaviors.call_out.bundles.base import CallOutBundle
from vultron.core.behaviors.call_out.capabilities.status_authorization import (
    VerifyPublicStateEvidenceCapability,
)
from vultron.core.behaviors.call_out.nodes import (
    AlwaysSucceed,
    RequireCaseOwnerApprovalNode,
    always_succeed_as,
)
from vultron.core.behaviors.call_out.protocol import CallOutBackendFactory


@dataclass(frozen=True)
class StatusAuthorizationCallOutBundle(CallOutBundle):
    """Call-out backend bundle for the received-side status authorization domain.

    The two fields map to the adoption gate (ADR-0046):

    - ``verify_public_state_evidence_factory`` → the
      ``VerifyPublicStateEvidence`` Evaluator call-out, asked for a claim
      that links its evidence, before the adoption call-out (RSH-07-009).
    - ``status_adoption_gate_factory`` → the ``CaseOwnerApprovesStatusUpdate``
      Evaluator call-out in
      :func:`~vultron.core.behaviors.status.add_participant_status_tree.add_participant_status_tree`
      (StatusAdoptionGate).

    The adoption also authorizes the embargo teardown an adopted P, X or A
    value calls for; the bundle has no teardown gate (ADR-0166).

    The adoption gate defaults to ``RequireCaseOwnerApprovalNode``
    (conservative: blocks until Case Owner approves).  No bundle's adoption
    call-out reaches a claim that links no evidence, or whose evidence the
    verification call-out answers is not verified: the gate declines it
    first (RSH-07-009, RSH-07-010).
    Use :data:`STATUS_AUTHORIZATION_PERMISSIVE` for demos and
    trusted-participant deployments (RSH-07-003, ADR-0076).
    """

    verify_public_state_evidence_factory: CallOutBackendFactory = field(
        default=always_succeed_as(VerifyPublicStateEvidenceCapability)
    )
    """VerifyPublicStateEvidence (Evaluator): the ceiling, AlwaysSucceed.

    The prototype's placeholder for a real check of the evidence answers
    verified, so a claim that links its evidence goes on to the adoption
    call-out (RSH-07-010).  A deployment injects its check here.
    """

    status_adoption_gate_factory: CallOutBackendFactory = field(
        default=RequireCaseOwnerApprovalNode
    )


STATUS_AUTHORIZATION_DETERMINISTIC = StatusAuthorizationCallOutBundle()
"""Conservative deterministic bundle: the adoption gate uses
RequireCaseOwnerApprovalNode (ADR-0076, RSH-07-001)."""

STATUS_AUTHORIZATION_PERMISSIVE = StatusAuthorizationCallOutBundle(
    status_adoption_gate_factory=AlwaysSucceed,
)
"""Permissive bundle: the adoption gate's call-out uses AlwaysSucceed.

A non-owner's claim with no supporting evidence, or with evidence the
verification call-out answers is not verified, is still declined, ahead of
the adoption call-out (RSH-07-009, RSH-07-010).  The verification keeps its
default, which answers verified.

MUST be explicitly configured — never the default (RSH-07-003, ADR-0076).
Suitable for demos and trusted-participant deployments only.
"""

__all__ = [
    "StatusAuthorizationCallOutBundle",
    "STATUS_AUTHORIZATION_DETERMINISTIC",
    "STATUS_AUTHORIZATION_PERMISSIVE",
]
