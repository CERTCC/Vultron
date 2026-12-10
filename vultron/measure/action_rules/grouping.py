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

"""Positions of one vendor grouped into patterns of the authored rules'
pattern language (SHD-05-015).

:func:`group_positions` finds patterns that hold every target position and
no other.  The grouping is greedy and deterministic: each position not yet
covered, in walk order, seeds the pattern of its own states, which widens one
CS letter, then one RM state, then one EM state at a time, in their enum
orders, wherever it still covers no other position; a pattern the others
cover is then dropped.  A part that does not reach every state is cut to the
states of the positions the pattern covers.  The same targets always give the
same patterns.

The generated rules and the expectations page both state their positions
this way.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import NamedTuple

from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.action_rules.model import (
    Position,
    RulePattern,
    cs_pattern_matches,
)


class PositionKey(NamedTuple):
    """One vendor's RM, CS and EM states: a position with no PEC part."""

    rm: RM
    cs: CS
    em: EM


class _Cube(NamedTuple):
    """A pattern while it grows: a set of states for each part, and the CS
    letters."""

    rm: frozenset[RM]
    letters: tuple[str, ...]
    em: frozenset[EM]

    def covers(self, key: PositionKey) -> bool:
        return (
            key.rm in self.rm
            and key.em in self.em
            and cs_pattern_matches("".join(self.letters), key.cs)
        )

    def pattern(self) -> RulePattern:
        return RulePattern(
            cs="".join(self.letters),
            rm=None if self.rm == frozenset(RM) else self.rm,
            em=None if self.em == frozenset(EM) else self.em,
        )


def _seed(key: PositionKey) -> _Cube:
    return _Cube(frozenset({key.rm}), tuple(key.cs.name), frozenset({key.em}))


def _widen(cube: _Cube, others: Sequence[PositionKey]) -> _Cube:
    """*cube* widened part by part while it covers none of *others*."""

    def clear(candidate: _Cube) -> bool:
        return not any(candidate.covers(k) for k in others)

    for index in range(len(cube.letters)):
        letters = list(cube.letters)
        letters[index] = "."
        candidate = cube._replace(letters=tuple(letters))
        if clear(candidate):
            cube = candidate
    for rm in RM:
        candidate = cube._replace(rm=cube.rm | {rm})
        if clear(candidate):
            cube = candidate
    for em in EM:
        candidate = cube._replace(em=cube.em | {em})
        if clear(candidate):
            cube = candidate
    return cube


def _trim(cube: _Cube, targets: Sequence[PositionKey]) -> _Cube:
    """*cube* with each RM and EM set that is not every state cut to the
    states of the positions it covers, so it names no state only a
    combination no walk reaches would use."""
    covered = [k for k in targets if cube.covers(k)]
    rm = (
        cube.rm
        if cube.rm == frozenset(RM)
        else frozenset(k.rm for k in covered)
    )
    em = (
        cube.em
        if cube.em == frozenset(EM)
        else frozenset(k.em for k in covered)
    )
    return cube._replace(rm=rm, em=em)


def group_positions(
    targets: Sequence[PositionKey], others: Sequence[PositionKey]
) -> tuple[RulePattern, ...]:
    """Patterns whose union holds every one of *targets* and none of
    *others*, greedily, in *targets*' order.

    Raises:
        ValueError: A position is both a target and one of *others*.
    """
    shared = set(targets) & set(others)
    if shared:
        raise ValueError(
            f"{len(shared)} positions are both targets and others; no"
            " pattern can hold one and not the other"
        )
    cubes: list[_Cube] = []
    uncovered = list(targets)
    while uncovered:
        cube = _trim(_widen(_seed(uncovered[0]), others), targets)
        cubes.append(cube)
        uncovered = [k for k in uncovered if not cube.covers(k)]
    kept = list(cubes)
    for cube in reversed(cubes):
        rest = [c for c in kept if c is not cube]
        if all(any(c.covers(k) for c in rest) for k in targets):
            kept = rest
    return tuple(c.pattern() for c in kept)


def key_of(position: Position) -> PositionKey:
    """*position*'s RM, CS and EM states, without its PEC part."""
    return PositionKey(position.rm, position.cs, position.em)


def distinct_keys(positions: Iterable[Position]) -> list[PositionKey]:
    """Each position of *positions* once, in first-seen order."""
    return list(dict.fromkeys(key_of(p) for p in positions))


def patterns_for(
    targets: Sequence[PositionKey], every: Sequence[PositionKey]
) -> tuple[RulePattern, ...]:
    """Patterns holding every one of *targets* and no other position of
    *every* (:func:`group_positions`)."""
    held = set(targets)
    return group_positions(targets, [k for k in every if k not in held])


__all__ = [
    "PositionKey",
    "distinct_keys",
    "group_positions",
    "key_of",
    "patterns_for",
]
