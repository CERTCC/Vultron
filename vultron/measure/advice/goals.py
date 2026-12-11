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

"""One desideratum after one option: its state, likelihood zone and move mark (ADR-0235).

:func:`judge_goal` reads a desideratum's state after an option from the walk's
reading there, through the one state classifier
(:func:`~vultron.measure.standing.desideratum_status`), and gives an in-play
desideratum its likelihood, its :class:`Zone` and its :class:`Mark` against
the chance value (SHD-03-007 to SHD-03-009).  Both numbers are the conditional
reading of :func:`~vultron.measure.baselines.desiderata_values`: the chance
the desideratum ends up met among the futures that enter its scope.  The
chance of entering the scope is read by neither: a future that leaves the
desideratum without a case to answer is no loss, so an option is not marked
down, or up, for making that future likelier.

Every number is an exact :class:`~fractions.Fraction`, so ``1/3`` and
``2/3`` are toss-up and ``=`` means exactly equal.  The zones and marks are
ordered labels: nothing here adds, averages or weights them.
:class:`GoalRank` is the order options are compared by, desideratum by
desideratum (SHD-03-010).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from fractions import Fraction

from vultron.measure.advice.invite_goals import (
    INVITE_ANSWER_CHANCE,
    GoalKey,
    InviteGoal,
    invite_status,
    invite_status_after,
)
from vultron.measure.advice.options import Option
from vultron.measure.advice.premises import Premise
from vultron.measure.baselines import ChanceReading, VendorDesideratum
from vultron.measure.standing import (
    CaseConsent,
    DesideratumStatus,
    desideratum_status,
)

LIKELY_ABOVE = Fraction(2, 3)
"""A likelihood above this is likely."""

UNLIKELY_BELOW = Fraction(1, 3)
"""A likelihood below this is unlikely; from it to :data:`LIKELY_ABOVE`,
both ends included, is a toss-up."""


class Zone(StrEnum):
    """How likely an in-play desideratum is to end up met (SHD-03-008)."""

    UNLIKELY = "unlikely"
    TOSS_UP = "toss-up"
    LIKELY = "likely"


def zone(likelihood: Fraction) -> Zone:
    """The zone of *likelihood*: unlikely below 1/3, likely above 2/3, and a
    toss-up from 1/3 to 2/3 with both ends included.

    Raises:
        ValueError: *likelihood* is not in [0, 1].
    """
    if not 0 <= likelihood <= 1:
        raise ValueError(f"a likelihood is in [0, 1], not {likelihood}")
    if likelihood < UNLIKELY_BELOW:
        return Zone.UNLIKELY
    if likelihood > LIKELY_ABOVE:
        return Zone.LIKELY
    return Zone.TOSS_UP


class Mark(StrEnum):
    """How an option moves an in-play desideratum against chance (SHD-03-009)."""

    SAME = "="
    UP = "+"
    DOWN = "−"
    JUMP_UP = "++"
    JUMP_DOWN = "−−"


def mark(likelihood: Fraction, chance: Fraction) -> Mark:
    """The move mark of *likelihood* after an option against the *chance*
    value, the likelihood if the next step is left to chance.

    ``=`` only when the two are exactly equal; ``++`` and ``−−`` only for a
    move from unlikely to likely and back; ``+`` or ``−`` for every other
    change, however small.

    Raises:
        ValueError: either value is not in [0, 1].
    """
    after, before = zone(likelihood), zone(chance)
    if likelihood == chance:
        return Mark.SAME
    if likelihood > chance:
        jump = before is Zone.UNLIKELY and after is Zone.LIKELY
        return Mark.JUMP_UP if jump else Mark.UP
    jump = before is Zone.LIKELY and after is Zone.UNLIKELY
    return Mark.JUMP_DOWN if jump else Mark.DOWN


class GoalRank(IntEnum):
    """The order options are compared by, on one desideratum (SHD-03-010).

    Met, then likely, then toss-up, then unlikely, then broken and no longer
    applies, which rank equal.  Unknown and not scored have no rank: they
    are left out of every comparison.
    """

    LOST = 0
    UNLIKELY = 1
    TOSS_UP = 2
    LIKELY = 3
    MET = 4


_ZONE_RANK: dict[Zone, GoalRank] = {
    Zone.UNLIKELY: GoalRank.UNLIKELY,
    Zone.TOSS_UP: GoalRank.TOSS_UP,
    Zone.LIKELY: GoalRank.LIKELY,
}

_STATE_RANK: dict[DesideratumStatus, GoalRank] = {
    DesideratumStatus.MET: GoalRank.MET,
    DesideratumStatus.BROKEN: GoalRank.LOST,
    DesideratumStatus.NO_LONGER_APPLIES: GoalRank.LOST,
}


type CompareRank = tuple[GoalRank, bool]
"""A desideratum's :class:`GoalRank` after an option, and whether the option
is taken as given to advance it (:attr:`GoalJudgment.compared`)."""


class Move(StrEnum):
    """What an option does to one desideratum, against where it stood.

    **Meets** and **breaks** are for good: a met desideratum stays met and a
    broken one stays broken.  **Improves odds** and **raises risk** are a
    move to a higher or a lower likelihood zone, toward met or toward
    broken, which a later step can undo.  A move inside a zone is none of
    the four: it shows only as its ``+`` or ``−`` mark.
    """

    MEETS = "meets"
    IMPROVES_ODDS = "improves odds"
    RAISES_RISK = "raises risk"
    BREAKS = "breaks"


GAINING_MOVES: frozenset[Move] = frozenset({Move.MEETS, Move.IMPROVES_ODDS})
"""The moves an option gains by."""

LOSING_MOVES: frozenset[Move] = frozenset({Move.BREAKS, Move.RAISES_RISK})
"""The moves an option gives up by.  A desideratum that no longer applies
is neither."""


def goal_move(
    before: DesideratumStatus,
    after: DesideratumStatus,
    chance_zone: Zone | None = None,
    after_zone: Zone | None = None,
) -> Move | None:
    """What a step did to one desideratum, from its state *before* and
    *after*, and, in play, the zone of its chance value and its zone after.

    It meets or breaks a desideratum that was not met or broken before.  It
    improves the odds of an in-play one that it moves to a higher zone than
    its chance value's, and raises the risk to one that it moves to a lower
    zone.  A rise or fall inside its zone keeps its ``+`` or ``−`` mark and
    is no move; a desideratum that no longer applies is not a loss.
    """
    if after is DesideratumStatus.MET:
        return None if before is DesideratumStatus.MET else Move.MEETS
    if after is DesideratumStatus.BROKEN:
        return None if before is DesideratumStatus.BROKEN else Move.BREAKS
    if chance_zone is None or after_zone is None:
        return None
    rise = _ZONE_RANK[after_zone] - _ZONE_RANK[chance_zone]
    if rise > 0:
        return Move.IMPROVES_ODDS
    if rise < 0:
        return Move.RAISES_RISK
    return None


@dataclass(frozen=True)
class GoalJudgment:
    """One goal after one option: a desideratum, for one vendor, or an
    embargo Invite, for its invitee (:class:`.InviteGoal`).

    Fields:
        key: The desideratum and the vendor it is judged for, or the
            Invite and its invitee.
        state: Its state after the option, one of the six.
        before: Its state where the case stands, before the option.
        likelihood: The chance it ends up met, among the futures that enter
            its scope; set exactly when *state* is in play.
        chance: The same chance if the next step is left to chance from
            where the case stands, the chance value; set exactly when
            *state* is in play.
        premise: The premise under which the option is taken as given to
            advance it, where the walk cannot show that (ADR-0240,
            :mod:`.premises`); set only when *state* is in play.
    """

    key: GoalKey
    state: DesideratumStatus
    before: DesideratumStatus
    likelihood: Fraction | None = None
    chance: Fraction | None = None
    premise: Premise | None = None

    def __post_init__(self) -> None:
        """Refuse a likelihood or chance value that its state does not
        have (ARCH-10-001).

        Raises:
            ValueError: an in-play desideratum lacks either number, or
                another state holds one; or a number is not in [0, 1].
        """
        if self.state is not DesideratumStatus.IN_PLAY:
            if self.likelihood is not None or self.chance is not None:
                raise ValueError(
                    f"a desideratum that is {self.state} has no likelihood"
                )
            if self.premise is not None:
                raise ValueError(
                    f"a desideratum that is {self.state} is taken as given"
                    " under no premise: only an in-play one has odds left"
                )
            return
        if self.likelihood is None or self.chance is None:
            raise ValueError(
                "an in-play desideratum has a likelihood and a chance value"
            )
        zone(self.likelihood)
        zone(self.chance)

    @property
    def zone(self) -> Zone | None:
        """The likelihood's zone; ``None`` unless the desideratum is in play."""
        return None if self.likelihood is None else zone(self.likelihood)

    @property
    def chance_zone(self) -> Zone | None:
        """The chance value's zone; ``None`` unless the desideratum is in
        play."""
        return None if self.chance is None else zone(self.chance)

    @property
    def mark(self) -> Mark | None:
        """The move mark; ``None`` unless the desideratum is in play."""
        if self.likelihood is None or self.chance is None:
            return None
        return mark(self.likelihood, self.chance)

    @property
    def rank(self) -> GoalRank | None:
        """Its place in the comparison; ``None`` for unknown and not scored,
        which no comparison reads."""
        if (found := self.zone) is not None:
            return _ZONE_RANK[found]
        return _STATE_RANK.get(self.state)

    @property
    def compared(self) -> CompareRank | None:
        """What options are compared by: its :attr:`rank`, and above it in
        that rank whether it is taken as given under a :attr:`premise`
        (ADR-0240)."""
        found = self.rank
        return None if found is None else (found, self.premise is not None)

    @property
    def move(self) -> Move | None:
        """Whether the option meets, improves the odds of, raises the risk
        to or breaks it (:func:`goal_move`); ``None`` when it does none of
        these, as for a rise or fall inside its zone."""
        return goal_move(self.before, self.state, self.chance_zone, self.zone)

    @property
    def moves(self) -> bool:
        """Whether the option moves it to another state or zone, or is taken
        as given to advance it under a :attr:`premise` (SHD-03-011).

        A change inside its zone is marked ``+`` or ``−`` but moves it
        nowhere.
        """
        return (
            self.state is not self.before
            or self.move is not None
            or self.premise is not None
        )

    @property
    def advances(self) -> bool:
        """Whether the option meets it or improves its odds (:attr:`move`),
        or is taken as given to under a :attr:`premise`.

        A rise inside its zone is marked ``+`` but advances it nowhere.
        """
        return self.premise is not None or self.move in GAINING_MOVES

    @property
    def harms(self) -> bool:
        """Whether the option breaks it or raises the risk to it
        (:attr:`move`, SHD-03-011); never when it is taken as given to
        advance it under a :attr:`premise`, even where the walk reads a
        fall (:func:`.premises.asserted_goals`).

        A fall inside its zone is marked ``−`` but is no harm.
        """
        return self.premise is None and self.move in LOSING_MOVES


def judge_goal(
    key: VendorDesideratum,
    before: ChanceReading | None,
    after: ChanceReading | None,
    *,
    unknown: bool = False,
) -> GoalJudgment:
    """*key*'s judgment after an option, from the walk's readings.

    Args:
        key: The desideratum and its vendor.
        before: The reading where the case stands; ``None`` when the
            vendor's case stands in no state of the chance model.
        after: The reading at that point extended by the option; ``None``
            exactly when *before* is.
        unknown: The desideratum orders an event the case's source cannot
            observe (CRD-02-005).

    Returns:
        Unknown when *unknown*, not scored with no reading, and otherwise the
        state the classifier gives at each point, with the likelihood and
        chance value of an in-play desideratum.

    Raises:
        ValueError: one reading is ``None`` and the other is not; or the
            classifier puts the desideratum in play after the option where no
            future from the case enters its scope.
    """
    if (before is None) != (after is None):
        raise ValueError("an option is read at both points or at neither")
    if unknown:
        return GoalJudgment(
            key, DesideratumStatus.UNKNOWN, DesideratumStatus.UNKNOWN
        )
    if before is None or after is None:
        return GoalJudgment(
            key, DesideratumStatus.UNSCORED, DesideratumStatus.UNSCORED
        )
    state = desideratum_status(after)
    was = desideratum_status(before)
    if state is not DesideratumStatus.IN_PLAY:
        return GoalJudgment(key, state, was)
    if after.value is None or before.value is None:
        raise ValueError(
            f"{key.desideratum.notation} is in play with no future that"
            " enters its scope"
        )
    return GoalJudgment(key, state, was, after.value, before.value)


def judge_invite(
    key: InviteGoal, option: Option, consent: CaseConsent
) -> GoalJudgment:
    """*key*'s judgment after *option*, from the Invites in *consent*
    (:mod:`.invite_goals`).

    Its state where the case stands and after the option; in play, its
    likelihood and chance value are both :data:`.INVITE_ANSWER_CHANCE`, the
    same from every point, so an option that leaves it open marks it ``=``.

    Raises:
        ValueError: *consent* holds no such Invite.
    """
    was = invite_status(key, consent)
    state = invite_status_after(key, was, option)
    if state is not DesideratumStatus.IN_PLAY:
        return GoalJudgment(key, state, was)
    return GoalJudgment(
        key, state, was, INVITE_ANSWER_CHANCE, INVITE_ANSWER_CHANCE
    )
