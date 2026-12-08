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

from pydantic import BaseModel, ConfigDict

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    ChanceReading,
    Desideratum,
    EventKind,
    Theme,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.scoring import ScopeScore, TermScore, UnscoredScope
from vultron.primitives import NonEmptyString


class DesideratumStatus(StrEnum):
    """Where a vendor's case stands on a desideratum (ADR-0190, ADR-0235).

    The six states of ADR-0235 rule 1, which a case's standing and case
    advice share.  :func:`desideratum_status` classifies the first four by
    the ends the vendor's walk can still reach.
    """

    #: Nothing left can break it: every end the vendor's walk can reach
    #: enters its scope and meets it.
    MET = "met"
    #: Nothing left can meet it: some reachable ends enter its scope, and
    #: none meets it.
    BROKEN = "broken"
    #: The options still to come decide it: some reachable ends meet it,
    #: and others fail it or never enter its scope.
    IN_PLAY = "in play"
    #: The case's path has left it without a case to answer: no reachable
    #: end enters its scope.  It is neither met nor broken.
    NO_LONGER_APPLIES = "no longer applies"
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
        status: Met, broken, in play, no longer applies, unknown when it
            orders an event the source cannot observe, or unscored when no
            walk reads it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    notation: NonEmptyString
    theme: Theme
    before: EventKind
    after: EventKind
    status: DesideratumStatus


def desideratum_status(reading: ChanceReading) -> DesideratumStatus:
    """A desideratum's state, from the walk's *reading* of it at one point.

    *reading* is what the desideratum's solved table says from a point of
    the vendor's walk: the chance the walk enters its scope, and the chance
    it is met among the ends that do.  Every step the walk can take has a
    chance above 0, so a chance of 0 or 1 says what every reachable end
    does:

    * no reachable end enters its scope: no longer applies;
    * some enter it and none meets it: broken;
    * every one enters it and meets it: met;
    * otherwise some meet it, and others fail it or never enter its scope:
      in play.

    A case's standing calls it at where the case stands; case advice calls
    it at that point extended by an option (ADR-0235 rule 1).  How a case
    score counts a scope never entered (ADR-0182) is a scoring rule, and
    does not change the state.
    """
    value = reading.value
    if value is None:
        # The table gives no value exactly when no walk enters the scope,
        # so ``entered`` is 0 here (:class:`.ChanceReading`).
        return DesideratumStatus.NO_LONGER_APPLIES
    if value == 0:
        return DesideratumStatus.BROKEN
    if value == 1 and reading.entered == 1:
        return DesideratumStatus.MET
    return DesideratumStatus.IN_PLAY


def _terms(scope: ScopeScore | UnscoredScope) -> dict[str, TermScore]:
    if isinstance(scope, UnscoredScope):
        return {}
    return {t.notation: t for t in (*scope.end.terms, *scope.embargo.terms)}


def _standing(
    desideratum: Desideratum, status: DesideratumStatus
) -> DesideratumStanding:
    (ordering,) = desideratum.query.orderings
    return DesideratumStanding(
        notation=desideratum.notation,
        theme=desideratum.theme,
        before=ordering.before.kind,
        after=ordering.after.kind,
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
    the vendor's walk from where it stands (:func:`desideratum_status`), and is
    unscored when *scope* is an
    :class:`~vultron.measure.scoring.UnscoredScope`.  Each status agrees
    with the score it is read from.

    Raises:
        ValueError: *scope* holds no term for a desideratum of the scope, so
            it was not scored from the same list.
    """
    terms = _terms(scope)
    standings = []
    for desideratum in scope_desiderata():
        if ordered_cs_events(desideratum) & unobservable:
            status = DesideratumStatus.UNKNOWN
        elif isinstance(scope, UnscoredScope):
            status = DesideratumStatus.UNSCORED
        elif desideratum.notation in terms:
            status = desideratum_status(terms[desideratum.notation].reading)
        else:
            raise ValueError(
                f"the vendor's score has no term for {desideratum.notation}"
            )
        standings.append(_standing(desideratum, status))
    return tuple(standings)
