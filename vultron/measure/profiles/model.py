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
"""A benchmark profile and its entries, as data (ADR-0239, CEH-11).

A :class:`Profile` is a named list of :class:`ProfileEntry` values.  Each
entry states its scope (what it judges: an :class:`OrderingCheck` over a
desideratum, a :class:`LimitCheck` on the interval between two kinds of
case event, or a :class:`PresenceByCloseCheck` that one event is in the
case by its close once another is; the role it applies to; and its
conditions), each :class:`Source` it rests on with that text's
:class:`LegalForce`, its limit, the clock it reads, and the
:class:`Assumption` values a case cannot check.  An entry that needs an event
no case holds names it with an :class:`UnrecordedEvent` and gives no
verdict, as does a limit whose sources set no number.

Every type here validates from plain data (``Profile.model_validate``), so a
new profile is a new value, never new code (CEH-11-002).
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
    Event,
    EventKind,
    desideratum_by_notation,
    sides,
)
from vultron.measure.history import (
    CaseEventKind,
    EventKind as RecordKind,
    IntervalClock,
)
from vultron.measure.standing import RECORDED_KINDS, recorded_kind
from vultron.primitives import NonEmptyString

type Limit = Annotated[
    timedelta,
    BeforeValidator(parse_duration),
    PlainSerializer(format_duration, return_type=str),
]
"""A bound on an interval: a non-negative duration, read and written in the
restricted ISO 8601 grammar, such as ``PT24H`` (DUR-01-001, DUR-05-002)."""


class LegalForce(StrEnum):
    """The legal force of the text an entry cites, in the terms of the law it
    comes from (ADR-0239)."""

    #: An article or an annex of the act, or of an act adopted under it.
    BINDING_PROVISION = "binding provision"
    #: A recital: it explains the provisions and binds no one.
    RECITAL = "recital"
    #: The Commission's reading of the act, which binds no one.
    COMMISSION_GUIDANCE = "Commission guidance"


class Source(BaseModel):
    """One text an entry rests on.

    Fields:
        citation: Where in the text, such as ``Article 14(2)(a)``.
        legal_force: That text's legal force.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    citation: NonEmptyString
    legal_force: LegalForce


type Proposal = Annotated[int, Field(gt=0)]
"""The number of the Vultron issue that proposes a missing fact."""


class UnrecordedEvent(BaseModel):
    """An event an entry needs that no case holds, such as a report to an
    authority (CEH-11-007).

    Fields:
        name: The event, in plain words, so a proposal can ask for it.
        proposal: The issue that proposes the case hold it, if any.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: NonEmptyString
    proposal: Proposal | None = None


class Assumption(BaseModel):
    """A fact an entry turns on that no case holds, so a verdict is read as
    if it were true, such as the vendor being a manufacturer under the law
    (CEH-11-009).

    Fields:
        name: The fact, in plain words.
        proposal: The issue that proposes the case hold it, if any.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: NonEmptyString
    proposal: Proposal | None = None


type End = EventKind | RecordKind | UnrecordedEvent
"""One end of a limit: an event a desideratum can order, another kind of
case event the history holds (such as ``fix_published``), or an event no
case holds."""


def _recordable(kind: EventKind) -> EventKind:
    """*kind*, when the case event history holds events of it."""
    if kind not in RECORDED_KINDS:
        raise ValueError(
            f"the case event history records no event of kind {kind}; "
            "name it as an unrecorded event instead"
        )
    return kind


class OrderingCheck(BaseModel):
    """An entry that judges an ordering desideratum: met when its first event
    comes before its second, by log order (CEH-11-004).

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
    def ends(self) -> tuple[Event, Event]:
        """The desideratum's two ordered events, first then second."""
        return _ordered_ends(self.ordered)

    @property
    def conditions(self) -> tuple[EventKind, ...]:
        """The events the desideratum's scope needs recorded, such as an
        embargo ending on its own terms for ``F_i ≺ ExOwn``."""
        return tuple(sorted(e.kind for e in self.ordered.query.given))


def _ordered_ends(desideratum: Desideratum) -> tuple[Event, Event]:
    """*desideratum*'s two ordered events, first then second.

    Raises:
        ValueError: Its left side is a group, or it orders several events
            first, which no entry judges.
    """
    before, after, _ = sides(desideratum)
    if len(before) != 1:
        raise ValueError(
            f"{desideratum.notation} orders {len(before)} events first, not one"
        )
    return before[0], after


def _ordered_kinds(desideratum: Desideratum) -> tuple[EventKind, ...]:
    """The kinds *desideratum* reads: its two ordered events, then its
    scope's.

    Raises:
        ValueError: Its left side is a group, which no entry judges.
    """
    before, after = _ordered_ends(desideratum)
    given = (event.kind for event in desideratum.query.given)
    return (before.kind, after.kind, *given)


class LimitCheck(BaseModel):
    """An entry that judges the signed interval from *start* to *end*
    against a lower bound, an upper bound or both (CEH-11-003).  With
    neither, its sources set no number, and the entry gives no verdict
    (CEH-11-010).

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
        """Refuse an ordered kind the history never holds, which must be
        named as an unrecorded event instead."""
        if isinstance(value, EventKind):
            return _recordable(value)
        return value

    @model_validator(mode="after")
    def _a_real_limit(self) -> LimitCheck:
        """Refuse bounds that admit nothing, or one event at both ends."""
        problems: list[str] = []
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
    def bounded(self) -> bool:
        """Whether the limit has a number to judge by: a lower bound, an
        upper bound or both."""
        return self.at_least is not None or self.at_most is not None

    @property
    def unrecorded(self) -> tuple[UnrecordedEvent, ...]:
        """Each end no case holds."""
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


class PresenceByCloseCheck(BaseModel):
    """An entry that judges whether, once *once* is recorded for the
    participant, *then* is on the record by the case's close, in either
    order (CEH-11-011).  Unlike an ordering, a close with *once* recorded
    and *then* not is a miss.

    Fields:
        once: The event that brings the obligation, such as the vendor's
            fix being ready.
        then: The event that must be on the record by the close, such as
            the fix being published.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal["presence_by_close"] = "presence_by_close"
    once: EventKind | RecordKind
    then: EventKind | RecordKind

    @field_validator("once", "then")
    @classmethod
    def _recorded(
        cls, value: EventKind | RecordKind
    ) -> EventKind | RecordKind:
        """Refuse an ordered kind the history never holds."""
        if isinstance(value, EventKind):
            return _recordable(value)
        return value

    @model_validator(mode="after")
    def _two_kinds(self) -> PresenceByCloseCheck:
        """Refuse one kind of recorded event at both ends."""
        if _one_recorded_kind(self.once, self.then):
            raise ValueError(
                "a presence-by-close check reads two different kinds of recorded event"
            )
        return self


def history_kind(end: EventKind | RecordKind) -> CaseEventKind:
    """The kind of case event *end* reads as in the history."""
    if isinstance(end, EventKind):
        return recorded_kind(end)
    return end


def _one_recorded_kind(start: End, end: End) -> bool:
    """Whether *start* and *end* read as one kind of recorded event, as two
    causes of embargo exit do, which no interval can run between."""
    if isinstance(start, UnrecordedEvent) or isinstance(end, UnrecordedEvent):
        return False
    return history_kind(start) == history_kind(end)


type Check = Annotated[
    OrderingCheck | LimitCheck | PresenceByCloseCheck,
    Field(discriminator="type"),
]
"""What an entry judges."""


class ProfileEntry(BaseModel):
    """One rule of a profile, from one or more texts (ADR-0239).

    Fields:
        key: The entry's name, unique in its profile.
        summary: What the entry asks for, in plain words.
        role: The CVD role the entry applies to; a participant that does
            not hold it has no case to answer.
        sources: Each text the entry rests on, with its legal force.
        reading: ``True`` when no source states the ordering or limit the
            entry judges, so linking them is the profile's own reading.
        check: What the entry judges; ``None`` when no limit or ordering
            over case events states it, so it names its events in
            *unrecorded* alone.
        conditions: Events that must be in the case for the entry to apply,
            besides those its desideratum's scope needs.
        unrecorded: Events no case holds that the entry needs, besides the
            ends of its limit.
        assumes: Facts the entry turns on that no case holds; a verdict is
            read as if each were true (CEH-11-009).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: NonEmptyString
    summary: NonEmptyString
    role: CVDRole
    sources: tuple[Source, ...] = Field(min_length=1)
    reading: bool = False
    check: Check | None = None
    conditions: tuple[EventKind, ...] = ()
    unrecorded: tuple[UnrecordedEvent, ...] = ()
    assumes: tuple[Assumption, ...] = ()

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
                "events no case holds that it needs"
            )
        return self

    @property
    def unlimited(self) -> bool:
        """Whether the entry limits an interval its sources set no number
        for, so it gives no verdict (CEH-11-010)."""
        return isinstance(self.check, LimitCheck) and not self.check.bounded

    @property
    def needs(self) -> tuple[UnrecordedEvent, ...]:
        """Every event the entry needs that no case holds, once each: the
        unrecorded ends of its limit, then :attr:`unrecorded`
        (CEH-11-007)."""
        ends = (
            self.check.unrecorded if isinstance(self.check, LimitCheck) else ()
        )
        return tuple(dict.fromkeys((*ends, *self.unrecorded)))

    @property
    def all_conditions(self) -> tuple[EventKind, ...]:
        """Every event that must be in the case for the entry to apply: its
        own :attr:`conditions`, then its desideratum's scope."""
        given = (
            self.check.conditions
            if isinstance(self.check, OrderingCheck)
            else ()
        )
        return tuple(dict.fromkeys((*self.conditions, *given)))


class Profile(BaseModel):
    """A benchmark profile: a named list of rules from one source over case
    events (ADR-0239).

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
    "Assumption",
    "PresenceByCloseCheck",
    "Check",
    "End",
    "LegalForce",
    "Limit",
    "LimitCheck",
    "OrderingCheck",
    "Profile",
    "ProfileEntry",
    "Proposal",
    "Source",
    "UnrecordedEvent",
    "history_kind",
]
