#!/usr/bin/env python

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


"""How the goal-by-goal advice names desiderata, participants and
controllers (SHD-03-021).

Each controller of the joint model is named by the participants that hold
it, and a desideratum of only shared events is for every vendor.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple, TypeGuard

from vultron.measure.advice import CaseGoals, Controller, option_controller
from vultron.measure.advice.invite_goals import (
    INVITE_ANSWERED,
    INVITE_GOAL_NOTATION,
    INVITE_TIMED_OUT,
    GoalEvent,
    GoalKey,
    InviteEvent,
    InviteGoal,
)
from vultron.measure.advice.judgment import Option
from vultron.measure.baselines import Desideratum, VendorDesideratum, sides
from vultron.measure.standing import PECOption
from vultron.shadow.dashboard.view.desiderata import (
    DESIDERATUM_EVENT_LABELS,
    event_kind_label,
    ordering_code,
    ordering_label,
)
from vultron.shadow.dashboard.view.goal_advice.text import (
    ANSWER_LABELS,
    EVERY_VENDOR,
    NAMED_VENDORS,
    NOBODY_LABEL,
)
from vultron.shadow.dashboard.view.labels import actor_label


def is_shared(desideratum: Desideratum) -> bool:
    """Whether *desideratum* orders and scopes only shared events, such as
    public awareness before an exploit: it concerns every vendor."""
    query = desideratum.query
    events = [e for o in query.tracked for e in (*o.firsts, o.after)]
    return all(e.vendor is None for e in (*events, *query.given))


def goal_label(desideratum: Desideratum) -> str:
    """*desideratum* in words: ``Fix Ready before Public Awareness``."""
    before, after, each = sides(desideratum)
    return ordering_label([e.kind for e in before], after.kind, each=each)


def goal_code(desideratum: Desideratum) -> str:
    """*desideratum* in event letters: ``F ≺ P``, ``(F ∨ M) ≺ P``, or
    ``F, D ≺ C``."""
    before, after, each = sides(desideratum)
    return ordering_code([e.kind for e in before], after.kind, each=each)


def key_label(key: GoalKey) -> str:
    """*key*'s goal in words (:func:`goal_label`): an Invite goal names
    its embargo, ``Invite Answered before Invite Timed Out: embargo-1``."""
    if isinstance(key, InviteGoal):
        words = ordering_label([INVITE_ANSWERED], INVITE_TIMED_OUT, each=False)
        return f"{words}: {key.embargo_id}"
    return goal_label(key.desideratum)


def key_code(key: GoalKey) -> str:
    """*key*'s goal in event letters (:func:`goal_code`): an Invite goal is
    :data:`~vultron.measure.advice.invite_goals.INVITE_GOAL_NOTATION`."""
    if isinstance(key, InviteGoal):
        return INVITE_GOAL_NOTATION
    return goal_code(key.desideratum)


def is_shared_key(key: GoalKey) -> TypeGuard[VendorDesideratum]:
    """Whether *key* is a desideratum of only shared events
    (:func:`is_shared`); an Invite goal concerns its invitee alone."""
    return isinstance(key, VendorDesideratum) and is_shared(key.desideratum)


class Names(NamedTuple):
    """How the page names the case's participants and controllers.

    Fields:
        goals: The case's judgments and who holds each controller.
        names: Each actor's display name, by actor id.
    """

    goals: CaseGoals
    names: Mapping[str, str]

    def participant(self, participant: str) -> str:
        """*participant* by its display name."""
        return actor_label(participant, self.names)

    def controller(self, held: Controller) -> str:
        """*held* by the participants that hold it (SHD-03-021): ``Vendor``,
        or ``Owner or Manager``; nobody as :data:`NOBODY_LABEL`, and a
        controller no participant holds by its role, ``coordinator``."""
        if not held.is_participant:
            return NOBODY_LABEL
        holders = self.goals.holders(held)
        if not holders:
            return str(held)
        return " or ".join(self.participant(p) for p in holders)

    def vendor(self, number: int) -> str:
        """Vendor *number* by the participant that is it."""
        return self.participant(self.goals.vendors[number - 1])

    def vendors(self, numbers: Sequence[int]) -> str:
        """The vendors *numbers* by their participants, the first
        :data:`NAMED_VENDORS` of them and how many more: ``Vendor A,
        Vendor B and 3 more``."""
        named = ", ".join(self.vendor(n) for n in numbers[:NAMED_VENDORS])
        more = len(numbers) - NAMED_VENDORS
        return f"{named} and {more} more" if more > 0 else named

    def event(self, event: GoalEvent) -> str:
        """*event* in words, with its vendor: ``Fix Ready (Vendor)``, or
        with its participant for an Invite goal's: ``Invite Answered
        (Reporter)``."""
        label = event_kind_label(event.kind)
        if isinstance(event, InviteEvent):
            return f"{label} ({self.participant(event.participant)})"
        if event.vendor is None:
            return label
        return f"{label} ({self.vendor(event.vendor)})"

    def option(self, option: Option) -> str:
        """*option* by who takes it and what it is: ``Vendor: Fix Ready``.

        The event's vendor is named too when another participant takes it,
        as a notice to a vendor is the coordinator's:
        ``Owner: Vendor Awareness (Vendor)``.  A participant's answer to
        its own embargo Invite names the embargo:
        ``Vendor: Agree to the embargo (embargo-1)``.
        """
        who = self.controller(option_controller(option))
        if isinstance(option, PECOption):
            what = ANSWER_LABELS[option.trigger.value]
            return f"{who}: {what} ({option.embargo_id})"
        event = option.event
        what = DESIDERATUM_EVENT_LABELS[event.kind]
        if event.vendor is not None and self.vendor(event.vendor) != who:
            what = self.event(event)
        return f"{who}: {what}"

    def whom(self, key: GoalKey) -> str:
        """Whom *key* is for: its vendor, :data:`EVERY_VENDOR` for a
        desideratum of only shared events, or an Invite goal's invitee."""
        if isinstance(key, InviteGoal):
            return self.participant(key.participant)
        if is_shared(key.desideratum):
            return EVERY_VENDOR
        return self.vendor(key.vendor)

    def goals_text(self, keys: Sequence[GoalKey]) -> str:
        """*keys* in words, each with whom it is for, a shared desideratum
        once: ``Fix Ready before Public Awareness (Vendor)``."""
        seen: list[str] = []
        for key in keys:
            text = f"{key_label(key)} ({self.whom(key)})"
            if text not in seen:
                seen.append(text)
        return "; ".join(seen)


__all__ = [
    "Names",
    "goal_code",
    "goal_label",
    "is_shared",
    "is_shared_key",
    "key_code",
    "key_label",
]
