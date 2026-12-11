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
* :func:`consent_walk_points` gives the same prefixes where an embargo is
  proposed and not yet started (EM ``PROPOSED``), with the vendor invited
  to answer it: the positions where a rule with a PEC part is read
  (#6677).  The vendor holds every role, the Case Owner's included, so the
  chance model holds its row for a proposal of an embargo not yet started
  (:mod:`vultron.measure.baselines.answers`).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from functools import cache
from types import MappingProxyType

from vultron.core.states.cs import CS, CS_d, CS_vf
from vultron.core.states.cs_invariants import cs_dimensions, cs_from_dimensions
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.desiderata import case_advice_desiderata
from vultron.measure.action_rules.model import (
    ConsentReading,
    Position,
    ProposalConsent,
)
from vultron.measure.baselines import ONE_VENDOR_CORE_MODEL, WalkPrefix
from vultron.measure.baselines.answers import HOLDING_EM
from vultron.measure.baselines.walk import left_scope, settled_by_history
from vultron.measure.standing import (
    AllowedOption,
    CaseConsent,
    ConsentRow,
    StandingRecord,
    cs_options,
    em_options,
    rm_options,
)
from vultron.measure.standing.joint import CasePrefix

VENDOR = "vendor"
"""The one vendor of the one-vendor walk."""

WALK_PROPOSAL = "walk-proposal"
"""The open proposal of the walk's consent points, by a register entry of
its own: the walk holds no embargo terms."""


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


def _reading(consent: CaseConsent) -> ConsentReading:
    """The vendor's consent states that *consent* holds."""
    return ConsentReading(
        in_force=None
        if consent.in_force is None
        else consent.row(VENDOR, consent.in_force),
        proposals=tuple(
            ProposalConsent(proposal=p, state=consent.row(VENDOR, p))
            for p in consent.proposals
        ),
    )


def walk_position(
    prefix: CasePrefix, consent: CaseConsent | None = None
) -> Position:
    """The one vendor's position at *prefix*, a walk of the one-vendor
    model, with its consent states when *consent* holds them.

    Raises:
        ValueError: *prefix* holds more than one vendor.
    """
    state = prefix.state
    (path,) = state.vendors
    cs = cs_from_dimensions(path.vf, path.d, state.pxa)
    return Position(
        vendor=VENDOR,
        rm=path.rm,
        cs=cs,
        em=state.em,
        consent=None if consent is None else _reading(consent),
    )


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


def walk_options(
    prefix: CasePrefix, consent: CaseConsent | None = None
) -> tuple[AllowedOption, ...]:
    """:func:`every_role_options` for the one vendor at *prefix*, then its
    answers to the Invites *consent* holds open.

    Raises:
        ValueError: *prefix* holds more than one vendor.
    """
    answers = () if consent is None else consent.answers()
    return (*every_role_options(walk_position(prefix)), *answers)


def walk_consent(em: EM) -> CaseConsent:
    """The consent rows of a consent point at EM *em*: the vendor, the Case
    Owner, invited to the open proposal.

    Raises:
        ValueError: *em* is not the EM state at which the chance model holds
            the Case Owner's row (:data:`HOLDING_EM`, SHD-03-027).
    """
    if em is not HOLDING_EM:
        raise ValueError(
            f"the chance model holds the Case Owner's row only at EM"
            f" {HOLDING_EM}, not {em}"
        )
    return CaseConsent(
        proposals=(WALK_PROPOSAL,),
        rows=(ConsentRow(VENDOR, WALK_PROPOSAL, EmbargoConsentState.INVITED),),
        owners=frozenset({VENDOR}),
    )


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


type ConsentPoint = tuple[CasePrefix, CaseConsent]
"""A walk prefix, with the consent rows the vendor holds there."""


@cache
def consent_walk_points() -> tuple[ConsentPoint, ...]:
    """Each of :func:`walk_prefixes` where an embargo is proposed and not
    yet started (EM ``PROPOSED``), with the vendor invited to answer it
    (:func:`walk_consent`), in the same order (#6677)."""
    return tuple(
        (prefix, walk_consent(prefix.state.em))
        for prefix in walk_prefixes()
        if prefix.state.em is HOLDING_EM
    )


__all__ = [
    "VENDOR",
    "WALK_NUMBERS",
    "WALK_PROPOSAL",
    "ConsentPoint",
    "case_positions",
    "consent_walk_points",
    "every_role_options",
    "open_desiderata",
    "walk_options",
    "walk_position",
    "walk_consent",
    "walk_prefixes",
]
