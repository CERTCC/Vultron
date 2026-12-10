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
"""The premises the chance model leaves out, under which a rule asserts a
desideratum (ADR-0240, SHD-05-045).

An authored rule names each desideratum as checked or as asserted.  An
asserted desideratum (:class:`AssertedGoal`) rests on one or more premises
from :data:`PREMISES`, and the expectation check does not check it at any
position.  Each premise states, in plain words, what CVD practice holds and
what the chance model leaves out; a rule that names a premise not in the list
is refused.  A premise is shown in full words, never by its key.

A premise differs from a blind spot (:mod:`.blind_spots`): a blind spot is a
gap in the chance model that work could close, so a rule cites its open
issue; a premise is left out of the chance model on purpose.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from vultron.primitives import NonEmptyString


class Premise(BaseModel):
    """One premise of CVD practice that the chance model leaves out.

    Fields:
        holds: What CVD practice holds, in plain words.
        left_out: What the chance model leaves out, so that it cannot
            check the claim.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    holds: NonEmptyString
    left_out: NonEmptyString

    @property
    def text(self) -> str:
        """The premise in full words: what practice holds, then what the
        chance model leaves out."""
        return f"{self.holds} {self.left_out}"


EMBARGO_LOWERS_PUBLICATION = "embargo-lowers-publication"
"""The key of the premise that an embargo makes publication less likely than
no embargo would (ADR-0240)."""

MORE_TIME_TO_DEPLOY = "more-time-to-deploy"
"""The key of the premise that more time lets a vendor deploy a fix before
the embargo ends (ADR-0240)."""

PREMISES: Mapping[str, Premise] = MappingProxyType(
    {
        EMBARGO_LOWERS_PUBLICATION: Premise(
            holds=(
                "An embargo makes publication less likely than no embargo"
                " would: it lowers the chance that a participant of the case"
                " publishes the vul, and does not change the chance that a"
                " person outside the case publishes it."
            ),
            left_out=(
                "The chance model holds public awareness as one source, with"
                " the same weight with or without an embargo."
            ),
        ),
        MORE_TIME_TO_DEPLOY: Premise(
            holds=(
                "More time lets a vendor deploy a fix before the embargo ends."
            ),
            left_out="The chance model has no clock.",
        ),
    }
)
"""The fixed list of premises, by key (ADR-0240)."""


def require_premise(key: str) -> str:
    """*key*, refused unless it names a premise of :data:`PREMISES`.

    Raises:
        ValueError: *key* is not in :data:`PREMISES`.
    """
    if key not in PREMISES:
        raise ValueError(
            f"{key!r} is not a premise on the list ({', '.join(PREMISES)});"
            " a rule asserts a desideratum only under a listed premise"
        )
    return key


KnownPremise = Annotated[str, AfterValidator(require_premise)]
"""A premise key that :func:`require_premise` admits."""


def _distinct(premises: tuple[str, ...]) -> tuple[str, ...]:
    if len(set(premises)) != len(premises):
        raise ValueError("a premise is named more than once")
    return premises


class AssertedGoal(BaseModel):
    """A desideratum a rule asserts, and the premises it rests on.

    Fields:
        desideratum: The desideratum, by plain name, from the case-advice
            list.
        premises: The keys of the premises, from :data:`PREMISES`, each
            once.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    desideratum: NonEmptyString
    premises: Annotated[
        tuple[KnownPremise, ...],
        Field(min_length=1),
        AfterValidator(_distinct),
    ]

    @property
    def premise_texts(self) -> tuple[str, ...]:
        """Each premise in full words, in order."""
        return tuple(PREMISES[key].text for key in self.premises)

    @property
    def label(self) -> str:
        """It as text: the desideratum, taken as given, with each premise in
        full words."""
        return f"{self.desideratum} {taken_as_given(self.premise_texts)}"


TAKEN_AS_GIVEN = "taken as given"
"""How the page and the option list show an asserted desideratum."""


def taken_as_given(premise_texts: tuple[str, ...]) -> str:
    """``taken as given, because`` and each of *premise_texts*, in order."""
    return f"{TAKEN_AS_GIVEN}, because: {' '.join(premise_texts)}"


def asserted(desideratum: str, *premises: str) -> AssertedGoal:
    """*desideratum*, asserted under *premises*."""
    return AssertedGoal(desideratum=desideratum, premises=premises)


__all__ = [
    "EMBARGO_LOWERS_PUBLICATION",
    "MORE_TIME_TO_DEPLOY",
    "PREMISES",
    "TAKEN_AS_GIVEN",
    "AssertedGoal",
    "KnownPremise",
    "Premise",
    "asserted",
    "require_premise",
    "taken_as_given",
]
