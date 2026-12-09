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
"""The terms check: mark each embargo proposal, and each Case Owner decision
on one, by its terms (ADR-0230, CEH-09).

:func:`terms_marks` reads only the
:class:`~vultron.measure.history.CaseEventHistory`: the proposals are its
``EMBARGO_PROPOSED`` events, the Case Owner's acceptances its
``EMBARGO_START`` events and its rejections its ``EMBARGO_REJECTED`` events.
A cancellation is no decision (CEH-04-025), and a participant's answer to its
own Invite (``pec.agree``, ``pec.decline``) is never judged here: it decides
only whether that participant is bound.  The embargo the case's creation
seated is no decision on a proposal either.

The marks follow ``notes/embargo-terms.md`` § "The Marks for Each Decision".
While some vendor's fix is not ready, an extension is marked only when it is
reasonable, small or quorum-agreed
(:mod:`~vultron.measure.preferences.reasonable`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from vultron.core.services.embargo_ordering import earliest_ending
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventKind,
    EventKind,
    GapLabel,
)
from vultron.measure.preferences.reasonable import (
    FirstEmbargo,
    QuorumReader,
)
from vultron.measure.preferences.terms_model import (
    EMBARGO_EXTENSION_THRESHOLD,
    EmbargoTermsMark,
    ExtensionShares,
    TermsDecision,
    TermsMark,
    TermsRelation,
    TermsRule,
    added_time,
)

_K = EventKind
_D = TermsDecision
_GOOD, _BAD, _NONE = TermsMark.GOOD, TermsMark.BAD, TermsMark.NO_MARK


def one_year_after(moment: datetime) -> datetime:
    """*moment* plus one calendar year (P1Y, VP-05-002); 29 February goes
    to 28 February."""
    try:
        return moment.replace(year=moment.year + 1)
    except ValueError:
        return moment.replace(year=moment.year + 1, day=28)


@dataclass(frozen=True)
class _InForce:
    """The embargo in force: its id and its end time, when it states one."""

    embargo_id: str
    end_time: datetime | None


class _FixReadiness:
    """Whether every vendor is at ``VF`` at a log index.

    The vendors are the participants whose vendor-awareness or fix-ready
    event (CEH-04-003) is at or before the index: readiness as it stands at
    the decision, so a vendor that becomes aware later never changes an
    earlier mark.  A vendor is ready at an index when its first ``F`` is at
    or before it; a later ``F`` does not reach back.  With no vendor known at
    the index, no fix is ready.
    """

    def __init__(self, history: CaseEventHistory) -> None:
        self._known_at: dict[str, int] = {}
        self._fixed_at: dict[str, int] = {}
        for event in history.of_kind(CSEvent.V, CSEvent.F):
            if event.participant is None:
                continue
            self._known_at.setdefault(event.participant, event.log_index)
            if event.kind is CSEvent.F:
                self._fixed_at.setdefault(event.participant, event.log_index)

    def at(self, log_index: int) -> bool:
        """Whether every vendor known at *log_index* has its fix ready."""
        vendors = [v for v, i in self._known_at.items() if i <= log_index]
        return bool(vendors) and all(
            self._fixed_at.get(v, log_index + 1) <= log_index for v in vendors
        )


@dataclass
class _Walk:
    """The state of the walk over the history, before the current event."""

    in_force: _InForce | None = None
    #: The open proposals, by embargo id, in the order they were proposed.
    open: dict[str, CaseEvent] = field(default_factory=dict)
    #: The embargo in force after each event: (log index, in force).
    after: list[tuple[int, _InForce | None]] = field(default_factory=list)
    #: For each embargo in force, the revisions open when the Case Owner
    #: first rejected one of them: a later rejection of one is implied.
    implied: dict[str, set[str]] = field(default_factory=dict)

    def in_force_after(self, log_index: int) -> _InForce | None:
        """The embargo in force after the entry *log_index*."""
        held: _InForce | None = None
        for index, in_force in self.after:
            if index > log_index:
                break
            held = in_force
        return held

    def step(self, event: CaseEvent) -> None:
        """Apply *event* to the open proposals and the embargo in force."""
        embargo = event.embargo_id
        if event.kind is _K.EMBARGO_PROPOSED and embargo is not None:
            self.open[embargo] = event
        elif event.kind in (_K.EMBARGO_REJECTED, _K.EMBARGO_CANCELLED):
            self.open.pop(embargo or "", None)
        elif event.kind is _K.EMBARGO_START and embargo is not None:
            self.open.pop(embargo, None)
            self.in_force = _InForce(embargo, event.end_time)
        elif (
            event.kind is _K.EMBARGO_EXIT
            and self.in_force is not None
            and embargo == self.in_force.embargo_id
        ):
            self.in_force = None
        self.after.append((event.log_index, self.in_force))


def _view_of(proposal: CaseEvent) -> int:
    """The entry a proposal is judged at: the one its ``ledgerPosition``
    names, or its own when it has none or one past the CASE_MANAGER's tail
    when it was recorded, a split position (SYNC-18-005)."""
    position = proposal.ledger_position
    if position is None or position.log_index >= proposal.log_index:
        return proposal.log_index
    return position.log_index


def _relation(
    end_time: datetime | None, in_force: _InForce | None
) -> TermsRelation:
    if in_force is None:
        return TermsRelation.FIRST
    if end_time is None or in_force.end_time is None:
        return TermsRelation.UNKNOWN
    if end_time > in_force.end_time:
        return TermsRelation.EXTENSION
    if end_time < in_force.end_time:
        return TermsRelation.SHORTENING
    return TermsRelation.SAME_END


def _ends_earliest(embargo_id: str, end_time: datetime, walk: _Walk) -> bool:
    """Whether *embargo_id* is the open proposal that ends earliest
    (EP-08-001), by the comparator the protocol uses; an open proposal
    stating no end time cannot be ordered, so it is left out."""
    candidates: dict[str, datetime] = {
        e: p.end_time for e, p in walk.open.items() if p.end_time is not None
    }
    candidates.setdefault(embargo_id, end_time)
    first = earliest_ending(candidates, end=candidates.__getitem__)
    return candidates[first] == end_time


def _table(
    decision: TermsDecision,
    relation: TermsRelation,
    ready: bool,
    added: timedelta | None,
    threshold: timedelta,
    reasonable: bool,
) -> tuple[TermsRule, TermsMark]:
    """The marks table's row and mark, terms past one year aside.

    *reasonable* is whether an extension is small or quorum-agreed; it
    decides the extension rows only while some vendor's fix is not ready.
    """
    reject = decision is _D.REJECT
    if relation is TermsRelation.FIRST:
        if reject:
            return TermsRule.REJECT_ONLY_PROPOSAL, _GOOD if ready else _BAD
        return TermsRule.FIRST_PROPOSAL, _NONE if ready else _GOOD
    if relation is TermsRelation.EXTENSION:
        if ready:
            large = added is not None and added > threshold
            if reject:
                return TermsRule.REJECT_EXTENSION, _GOOD if large else _NONE
            return TermsRule.EXTENSION, _BAD if large else _NONE
        if reject:
            return TermsRule.REJECT_EXTENSION, _BAD if reasonable else _NONE
        return TermsRule.EXTENSION, _GOOD if reasonable else _NONE
    if relation is TermsRelation.SHORTENING:
        if reject:
            return TermsRule.REJECT_SHORTENING, _BAD if ready else _NONE
        return TermsRule.SHORTENING, _GOOD if ready else _NONE
    return TermsRule.NOT_LISTED, _NONE


def _later(
    decision: TermsDecision,
    event: CaseEvent,
    end_time: datetime | None,
    in_force: _InForce | None,
    walk: _Walk,
) -> TermsRule | None:
    """The no-mark rule a Case Owner decision falls under for being one of
    several open proposals, or ``None`` when it is judged by the table.

    With no embargo in force, a decision on an open proposal that does not
    end earliest (EP-08-001), or on terms stating no end time beside other
    open proposals; with one in force, a rejection of a revision that was
    open when the Case Owner rejected another (EP-08-005).
    """
    embargo = event.embargo_id or ""
    if decision is _D.PROPOSE:
        return None
    if in_force is None:
        if end_time is None:
            # Terms with no end time cannot be ordered: only the one open
            # proposal is surely the earliest.
            others = set(walk.open) - {embargo}
            return TermsRule.NOT_LISTED if others else None
        if not _ends_earliest(embargo, end_time, walk):
            return TermsRule.LATER_FIRST_PROPOSAL
        return None
    if decision is not _D.REJECT:
        return None
    implied = walk.implied.get(in_force.embargo_id)
    if implied is not None and embargo in implied:
        return TermsRule.LATER_REJECTION
    if implied is None:
        walk.implied[in_force.embargo_id] = set(walk.open) - {embargo}
    return None


@dataclass(frozen=True)
class _Judge:
    """What the walk judges every decision by: the vendors' fix readiness,
    the case's first activated embargo, the consent rows and the
    parameters."""

    readiness: _FixReadiness
    first: FirstEmbargo | None
    quorum: QuorumReader
    threshold: timedelta
    shares: ExtensionShares

    def small(self, end_time: datetime | None) -> bool:
        """Whether terms ending at *end_time* are a small extension
        (CEH-09-020).  An extension is judged against an embargo in force,
        so the case has a first activated embargo; ``None`` is only a
        history with no start at all."""
        share = self.shares.small_extension_share
        return self.first is not None and self.first.is_small(end_time, share)

    def quorum_agreed(self, decision: TermsDecision, event: CaseEvent) -> bool:
        """Whether a Case Owner decision is on a quorum-agreed embargo
        (CEH-09-024); a proposal never is (CEH-09-029)."""
        if decision is _D.PROPOSE or event.embargo_id is None:
            return False
        return self.quorum.is_quorum_agreed(
            event.embargo_id, event.log_index, self.shares.quorum_share
        )


def _mark(
    decision: TermsDecision,
    event: CaseEvent,
    walk: _Walk,
    judge: _Judge,
) -> EmbargoTermsMark:
    """Mark one proposal or Case Owner decision, before *event* is applied
    to *walk*."""
    view = _view_of(event) if decision is _D.PROPOSE else event.log_index
    in_force = (
        walk.in_force_after(view) if view < event.log_index else walk.in_force
    )
    end_time = _terms_end(event, walk)
    relation = _relation(end_time, in_force)
    ready = judge.readiness.at(view)
    past = end_time is not None and end_time > one_year_after(
        event.committed_at
    )
    later = _later(decision, event, end_time, in_force, walk)
    added = added_time(
        relation, end_time, None if in_force is None else in_force.end_time
    )
    extension = relation is TermsRelation.EXTENSION
    small = extension and judge.small(end_time)
    agreed = extension and judge.quorum_agreed(decision, event)
    if past:
        rule, mark = (
            (TermsRule.REJECT_PAST_ONE_YEAR, _GOOD)
            if decision is _D.REJECT
            else (TermsRule.PAST_ONE_YEAR, _BAD)
        )
    elif later is not None:
        rule, mark = later, _NONE
    else:
        rule, mark = _table(
            decision, relation, ready, added, judge.threshold, small or agreed
        )
    return EmbargoTermsMark(
        decision=decision,
        embargo_id=event.embargo_id or "",
        decided_by=event.proposer or event.closed_by,
        log_index=event.log_index,
        committed_at=event.committed_at,
        view_log_index=view,
        end_time=end_time,
        in_force=None if in_force is None else in_force.embargo_id,
        in_force_end_time=None if in_force is None else in_force.end_time,
        relation=relation,
        fixes_ready=ready,
        past_one_year=past,
        small=small,
        quorum_agreed=agreed,
        rule=rule,
        mark=mark,
    )


def _terms_end(event: CaseEvent, walk: _Walk) -> datetime | None:
    """The end time of the terms *event* decides: its own, or, for a
    rejection, which carries none, its proposal's."""
    if event.end_time is not None:
        return event.end_time
    proposal = walk.open.get(event.embargo_id or "")
    return None if proposal is None else proposal.end_time


_DECISIONS: dict[CaseEventKind, TermsDecision] = {
    _K.EMBARGO_PROPOSED: _D.PROPOSE,
    _K.EMBARGO_START: _D.ACCEPT,
    _K.EMBARGO_REJECTED: _D.REJECT,
}

_EMBARGO_KINDS = (*_DECISIONS, _K.EMBARGO_CANCELLED, _K.EMBARGO_EXIT)


def _decision_of(event: CaseEvent) -> TermsDecision | None:
    """The decision *event* records, or ``None``: the embargo the case's
    creation seated is no decision on a proposal."""
    if event.embargo_id is None or GapLabel.SEATED_AT_CREATION in event.gaps:
        return None
    return _DECISIONS.get(event.kind)


def terms_marks(
    history: CaseEventHistory,
    *,
    extension_threshold: timedelta = EMBARGO_EXTENSION_THRESHOLD,
    extension_shares: ExtensionShares | None = None,
) -> list[EmbargoTermsMark]:
    """Mark each embargo proposal, and each Case Owner decision on one, in
    *history* by its terms (CEH-09-001).

    Read-only.  Each mark is made from what the history holds at the
    decision, so a later event never changes it.

    Args:
        history: One case's event history.
        extension_threshold: Once every vendor's fix is ready, the time an
            extension may add before proposing or accepting it is bad; this
            codebase's value is
            :data:`~vultron.measure.preferences.EMBARGO_EXTENSION_THRESHOLD`
            (CEH-09-016, CEH-09-017).
        extension_shares: While some vendor's fix is not ready, the
            small-extension share and the quorum share that make an
            extension reasonable; ``None`` takes this codebase's values,
            one-quarter and one (CEH-09-022, CEH-09-027).

    Returns:
        One mark per decision, in history order.

    Raises:
        ValueError: *extension_threshold* is negative.
    """
    if extension_threshold < timedelta(0):
        raise ValueError(
            f"the extension threshold {extension_threshold} is negative"
        )
    judge = _Judge(
        readiness=_FixReadiness(history),
        first=FirstEmbargo.of(history),
        quorum=QuorumReader(history),
        threshold=extension_threshold,
        shares=extension_shares or ExtensionShares(),
    )
    walk = _Walk()
    marks: list[EmbargoTermsMark] = []
    for event in _embargo_events(history.events):
        decision = _decision_of(event)
        if decision is not None:
            marks.append(_mark(decision, event, walk, judge))
        walk.step(event)
    return marks


def _embargo_events(events: Iterable[CaseEvent]) -> Iterable[CaseEvent]:
    return (e for e in events if e.kind in _EMBARGO_KINDS)


__all__ = ["one_year_after", "terms_marks"]
