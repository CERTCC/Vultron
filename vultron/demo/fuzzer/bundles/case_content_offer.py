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

"""STOCHASTIC call-out bundle for a CASE_MANAGER's content offers (CM-34-010).

Provides the simulation-layer :data:`CASE_CONTENT_OFFER_STOCHASTIC`
singleton, which wires the probabilistic ``AdmitCaseContentOffer`` fuzzer
node into the core-owned
:class:`~vultron.core.behaviors.call_out.bundles.case_content_offer.CaseContentOfferCallOutBundle`.
The bundle dataclass and its core singletons are re-exported here for
backward-compatible import paths.

Ceiling/floor mapping for the DETERMINISTIC counterpart (BT-23-006):

- ``admit_offer_factory`` — AdmitCaseContentOffer (p=0.10) → AlwaysFail
"""

from __future__ import annotations

import py_trees

from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_AUTO_ADMIT,
    CASE_CONTENT_OFFER_DETERMINISTIC,
    CaseContentOfferCallOutBundle,
)
from vultron.demo.fuzzer.case_management import AdmitCaseContentOffer


def _stochastic_admit_offer(name: str) -> py_trees.behaviour.Behaviour:
    return AdmitCaseContentOffer(name)


CASE_CONTENT_OFFER_STOCHASTIC = CaseContentOfferCallOutBundle(
    admit_offer_factory=_stochastic_admit_offer,  # type: ignore[arg-type]
)
"""Stochastic bundle: an offer is admitted at once one time in ten."""

__all__ = [
    "CASE_CONTENT_OFFER_AUTO_ADMIT",
    "CASE_CONTENT_OFFER_DETERMINISTIC",
    "CASE_CONTENT_OFFER_STOCHASTIC",
    "CaseContentOfferCallOutBundle",
]
