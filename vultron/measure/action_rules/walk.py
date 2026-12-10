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
"""The positions an action rule is read at (ADR-0235): a live case's, one
for each vendor, and every valid position of one vendor in the one-vendor
chance model.

* :func:`case_positions` reads a live case's
  :class:`~vultron.measure.standing.StandingRecord`: each vendor's position.
* :func:`walk_prefixes` walks the one-vendor joint model and gives every
  valid position of one vendor, with :func:`walk_options`, the options the
  state machines allow there.  An option's judgement reads a position's
  history as well as its states, but only through which desiderata are
  still open: one already met or broken changes by nothing.  So the walk
  gives one prefix for each position and each set of desiderata a history
  can leave open there (:func:`open_desiderata`), read at the first walk,
  breadth first, that reaches it (#6676, D6).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from functools import cache
from types import MappingProxyType

from vultron.core.states.cs import CS, CS_d, CS_vf
from vultron.core.states.cs_invariants import cs_dimensions, cs_from_dimensions
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.model import (
    Position,
    case_advice_desiderata,
)
from vultron.measure.baselines import ONE_VENDOR_CORE_MODEL, WalkPrefix
from vultron.measure.baselines.walk import left_scope, settled_by_history
from vultron.measure.standing import (
    AllowedOption,
    StandingRecord,
    cs_options,
    em_options,
    rm_options,
)
from vultron.measure.standing.joint import CasePrefix

VENDOR = "vendor"
"""The one vendor of the one-vendor walk."""


def case_positions(record: StandingRecord) -> tuple[Position, ...]:
    """Each vendor's position in the case *record* reads, in vendor order.

    A vendor not yet notified stands at no fix and no deployment beside the
    case's public state.  The record holds no consent state, so each
    position holds none (SHD-05-003).  Empty for a record with a gap.
    """
    if record.case is None:
        return ()
    positions = []
    for vendor in record.vendors:
        standing = record.for_participant(vendor)
        assert standing is not None, "every vendor is a participant"
        state = standing.case_state or cs_from_dimensions(
            CS_vf.vf, CS_d.d, record.case.pxa
        )
        positions.append(
            Position(
                vendor=vendor, rm=standing.rm, cs=state, em=record.case.em
            )
        )
    return tuple(positions)


def open_desiderata(prefix: CasePrefix) -> tuple[str, ...]:
    """The case-advice desiderata still open at *prefix*, by plain name.

    A desideratum ``a ≺ b`` is open while neither ``a`` nor ``b`` has
    occurred; once ``a`` has, it is met, and once ``b`` has without ``a``, it
    is broken (ADR-0227), and either stays so, so no option changes it.  A
    group on the left is open while none of its members has occurred.  An
    ordering scoped to the histories holding its left side stays open after
    ``b`` until the left side occurs (ADR-0229), and a desideratum of
    several orderings is open while the history settles none of them
    broken and not all of them met.  A desideratum whose scope of orderings
    the history has left is not open either: no option can bring it back
    (:func:`~vultron.measure.baselines.walk.settled_by_history`,
    :func:`~vultron.measure.baselines.walk.left_scope`).  Every
    ordering names the walk's own events, vendor 1's and the case's, so
    each is read against the walk's history.  In catalog order.
    """
    return tuple(
        name
        for name, desideratum in case_advice_desiderata().items()
        if settled_by_history(desideratum.query, prefix.history) is None
        and not (
            desideratum.query.given_orderings
            and left_scope(desideratum.query, prefix.history)
        )
    )


type _PointKey = tuple[RM, CS, EM, tuple[str, ...]]


def _key(prefix: CasePrefix) -> _PointKey:
    state = prefix.state
    (vendor,) = state.vendors
    cs = cs_from_dimensions(vendor.vf, vendor.d, state.pxa)
    return (vendor.rm, cs, state.em, open_desiderata(prefix))


@cache
def _first_prefixes() -> Mapping[_PointKey, CasePrefix]:
    """The first walk of the one-vendor model, breadth first, to reach each
    position with each set of open desiderata.

    The walk takes no defensive step (ADR-0228): a position holds no
    defensive fact, so a point with a mitigation, a detection or a fix
    published would share its position and its open desiderata with one
    without.  Each point is read where the case has recorded none; the
    chance after it still holds every defensive step.
    """
    start: CasePrefix = WalkPrefix(ONE_VENDOR_CORE_MODEL.initial)
    found: dict[_PointKey, CasePrefix] = {}
    seen = {(start.state, _key(start)[3])}
    queue = deque([start])
    while queue:
        prefix = queue.popleft()
        found.setdefault(_key(prefix), prefix)
        for step in ONE_VENDOR_CORE_MODEL.steps(prefix.state):
            after = prefix.then(step)
            node = (after.state, _key(after)[3])
            if node not in seen:
                seen.add(node)
                queue.append(after)
    return found


def walk_position(prefix: CasePrefix) -> Position:
    """The one vendor's position at *prefix*, a walk of the one-vendor
    model.

    Raises:
        ValueError: *prefix* holds more than one vendor.
    """
    state = prefix.state
    (path,) = state.vendors
    cs = cs_from_dimensions(path.vf, path.d, state.pxa)
    return Position(vendor=VENDOR, rm=path.rm, cs=cs, em=state.em)


def every_role_options(position: Position) -> tuple[AllowedOption, ...]:
    """Every option the state machines allow *position*'s vendor, RM first,
    then CS, then EM, for a vendor that holds every role, so every EM option
    is listed for it."""
    vf, d, pxa = cs_dimensions(position.cs)
    vendor = position.vendor
    return (
        *rm_options(vendor, position.rm, vf, d),
        *cs_options(vendor, position.cs, position.rm),
        *em_options(vendor, frozenset(CVDRole), position.em, pxa),
    )


def walk_options(prefix: CasePrefix) -> tuple[AllowedOption, ...]:
    """:func:`every_role_options` for the one vendor at *prefix*.

    Raises:
        ValueError: *prefix* holds more than one vendor.
    """
    return every_role_options(walk_position(prefix))


#: The vendor numbers of the one-vendor model's walks.
WALK_NUMBERS: Mapping[str, int] = MappingProxyType({VENDOR: 1})


@cache
def walk_prefixes() -> tuple[CasePrefix, ...]:
    """Every valid position of one vendor, once for each set of desiderata a
    history can leave open there, in the order a breadth-first walk of the
    one-vendor model first reaches each (#6676, D6).

    The vendor holds every role.  A position holds no consent state: the
    chance model has none (SHD-05-003)."""
    return tuple(_first_prefixes().values())


__all__ = [
    "VENDOR",
    "WALK_NUMBERS",
    "case_positions",
    "every_role_options",
    "open_desiderata",
    "walk_options",
    "walk_position",
    "walk_prefixes",
]
