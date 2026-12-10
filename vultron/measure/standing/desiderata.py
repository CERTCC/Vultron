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

from pydantic import BaseModel, ConfigDict, Field

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    ChanceReading,
    Desideratum,
    EventKind,
    Theme,
    ordered_cs_events,
    scope_desiderata,
    sides,
)
from vultron.measure.scoring import ScopeScore, TermScore, UnscoredScope
from vultron.primitives import NonEmptyString


class DesideratumStatus(StrEnum):
    """Where a vendor's case stands on a desideratum (ADR-0190, ADR-0235).

    The six states of SHD-03-005, which a case's standing and case advice
    share.  :func:`desideratum_status` classifies the first four from
    the history and the ends the vendor's walk can still reach.
    """

    #: Nothing later can break it: its first event came before its second
    #: or with it.
    MET = "met"
    #: Nothing later can meet it: its second event came first, or no
    #: reachable end meets it and some enter its scope.
    BROKEN = "broken"
    #: The options still to come decide it: neither event settles it, and
    #: some reachable ends meet it.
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
        before: The event the desideratum wants first, or each member of
            the group it wants first, in event-kind order: ``(F, M)`` for
            ``(F ∨ M) ≺ P``, met when either comes first (CEH-10-002); or,
            when *each* is set, every event it wants no later than *after*,
            as the completion goal orders each completion event before the
            close (ADR-0229).
        after: The event it wants after *before*.
        each: Whether every event of *before* must come no later than
            *after*, not only the first of them
            (:class:`~vultron.measure.baselines.Sides`).
        status: Met, broken, in play, no longer applies, unknown when it
            orders an event the source cannot observe, or unscored when no
            walk reads it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    notation: NonEmptyString
    theme: Theme
    before: tuple[EventKind, ...] = Field(min_length=1)
    after: EventKind
    each: bool
    status: DesideratumStatus


def desideratum_status(reading: ChanceReading) -> DesideratumStatus:
    """A desideratum's state, from the walk's *reading* of it at one point.

    Events cannot be undone, so what the history has already decided
    holds in every future, whatever the scope of those futures:

    * its first event came, before its second or with it: met;
    * its second event came while its first had not: broken (CEH-10-001).

    Otherwise the ends the walk can still reach decide it.  Every step the
    walk can take has a chance above 0, so a chance of 0 says what every
    reachable end does:

    * no reachable end enters its scope: no longer applies;
    * some enter it and none meets it: broken;
    * otherwise: in play, also when every reachable end meets it, since
      only the history makes it met.

    A case's standing calls it at where the case stands; case advice calls
    it at that point extended by an option (SHD-03-006).  How a case
    score counts a scope never entered (ADR-0182) is a scoring rule, and
    does not change the state.
    """
    if reading.settled is True:
        return DesideratumStatus.MET
    if reading.settled is False:
        return DesideratumStatus.BROKEN
    if reading.value is None:
        # The table gives no value exactly when no walk enters the scope,
        # so ``entered`` is 0 here (:class:`.ChanceReading`).
        return DesideratumStatus.NO_LONGER_APPLIES
    if reading.value == 0:
        return DesideratumStatus.BROKEN
    return DesideratumStatus.IN_PLAY


def _terms(scope: ScopeScore | UnscoredScope) -> dict[str, TermScore]:
    if isinstance(scope, UnscoredScope):
        return {}
    return {t.notation: t for t in (*scope.end.terms, *scope.embargo.terms)}


def _standing(
    desideratum: Desideratum, status: DesideratumStatus
) -> DesideratumStanding:
    """*desideratum*'s standing, read from its sides.

    Raises:
        ValueError: as for :func:`~vultron.measure.baselines.sides`.
    """
    before, after, each = sides(desideratum)
    return DesideratumStanding(
        notation=desideratum.notation,
        theme=desideratum.theme,
        before=tuple(event.kind for event in before),
        after=after.kind,
        each=each,
        status=status,
    )


def desiderata_standing(
    scope: ScopeScore | UnscoredScope,
    unobservable: frozenset[CSEvent] = frozenset(),
    *,
    deployer: bool,
) -> tuple[DesideratumStanding, ...]:
    """Each desideratum of a vendor's scope and its status, in the order of
    :func:`~vultron.measure.baselines.scope_desiderata`; *deployer* is
    whether the vendor also deploys, as its score was read.

    A desideratum that orders an event in *unobservable* is unknown: the
    sequence reads that event as not yet happened, which the source cannot
    say (CRD-02-005).  Each of the rest is read from its term in *scope*,
    the vendor's walk from where it stands (:func:`desideratum_status`), and is
    unscored when *scope* is an
    :class:`~vultron.measure.scoring.UnscoredScope`.  Each status agrees
    with the score it is read from.

    Raises:
        ValueError: *scope* holds no term for a desideratum of the scope, so
            it was not scored from the same list, or a desideratum's sides
            cannot be read (:func:`~vultron.measure.baselines.sides`).
    """
    terms = _terms(scope)
    standings = []
    for desideratum in scope_desiderata(deployer):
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
