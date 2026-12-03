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

"""Call-out backend bundle for a CASE_MANAGER's content offers (CM-34-010).

Provides :class:`CaseContentOfferCallOutBundle` and two pre-built core
singletons:

- :data:`CASE_CONTENT_OFFER_DETERMINISTIC` — the default: every offer is
  held for the CASE_MANAGER to decide (``AlwaysFail``).
- :data:`CASE_CONTENT_OFFER_AUTO_ADMIT` — a deployment's choice to admit
  every admissible offer with no further input (``AlwaysSucceed``).

The matching STOCHASTIC singleton lives in the simulation layer
(:data:`vultron.demo.fuzzer.bundles.case_content_offer.CASE_CONTENT_OFFER_STOCHASTIC`).

One call-out point serves every offer a participant may make: a new
vulnerability item, a new case reference and an item update (CM-34-001 to
CM-34-003), and a new product and a product update (CM-36-005).
Admission is a choice, not a rule (CM-34-010, ADR-0187), so the default
asks: the field defaults to the floor whatever its stochastic
counterpart's probability.  The gate is not security-significant
(BT-23-012): it admits case content, never a case state or an embargo
consequence, and the admission it opens refuses any offer that is not
admissible.  The floor is the default because CM-34-010 makes asking the
default, not because of BT-23-012.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from vultron.core.behaviors.call_out.bundles.base import CallOutBundle
from vultron.core.behaviors.call_out.capabilities.case_management import (
    AdmitCaseContentOfferCapability,
)
from vultron.core.behaviors.call_out.nodes import (
    always_fail_as,
    always_succeed_as,
)
from vultron.core.behaviors.call_out.protocol import CallOutBackendFactory


@dataclass(frozen=True)
class CaseContentOfferCallOutBundle(CallOutBundle):
    """Call-out backend bundle for the CASE_MANAGER's content offers.

    The one field maps to the auto-admit branch of
    :func:`~vultron.core.behaviors.case.content_offer_tree.create_case_content_offer_received_tree`:
    ``admit_offer_factory`` answers *yes* to admit an offer at once and
    *no* to hold it.
    """

    admit_offer_factory: CallOutBackendFactory = field(
        default=always_fail_as(AdmitCaseContentOfferCapability)  # type: ignore[assignment]
    )
    """AdmitCaseContentOffer (Evaluator): the floor, AlwaysFail (hold).

    CM-34-010 makes admission a deployment's choice, so the default asks.
    """


CASE_CONTENT_OFFER_DETERMINISTIC = CaseContentOfferCallOutBundle()
"""Deterministic bundle: every offer is held for the CASE_MANAGER to decide."""

CASE_CONTENT_OFFER_AUTO_ADMIT = CaseContentOfferCallOutBundle(
    admit_offer_factory=always_succeed_as(AdmitCaseContentOfferCapability),  # type: ignore[arg-type]
)
"""Auto-admit bundle: every admissible offer is admitted at once (CM-34-010).

A deployment chooses it; it is never the default.
"""

__all__ = [
    "CASE_CONTENT_OFFER_AUTO_ADMIT",
    "CASE_CONTENT_OFFER_DETERMINISTIC",
    "CaseContentOfferCallOutBundle",
]
