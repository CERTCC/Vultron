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

An ordering may take as its scope the histories in which its left side
occurs (:attr:`Ordering.if_before_occurs`).  The reading is unchanged; a
history in which the left side never occurs is outside the scope, so it
meets the ordering, and the ordering breaks only when the left side first
occurs after ``b``.  The completion goal reads its completion events so
(ADR-0229): a close before an event that never occurs breaks nothing.

A strict ordering (:attr:`Ordering.strict`) asks for ``a`` in an earlier
step than ``b``, so a tie breaks it.  A query's scope may be an order of
events as well as their occurrence (:attr:`OrderingQuery.given_orderings`):
a history in which one of those orderings breaks is outside the scope, as a
history missing a ``given`` event is.  The vendor's public completion goal
is scoped so to the histories in which the vendor learned of the vul before
the public did (ADR-0229).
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
    is ordered.  With ``if_before_occurs``, the ordering's scope is the
    histories in which its left side occurs: one in which it never occurs
    meets the ordering even when ``after`` does, so the ordering breaks
    only when the left side first occurs after ``after`` (ADR-0229).  With
    ``strict``, the left side must come in an earlier step than ``after``:
    a tie breaks the ordering instead of meeting it.
    """

    before: E | FirstOf[E]
    after: E
    if_before_occurs: bool = False
    strict: bool = False

    @property
    def firsts(self) -> frozenset[E]:
        """The events of the left side: ``before``, or each member of its group."""
        if isinstance(self.before, FirstOf):
            return self.before.members
        return frozenset((self.before,))

    def decided_by(
        self, emitted: frozenset[E], after_seen: bool = False
    ) -> bool | None:
        """Whether a step emitting *emitted* decides this ordering met
        (``True``) or broken (``False``), when no left-side event came
        before it; ``None`` when the step decides nothing.

        A step with a left-side event meets it, ``after`` with it or not;
        a step with ``after`` alone breaks it (ADR-0227).  A
        :attr:`strict` ordering breaks on a step with ``after`` even when
        its left side comes in the same step.  An :attr:`if_before_occurs`
        ordering is decided only by its left side, so a caller remembers
        *after_seen*, whether ``after`` came at an earlier step: the left
        side then breaks it, and otherwise meets it unless it ties with
        ``after`` under :attr:`strict`.  No other ordering reads
        *after_seen*, since its ``after`` decides it.
        """
        left = bool(self.firsts & emitted)
        if self.if_before_occurs:
            if not left:
                return None
            return not (after_seen or (self.strict and self.after in emitted))
        if self.strict and self.after in emitted:
            return False
        if left:
            return True
        if self.after in emitted:
            return False
        return None

    def broken_by(self, seen: frozenset[E], emitted: frozenset[E]) -> bool:
        """Whether a step emitting *emitted*, after *seen*, breaks this ordering.

        It breaks when ``after`` first occurs in the step and no event of the
        left side occurred before it or in the same step.  Once broken it
        stays broken, and a step after ``after`` first occurred decides
        nothing.  With :attr:`if_before_occurs`, it breaks instead when the
        left side first occurs in the step and ``after`` occurred at an
        earlier step, since a left side that never occurs is outside its
        scope.  A tie meets it, unless it is :attr:`strict`.
        """
        if self.if_before_occurs:
            if self.firsts & seen or not self.firsts & emitted:
                return False
            return self.after in seen or (
                self.strict and self.after in emitted
            )
        if self.after not in emitted or self.after in seen:
            return False
        before = seen if self.strict else seen | emitted
        return not self.firsts & before


class OrderingQuery[E: Hashable](NamedTuple):
    """Every ordering in ``orderings`` holds, among the walks in its scope.

    A desideratum is one ordering, or several that must all hold, as the
    vendor's completion goal orders each completion event before its close
    (ADR-0229); a conjunction of desiderata (used to test whether one
    implies another) is several.  The scope is the cases a desideratum is
    measured over: those in which every ``given`` event occurs, such as
    cases whose embargo ends on its own terms, and every ordering of
    ``given_orderings`` holds, such as cases in which the vendor learned of
    the vul before the public.

    The walk tracks the orderings and then the scope's orderings, in that
    order (:attr:`tracked`): index ``i`` of a ``met`` set is
    ``orderings[i]`` below ``len(orderings)``, and a scope ordering above.
    """

    orderings: tuple[Ordering[E], ...]
    given: frozenset[E] = frozenset()
    given_orderings: tuple[Ordering[E], ...] = ()

    @property
    def tracked(self) -> tuple[Ordering[E], ...]:
        """The orderings the walk tracks: the query's, then its scope's."""
        return self.orderings + self.given_orderings

    @property
    def watched(self) -> frozenset[E]:
        """The events whose first occurrence the walk must remember."""
        named = {e for o in self.tracked for e in (*o.firsts, o.after)}
        return frozenset(named) | self.given

    @property
    def every(self) -> frozenset[int]:
        """The index of each ordering: the ``met`` set of a walk that meets them all."""
        return frozenset(range(len(self.orderings)))

    @property
    def scope_indices(self) -> frozenset[int]:
        """The index of each ordering of ``given_orderings`` among :attr:`tracked`."""
        start = len(self.orderings)
        return frozenset(range(start, start + len(self.given_orderings)))

    def entered(self, seen: frozenset[E], met: frozenset[int]) -> bool:
        """Whether a walk with *seen* events and *met* tracked orderings is
        in the scope: every ``given`` event seen, no scope ordering broken."""
        return self.given <= seen and self.scope_indices <= met

    def held(self, seen: frozenset[E], met: frozenset[int]) -> bool:
        """Whether such a walk is in the scope and meets every ordering."""
        return self.entered(seen, met) and self.every <= met
