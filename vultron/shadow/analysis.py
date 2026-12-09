#!/usr/bin/env python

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

"""A case reading's standing: what the dashboard shows for one case.

A :class:`~vultron.core.models.case_reading.CaseReading` holds its ledger as
core :class:`~vultron.core.models.case_ledger_entry.CaseLedgerEntry` objects;
the measure layer reads a case from ledger rows.  :func:`reading_ledger`
turns the one into the other, and :func:`analyse` reads the standing record
(:func:`~vultron.measure.standing.case_standing`) from it, so the dashboard
shows the reader's own result beside the analysis (SHD-01-004).  It reads
the case narrative from the same ledger
(:func:`~vultron.measure.history.case_narrative`): one line per entry,
naming who did what, when, and which states the entry changed.  Each
scored vendor's desiderata margins come from the same walk's event history
(:func:`~vultron.measure.standing.desiderata_margins`), measured to the last
entry's commit stamp (:func:`margin_as_of`).

The case as it stood at an earlier point is the same computation over a
prefix of the reading: :func:`reading_prefix` keeps the reading's first
entries, and :func:`analyse_prefix` analyses that, so the standing at a
point is the standing of a reading that holds only those entries (#6671).
:func:`point_analysis` is that analysis as the dashboard shows it at a
picked entry, and :func:`analysis_goals` judges an analysis's open options
goal by goal (ADR-0235).  :func:`prefix_advice` is the case advice for a prefix
(:func:`ledger_advice` of its entries), and :func:`narrative_marks` grades each
narrative line's step by the advice open before its entry: its hindsight
mark (#6672).

A reading is already one case's ledger in log-index order, refused whole
otherwise (CRD-02-001), so the rows it yields are one complete copy.
Nothing here is written anywhere: the rows live only for the request
(SHD-01-003).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reading import CaseReading
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice import (
    CaseAdvice,
    CaseGoals,
    case_advice,
    case_goals,
)
from vultron.measure.advice.hindsight import (
    NarrativeMark,
    consent_entries,
    embargo_ended_on_own_terms,
    hindsight_mark,
)
from vultron.measure.history import (
    CaseEventHistory,
    NarrativeLine,
    ReachedState,
    case_narrative,
    derive_case,
    derive_case_steps,
)
from vultron.measure.ledger import (
    CaseLedger,
    LedgerFile,
    LedgerRow,
    actor_uri,
    case_ledgers_from_files,
    collect_actor_names,
    payload_of,
)
from vultron.measure.preferences import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    ExtensionShares,
)
from vultron.measure.standing import (
    DesideratumMargin,
    MissingEntry,
    StandingRecord,
    case_standing,
    desiderata_margins,
    missing_entries,
    scored_vendors,
)

#: The name a reading's rows carry as their source.  No file is opened: the
#: measure layer names every row's source, and a reading has none on disk.
READING_SOURCE = Path("<case reading>")


def _ledger_of(entries: Sequence[CaseLedgerEntry]) -> CaseLedger | None:
    """*entries*, one case's ledger in log-index order, as the measure layer
    reads a case; ``None`` when there is none."""
    if not entries:
        return None
    rows = [
        LedgerRow(
            path=READING_SOURCE,
            line=line,
            data=entry.model_dump(by_alias=True, mode="json"),
        )
        for line, entry in enumerate(entries, start=1)
    ]
    read = case_ledgers_from_files(
        [LedgerFile(path=READING_SOURCE, rows=rows)]
    )
    return read.cases[entries[0].context]


def reading_ledger(reading: CaseReading) -> CaseLedger | None:
    """*reading*'s ledger as the measure layer reads a case.

    Returns:
        The case's ledger, or ``None`` when the reading holds no entry, as
        an outside-system reading that translated nothing does.
    """
    return _ledger_of(reading.ledger)


class CaseAnalysis(BaseModel):
    """One case reading, and the standing the dashboard reads from it.

    Fields:
        reading: The case reading, as the case reader returned it.
        standing: Where the case stands at its last entry; ``None`` when the
            reading holds no ledger entry to read it from.
        actor_names: The display name each actor's payload gives it, by
            actor id, for labels that read better than a URI.
        narrative: The case narrative: one line per ledger entry of the
            reading, in log-index order; empty when the reading holds none.
        margins: Each scored vendor's margin for each desideratum of its
            scope, by actor id, in the order of its desiderata standing;
            empty when there is no standing or it has a gap.
        missing: Each event the scoring places where the ledger records
            none, for any scored vendor, once each: an error in the ledger
            data (CSB-13-001); empty when there is none to score.
        outlive_allowance: The allowance the standing's outlive goal was
            judged against (CEH-08-006), so an analysis at an earlier point
            is judged against the same one.
        extension_shares: The shares the terms check judged a reasonable
            extension by (CEH-09-030), kept for the same reason.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reading: CaseReading
    standing: StandingRecord | None
    actor_names: dict[str, str] = Field(default_factory=dict)
    narrative: tuple[NarrativeLine, ...] = ()
    margins: dict[str, tuple[DesideratumMargin, ...]] = Field(
        default_factory=dict
    )
    missing: tuple[MissingEntry, ...] = ()
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE
    extension_shares: ExtensionShares = Field(default_factory=ExtensionShares)


def margin_as_of(narrative: Sequence[NarrativeLine]) -> datetime:
    """The time an open margin is measured to: the commit stamp of the last
    entry the reading holds, never the wall clock (ADR-0176).

    A followed case's bound so moves only when an entry arrives.  The
    latest stamp is taken, which is the last entry's on a ledger whose
    stamps never go back, so no event's stamp is after it.

    Raises:
        ValueError: No entry of *narrative* has a commit stamp.
    """
    stamps = [line.committed_at for line in narrative if line.committed_at]
    if not stamps:
        raise ValueError("no entry of the reading has a commit stamp")
    return max(stamps)


def _margins(
    history: CaseEventHistory,
    standing: StandingRecord,
    narrative: Sequence[NarrativeLine],
    unobservable: frozenset[CSEvent],
) -> tuple[dict[str, tuple[DesideratumMargin, ...]], tuple[MissingEntry, ...]]:
    """Each scored vendor's desiderata margins, read from the interval
    query over the events the reading holds (CEH-07), and every event the
    scoring places where the ledger records none, once each."""
    scored = [p.participant for p in scored_vendors(standing.participants)]
    if not scored:
        return {}, ()
    as_of = margin_as_of(narrative)
    margins: dict[str, tuple[DesideratumMargin, ...]] = {}
    missing: dict[MissingEntry, None] = {}
    for participant in scored:
        own = missing_entries(history, participant, unobservable=unobservable)
        missing.update(dict.fromkeys(own))
        margins[participant] = desiderata_margins(
            history.events,
            participant,
            as_of=as_of,
            unobservable=unobservable,
            missing=own,
        )
    return margins, tuple(missing)


def analyse(
    reading: CaseReading,
    *,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
    extension_shares: ExtensionShares | None = None,
) -> CaseAnalysis:
    """Read *reading*'s standing record (ADR-0190, level 1).

    Each case-state event the reading declares unobservable is read as
    unknown, never as not happened (CRD-02-005): a desideratum that orders
    one is unknown, its margin too, and an option whose change rests on one
    carries a reason instead of a number.  The outlive goal is judged
    against *outlive_allowance*, as
    :func:`~vultron.measure.standing.case_standing` takes it (CEH-08-006),
    and a reasonable extension by *extension_shares*, this codebase's when
    ``None`` (CEH-09-030).
    """
    shares = extension_shares or ExtensionShares()
    ledger = reading_ledger(reading)
    if ledger is None:
        return CaseAnalysis(
            reading=reading,
            standing=None,
            outlive_allowance=outlive_allowance,
            extension_shares=shares,
        )
    # One walk of the ledger serves the standing, the narrative and the
    # margins.
    history, steps = derive_case_steps(ledger)
    unobservable = reading.unobservable_events
    standing = case_standing(
        ledger,
        unobservable,
        derived=(history, steps[-1]),
        outlive_allowance=outlive_allowance,
        extension_shares=shares,
    )
    narrative = case_narrative(ledger, derived=(history, steps))
    margins, missing = _margins(history, standing, narrative, unobservable)
    return CaseAnalysis(
        reading=reading,
        standing=standing,
        actor_names=collect_actor_names({ledger.case_id: ledger.entries}),
        narrative=narrative,
        margins=margins,
        missing=missing,
        outlive_allowance=outlive_allowance,
        extension_shares=shares,
    )


def reading_prefix(reading: CaseReading, count: int) -> CaseReading:
    """*reading* as if it held only its first *count* ledger entries.

    Each kept entry keeps its citation and its inferences.  The facts the
    reader could not translate and its declaration of what the source cannot
    observe are kept whole: neither belongs to an entry, and an unobservable
    event still reads as unknown at every point (CRD-02-005).

    Raises:
        ValueError: When *count* is negative or more than the reading's
            entries.
    """
    if not 0 <= count <= len(reading.ledger):
        raise ValueError(
            f"A prefix of a reading with {len(reading.ledger)} ledger"
            f" entries cannot hold {count}"
        )
    ledger = reading.ledger[:count]
    kept = {entry.id_ for entry in ledger}
    return CaseReading(
        ledger=ledger,
        citations=tuple(c for c in reading.citations if c.entry_id in kept),
        inferences=tuple(i for i in reading.inferences if i.entry_id in kept),
        untranslated=reading.untranslated,
        unobservable=reading.unobservable,
    )


def count_through(reading: CaseReading, log_index: int) -> int:
    """How many of *reading*'s entries come up to and including the entry
    at *log_index*: the prefix that ends with that entry.

    Raises:
        ValueError: When no entry of the reading has *log_index*.
    """
    for count, entry in enumerate(reading.ledger, start=1):
        if entry.log_index == log_index:
            return count
    raise ValueError(f"The reading holds no ledger entry at {log_index}")


def analyse_prefix(
    reading: CaseReading,
    count: int,
    *,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
    extension_shares: ExtensionShares | None = None,
) -> CaseAnalysis:
    """The analysis of *reading*'s first *count* entries alone.

    The same computation as :func:`analyse`, over
    :func:`reading_prefix`: the standing is where the case stood just after
    its *count*-th entry, read from those entries only, and a hole after
    them does not reach it.  A *count* of 0 is the reading before its first
    entry, which has no standing.  The outlive goal is judged against
    *outlive_allowance*, and a reasonable extension by *extension_shares*,
    as :func:`analyse` judges them.

    Raises:
        ValueError: When *count* is negative or more than the reading's
            entries.
    """
    return analyse(
        reading_prefix(reading, count),
        outlive_allowance=outlive_allowance,
        extension_shares=extension_shares,
    )


def point_analysis(analysis: CaseAnalysis, log_index: int) -> CaseAnalysis:
    """*analysis* at the point just after its entry at *log_index*.

    The standing and narrative are :func:`analyse_prefix`'s, over the
    entries up to and including that one.  The actors keep the names the
    whole reading gives them, so a participant an earlier entry names only
    by its id reads as the rest of the page names it (DRPT-03-007), and the
    outlive goal is judged against *analysis*'s allowance (CEH-08-006),
    and a reasonable extension by its shares (CEH-09-030).

    Raises:
        ValueError: When no entry of the reading has *log_index*.
    """
    reading = analysis.reading
    at_point = analyse_prefix(
        reading,
        count_through(reading, log_index),
        outlive_allowance=analysis.outlive_allowance,
        extension_shares=analysis.extension_shares,
    )
    return at_point.model_copy(update={"actor_names": analysis.actor_names})


def analysis_goals(analysis: CaseAnalysis) -> CaseGoals | None:
    """*analysis*'s open options, judged goal by goal (ADR-0235).

    Read from the same entries as *analysis*'s standing, so at a picked
    point the options are those open just after its entry (SHD-10-001).

    Returns:
        The judgments, or ``None`` when there is no standing or it has a
        gap, which leaves no point to judge an option from.
    """
    standing = analysis.standing
    if standing is None or standing.gap is not None:
        return None
    ledger = reading_ledger(analysis.reading)
    assert ledger is not None, "a reading with a standing holds an entry"
    history, _ = derive_case(ledger)
    return case_goals(standing, history)


def ledger_advice(
    entries: Sequence[CaseLedgerEntry],
    unobservable: frozenset[CSEvent] = frozenset(),
) -> CaseAdvice | None:
    """The case advice open at the last of *entries* (ADR-0200).

    *entries* are a reading's ledger, or its first entries, and
    *unobservable* the case-state events the reading declares its source
    cannot observe: all the advice reads, so a reading's citations and
    inferences do not change it.  It is the advice of :func:`analyse`'s
    standing, read without the narrative or the actors' names.  Entries
    with a hole yield only the hole.

    Returns:
        The advice, or ``None`` when there is no entry, which leaves no
        standing to advise from.
    """
    ledger = _ledger_of(entries)
    if ledger is None:
        return None
    return case_advice(case_standing(ledger, unobservable))


def prefix_advice(reading: CaseReading, count: int) -> CaseAdvice | None:
    """The case advice open just after *reading*'s *count*-th entry.

    The advice of :func:`analyse_prefix`'s standing (ADR-0200), so the options
    open before an entry are ``prefix_advice(reading, i)`` for the entry at
    position *i* (from 0).  A prefix with a hole yields only the hole.

    Returns:
        The advice, or ``None`` for the prefix that holds no entry, which
        has no standing to advise from.

    Raises:
        ValueError: When *count* is negative or more than the reading's
            entries.
    """
    prefix = reading_prefix(reading, count)
    return ledger_advice(prefix.ledger, prefix.unobservable_events)


#: Gives the case advice open at the last of a reading's first entries, as
#: :func:`ledger_advice` does; a caller may pass one that keeps what it
#: worked out.
type AdviceOf = Callable[
    [tuple[CaseLedgerEntry, ...], frozenset[CSEvent]], CaseAdvice | None
]


def narrative_marks(
    reading: CaseReading, advice_of: AdviceOf = ledger_advice
) -> tuple[NarrativeMark, ...]:
    """The hindsight mark of each line of *reading*'s narrative, in
    log-index order; empty when the reading holds no entry (#6672).

    Each line's step is graded by the advice for the entries before it,
    as *advice_of* reads it (:func:`ledger_advice` by default, the advice
    :func:`prefix_advice` gives), worked out only for an entry that changes
    a state the advice weighs: most entries, such as notes, invitations and
    consent rows, change none, and are neutral or not graded whatever the
    advice (#6888).  A case's first entries are the same in every longer
    reading of it, so a caller whose *advice_of* keeps its results, as the
    page's does, works out a followed case's new entries alone.
    """
    ledger = reading_ledger(reading)
    if ledger is None:
        return ()
    history, steps = derive_case_steps(ledger)
    reached = [ReachedState(), *steps]
    unobservable = reading.unobservable_events
    consent = consent_entries(history)
    return tuple(
        hindsight_mark(
            row.log_index,
            reached[count],
            reached[count + 1],
            partial(advice_of, reading.ledger[:count], unobservable),
            actor_uri(payload_of(row.data).get("actor")),
            ended_on_own_terms=embargo_ended_on_own_terms(
                history, row.log_index
            ),
            changes_consent=row.log_index in consent,
        )
        for count, row in enumerate(ledger.rows)
    )


__all__ = [
    "READING_SOURCE",
    "AdviceOf",
    "CaseAnalysis",
    "analyse",
    "analysis_goals",
    "analyse_prefix",
    "count_through",
    "margin_as_of",
    "ledger_advice",
    "narrative_marks",
    "point_analysis",
    "prefix_advice",
    "reading_ledger",
    "reading_prefix",
]
