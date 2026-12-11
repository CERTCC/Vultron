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


"""One list of what a participant could do next: its open options and the
good practices that match (ADR-0235, SHD-06-010).

:func:`next_actions` merges a participant's options with the good practices
(:func:`~vultron.measure.action_rules.matching_practices`) that match a
vendor's position and that the participant's roles may take.  It only adds:
every option it is given stays in the list, in its order, and the good
practices follow (SHD-06-011).  An expectation is never listed: it checks an
option, and never adds or removes one.  An option entry carries what the
matching expectations assert under a premise the chance model leaves out,
taken as given with each premise in full words (ADR-0240, SHD-05-052).

:func:`participant_next_actions` reads both from a standing.  A vendor's good
practices read its own position; any other participant's read each vendor's
position, and each entry names the vendor it matched.  A view that judges the
options goal by goal passes its own options to :func:`next_actions`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.core.states.cs_invariants import CSEvent
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    AssertedGoal,
    AuthoredRule,
    Position,
    asserted_goals,
    case_positions,
    matching_practices,
)
from vultron.measure.advice.options import is_chance_option
from vultron.measure.standing import AllowedOption, StandingRecord
from vultron.primitives import NonEmptyString
from vultron.shadow.dashboard.view.labels import Row, actor_label, option_label

OPTION: Literal["option"] = "option"
"""The kind of an entry that is one of the participant's options."""

GOOD_PRACTICE: Literal["good practice"] = "good practice"
"""The kind of an entry that is a good practice."""

#: The caption above the list.
NEXT_ACTIONS_NOTE = (
    "What each participant could do next: its options, then the good"
    " practices that match a vendor's position and that its roles may take."
    " A good practice changes no state the chance model holds, such as"
    " monitoring for attacks. A good practice never removes an option from"
    " the list."
)

#: What the page says for a participant with nothing to do next.
NO_NEXT_ACTION = "None: no option is open and no good practice matches."


class NextAction(BaseModel):
    """One entry of a participant's list of next actions.

    Fields:
        kind: An option or a good practice.
        option: The option; set exactly for an option.
        practice: The good practice; set exactly for a good practice.
        vendor: The vendor whose position the good practice matched; set
            exactly for a good practice.
        asserted: What the expectations on the option assert, taken as given
            under premises the chance model leaves out; only an option has
            any (ADR-0240).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["option", "good practice"]
    option: AllowedOption | None = None
    practice: AuthoredRule | None = None
    vendor: NonEmptyString | None = None
    asserted: tuple[AssertedGoal, ...] = ()

    @model_validator(mode="after")
    def _one_of_its_kind(self) -> NextAction:
        is_option = self.kind == OPTION
        if is_option != (self.option is not None) or is_option == (
            self.practice is not None
        ):
            raise ValueError(
                "an option entry holds an option, a good practice entry a"
                " good practice, and neither holds both"
            )
        if (self.vendor is not None) != (self.practice is not None):
            raise ValueError(
                "a good practice entry names the vendor it matched, and only"
                " it does"
            )
        if self.asserted and not is_option:
            raise ValueError("only an option entry carries asserted goals")
        return self


def practice_entries(
    positions: Iterable[Position],
    roles: Iterable[CVDRole],
    practices: Sequence[AuthoredRule] | None = None,
    unobservable: frozenset[CSEvent] = frozenset(),
) -> tuple[NextAction, ...]:
    """The good practices that match each of *positions* and that *roles*
    may take, position by position, each in table order; a practice that
    reads an *unobservable* event is undecided and not listed (CRD-02-005).

    *practices* defaults to the authored table's.
    """
    held = frozenset(roles)
    return tuple(
        NextAction(kind=GOOD_PRACTICE, practice=rule, vendor=position.vendor)
        for position in positions
        for rule in matching_practices(position, held, practices, unobservable)
    )


def next_actions(
    options: Iterable[AllowedOption],
    practices: Iterable[NextAction],
    asserted: Mapping[str, tuple[AssertedGoal, ...]] | None = None,
) -> tuple[NextAction, ...]:
    """*options*, in order, then *practices*: one list (SHD-06-010).  Each
    option carries the goals *asserted* gives its name (SHD-05-052).

    Raises:
        ValueError: an entry of *practices* is not a good practice.
    """
    entries = tuple(practices)
    if any(e.kind != GOOD_PRACTICE for e in entries):
        raise ValueError("practices holds an entry that is not one")
    taken = asserted or {}
    return (
        *(
            NextAction(
                kind=OPTION, option=option, asserted=taken.get(option.name, ())
            )
            for option in options
        ),
        *entries,
    )


def _practice_positions(
    record: StandingRecord, participant: str
) -> tuple[Position, ...]:
    """The positions *participant*'s good practices read: its own, for a
    vendor, and else every vendor's."""
    positions = case_positions(record)
    own = tuple(p for p in positions if p.vendor == participant)
    return own if participant in record.vendors else positions


def participant_next_actions(
    record: StandingRecord,
    participant: str,
    practices: Sequence[AuthoredRule] | None = None,
) -> tuple[NextAction, ...]:
    """*participant*'s list of next actions in *record*: each option the
    record allows it, in the record's order, less the events no participant
    chooses (a public exploit, observed attacks), each with what the
    authored expectations on it assert (SHD-05-052), then each good practice of
    *practices*, by default the authored table's, that matches a position it
    reads and that its roles may take (SHD-06-010).

    A good practice that reads an event the case's source cannot observe is
    undecided there and not listed (CRD-02-005).  Empty for a participant the
    record does not hold, and for a record with a gap.
    """
    standing = record.for_participant(participant)
    if standing is None or record.case is None:
        return ()
    options = [
        s.option
        for s in record.options
        if s.option.participant == participant
        and not is_chance_option(s.option)
    ]
    positions = _practice_positions(record, participant)
    unobservable = record.case.unobservable
    return next_actions(
        options,
        practice_entries(
            positions, standing.cvd_roles, practices, unobservable
        ),
        {
            o.name: asserted_goals(
                o.name,
                positions,
                standing.cvd_roles,
                unobservable=unobservable,
            )
            for o in options
        },
    )


def next_action_row(entry: NextAction, names: Mapping[str, str]) -> Row:
    """*entry* as a row: its kind, the action, the vendor a good practice
    matched, and its reason or the option's move, followed by each goal
    the option's expectations assert, taken as given with its premises in
    full words."""
    if entry.option is not None:
        machine, label = option_label(entry.option)
        option = entry.option
        why = f"{option.source.name} → {option.destination.name}"
        taken = "".join(f"; {goal.label}" for goal in entry.asserted)
        return {
            "Kind": OPTION,
            "Action": f"{machine} {label}",
            "Vendor": "",
            "Why": why + taken,
        }
    assert entry.practice is not None, "a good practice entry"
    assert entry.vendor is not None, "a good practice names its vendor"
    return {
        "Kind": GOOD_PRACTICE,
        "Action": entry.practice.action_label,
        "Vendor": actor_label(entry.vendor, names),
        "Why": entry.practice.reason,
    }


def next_actions_label(name: str, entries: Sequence[NextAction]) -> str:
    """The heading of *name*'s list: its name and how many options and good
    practices it holds: ``Vendor (2 options, 3 good practices)``."""
    options = sum(e.kind == OPTION for e in entries)
    practices = len(entries) - options
    return (
        f"{name} ({options} option{'' if options == 1 else 's'},"
        f" {practices} good practice{'' if practices == 1 else 's'})"
    )


def next_action_rows(
    entries: Iterable[NextAction], names: Mapping[str, str]
) -> list[Row]:
    """Each of *entries* as a row, in order."""
    return [next_action_row(e, names) for e in entries]


__all__ = [
    "GOOD_PRACTICE",
    "NEXT_ACTIONS_NOTE",
    "NO_NEXT_ACTION",
    "OPTION",
    "NextAction",
    "next_action_row",
    "next_action_rows",
    "next_actions_label",
    "next_actions",
    "participant_next_actions",
    "practice_entries",
]
