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
"""The desiderata an authored rule asserts under a premise the chance model
leaves out (ADR-0240, SHD-05-049).

An authored rule names each desideratum as checked or as asserted.  An
asserted desideratum (:class:`AssertedGoal`) rests on one or more premises
from the one fixed list, :class:`~vultron.measure.advice.premises.Premise`,
which case advice names too, and the expectation check does not check it at
any position.  A rule that names a premise not on the list is refused.  A
premise is shown in full words (:data:`PREMISE_TEXT`), never by its key.

A premise differs from a blind spot (:mod:`.blind_spots`): a blind spot is a
gap in the chance model that work could close, so a rule cites its open
issue; a premise is left out of the chance model on purpose.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from vultron.measure.action_rules.desiderata import case_advice_desiderata
from vultron.measure.advice.premises import (
    PREMISE_TEXT,
    TAKEN_AS_GIVEN,
    Premise,
    given_text,
)
from vultron.primitives import NonEmptyString

EMBARGO_LOWERS_PUBLICATION = Premise.EMBARGO_LOWERS_PUBLICATION
"""The premise that an embargo makes publication less likely than no
embargo would (ADR-0240)."""

MORE_TIME_TO_DEPLOY = Premise.MORE_TIME_TO_DEPLOY
"""The premise that more time lets a vendor deploy a fix before the embargo
ends (ADR-0240)."""


def _listed(desideratum: str) -> str:
    listed = case_advice_desiderata()
    if desideratum not in listed:
        raise ValueError(
            f"{desideratum} is not in the case-advice desiderata list"
            f" ({', '.join(listed)})"
        )
    return desideratum


def _distinct(premises: tuple[Premise, ...]) -> tuple[Premise, ...]:
    if len(set(premises)) != len(premises):
        raise ValueError("a premise is named more than once")
    return premises


class AssertedGoal(BaseModel):
    """A desideratum a rule asserts, and the premises it rests on.

    Fields:
        desideratum: The desideratum, by plain name, from the case-advice
            list.
        premises: Its premises, from the fixed list, each once.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    desideratum: Annotated[NonEmptyString, AfterValidator(_listed)]
    premises: Annotated[
        tuple[Premise, ...],
        Field(min_length=1),
        AfterValidator(_distinct),
    ]

    @property
    def premise_texts(self) -> tuple[str, ...]:
        """Each premise in full words, in order."""
        return tuple(PREMISE_TEXT[p] for p in self.premises)

    @property
    def given(self) -> str:
        """How a page says it is taken as given: each premise in full
        words (:func:`~vultron.measure.advice.premises.given_text`)."""
        return given_text(*self.premises)

    @property
    def label(self) -> str:
        """It as text: the desideratum, then :attr:`given`."""
        return f"{self.desideratum} {self.given}"


def asserted(desideratum: str, *premises: Premise) -> AssertedGoal:
    """*desideratum*, asserted under *premises*."""
    return AssertedGoal(desideratum=desideratum, premises=premises)


__all__ = [
    "EMBARGO_LOWERS_PUBLICATION",
    "MORE_TIME_TO_DEPLOY",
    "PREMISE_TEXT",
    "TAKEN_AS_GIVEN",
    "AssertedGoal",
    "Premise",
    "asserted",
]
