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
"""Who controls each event, and what an in-play desideratum still needs
(SHD-03-012).

:func:`controller` says who controls an event of the case's joint model:
one vendor, the coordinator, or nobody; :func:`option_controller` says who
controls an option, a participant's answer to its own embargo Invite
included, which only that participant gives.  :func:`needed_events` lists, for a
desideratum an option leaves in play, the events still needed to meet it,
each with its controller, and for an Invite goal its invitee's answer
(:func:`invite_needed`); the members of a group on the left are listed as
alternatives, any one of which meets it (CEH-10-002).  :class:`Ask` is an
"ask that participant to take that action" entry; :mod:`.judgment` builds
the asks from the needed events.  It writes nothing (CEH-01-002).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from vultron.measure.advice.invite_goals import (
    INVITE_ANSWERED,
    INVITE_TIMED_OUT,
    GoalEvent,
    GoalKey,
    InviteEvent,
    InviteGoal,
)
from vultron.measure.advice.options import CHANCE_EVENTS, Option
from vultron.measure.baselines import Event, EventKind
from vultron.measure.baselines.values import CasePrefix
from vultron.measure.standing import PECOption


class ControllerKind(StrEnum):
    """The three kinds of controller of an event (SHD-03-012)."""

    #: A vendor's own report handling, fix and deployment.
    VENDOR = "vendor"
    #: A step the case's coordinator takes: a notice to a vendor,
    #: publication, or a step of the embargo.
    COORDINATOR = "coordinator"
    #: An event that no participant chooses (:data:`.CHANCE_EVENTS`).
    NOBODY = "nobody"
    #: One participant's answer to its own embargo Invite: only that
    #: participant gives it (#6677).
    PARTICIPANT = "participant"


@dataclass(frozen=True)
class Controller:
    """Who controls an event: one vendor, the coordinator, one participant's
    own consent answer, or nobody.

    *vendor* is set exactly for a vendor, numbered as in
    :attr:`.JointState.vendors`, and *participant* exactly for one
    participant's own answer.
    """

    kind: ControllerKind
    vendor: int | None = None
    participant: str | None = None

    def __post_init__(self) -> None:
        """Refuse a vendor number on any controller but a vendor, and a
        participant on any but a participant's own (ARCH-10-001).

        Raises:
            ValueError: a vendor has no number of 1 up, a participant's own
                controller names no participant, or another controller has
                either.
        """
        problems: list[str] = []
        if self.kind is ControllerKind.VENDOR:
            if self.vendor is None or self.vendor < 1:
                problems.append("a vendor controller names its vendor from 1")
        elif self.vendor is not None:
            problems.append(f"the {self.kind} names no vendor")
        if self.kind is ControllerKind.PARTICIPANT:
            if not self.participant:
                problems.append("a participant's controller names it")
        elif self.participant is not None:
            problems.append(f"the {self.kind} names no participant")
        if problems:
            raise ValueError("; ".join(problems))

    @property
    def is_participant(self) -> bool:
        """Whether a participant controls the event, so it can be asked."""
        return self.kind is not ControllerKind.NOBODY

    def __str__(self) -> str:
        if self.participant is not None:
            return self.participant
        if self.vendor is None:
            return self.kind.value
        return f"{self.kind.value} {self.vendor}"


COORDINATOR = Controller(ControllerKind.COORDINATOR)
"""The case's coordinator."""

NOBODY = Controller(ControllerKind.NOBODY)
"""No participant: a chance event."""

type Viewer = Controller | frozenset[Controller]
"""The participant whose view it is, by the controllers it holds: one, or
several for a participant that holds more than one, such as a vendor that
coordinates its own case."""


def holds(viewer: Viewer | None, held: Controller) -> bool:
    """Whether *viewer* holds *held*; the whole case's view, ``None``, holds
    every controller."""
    if viewer is None:
        return True
    if isinstance(viewer, Controller):
        return viewer == held
    return held in viewer


def vendor_controller(number: int) -> Controller:
    """Vendor *number*, numbered as in :attr:`.JointState.vendors`."""
    return Controller(ControllerKind.VENDOR, number)


def participant_controller(participant: str) -> Controller:
    """*participant*'s own controller: its answers to its embargo Invites."""
    return Controller(ControllerKind.PARTICIPANT, participant=participant)


def option_controller(option: Option) -> Controller:
    """Who controls *option*: its joint event's controller
    (:func:`controller`), or the answering participant for a consent
    answer."""
    if isinstance(option, PECOption):
        return participant_controller(option.participant)
    return controller(option.event)


def controller(event: Event) -> Controller:
    """Who controls *event* in the case's joint model.

    Nobody controls a chance event.  A vendor controls its own events but
    its notice, ``V``, which reaches it from the coordinator; the
    coordinator controls publication and every embargo step.
    """
    if event.kind in CHANCE_EVENTS:
        return NOBODY
    if event.vendor is not None and event.kind is not EventKind.V:
        return vendor_controller(event.vendor)
    return COORDINATOR


class Concern(StrEnum):
    """Who controls a needed event, as the participant in view sees it."""

    IN_VIEW = "the participant in view"
    OTHER = "another participant"
    NOBODY = "nobody"


class NeededEvent(NamedTuple):
    """One event an in-play desideratum still needs, to be met.

    When the desideratum's left side is a group, each member is one
    ``NeededEvent``, and the entries that share a ``goal`` and ``ahead_of``
    are alternatives: any one of them happening meets it (CEH-10-002).

    Fields:
        goal: The desideratum and its vendor, or the Invite and its
            invitee.
        event: The event that has to happen, or one alternative to it.
        ahead_of: The event it has to happen before.
        controller: Who controls *event*.
    """

    goal: GoalKey
    event: GoalEvent
    ahead_of: GoalEvent
    controller: Controller

    def concern(self, viewer: Viewer | None) -> Concern:
        """Whom *event* is up to, seen by *viewer*.

        In the whole case's view, *viewer* ``None``, every participant is
        in view, so no event is another participant's.
        """
        if not self.controller.is_participant:
            return Concern.NOBODY
        if holds(viewer, self.controller):
            return Concern.IN_VIEW
        return Concern.OTHER


class Ask(NamedTuple):
    """An "ask that participant to take that action" entry (SHD-03-012).

    Fields:
        participant: The participant to ask.
        event: The action to ask for.
        stakes: The goals the action would meet or improve the odds of,
            each with the vendor or the invitee it is for.  The ask has no
            score of its own.
    """

    participant: Controller
    event: GoalEvent
    stakes: tuple[GoalKey, ...]


def _for_vendor(event: Event, number: int) -> Event:
    """A desideratum's vendor-1 *event* as vendor *number*'s."""
    return event if event.vendor is None else event._replace(vendor=number)


def _seen(prefix: CasePrefix) -> frozenset[Event]:
    return frozenset(e for step in prefix.history for e in step)


def invite_needed(goal: InviteGoal) -> NeededEvent:
    """What an Invite goal left in play still needs: its invitee's answer,
    agree or decline, before the Invite times out.  Only the invitee gives
    it (:func:`participant_controller`)."""
    return NeededEvent(
        goal,
        InviteEvent(INVITE_ANSWERED, goal.participant),
        InviteEvent(INVITE_TIMED_OUT, goal.participant),
        participant_controller(goal.participant),
    )


def needed_events(goal: GoalKey, after: CasePrefix) -> tuple[NeededEvent, ...]:
    """What *goal*'s ordering still needs from *after*, where an option
    leaves it in play.

    Its first event, unless the history already holds it, has to happen
    ahead of its second.  A desideratum whose first event has happened is
    in play only until its scope is settled, and needs nothing.  A group on
    the left (ADR-0227) needs any one of its members, so each member is
    listed as an alternative until one has happened.  An ordering scoped
    to the histories holding its first event (ADR-0229) needs nothing once
    its second has happened: the first can then only break it, and its
    never occurring meets it.  An Invite goal needs its invitee's answer
    (:func:`invite_needed`).
    """
    if isinstance(goal, InviteGoal):
        return (invite_needed(goal),)
    seen = _seen(after)
    found = []
    for ordering in goal.desideratum.query.orderings:
        firsts = sorted(
            (_for_vendor(e, goal.vendor) for e in ordering.firsts), key=str
        )
        if any(first in seen for first in firsts):
            continue
        second = _for_vendor(ordering.after, goal.vendor)
        if ordering.if_before_occurs and second in seen:
            continue
        found.extend(
            NeededEvent(goal, first, second, controller(first))
            for first in firsts
        )
    return tuple(found)
