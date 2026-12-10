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

"""What an ordering question asks of the walk (ADR-0227).

An ordering ``a ≺ b`` reads as ``¬(b ≺ a)``: it is met unless ``b`` occurs
while ``a`` has not yet.  So it is met when ``a`` comes first, when ``a`` and
``b`` occur in the same step, when ``a`` occurs and ``b`` never does, and when
neither occurs; an event that never occurs is placed after every event that
does.  A left side may be a group, :class:`FirstOf`, which orders the first of
its members: ``(f ∨ m) ≺ p`` is met unless ``p`` occurs while no member has.
"""

from collections.abc import Hashable
from dataclasses import dataclass
from typing import NamedTuple


@dataclass(frozen=True)
class FirstOf[E: Hashable]:
    """The first of a group of events, as the left side of an ordering.

    ``(f ∨ m) ≺ p`` orders the earlier of ``f`` and ``m`` before ``p``, so a
    history holding only one member still meets it when that member does not
    follow ``p``.  It is not the conjunction ``f ≺ p ∧ m ≺ p``, which asks
    that no member follow ``p`` (ADR-0227).

    Raises:
        ValueError: *members* holds fewer than two events, which is no
            group: a single event is an ordering's left side itself.
    """

    members: frozenset[E]

    def __post_init__(self) -> None:
        if len(self.members) < 2:
            raise ValueError(
                "a group orders the first of two events or more, not"
                f" {set(self.members) or 'none'}"
            )


class Ordering[E: Hashable](NamedTuple):
    """The ordering ``before ≺ after``, read as ``¬(after ≺ before)`` (ADR-0227).

    ``before`` is one event, or a :class:`FirstOf` group whose first member
    is ordered.
    """

    before: E | FirstOf[E]
    after: E

    @property
    def firsts(self) -> frozenset[E]:
        """The events of the left side: ``before``, or each member of its group."""
        if isinstance(self.before, FirstOf):
            return self.before.members
        return frozenset((self.before,))

    @property
    def single(self) -> tuple[E, E]:
        """``(before, after)`` when the left side is one event.

        For a reader that takes one event on each side.  A desideratum's
        sides, group or not, come from
        :func:`~vultron.measure.baselines.desiderata.sides`.

        Raises:
            ValueError: the left side is a group.
        """
        before = self.before
        if not isinstance(before, FirstOf):
            return before, self.after
        raise ValueError(
            f"{self!r} orders the first of a group, not one event"
        )

    def decided_by(self, emitted: frozenset[E]) -> bool | None:
        """Whether a step emitting *emitted* decides this ordering met
        (``True``) or broken (``False``), when no event of it came before;
        ``None`` when the step emits none of its events.

        A step with a left-side event meets it, ``after`` with it or not;
        a step with ``after`` alone breaks it (ADR-0227).
        """
        if self.firsts & emitted:
            return True
        if self.after in emitted:
            return False
        return None

    def broken_by(self, seen: frozenset[E], emitted: frozenset[E]) -> bool:
        """Whether a step emitting *emitted*, after *seen*, breaks this ordering.

        It breaks when ``after`` first occurs in the step and no event of the
        left side occurred before it or in the same step.  Once broken it
        stays broken, and a step after ``after`` first occurred decides
        nothing.
        """
        if self.after not in emitted or self.after in seen:
            return False
        return not self.firsts & (seen | emitted)


class OrderingQuery[E: Hashable](NamedTuple):
    """Every ordering in ``orderings`` holds, among walks where every ``given`` occurs.

    A desideratum is one ordering; a conjunction of desiderata (used to test
    whether one implies another) is several.  ``given`` scopes a desideratum
    to the cases it is measured over, such as cases whose embargo ends on
    its own terms.
    """

    orderings: tuple[Ordering[E], ...]
    given: frozenset[E] = frozenset()

    @property
    def watched(self) -> frozenset[E]:
        """The events whose first occurrence the walk must remember."""
        named = {e for o in self.orderings for e in (*o.firsts, o.after)}
        return frozenset(named) | self.given

    @property
    def every(self) -> frozenset[int]:
        """The index of each ordering: the ``met`` set of a walk that meets them all."""
        return frozenset(range(len(self.orderings)))
