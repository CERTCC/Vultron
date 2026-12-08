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
"""Each desideratum of a vendor's scope, and whether its case has met it.

:func:`desiderata_standing` reads one status for each desideratum of
:func:`~vultron.measure.baselines.scope_desiderata`, the list case advice
sums too, each from its term in the vendor's case score
(:mod:`~vultron.measure.scoring.scope`).  Every desideratum takes its
chance from the one-vendor model (ADR-0234), so all are read one way.
Each status agrees with the score it is read from, so the page and the score
cannot disagree.
"""

from __future__ import annotations

from enum import StrEnum
from fractions import Fraction

from pydantic import BaseModel, ConfigDict

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    Desideratum,
    EventKind,
    Theme,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.scoring import ScopeScore, TermScore, UnscoredScope
from vultron.primitives import NonEmptyString


class DesideratumStatus(StrEnum):
    """Whether a vendor's case has met a desideratum (ADR-0190)."""

    #: Nothing left can break it: every end the vendor's walk can reach
    #: meets it or never enters its scope.
    MET = "met"
    #: Nothing left can meet it: no reachable end meets it.
    BROKEN = "broken"
    #: Some ends meet it and some do not: the options still to come decide
    #: it.
    OPEN = "open"
    #: It orders an event the case's source cannot observe, so the case
    #: cannot say whether it is met (CRD-02-005).
    UNKNOWN = "unknown"
    #: A desideratum of a vendor whose case stands in no state of the
    #: one-vendor model, so no walk reads it (``UnscoredScope``).
    UNSCORED = "unscored"


class DesideratumStanding(BaseModel):
    """One desideratum of a vendor's scope and whether its case has met it.

    Fields:
        notation: The desideratum as the Measuring CVD pages print it.  The
            first of a group of equivalent desiderata stands for the group
            (ADR-0200).
        theme: The protection it puts before an exposure.
        before: The event the desideratum wants first.
        after: The event it wants after *before*.
        status: Met, broken, still open, unknown when it orders an event
            the source cannot observe, or unscored when no walk reads it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    notation: NonEmptyString
    theme: Theme
    before: EventKind
    after: EventKind
    status: DesideratumStatus


def _status(share: Fraction) -> DesideratumStatus:
    """Met when *share* is 1, broken when it is 0, else open.

    *share* is the part of what can still happen that meets the
    desideratum: its expected outcome on the vendor's walk.  That outcome
    is 1 exactly
    when every reachable end meets it or never enters its scope, and 0
    exactly when none does, since every step the walk can take has a
    chance above 0.
    """
    if share == 1:
        return DesideratumStatus.MET
    if share == 0:
        return DesideratumStatus.BROKEN
    return DesideratumStatus.OPEN


def _terms(scope: ScopeScore | UnscoredScope) -> dict[str, TermScore]:
    if isinstance(scope, UnscoredScope):
        return {}
    return {t.notation: t for t in (*scope.end.terms, *scope.embargo.terms)}


def _standing(
    desideratum: Desideratum, status: DesideratumStatus
) -> DesideratumStanding:
    (ordering,) = desideratum.query.orderings
    before, after = ordering.single
    return DesideratumStanding(
        notation=desideratum.notation,
        theme=desideratum.theme,
        before=before.kind,
        after=after.kind,
        status=status,
    )


def desiderata_standing(
    scope: ScopeScore | UnscoredScope,
    unobservable: frozenset[CSEvent] = frozenset(),
) -> tuple[DesideratumStanding, ...]:
    """Each desideratum of a vendor's scope and its status, in the order of
    :func:`~vultron.measure.baselines.scope_desiderata`.

    A desideratum that orders an event in *unobservable* is unknown: the
    sequence reads that event as not yet happened, which the source cannot
    say (CRD-02-005).  Each of the rest is read from its term in *scope*,
    the vendor's walk from where it stands (:func:`_status`), and is
    unscored when *scope* is an
    :class:`~vultron.measure.scoring.UnscoredScope`.  Each status agrees
    with the score it is read from.

    Raises:
        ValueError: *scope* holds no term for a desideratum of the scope, so
            it was not scored from the same list, or a desideratum's left
            side is a group, which a standing's one ``before`` cannot name.
    """
    terms = _terms(scope)
    standings = []
    for desideratum in scope_desiderata():
        if ordered_cs_events(desideratum) & unobservable:
            status = DesideratumStatus.UNKNOWN
        elif isinstance(scope, UnscoredScope):
            status = DesideratumStatus.UNSCORED
        elif desideratum.notation in terms:
            status = _status(terms[desideratum.notation].met)
        else:
            raise ValueError(
                f"the vendor's score has no term for {desideratum.notation}"
            )
        standings.append(_standing(desideratum, status))
    return tuple(standings)
