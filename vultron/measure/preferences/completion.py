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

"""Each report closure judged against the closer's completion events (ADR-0229).

A close breaks the completion goal when one of the closer's completion
events comes after it.  Only the events the history contains, or that a
recorded event implies (a fix implies its vendor's awareness), count: one
that never occurs, or has not occurred yet, breaks nothing, and a report
never closed breaks nothing.  An event in the closer's close entry ties with the
close and does not break it (CEH-10-001).

The completion events of a closer follow its roles at the close
(:data:`ROLE_COMPLETION`), and a closer with several roles takes the union.
Every closer also has the exit of the embargo in force at its close, and
the case's first published mitigation and first published detection when
it published them: the history emits only the first of each
(CEH-04-030).  The publisher of a defensive fact is the actor its
reference states in ``attributedTo``
(:attr:`~vultron.measure.history.CaseEvent.published_by`, CEH-04-035,
CM-05-030), never the participant that offered the reference.  A
published fix is the case's: the history emits one per case, and its patch
reference states no vendor whose fix it is, so it counts for every
vendor.  Like every completion event, a
publication that never occurs breaks nothing (ADR-0229).  The
Case Owner's close is not judged: nothing is recorded after a full close
(CM-23-013), so it is a conformance ordering.  A participant whose only role
is CASE_MANAGER closes as part of that full close, and is not judged either.

The history is read as the scoring places its events (CEH-10-003):

* public awareness comes no later than a public exploit, which brings it
  in the same write (CSB-13-001);
* an embargo ends at its recorded exit, or at the first public awareness,
  public exploit or observed attacks while it is in force, which leave no
  room for it (CSB-18-002 to CSB-18-004), whichever comes first.  A
  revision continues the embargo it replaces.

A later case state implies the earlier ones it needs, observed or not: a
fix ready implies that its vendor was aware (:data:`_IMPLIED`), so the
awareness is read at the fix's entry unless the history records it
earlier.  A deployment implies a fix, but not whose, since a Deployer
deploys a vendor's fix, so the judgment draws no implication from it.

A vendor's own deployment counts only when it also holds the Deployer
role: the history records a deployment only for a participant that holds
that role or none (CEH-04-004).

For the vendor, the goal is also two desiderata of the case-advice list
(:data:`~vultron.measure.baselines.VENDOR_OWN_COMPLETION`, or
:data:`~vultron.measure.baselines.DEPLOYER_OWN_COMPLETION` for a vendor
that also deploys, and
:data:`~vultron.measure.baselines.PUBLIC_COMPLETION`); this reading judges
every close the history records, for any closer but the Case Owner.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field, computed_field

from vultron.core.states.cs_invariants import CSEvent
from vultron.enums.roles import CVDRole
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    EventKind,
    is_owner_or_relay,
    roles_at,
)
from vultron.primitives import NonEmptyString

_K = EventKind


class CompletionEventKind(StrEnum):
    """The kinds of completion event a close is judged against (ADR-0229)."""

    #: A vendor's fix is ready (``F``).
    FIX_READY = "fix_ready"
    #: A participant deploys the fix (``D``).
    DEPLOYED = "deployed"
    #: A vendor becomes aware of the vul (``V``).
    VENDOR_AWARE = "vendor_aware"
    #: The public becomes aware of the vul (``P``).
    PUBLIC_AWARENESS = "public_awareness"
    #: The embargo in force at the close ends.
    EMBARGO_EXIT = "embargo_exit"
    #: The vul and a fix for it are both public (``Fpub``).
    FIX_PUBLISHED = "fix_published"
    #: A mitigation is first public (``Mpub``).
    MITIGATION_PUBLISHED = "mitigation_published"
    #: A detection is first public (``Dtpub``).
    DETECTION_PUBLISHED = "detection_published"


class Whose(StrEnum):
    """Whose events of a completion kind count.

    A participant-scoped kind is read for its participant; a published
    mitigation or detection, for the publisher its reference states
    (:attr:`~vultron.measure.history.CaseEvent.published_by`).  A
    case event no participant owns counts for every closer that holds it.
    """

    #: The closer's own.
    OWN = "own"
    #: Every participant's.
    EVERY = "every"


#: The participant-scoped completion events each role adds, and whose.
#: The case's events, public awareness and the embargo exit, are in
#: :data:`_CASE_COMPLETION`.  ``notes/case-completion.md`` § "Completion
#: Sets" gives the sets; extend this table to add an event.
ROLE_COMPLETION: Mapping[str, frozenset[tuple[CompletionEventKind, Whose]]] = (
    MappingProxyType(
        {
            CVDRole.VENDOR.name: frozenset(
                {
                    (CompletionEventKind.FIX_READY, Whose.OWN),
                    (CompletionEventKind.FIX_PUBLISHED, Whose.EVERY),
                    (CompletionEventKind.PUBLIC_AWARENESS, Whose.EVERY),
                }
            ),
            CVDRole.DEPLOYER.name: frozenset(
                {(CompletionEventKind.DEPLOYED, Whose.OWN)}
            ),
            CVDRole.REPORTER.name: frozenset(
                {
                    (CompletionEventKind.VENDOR_AWARE, Whose.EVERY),
                    (CompletionEventKind.PUBLIC_AWARENESS, Whose.EVERY),
                }
            ),
            CVDRole.COORDINATOR.name: frozenset(
                {
                    (CompletionEventKind.FIX_READY, Whose.EVERY),
                    (CompletionEventKind.DEPLOYED, Whose.EVERY),
                    (CompletionEventKind.VENDOR_AWARE, Whose.EVERY),
                    (CompletionEventKind.PUBLIC_AWARENESS, Whose.EVERY),
                    (CompletionEventKind.FIX_PUBLISHED, Whose.EVERY),
                    (CompletionEventKind.MITIGATION_PUBLISHED, Whose.EVERY),
                    (CompletionEventKind.DETECTION_PUBLISHED, Whose.EVERY),
                }
            ),
        }
    )
)

#: The completion events of every closer, whatever its roles: the embargo
#: exit, and the case's first published mitigation and detection when it
#: published them.
_EVERY_CLOSER: frozenset[tuple[CompletionEventKind, Whose]] = frozenset(
    {
        (CompletionEventKind.EMBARGO_EXIT, Whose.EVERY),
        (CompletionEventKind.MITIGATION_PUBLISHED, Whose.OWN),
        (CompletionEventKind.DETECTION_PUBLISHED, Whose.OWN),
    }
)

#: The defensive fact each publication completion kind reads.
_PUBLISHED_KIND: Mapping[CompletionEventKind, EventKind] = MappingProxyType(
    {
        CompletionEventKind.FIX_PUBLISHED: _K.FIX_PUBLISHED,
        CompletionEventKind.MITIGATION_PUBLISHED: _K.MITIGATION_PUBLISHED,
        CompletionEventKind.DETECTION_PUBLISHED: _K.DETECTION_PUBLISHED,
    }
)

#: The case-state event each participant-scoped completion kind reads.
_CS_KIND: Mapping[CompletionEventKind, CSEvent] = MappingProxyType(
    {
        CompletionEventKind.FIX_READY: CSEvent.F,
        CompletionEventKind.DEPLOYED: CSEvent.D,
        CompletionEventKind.VENDOR_AWARE: CSEvent.V,
    }
)

_THREAT_SIGNALS = frozenset({CSEvent.P, CSEvent.X, CSEvent.A})

_PUBLISHED_FACTS = frozenset(_PUBLISHED_KIND.values())

#: The earlier case states of the same participant that each case-state
#: event implies happened, observed or not: only a vendor's fix is ready.
_IMPLIED: Mapping[CSEvent, tuple[CSEvent, ...]] = MappingProxyType(
    {CSEvent.F: (CSEvent.V,)}
)


class CompletionBreak(BaseModel):
    """One completion event that came after a close.

    Fields:
        kind: The completion event.
        event: The history event it is read at: the event itself, or, for
            public awareness, the public exploit that brings it, for a
            vendor's awareness the history does not record earlier, that
            vendor's fix ready, and, for the embargo exit, the recorded exit
            or the public-state event that ends the embargo.
        participant: The participant the event belongs to: for a
            published mitigation or detection, the publisher its reference
            states (``published_by``, CEH-04-035), when it states one.  ``None`` for the
            case's public awareness, embargo exit and published fix.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: CompletionEventKind
    event: CaseEvent
    participant: NonEmptyString | None = None


class CloseCompletion(BaseModel):
    """One report closure judged against the closer's completion events.

    Fields:
        participant: The closer.
        roles: Its case roles at the close; the union of their completion
            sets, with the embargo exit, is what the close is judged
            against.
        close: The closer's first report-closure event.
        breaks: Each completion event after the close, in history order;
            empty when the close breaks nothing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    roles: tuple[NonEmptyString, ...] = ()
    close: CaseEvent
    breaks: list[CompletionBreak] = Field(default_factory=list)

    @computed_field
    @property
    def breaks_goal(self) -> bool:
        """Whether a completion event came after the close."""
        return bool(self.breaks)


def completion_kinds(
    roles: tuple[str, ...],
) -> frozenset[tuple[CompletionEventKind, Whose]]:
    """The completion events a closer holding *roles* is judged against: the
    union of its roles' sets, with the embargo exit and the case's first
    published mitigation and detection when it published them, which every
    closer has.  A kind held both as the closer's own and as every
    participant's is held once, as every participant's."""
    found = set(_EVERY_CLOSER)
    for role in roles:
        found |= ROLE_COMPLETION.get(role, frozenset())
    return frozenset(
        (kind, whose)
        for kind, whose in found
        if whose is Whose.EVERY or (kind, Whose.EVERY) not in found
    )


@dataclass
class _Embargo:
    """An embargo in force and the event that ended it, once one has."""

    embargo_id: str
    end: CaseEvent | None = None


@dataclass
class _CaseReading:
    """The case's events, read once: where each completion event first
    occurs, and the embargo in force after each entry."""

    #: Each participant's first event of each case-state kind.
    own: dict[tuple[str, CSEvent], CaseEvent] = field(default_factory=dict)
    #: The first public awareness, placed no later than a public exploit.
    public: CaseEvent | None = None
    #: The first event of each published defensive fact (CEH-04-030,
    #: CEH-04-031).
    published: dict[EventKind, CaseEvent] = field(default_factory=dict)
    #: Each embargo that was in force, by start, with how it ended.
    embargoes: list[tuple[int, _Embargo]] = field(default_factory=list)
    #: The public-state signals seen so far.
    _signals: set[CSEvent] = field(default_factory=set)
    #: The embargo in force after the last event read.
    _in_force: _Embargo | None = None

    def in_force_at(self, log_index: int) -> _Embargo | None:
        """The embargo in force after the entry *log_index*, or ``None``."""
        for start, embargo in reversed(self.embargoes):
            if start > log_index:
                continue
            ended = embargo.end is not None and (
                embargo.end.log_index <= log_index
            )
            return None if ended else embargo
        return None

    def read(self, event: CaseEvent) -> None:
        """Take *event* into the reading."""
        kind = event.kind
        if event.participant is not None:
            if isinstance(kind, CSEvent):
                for state in (kind, *_IMPLIED.get(kind, ())):
                    self.own.setdefault((event.participant, state), event)
        elif isinstance(kind, EventKind) and kind in _PUBLISHED_FACTS:
            self.published.setdefault(kind, event)
        elif kind in _THREAT_SIGNALS:
            self._signal(event, CSEvent(kind))
        elif kind is _K.EMBARGO_START:
            self._start(event)
        elif kind is _K.EMBARGO_EXIT:
            self._end(event, event.embargo_id)

    def _signal(self, event: CaseEvent, signal: CSEvent) -> None:
        """A public-state signal: public awareness, placed no later than a
        public exploit, and the end of any embargo in force."""
        self._signals.add(signal)
        if signal is not CSEvent.A and self.public is None:
            self.public = event
        if self._in_force is not None:
            self._end(event, self._in_force.embargo_id)

    def _start(self, event: CaseEvent) -> None:
        """An embargo start: a new embargo, or a revision continuing the
        one in force.  None is in force beside a public signal.  A start
        always names its embargo (CaseEvent validates it); the ``None``
        test only narrows the type."""
        if event.embargo_id is None or self._signals:
            return
        in_force = self._in_force
        if in_force is not None and (
            event.replaces_embargo_id == in_force.embargo_id
        ):
            in_force.embargo_id = event.embargo_id
            return
        self._in_force = _Embargo(event.embargo_id)
        self.embargoes.append((event.log_index, self._in_force))

    def _end(self, event: CaseEvent, embargo_id: str | None) -> None:
        """The end of *embargo_id*, when it is the embargo in force."""
        in_force = self._in_force
        if in_force is not None and embargo_id == in_force.embargo_id:
            in_force.end = event
            self._in_force = None


def _read_case(history: CaseEventHistory) -> _CaseReading:
    reading = _CaseReading()
    for event in history.events:
        reading.read(event)
    return reading


def _occurrences(
    reading: _CaseReading,
    closer: str,
    kinds: frozenset[tuple[CompletionEventKind, Whose]],
    close: CaseEvent,
) -> Iterator[CompletionBreak]:
    """Each completion event of *kinds*, for *closer*, wherever it occurs."""
    for kind, whose in kinds:
        cs_kind = _CS_KIND.get(kind)
        if cs_kind is not None:
            for (participant, recorded), event in reading.own.items():
                if recorded is cs_kind and (
                    whose is Whose.EVERY or participant == closer
                ):
                    yield CompletionBreak(
                        kind=kind, event=event, participant=participant
                    )
        elif kind is CompletionEventKind.PUBLIC_AWARENESS:
            if reading.public is not None:
                yield CompletionBreak(kind=kind, event=reading.public)
        elif (fact := _PUBLISHED_KIND.get(kind)) is not None:
            yield from _publication(reading, closer, kind, whose, fact)
        else:
            embargo = reading.in_force_at(close.log_index)
            if embargo is not None and embargo.end is not None:
                yield CompletionBreak(kind=kind, event=embargo.end)


def _publication(
    reading: _CaseReading,
    closer: str,
    kind: CompletionEventKind,
    whose: Whose,
    fact: EventKind,
) -> Iterator[CompletionBreak]:
    """The case's first *fact*, when it counts for *closer*.

    A published fix is the case's: the history emits one per case, and its
    patch reference states no vendor whose fix it is, so it counts for
    every closer holding it.  A published mitigation or detection is its
    publisher's, the actor its reference states (CEH-04-035):
    :attr:`Whose.OWN` counts it only for that participant, and a publisher
    outside the case is no closer's own.
    """
    event = reading.published.get(fact)
    if event is None:
        return
    publisher = (
        None
        if kind is CompletionEventKind.FIX_PUBLISHED
        else event.published_by
    )
    if whose is Whose.OWN and publisher != closer:
        return
    yield CompletionBreak(kind=kind, event=event, participant=publisher)


def close_completions(history: CaseEventHistory) -> list[CloseCompletion]:
    """Each judged report closure *history* records, in history order.

    Every participant's first report closure is judged, but the Case
    Owner's and a CASE_MANAGER-only participant's (see the module
    docstring).  Read-only.
    """
    reading = _read_case(history)
    judged: list[CloseCompletion] = []
    closed: set[str] = set()
    for close in history.of_kind(_K.REPORT_CLOSED):
        closer = close.participant
        if closer is None or closer in closed:
            continue
        closed.add(closer)
        record = roles_at(history.participant_roles, close.log_index).get(
            closer
        )
        roles = () if record is None else record.roles
        if is_owner_or_relay(roles):
            continue
        kinds = completion_kinds(roles)
        breaks = sorted(
            (
                found
                for found in _occurrences(reading, closer, kinds, close)
                if found.event.log_index > close.log_index
            ),
            key=lambda b: (b.event.log_index, b.kind, b.participant or ""),
        )
        judged.append(
            CloseCompletion(
                participant=closer, roles=roles, close=close, breaks=breaks
            )
        )
    return judged


__all__ = [
    "ROLE_COMPLETION",
    "CloseCompletion",
    "CompletionBreak",
    "CompletionEventKind",
    "Whose",
    "close_completions",
    "completion_kinds",
]
