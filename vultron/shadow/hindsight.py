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
the options open before its entry (#6672, ADR-0235).

:func:`narrative_marks` gives each line its hindsight mark
(:func:`~vultron.measure.advice.hindsight.hindsight_mark`): beaten or not
beaten by the options open before it, with what it gained and lost, and what
a trade traded.  The point before each entry is read once per entry, by
:func:`~vultron.shadow.analysis.ledger_point_before` or a caller's reader
that keeps what it worked out.  Nothing here is written anywhere
(SHD-01-003).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache, partial

from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reading import CaseReading
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice.hindsight import (
    NarrativeMark,
    PointBefore,
    consent_entries,
    embargo_ended_on_own_terms,
    hindsight_mark,
    made_public,
    own_publication,
    recorded_answers,
    recorded_defense_facts,
    recorded_defense_publishers,
)
from vultron.measure.history import ReachedState, derive_case_steps
from vultron.measure.ledger import actor_uri, payload_of
from vultron.shadow.analysis import ledger_point_before, reading_ledger

#: Gives where the case stood at the last of a reading's first entries, as
#: :func:`ledger_point_before` does; a caller may pass one that keeps what
#: it worked out.
type PointOf = Callable[
    [tuple[CaseLedgerEntry, ...], frozenset[CSEvent]], PointBefore | None
]


def narrative_marks(
    reading: CaseReading, point_of: PointOf = ledger_point_before
) -> tuple[NarrativeMark, ...]:
    """The hindsight mark of each line of *reading*'s narrative, in
    log-index order; empty when the reading holds no entry (#6672).

    Each line's step is graded by the options open after the entries before
    it, as *point_of* reads them (:func:`ledger_point_before` by default),
    worked out only for an entry that changes a state the advice weighs:
    most entries, such as notes, invitations and timed-out consent rows,
    change none, and are neutral or not graded whatever the options
    (#6888).  A participant's own answer to an open embargo Invite is graded
    by the options open before it (#6677).  The
    entry that makes the public aware is graded by its publisher's own
    deliberate publication, when a participant's own status states one
    (:func:`~vultron.measure.advice.hindsight.own_publication`, ADR-0236).
    The first published mitigation or detection is graded by the option
    that publishes it, credited to the publisher its reference states
    (ADR-0228, CEH-04-035).  A case's first entries are the same in
    every longer reading of it, so a caller whose *point_of* keeps its
    results, as the page's does, works out a followed case's new entries
    alone.
    """
    ledger = reading_ledger(reading)
    if ledger is None:
        return ()
    history, steps = derive_case_steps(ledger)
    reached = [ReachedState(), *steps]
    unobservable = reading.unobservable_events
    consent = consent_entries(history)
    defenses = recorded_defense_facts(history)
    publishers = recorded_defense_publishers(history)
    marks: list[NarrativeMark] = []
    for count, row in enumerate(ledger.rows):
        before, after = reached[count], reached[count + 1]
        marks.append(
            hindsight_mark(
                row.log_index,
                before,
                after,
                cache(partial(point_of, reading.ledger[:count], unobservable)),
                actor_uri(payload_of(row.data).get("actor")),
                ended_on_own_terms=embargo_ended_on_own_terms(
                    history, row.log_index
                ),
                changes_consent=row.log_index in consent,
                answers=recorded_answers(history, row.log_index),
                publication=own_publication(history, row.log_index)
                if made_public(before, after)
                else None,
                defenses=defenses.get(row.log_index, frozenset()),
                defense_publisher=publishers.get(row.log_index),
            )
        )
    return tuple(marks)


__all__ = [
    "PointOf",
    "narrative_marks",
]
