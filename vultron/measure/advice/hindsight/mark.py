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
and :class:`NarrativeMark`, one narrative line's mark (#6672, #6888,
ADR-0235).

Every narrative line has a mark.  The reasons are shown to the analyst, so
they speak of options and case advice, and name no issue or future work.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.measure.advice.hindsight.beaten import StepGoals, Verdict
from vultron.measure.standing import AllowedOption, StandingGap
from vultron.primitives import NonEmptyString


class HindsightMark(StrEnum):
    """What the step an entry took was, by the options open before it."""

    #: No option open before the entry beat its step (ADR-0235).
    NOT_BEATEN = "not beaten"
    #: An option open before the entry beat its step (ADR-0235).
    BEATEN = "beaten"
    #: A participant's own deliberate publication while an embargo it had
    #: agreed to was in force, whatever the options open (ADR-0236).
    BAD = "bad"
    #: Grades nothing: the entry changes no state, or its option keeps
    #: every state.
    NEUTRAL = "neutral"
    #: Grades nothing: an event no participant of the case chose under an
    #: embargo it agreed to.  Either no participant chose it (an exploit
    #: made public, attacks observed, a leak), or the participant that
    #: published had not agreed to the embargo in force (ADR-0236).
    CHANCE = "chance"
    #: Grades nothing: a state change the case advice does not grade, such
    #: as a consent answer, or one with no case advice open before it.
    NOT_GRADED = "not graded"


#: The marks that grade a step goal by goal.
GRADED: frozenset[HindsightMark] = frozenset(
    {HindsightMark.NOT_BEATEN, HindsightMark.BEATEN}
)

#: Each goal-by-goal verdict's mark.
VERDICT_MARKS: Mapping[Verdict, HindsightMark] = MappingProxyType(
    {
        Verdict.NOT_BEATEN: HindsightMark.NOT_BEATEN,
        Verdict.BEATEN: HindsightMark.BEATEN,
    }
)

NO_STATE_CHANGE = "The entry changes no state."
"""Why a note or an invitation to the case grades nothing."""

KEEPS_EVERY_STATE = "It keeps every state: it is advice, not a step."
"""Why an option that keeps every state grades nothing."""

CHANCE_EVENT = (
    "No participant of the case chooses this event under an embargo it"
    " agreed to."
)
"""Why a public exploit or observed attacks grades nothing, whether or not an
open option names it."""

CONSENT_ONLY = (
    "The entry changes only embargo consent, and no participant's answer to"
    " an open embargo Invite makes the change."
)
"""Why an entry that changes only embargo consent, and is not one
participant's own answer to an Invite open before it, is not graded: an
invitation, a timeout, a carried-over row, or an answer no Invite asked
for (#6677)."""

NO_ADVICE = "No case advice is open before the case's first entry."
"""Why the first entry is not graded."""

NO_ADVISED_OPTION = "No single option open before this entry makes its change."
"""Why an entry whose change no single open option makes is not graded."""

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

NO_STATED_PUBLISHER = (
    "The reference that publishes this mitigation or detection states no"
    " publisher, so no participant's option names the step."
)
"""Why a first published mitigation or detection whose reference states no
publisher is not graded: no publisher is inferred (CM-05-031, SHD-09-033)."""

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


def no_step(reason: str) -> str:
    """Why an entry whose option the chance model holds no step for is not
    graded: *reason*, as the standing record gives it."""
    return f"The chance model holds no step for this option: {reason}"


class NarrativeMark(BaseModel):
    """The hindsight mark of one case narrative line.

    Fields:
        log_index: The line's entry's log index.
        mark: The mark.
        option: The option open before the entry that the entry made;
            ``None`` when it made none, or when a bound publisher's own
            deliberate publication is bad and no open option of that
            publisher makes it (ADR-0236).
        note: Why a line grades nothing, or why it is bad.
        goals: The step graded goal by goal: beaten or not beaten by the
            options open before it, with what it gained and lost, and
            what a trade traded (:mod:`.beaten`, ADR-0235).  Set exactly
            for a not-beaten or beaten mark, whose verdict it holds.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    log_index: int = Field(ge=0)
    mark: HindsightMark
    option: AllowedOption | None = None
    note: NonEmptyString | None = None
    goals: StepGoals | None = None

    def _verdict_problems(self) -> list[str]:
        """What is wrong with a graded line's option, verdict and note, or
        with another line's verdict and its reason."""
        if self.mark not in GRADED:
            problems = []
            if self.goals is not None:
                problems.append("only a graded line has a verdict")
            if self.note is None:
                problems.append("a line that grades nothing says why")
            return problems
        problems = []
        if self.option is None:
            problems.append(f"a {self.mark} mark grades an option")
        if self.goals is None:
            problems.append(f"a {self.mark} mark holds its verdict")
        elif VERDICT_MARKS[self.goals.verdict] is not self.mark:
            problems.append(
                f"a {self.mark} mark holds a {self.goals.verdict} verdict"
            )
        if self.note is not None:
            problems.append("a graded line needs no note")
        return problems

    @model_validator(mode="after")
    def _fits_its_mark(self) -> NarrativeMark:
        problems = self._verdict_problems()
        if self.mark is HindsightMark.NEUTRAL and self.note != (
            NO_STATE_CHANGE if self.option is None else KEEPS_EVERY_STATE
        ):
            problems.append(
                "a neutral line with no option changes no state, and one"
                " with an option keeps every state"
            )
        if self.mark is HindsightMark.BAD and self.note != BOUND_PUBLISHER:
            problems.append(
                "a bad line is a bound publisher's own deliberate publication"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self


__all__ = [
    "BOUND_PUBLISHER",
    "CHANCE_EVENT",
    "CONSENT_ONLY",
    "FORCED_BY_EXPLOIT",
    "GRADED",
    "KEEPS_EVERY_STATE",
    "NO_ADVICE",
    "NO_ADVISED_OPTION",
    "NO_KNOWN_PUBLISHER",
    "NO_STATE_CHANGE",
    "NO_STATED_PUBLISHER",
    "REGISTER_PROBLEM",
    "UNBOUND_PUBLISHER",
    "VERDICT_MARKS",
    "HindsightMark",
    "NarrativeMark",
    "advice_gap",
    "no_step",
]
