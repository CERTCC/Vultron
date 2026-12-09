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
"""A duty profile and its entries, as data (ADR-0239, CEH-10).

A :class:`Profile` is a named list of :class:`ProfileEntry` values.  Each
entry states its scope (an :class:`OrderingCheck` over a desideratum or a
:class:`LimitCheck` on the interval between two kinds of case event, the
role it applies to, and its conditions), its :class:`Strength`, its limit,
the clock it reads and its citation.  An entry that needs an event no case
records names it with an :class:`UnrecordedEvent` and gives no verdict.

Every type here validates from plain data (``Profile.model_validate``), so a
new profile is a new value, never new code (CEH-10-002).
"""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

from vultron.core.models._helpers import format_duration, parse_duration
from vultron.enums.roles import CVDRole
from vultron.measure.baselines import (
    Desideratum,
    EventKind,
    desideratum_by_notation,
)
from vultron.measure.history import IntervalClock
from vultron.measure.standing import RECORDED_KINDS, recorded_kind
from vultron.primitives import NonEmptyString

type Limit = Annotated[
    timedelta,
    BeforeValidator(parse_duration),
    PlainSerializer(format_duration, return_type=str),
]
"""A bound on an interval: a non-negative duration, read and written in the
restricted ISO 8601 grammar, such as ``PT24H`` (DUR-01-001, DUR-05-002)."""


class Strength(StrEnum):
    """How strongly an entry's source asks for it (ADR-0239)."""

    #: From the source's enacted text: in the CRA, an article or an annex.
    DUTY = "duty"
    #: From its explanatory text: in the CRA, a recital.
    EXPECTATION = "expectation"


class UnrecordedEvent(BaseModel):
    """An event an entry needs that no case records, such as a report to an
    authority (CEH-10-007).

    Fields:
        name: The event, in plain words, so a proposal can ask for it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: NonEmptyString


type End = EventKind | UnrecordedEvent
"""One end of a limit: a kind of case event, or an event no case records."""


def _recordable(kind: EventKind) -> EventKind:
    """*kind*, when the case event history records events of it."""
    if kind not in RECORDED_KINDS:
        raise ValueError(
            f"the case event history records no event of kind {kind}; "
            "name it as an unrecorded event instead"
        )
    return kind


class OrderingCheck(BaseModel):
    """An entry that judges an ordering desideratum: met when its first event
    comes before its second, by log order (CEH-10-004).

    Fields:
        desideratum: The desideratum, as the Measuring CVD pages print it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal["ordering"] = "ordering"
    desideratum: NonEmptyString

    @field_validator("desideratum")
    @classmethod
    def _in_the_catalog(cls, value: str) -> str:
        """Refuse a notation no catalogued desideratum prints as."""
        for kind in _ordered_kinds(desideratum_by_notation(value)):
            _recordable(kind)
        return value

    @property
    def ordered(self) -> Desideratum:
        """The catalogued desideratum this entry judges."""
        return desideratum_by_notation(self.desideratum)

    @property
    def conditions(self) -> tuple[EventKind, ...]:
        """The events the desideratum's scope needs recorded, such as an
        embargo ending on its own terms for ``F_i ≺ ExOwn``."""
        return tuple(sorted(e.kind for e in self.ordered.query.given))


def _ordered_kinds(desideratum: Desideratum) -> tuple[EventKind, ...]:
    (ordering,) = desideratum.query.orderings
    given = (event.kind for event in desideratum.query.given)
    return (ordering.before.kind, ordering.after.kind, *given)


class LimitCheck(BaseModel):
    """An entry that judges the signed interval from *start* to *end*
    against a lower bound, an upper bound or both (CEH-10-003).

    Fields:
        start: The event the interval runs from.
        end: The event it runs to.
        at_least: The shortest the interval may be; ``None`` for no lower
            bound.
        at_most: The longest it may be; ``None`` for no upper bound.
        clock: Which of an event's two times the interval reads
            (CEH-03-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal["limit"] = "limit"
    start: End
    end: End
    at_least: Limit | None = None
    at_most: Limit | None = None
    clock: IntervalClock = IntervalClock.COMMITTED

    @field_validator("start", "end")
    @classmethod
    def _recorded_or_named(cls, value: End) -> End:
        """Refuse a kind the history never records, which must be named as
        an unrecorded event instead."""
        if isinstance(value, EventKind):
            return _recordable(value)
        return value

    @model_validator(mode="after")
    def _a_real_limit(self) -> LimitCheck:
        """Refuse a limit with no bound, bounds that admit nothing, or one
        event at both ends."""
        problems: list[str] = []
        if self.at_least is None and self.at_most is None:
            problems.append(
                "a limit needs a lower bound, an upper bound or both"
            )
        if (
            self.at_least is not None
            and self.at_most is not None
            and self.at_least > self.at_most
        ):
            problems.append("the lower bound is above the upper bound")
        if self.start == self.end or _one_recorded_kind(self.start, self.end):
            problems.append(
                "a limit runs between two different kinds of recorded event"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def unrecorded(self) -> tuple[UnrecordedEvent, ...]:
        """Each end no case records."""
        return tuple(
            end
            for end in (self.start, self.end)
            if isinstance(end, UnrecordedEvent)
        )

    def within(self, length: timedelta) -> bool:
        """Whether an interval of *length* meets both bounds; a length
        exactly at a bound meets it."""
        if self.at_least is not None and length < self.at_least:
            return False
        return self.at_most is None or length <= self.at_most


def _one_recorded_kind(start: End, end: End) -> bool:
    """Whether *start* and *end* read as one kind of recorded event, as two
    causes of embargo exit do, which no interval can run between."""
    if isinstance(start, UnrecordedEvent) or isinstance(end, UnrecordedEvent):
        return False
    return recorded_kind(start) == recorded_kind(end)


type Check = Annotated[OrderingCheck | LimitCheck, Field(discriminator="type")]
"""What an entry judges."""


class ProfileEntry(BaseModel):
    """One duty or expectation of a profile (ADR-0239).

    Fields:
        key: The entry's name, unique in its profile.
        summary: What the entry asks for, in plain words.
        role: The CVD role the entry applies to; a participant that does
            not hold it has no case to answer.
        strength: A duty or an expectation.
        citation: Where in the profile's source the entry comes from.
        check: What the entry judges; ``None`` when no limit or ordering
            over case events states it, so it names its events in
            *unrecorded* alone.
        conditions: Events that must be recorded for the entry to apply,
            besides those its desideratum's scope needs.
        unrecorded: Events no case records that the entry needs, besides
            the ends of its limit.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: NonEmptyString
    summary: NonEmptyString
    role: CVDRole
    strength: Strength
    citation: NonEmptyString
    check: Check | None = None
    conditions: tuple[EventKind, ...] = ()
    unrecorded: tuple[UnrecordedEvent, ...] = ()

    @field_validator("conditions")
    @classmethod
    def _conditions_recorded(
        cls, value: tuple[EventKind, ...]
    ) -> tuple[EventKind, ...]:
        """Refuse a condition the history never records."""
        for kind in value:
            _recordable(kind)
        return value

    @model_validator(mode="after")
    def _judges_or_names_what_it_needs(self) -> ProfileEntry:
        """Refuse an entry that neither judges anything nor names the
        events it needs."""
        if self.check is None and not self.unrecorded:
            raise ValueError(
                f"entry {self.key} has no check, so it must name the "
                "events no case records that it needs"
            )
        return self

    @property
    def needs(self) -> tuple[UnrecordedEvent, ...]:
        """Every event the entry needs that no case records, once each: the
        unrecorded ends of its limit, then :attr:`unrecorded`
        (CEH-10-007)."""
        ends = (
            self.check.unrecorded if isinstance(self.check, LimitCheck) else ()
        )
        return tuple(dict.fromkeys((*ends, *self.unrecorded)))

    @property
    def all_conditions(self) -> tuple[EventKind, ...]:
        """Every event that must be recorded for the entry to apply: its
        own :attr:`conditions`, then its desideratum's scope."""
        given = (
            self.check.conditions
            if isinstance(self.check, OrderingCheck)
            else ()
        )
        return tuple(dict.fromkeys((*self.conditions, *given)))


class Profile(BaseModel):
    """A named list of duties and expectations over case events
    (ADR-0239).

    Fields:
        key: The profile's name.
        title: Its title, in plain words.
        source: The text its entries cite.
        entries: Its entries, in the order its pages list them.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: NonEmptyString
    title: NonEmptyString
    source: NonEmptyString
    entries: tuple[ProfileEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _keys_unique(self) -> Profile:
        """Refuse two entries with one key."""
        keys = [entry.key for entry in self.entries]
        twice = sorted({key for key in keys if keys.count(key) > 1})
        if twice:
            raise ValueError(f"entry keys appear twice: {', '.join(twice)}")
        return self

    def entry(self, key: str) -> ProfileEntry:
        """The entry named *key*.

        Raises:
            KeyError: No entry is named *key*.
        """
        for entry in self.entries:
            if entry.key == key:
                return entry
        raise KeyError(f"profile {self.key} has no entry {key}")


__all__ = [
    "Check",
    "End",
    "Limit",
    "LimitCheck",
    "OrderingCheck",
    "Profile",
    "ProfileEntry",
    "Strength",
    "UnrecordedEvent",
]
