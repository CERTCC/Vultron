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

"""A case reading's hindsight marks: each narrative line's step, graded by
the case advice open before its entry (#6672).

:func:`narrative_marks` gives each line its hindsight mark
(:func:`~vultron.measure.advice.hindsight.hindsight_mark`).  A line whose
step took an option with a band is also graded goal by goal from the same
point: beaten or not beaten by the options open there, with what it gained
and lost, and what a trade traded (ADR-0235).  The advice and the point are
read once per entry, by :func:`~vultron.shadow.analysis.ledger_point_advice`
or a caller's reader that keeps what it worked out.  Nothing here is written
anywhere (SHD-01-003).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache, partial

from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reading import CaseReading
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice import CaseAdvice
from vultron.measure.advice.hindsight import (
    JudgedPoint,
    NarrativeMark,
    consent_entries,
    embargo_ended_on_own_terms,
    hindsight_mark,
    made_public,
    own_publication,
)
from vultron.measure.history import ReachedState, derive_case_steps
from vultron.measure.ledger import actor_uri, payload_of
from vultron.shadow.analysis import (
    PointAdvice,
    ledger_point_advice,
    reading_ledger,
)

#: Gives the case advice open at the last of a reading's first entries, with
#: the case's point there, as :func:`ledger_point_advice` does; a caller may
#: pass one that keeps what it worked out.
type AdviceOf = Callable[
    [tuple[CaseLedgerEntry, ...], frozenset[CSEvent]], PointAdvice | None
]


def _readers(
    advice_of: AdviceOf,
    entries: tuple[CaseLedgerEntry, ...],
    unobservable: frozenset[CSEvent],
) -> tuple[Callable[[], CaseAdvice | None], Callable[[], JudgedPoint | None]]:
    """The advice and the point after *entries*, worked out once, and only
    when one of them is asked for."""
    read = cache(partial(advice_of, entries, unobservable))

    def advice() -> CaseAdvice | None:
        found = read()
        return None if found is None else found.advice

    def point() -> JudgedPoint | None:
        found = read()
        return None if found is None else found.point

    return advice, point


def narrative_marks(
    reading: CaseReading, advice_of: AdviceOf = ledger_point_advice
) -> tuple[NarrativeMark, ...]:
    """The hindsight mark of each line of *reading*'s narrative, in
    log-index order; empty when the reading holds no entry (#6672).

    Each line's step is graded by the advice for the entries before it,
    as *advice_of* reads it (:func:`ledger_point_advice` by default, the
    advice :func:`~vultron.shadow.analysis.prefix_advice` gives), worked out
    only for an entry that changes a state the advice weighs: most entries,
    such as notes, invitations and consent rows, change none, and are
    neutral or not graded whatever the advice (#6888).  A line whose option
    has a band is also graded goal by goal from the same point (ADR-0235).
    The entry that makes the public aware is graded by its publisher's own
    deliberate publication, when a participant's own status states one
    (:func:`~vultron.measure.advice.hindsight.own_publication`, ADR-0236).
    A case's first entries are the same in every longer reading of it, so a
    caller whose *advice_of* keeps its results, as the page's does, works
    out a followed case's new entries alone.
    """
    ledger = reading_ledger(reading)
    if ledger is None:
        return ()
    history, steps = derive_case_steps(ledger)
    reached = [ReachedState(), *steps]
    unobservable = reading.unobservable_events
    consent = consent_entries(history)
    marks: list[NarrativeMark] = []
    for count, row in enumerate(ledger.rows):
        advice, point = _readers(
            advice_of, reading.ledger[:count], unobservable
        )
        before, after = reached[count], reached[count + 1]
        marks.append(
            hindsight_mark(
                row.log_index,
                before,
                after,
                advice,
                actor_uri(payload_of(row.data).get("actor")),
                ended_on_own_terms=embargo_ended_on_own_terms(
                    history, row.log_index
                ),
                changes_consent=row.log_index in consent,
                point_before=point,
                publication=own_publication(history, row.log_index)
                if made_public(before, after)
                else None,
            )
        )
    return tuple(marks)


__all__ = [
    "AdviceOf",
    "narrative_marks",
]
