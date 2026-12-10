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

"""The hindsight mark model: the marks, the reasons a line gives on hover,
and :class:`NarrativeMark`, one narrative line's mark (#6672, #6888).

Every narrative line has a mark.  The reasons are shown to the analyst, so
they speak of options and case advice, and name no issue or future work.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.measure.advice.bands import Band
from vultron.measure.advice.case import AllowedOption
from vultron.measure.advice.hindsight.beaten import StepGoals
from vultron.measure.standing import StandingGap
from vultron.primitives import NonEmptyString


class HindsightMark(StrEnum):
    """How good the step an entry took was, by the advice open before it."""

    BEST = "best"
    GOOD = "good"
    SUB_OPTIMAL = "sub-optimal"
    NEUTRAL = "neutral"
    BAD = "bad"
    #: Grades nothing: an event no participant of the case chose under an
    #: embargo it agreed to.  Either no participant chose it (an exploit
    #: made public, attacks observed, a leak), or the participant that
    #: published had not agreed to the embargo in force (ADR-0236).
    CHANCE = "chance"
    #: Grades nothing: a state change the case advice does not grade, such
    #: as a consent answer, or one with no case advice open before it.
    NOT_GRADED = "not graded"


#: The marks that grade a step; the others grade nothing.  Every one but
#: neutral grades an option of the case advice: neutral also marks an
#: entry that changes no state, whose shift is zero.
GRADED: frozenset[HindsightMark] = frozenset(
    {
        HindsightMark.BEST,
        HindsightMark.GOOD,
        HindsightMark.SUB_OPTIMAL,
        HindsightMark.NEUTRAL,
        HindsightMark.BAD,
    }
)

#: The marks of an option in a shaded band, which take the band's shade.
SHADED: frozenset[HindsightMark] = frozenset(
    {HindsightMark.BEST, HindsightMark.GOOD, HindsightMark.SUB_OPTIMAL}
)

DID_AS_WELL = "A harm-free option did as well."
"""What a sub-optimal mark adds when a harm-free option dominated its
option."""

NO_STATE_CHANGE = "The entry changes no state, so its shift is zero."
"""Why a note or an invitation to the case is neutral."""

CONSENT_ONLY = (
    "The entry changes only a participant's embargo consent, which the case"
    " advice does not weigh."
)
"""Why an entry that records a participant's consent to an embargo, such as
its answer to an invitation, and changes no other state is not graded."""

NO_ADVICE = "No case advice is open before the case's first entry."
"""Why the first entry is not graded."""

NO_ADVISED_OPTION = (
    "No single option the case advice before this entry lists makes its"
    " change."
)
"""Why an entry whose change no single listed option makes is not graded."""

FORCED_BY_EXPLOIT = (
    "The exploit was already public, which makes the public aware of the"
    " vul: no participant chose this."
)
"""Why public awareness that follows a public exploit grades nothing."""

NO_KNOWN_PUBLISHER = (
    "Neither a public exploit nor an embargo that ended on its own terms"
    " comes before the vul became public, so the ledger cannot tell a"
    " publication from a leak."
)
"""Why the public becoming aware of the vul is chance unless an embargo
ended on its own terms at or before it, when no participant's own status
states that it published deliberately."""

BOUND_PUBLISHER = (
    "The participant that made the vul public stated that it did so"
    " deliberately, while an embargo it had agreed to was in force."
)
"""Why a participant's own deliberate publication, while it is a signatory
of the embargo in force or has lapsed from it, is bad (ADR-0236)."""

UNBOUND_PUBLISHER = (
    "The participant that made the vul public stated that it did so"
    " deliberately, but it had not agreed to the embargo in force."
)
"""Why a participant's own deliberate publication, during an embargo it had
neither agreed to nor lapsed from, is chance (ADR-0236)."""

UNLISTED_CHANCE = (
    "No participant of the case chooses this event under an embargo it"
    " agreed to."
)
"""Why an X or A change the case advice lists no option for grades
nothing."""

REGISTER_PROBLEM = (
    "The embargo register this entry leaves gives no EM state, so no EM"
    " option makes its change."
)
"""Why an entry that breaks the embargo register is not graded."""


def _at(indices: list[int]) -> str:
    """``the entry at log index 2`` or ``the entries at log index 2, 3``,
    each index once, in order."""
    unique = sorted(set(indices))
    entries = "the entry" if len(unique) == 1 else "the entries"
    return f"{entries} at log index {', '.join(str(i) for i in unique)}"


def advice_gap(gap: StandingGap) -> str:
    """Why an entry is not graded when the ledger before it has *gap*: what
    is missing or unreadable there, so no case advice is open."""
    missing: list[str] = []
    if gap.missing_log_indices:
        missing.append(f"it lacks {_at(gap.missing_log_indices)}")
    if gap.conflicting_log_indices:
        missing.append(
            f"its copies disagree on {_at(gap.conflicting_log_indices)}"
        )
    if gap.unusable_rows:
        count = len(gap.unusable_rows)
        rows = "a row" if count == 1 else f"{count} rows"
        missing.append(f"{rows} naming the case could not be placed")
    if gap.unreadable_entries:
        unreadable = [e.log_index for e in gap.unreadable_entries]
        missing.append(f"{_at(unreadable)} could not be read")
    if gap.register_problem is not None:
        missing.append("its embargo register gives no EM state")
    return (
        "No case advice is open: in the ledger before this entry,"
        f" {'; '.join(missing)}."
    )


def no_band(reason: str) -> str:
    """Why an entry whose option has no band is not graded."""
    return f"The option has no band: {reason}"


class NarrativeMark(BaseModel):
    """The hindsight mark of one case narrative line.

    Fields:
        log_index: The line's entry's log index.
        mark: The mark.
        option: The option of the case advice before the entry that the entry
            made; ``None`` when it made none, or when a bound publisher's
            own deliberate publication is bad and the advice lists that
            publisher no option of its own (ADR-0236).
        band: The option's band, for an option that has one.
        layer: The option's layer, in a harm-free or trade-off band.
        deepest_layer: The deepest layer of the advice the option was
            graded by, so a page shades the mark as that advice's band
            legend shades the layer.
        note: What the mark adds: that a harm-free option did as well, for
            a sub-optimal option a harm-free option dominated, why an entry
            with no option is neutral, or why a line grades nothing.
        goals: The step graded goal by goal: beaten or not beaten by the
            options open before it, with what it gained and lost, and
            what a trade traded (:mod:`.beaten`, ADR-0235).  Only a line
            whose option has a band has it, set when the grader was given
            the case's joint point.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    log_index: int = Field(ge=0)
    mark: HindsightMark
    option: AllowedOption | None = None
    band: Band | None = None
    layer: int | None = Field(default=None, ge=1)
    deepest_layer: int | None = Field(default=None, ge=1)
    note: NonEmptyString | None = None
    goals: StepGoals | None = None

    def _a_breach(self) -> bool:
        """Whether the line marks a bound publisher's own deliberate
        publication bad, which needs no option (ADR-0236)."""
        return self.mark is HindsightMark.BAD and self.note == BOUND_PUBLISHER

    def _option_problems(self) -> list[str]:
        """What is wrong with the line's option, or with its lack of one."""
        if self.option is not None:
            return []
        problems: list[str] = []
        if (
            self.mark in GRADED
            and self.mark is not HindsightMark.NEUTRAL
            and not self._a_breach()
        ):
            problems.append(f"a {self.mark} mark grades an option")
        if self.note is None:
            problems.append("a line with no option says why")
        elif (
            self.mark is HindsightMark.NEUTRAL and self.note != NO_STATE_CHANGE
        ):
            problems.append("a neutral line with no option changes no state")
        if self.band is not None:
            problems.append("a band comes with its option")
        return problems

    @model_validator(mode="after")
    def _fits_its_mark(self) -> NarrativeMark:
        problems = self._option_problems()
        shaded = self.mark in SHADED
        if shaded != (self.layer is not None):
            problems.append(
                "only a best, good or sub-optimal mark has a layer"
            )
        if (self.layer is None) != (self.deepest_layer is None):
            problems.append("a layer comes with its advice's deepest layer")
        if (
            self.layer is not None
            and self.deepest_layer is not None
            and self.layer > self.deepest_layer
        ):
            problems.append("the layer is deeper than its advice's deepest")
        if shaded and self.band not in (Band.HARM_FREE, Band.TRADE_OFF):
            problems.append(
                "a best, good or sub-optimal mark is in the harm-free or"
                " trade-off band"
            )
        if self.goals is not None and self.band is None:
            problems.append(
                "only a line whose option has a band is graded goal by goal"
            )
        if (
            self.mark not in GRADED
            and self.option is not None
            and self.note is None
        ):
            problems.append("a line that grades nothing says why")
        if problems:
            raise ValueError("; ".join(problems))
        return self


__all__ = [
    "BOUND_PUBLISHER",
    "CONSENT_ONLY",
    "DID_AS_WELL",
    "FORCED_BY_EXPLOIT",
    "GRADED",
    "NO_ADVICE",
    "NO_ADVISED_OPTION",
    "NO_KNOWN_PUBLISHER",
    "NO_STATE_CHANGE",
    "REGISTER_PROBLEM",
    "SHADED",
    "UNBOUND_PUBLISHER",
    "UNLISTED_CHANCE",
    "HindsightMark",
    "NarrativeMark",
    "advice_gap",
    "no_band",
]
