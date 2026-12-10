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
"""The path preferences an authored rule may name as its reason, in place of
case-advice desiderata (ADR-0230, SHD-05-033).

A path preference is a goal the measures read from the ledger, not from the
chance model, so the chance model checks no rule that names one.  The terms goal is
the one a rule names here: the terms check marks each proposal, and each
Case Owner decision on one, good, bad or no mark by its terms
(:mod:`vultron.measure.preferences.terms`), and :mod:`.terms_check` judges
a terms-goal rule on that mark (SHD-05-034).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from vultron.measure.preferences import TermsDecision


class PathPreference(StrEnum):
    """A path preference a rule names as its reason."""

    #: Each embargo proposal, and each Case Owner decision on one, is good
    #: by its terms (ADR-0230).
    TERMS = "terms"


#: The terms goal in words, as a rule's reason names it.
TERMS_GOAL = (
    "the terms goal: each embargo proposal, and each Case Owner decision on"
    " one, is good by its terms (ADR-0230)"
)

#: The decision the terms check marks for each option a terms-goal rule may
#: name.
TERMS_DECISIONS: Mapping[str, TermsDecision] = MappingProxyType(
    {
        "em.propose": TermsDecision.PROPOSE,
        "em.accept": TermsDecision.ACCEPT,
        "em.reject": TermsDecision.REJECT,
    }
)


__all__ = ["TERMS_DECISIONS", "TERMS_GOAL", "PathPreference"]
