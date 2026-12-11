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
"""One desideratum an expectation names, judged after its option under the
rule's claim for it (ADR-0235, ADR-0229, SHD-05-041, SHD-05-047).

:class:`NamedGoal` reads whether the option does what the rule claims:
meets or improves the odds of a desideratum it serves, or neither breaks
nor raises the risk to one it breaks nowhere.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from vultron.measure.action_rules.desiderata import Claim
from vultron.measure.advice import (
    GAINING_MOVES,
    LOSING_MOVES,
    GoalJudgment,
    Mark,
    Move,
)
from vultron.measure.standing import DesideratumStatus
from vultron.primitives import NonEmptyString


class NamedGoal(BaseModel):
    """One desideratum an expectation names, after its option.

    Fields:
        desideratum: The desideratum, by plain name.
        claim: What the rule claims its option does to it.
        before: Its state where the case stands.
        state: Its state after the option.
        mark: Its move mark; ``None`` unless it is in play after the option.
        move: Whether the option meets, improves the odds of, raises the
            risk to or breaks it; ``None`` for a move inside a zone.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    desideratum: NonEmptyString
    claim: Claim
    before: DesideratumStatus
    state: DesideratumStatus
    mark: Mark | None = None
    move: Move | None = None

    @property
    def checked(self) -> bool:
        """Whether the check reads it: it is in play where the case stands."""
        return self.before is DesideratumStatus.IN_PLAY

    @property
    def passes(self) -> bool:
        """Whether the option does what the rule claims: for a served
        desideratum, it meets it or moves it to a higher zone, and a ``+``
        inside a zone does not pass; for one it breaks nowhere, it neither
        breaks it nor moves it to a lower zone, and a ``−`` inside a zone
        does not fail."""
        if self.claim is Claim.BREAKS_NONE:
            return self.move not in LOSING_MOVES
        return self.move in GAINING_MOVES

    @property
    def label(self) -> str:
        """It as text: ``D≺P in play =``, ``P≺X met (meets)``, ``P≺A broken
        (settled)``."""
        if not self.checked:
            return f"{self.desideratum} {self.before} (settled)"
        mark = f" {self.mark}" if self.mark is not None else ""
        move = f" ({self.move})" if self.move is not None else ""
        return f"{self.desideratum} {self.state}{mark}{move}"


def named_goal(name: str, goal: GoalJudgment, claim: Claim) -> NamedGoal:
    """*goal*, the judgement of the desideratum named *name* with the claim
    *claim*."""
    return NamedGoal(
        desideratum=name,
        claim=claim,
        before=goal.before,
        state=goal.state,
        mark=goal.mark,
        move=goal.move,
    )
