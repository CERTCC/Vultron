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
"""The reasons the authored action rules give, in words (ADR-0216, D10, D14).

A reason that names a path preference names its goal here: the outlive goal
(ADR-0226) and the terms goal (ADR-0230).
"""

from __future__ import annotations

from vultron.measure.action_rules.goals import TERMS_GOAL

#: The documentation's advice on embargo terms (D14).
TERMS_ADVICE = (
    "the shortest proposed embargo wins: accept the shorter proposal and"
    " negotiate a longer one by revision"
    " (docs/topics/process_models/em/defaults.md)"
)

#: R16's reason: publishing before any vendor is aware stays unconditional
#: (D2), and is mostly worth it when the case has no vendor to wait for.
R16_REASON = "Defense; mostly relevant when no vendor is in the case"

#: The Case Owner's reject rules' reason: they name the terms goal
#: (SHD-05-036).
REJECT_REASON = (
    "Coordination; rejection is rarely the advised answer:"
    f" {TERMS_ADVICE}; {TERMS_GOAL}"
)

#: The goal the end-the-embargo rules serve (ADR-0226, SHD-05-031).  It is a
#: path preference, not a case-advice desideratum, so the rules name none
#: and the comparison gives them an unscored-rule result (SHD-05-028).
OUTLIVE_GOAL = "the goal: the embargo does not outlive P, X or A"

#: What a participant's consent-answer rule adds: case advice weighs no
#: consent state, so the rule is unscored.
UNSCORED_ANSWER = "unscored, since case advice does not score a consent answer"


def shorten_reason(what: str) -> str:
    """The "propose shorter terms" rule's reason for the *what* it shortens:
    it names the terms goal (SHD-05-037)."""
    return (
        f"Coordination: to shorten the {what}, propose shorter terms;"
        f" {TERMS_ADVICE}; {TERMS_GOAL}"
    )


def decline_reason(what: str) -> str:
    """The vendor's ``pec.decline`` rule's reason for the *what* it declines.

    A consent answer decides only whether that vendor is bound, so the
    reason is not the Case Owner's reject reason and names no terms goal;
    the rule stays unscored until case advice scores consent options, which
    #6677 tracks (SHD-05-038).  The reason names no issue itself: the case
    shadow tool shows it, and its words name none (#6888).
    """
    return (
        f"Coordination: decline the {what}, so this vendor is not bound by"
        " it; unscored until case advice scores consent options"
    )


__all__ = [
    "OUTLIVE_GOAL",
    "R16_REASON",
    "REJECT_REASON",
    "TERMS_ADVICE",
    "UNSCORED_ANSWER",
    "decline_reason",
    "shorten_reason",
]
