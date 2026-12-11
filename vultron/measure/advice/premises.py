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
"""The premises case advice takes as given, where the chance model leaves
out what they state (ADR-0240).

A premise is a claim of CVD practice that the random walk cannot show,
such as the first of ADR-0240's list: an embargo makes publication less
likely than no embargo would.  The walk holds public awareness as one
source, with the same weight with or without an embargo, so no reading of
it can show that claim.

A participant's agreement to an embargo Invite binds it not to publish,
so by that premise it makes the vul's publication less likely, and each
desideratum ordered before public awareness that the embargo protects more
likely: the embargo before public (``E ≺ P``) and the fix deployed before
public (``D ≺ P``).  :func:`asserted_goals` marks those desiderata of an
agreement as taken as given (:attr:`.GoalJudgment.premise`), except where
the walk itself shows the change: the Case Owner's agreement to a
proposal frees the embargo's start (MSM-07-037,
:mod:`vultron.measure.baselines.answers`), so its ``E ≺ P`` stays the
walk's.  A decline asserts nothing: it binds no one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from enum import StrEnum
from functools import cache
from types import MappingProxyType
from typing import TYPE_CHECKING

from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.measure.baselines import (
    Desideratum,
    VendorDesideratum,
    desideratum_by_notation,
)
from vultron.measure.standing import DesideratumStatus
from vultron.measure.standing.options import PECOption

if TYPE_CHECKING:
    from vultron.measure.advice.goals import GoalJudgment
    from vultron.measure.advice.options import Option


class Premise(StrEnum):
    """A premise from ADR-0240's fixed list, by its claim: the one list
    that case advice and the authored action rules
    (:mod:`vultron.measure.action_rules.premises`) both name."""

    EMBARGO_LOWERS_PUBLICATION = (
        "an embargo makes publication less likely than no embargo would"
    )
    MORE_TIME_TO_DEPLOY = (
        "more time lets a vendor deploy a fix before the embargo ends"
    )


PREMISE_TEXT: Mapping[Premise, str] = MappingProxyType(
    {
        Premise.EMBARGO_LOWERS_PUBLICATION: (
            "An embargo makes publication less likely than no embargo"
            " would: it lowers the chance that a participant publishes and"
            " leaves the chance that someone outside the case publishes as"
            " it is. The chance model holds public awareness as one source,"
            " with the same weight with or without an embargo."
        ),
        Premise.MORE_TIME_TO_DEPLOY: (
            "More time lets a vendor deploy a fix before the embargo ends."
            " The chance model has no clock."
        ),
    }
)
"""Each premise in full words, with what the chance model leaves out."""

TAKEN_AS_GIVEN = "taken as given"
"""How a page names a desideratum asserted under a premise, never checked."""

E_BEFORE_P = r"$\evE \prec \evP$"
"""The embargo before public awareness."""

D_BEFORE_P = r"$\evD \prec \evP$"
"""The fix deployed before public awareness."""


def given_text(*premises: Premise) -> str:
    """How a page says a desideratum is taken as given under *premises*:
    ``taken as given:`` and each premise in full words, in order
    (ADR-0240)."""
    return f"{TAKEN_AS_GIVEN}: {' '.join(PREMISE_TEXT[p] for p in premises)}"


@cache
def _agreement_goals(frees_start: bool) -> frozenset[Desideratum]:
    """The desiderata an agreement asserts: ``D ≺ P``, and ``E ≺ P`` unless
    *frees_start*.

    Raises:
        ValueError: the catalog holds no desideratum printed as either.
    """
    names = (D_BEFORE_P,) if frees_start else (D_BEFORE_P, E_BEFORE_P)
    return frozenset(desideratum_by_notation(n) for n in names)


def asserted_goals(
    option: Option, goals: Sequence[GoalJudgment], *, frees_start: bool
) -> tuple[GoalJudgment, ...]:
    """*goals*, with each desideratum that *option* asserts under a premise
    marked so.

    An agreement to an embargo Invite asserts ``D ≺ P``, and ``E ≺ P``
    unless *frees_start*: the walk then holds the Case Owner's answer to a
    proposal and shows ``E ≺ P`` itself.  Only an in-play desideratum is
    asserted: a met or broken one has no odds left to take as given.  Any
    other option asserts nothing, and no Invite goal is asserted: an
    agreement meets its own Invite goal as a decline does
    (:mod:`.invite_goals`).

    A premise stands over the walk's own move: a desideratum taken as given
    advances and is never harmed, even where the walk reads a fall
    (:attr:`.GoalJudgment.harms`), and it keeps the walk's zone in the
    comparison (:attr:`.GoalJudgment.compared`), so an option the walk
    puts in a higher zone still ranks above it there.
    """
    if not (
        isinstance(option, PECOption) and option.trigger is PEC_Trigger.AGREE
    ):
        return tuple(goals)
    named = _agreement_goals(frees_start)
    premise = Premise.EMBARGO_LOWERS_PUBLICATION
    return tuple(
        replace(goal, premise=premise)
        if isinstance(goal.key, VendorDesideratum)
        and goal.key.desideratum in named
        and goal.state is DesideratumStatus.IN_PLAY
        else goal
        for goal in goals
    )


__all__ = [
    "D_BEFORE_P",
    "E_BEFORE_P",
    "PREMISE_TEXT",
    "TAKEN_AS_GIVEN",
    "Premise",
    "asserted_goals",
    "given_text",
]
