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
"""Count a case's path preferences from its event history (ADR-0182).

:func:`path_preferences` reads only the
:class:`~vultron.measure.history.CaseEventHistory`, never the ledger: the
invitations, answers and timeouts are its consent events, the revisions its
embargo starts, their proposers and the proposals never activated its
embargo proposals, and the case's close its ``CASE_CLOSED`` event.  The
embargo breaches are read from its public-state observations (ADR-0226).
Only the case's deployers come from elsewhere, the states the same walk
reached, since the history records no roles (:func:`case_deployers`).
``docs/topics/measuring_cvd/embargo_desiderata.md`` defines the measures.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import NamedTuple

from vultron.core.states.cs_invariants import CSEvent
from vultron.enums.roles import CVDRole
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    EventKind,
    GapLabel,
    IntervalForm,
    PublicStateObservation,
    ReachedState,
    SignalReport,
)
from vultron.measure.preferences.breach import BREACH_SIGNALS, EmbargoBreach
from vultron.measure.preferences.model import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    AttacksAfterClose,
    AttacksAfterDeployment,
    AttackTiming,
    CasePathCounts,
    DeploymentUndefined,
    DurationUndefined,
    EmbargoDuration,
    EmbargoOutlive,
    ParticipantPathCounts,
    PathPreferences,
)

logger = logging.getLogger(__name__)

_K = EventKind
_ANSWERS = frozenset({_K.CONSENT_AGREED, _K.CONSENT_DECLINED})


def _closed_out(timeout: CaseEvent, close: CaseEvent | None) -> bool:
    """Whether the Case Owner's close timed *timeout* out before its RSVP
    deadline (CM-23-014).

    The close's sweep follows the close entry, so a timeout before it is
    never the close's.  An Invite whose deadline is at or before the close's
    commit stamp had already lapsed, since expiry is evaluated lazily
    (CM-28-007), so it timed out at its deadline.  A timeout whose deadline
    the history lost, as a merge can, is read as the close's when it follows
    the close: nothing shows the deadline had passed.
    """
    return (
        close is not None
        and timeout.log_index > close.log_index
        and (timeout.deadline is None or timeout.deadline > close.committed_at)
    )


def _invitations(
    history: CaseEventHistory, participant: str, close: CaseEvent | None
) -> tuple[int, int, int]:
    """Count *participant*'s embargo Invites by how each first ended:
    answered, timed out at the deadline, and timed out by the close.

    An Invite is open from its row's ``CONSENT_INVITED`` event until the
    row's next answer or timeout, which ends it.  A row invited again after
    a timeout opens a new Invite (CM-18-003, EMB-17-003).

    Any agreement that ends an open Invite counts as answered: the
    participant's own reply, and also the Case Owner's agreement when it
    activates the embargo, and a signatory carried over to a revision that
    ends no later (CM-10-001).  The history records no actor on a consent
    event, so those cannot be told from a reply.  An actor field is added
    only if research needs the stricter count.
    """
    open_rows: set[str] = set()
    answered = timed_out = closed_out = 0
    for event in history.for_participant(participant):
        row = event.embargo_id
        if row is None:
            continue
        if event.kind is _K.CONSENT_INVITED:
            open_rows.add(row)
            continue
        if row not in open_rows:
            continue
        # Only a consent event carries a row (CEH-04-009): past the
        # invitation, it is an answer or a timeout, and either ends it.
        if event.kind in _ANSWERS:
            answered += 1
        elif _closed_out(event, close):
            closed_out += 1
        else:
            timed_out += 1
        open_rows.discard(row)
    return answered, timed_out, closed_out


def _participant(
    history: CaseEventHistory,
    participant: str,
    close: CaseEvent | None,
    report_closed: CaseEvent | None,
    attack: int | None,
) -> ParticipantPathCounts:
    """*participant*'s counts: its Invites, and whether attacks, first
    observed at log index *attack*, came after its report closure
    *report_closed*."""
    answered, timed_out, closed_out = _invitations(history, participant, close)
    return ParticipantPathCounts(
        participant=participant,
        answered=answered,
        timed_out=timed_out,
        timed_out_by_close=closed_out,
        attacks_after_close=(
            None
            if report_closed is None
            else AttacksAfterClose(
                close=report_closed,
                attack=_attack_timing(attack, report_closed),
            )
        ),
    )


class _Revisions(NamedTuple):
    """The case's embargo revisions, as :class:`CasePathCounts` names them."""

    default_replaced: bool
    count: int
    by_proposer: dict[str, int]


def _revisions(history: CaseEventHistory) -> _Revisions:
    """Whether the default embargo was replaced, and the other revisions,
    split by the participant that proposed each (CEH-08-011).

    The default embargo is the one the case's creation seated (EP-04-012);
    a revision is an embargo start that replaced an embargo in force.  Its
    proposer is the one its embargo's proposal names; a revision whose
    proposal the history lacks is counted, but by no proposer.
    """
    starts = history.of_kind(_K.EMBARGO_START)
    default = next(
        (
            s.embargo_id
            for s in starts
            if GapLabel.SEATED_AT_CREATION in s.gaps
        ),
        None,
    )
    proposers = {
        p.embargo_id: p.proposer for p in history.of_kind(_K.EMBARGO_PROPOSED)
    }
    default_replaced = False
    by_proposer: dict[str, int] = {}
    count = 0
    for start in starts:
        if start.replaces_embargo_id is None:
            continue
        if start.replaces_embargo_id == default:
            default_replaced = True
            continue
        count += 1
        proposer = proposers.get(start.embargo_id)
        if proposer is not None:
            by_proposer[proposer] = by_proposer.get(proposer, 0) + 1
    return _Revisions(default_replaced, count, by_proposer)


def _unactivated_proposals(history: CaseEventHistory) -> int:
    """The revision proposals the Case Owner never activated (CEH-08-010).

    A revision proposal is one made while an embargo was in force; it was
    activated when its embargo started.  One that was rejected, cancelled,
    or is still open never started.
    """
    started = {e.embargo_id for e in history.of_kind(_K.EMBARGO_START)}
    in_force: str | None = None
    count = 0
    for event in history.events:
        if event.kind is _K.EMBARGO_START:
            in_force = event.embargo_id
        elif event.kind is _K.EMBARGO_EXIT and event.embargo_id == in_force:
            in_force = None
        elif (
            event.kind is _K.EMBARGO_PROPOSED
            and in_force is not None
            and event.embargo_id not in started
        ):
            count += 1
    return count


def _first_events(
    history: CaseEventHistory, kind: CSEvent | EventKind
) -> dict[str, CaseEvent]:
    """Each participant's first event of *kind*, in the order the history
    first names each."""
    firsts: dict[str, CaseEvent] = {}
    for event in history.of_kind(kind):
        if event.participant is not None:
            firsts.setdefault(event.participant, event)
    return firsts


def _first_times(
    history: CaseEventHistory, kind: CSEvent | EventKind
) -> dict[str, datetime]:
    """Each participant's first event of *kind*, by its commit stamp."""
    return {
        participant: event.committed_at
        for participant, event in _first_events(history, kind).items()
    }


def _first_attack(history: CaseEventHistory) -> int | None:
    """The log index of the entry that first observed attacks, or ``None``
    when none did.

    The earlier of the first status reporting ``A`` and the case's ``A``
    event: the event is stamped when the CASE_MANAGER adopts it, which can
    follow a participant's report (CEH-03-012).
    """
    seen = [e.log_index for e in history.of_kind(CSEvent.A)]
    seen.extend(
        r.log_index for r in history.signal_reports if r.signal is CSEvent.A
    )
    return min(seen, default=None)


def _attack_timing(attack: int | None, point: CaseEvent) -> AttackTiming:
    """Where the first observed attacks, at log index *attack*, fall against
    *point*.  Attacks in *point*'s own entry are not after it: the entry
    does not order them."""
    if attack is None:
        return AttackTiming.NO_ATTACK
    if attack > point.log_index:
        return AttackTiming.AFTER
    return AttackTiming.BEFORE


def _deployers(
    reached: ReachedState, deployed: dict[str, CaseEvent]
) -> list[str]:
    """The deployers, given each participant's first fix-deployed event."""
    holders = [
        p.participant
        for p in reached.participants
        if p.participant in deployed
        or (p.joined and CVDRole.DEPLOYER.name in p.roles)
    ]
    # A participant that deployed is a deployer even when *reached* does not
    # list it; it follows those that *reached* orders, in history order.
    return holders + [d for d in deployed if d not in holders]


def case_deployers(
    history: CaseEventHistory, reached: ReachedState
) -> list[str]:
    """Every deployer of the case: in the order *reached* lists each, which
    is the order the ledger first records each, then any deployer *reached*
    omits, in history order.  A *reached* from the same walk omits none.

    A deployer is a participant that has joined and holds the Deployer role,
    or that has a fix-deployed event: the history emits that event only for
    a deployer, or for a participant whose records name no role
    (CEH-04-004).  An invitee that has not joined is outside the case.
    """
    return _deployers(reached, _first_events(history, CSEvent.D))


def _attacks_after_deployment(
    history: CaseEventHistory, reached: ReachedState, attack: int | None
) -> AttacksAfterDeployment:
    """Whether attacks were observed after every deployer had deployed."""
    deployed = _first_events(history, CSEvent.D)
    deployers = tuple(_deployers(reached, deployed))
    if not deployers:
        return AttacksAfterDeployment(
            undefined=DeploymentUndefined.NO_DEPLOYER
        )
    not_deployed = tuple(d for d in deployers if d not in deployed)
    if not_deployed:
        return AttacksAfterDeployment(
            deployers=deployers,
            not_deployed=not_deployed,
            undefined=DeploymentUndefined.NOT_ALL_DEPLOYED,
        )
    last = max((deployed[d] for d in deployers), key=lambda e: e.log_index)
    return AttacksAfterDeployment(
        deployers=deployers,
        all_deployed=last,
        attack=_attack_timing(attack, last),
    )


def _end_of(exit_: CaseEvent) -> datetime:
    """When an embargo really ended: at its end time when it reached it,
    since the stamp is then only the latest possible end (CEH-03-015)."""
    if exit_.ended_at_end_time and exit_.deadline is not None:
        return exit_.deadline
    return exit_.committed_at


def _duration(
    history: CaseEventHistory, close: CaseEvent | None
) -> EmbargoDuration:
    """The case's first embargo, across every revision, against the time
    until the last vendor's fix."""
    starts = history.of_kind(_K.EMBARGO_START)
    if not starts:
        return EmbargoDuration(undefined=DurationUndefined.NO_EMBARGO)
    start = starts[0]
    # An exit before any start ends an embargo whose start the input lacks,
    # as a merge missing the activation does; it is not this one's end.
    exit_ = next(
        (
            e
            for e in history.of_kind(_K.EMBARGO_EXIT)
            if e.log_index >= start.log_index
        ),
        None,
    )
    if exit_ is None:
        return EmbargoDuration(
            start=start.committed_at, undefined=DurationUndefined.NOT_ENDED
        )
    fixes = _first_times(history, CSEvent.F)
    vendors = _first_times(history, CSEvent.V)
    valid = _first_times(history, _K.REPORT_VALID)
    without_fix = tuple(v for v in vendors if v in valid and v not in fixes)
    last_fix = max(fixes.values(), default=None)
    end = _end_of(exit_)
    undefined: DurationUndefined | None = None
    if without_fix and close is None:
        undefined = DurationUndefined.FIX_PENDING
    elif last_fix is None:
        undefined = DurationUndefined.NO_FIX
    elif last_fix <= start.committed_at:
        undefined = DurationUndefined.FIXES_BEFORE_EMBARGO
    return EmbargoDuration(
        start=start.committed_at,
        end=end,
        last_fix=last_fix,
        vendors_without_fix=() if close is None else without_fix,
        undefined=undefined,
    )


def _exit_of(
    history: CaseEventHistory, embargo_id: str, from_index: int
) -> CaseEvent | None:
    """The first exit, at or after *from_index*, of the embargo in force:
    *embargo_id*, or the revision that last replaced it.

    An exit of an embargo a revision already replaced ends nothing in force,
    so it is not this embargo's end.
    """
    in_force = embargo_id
    for event in history.events:
        if event.log_index < from_index:
            continue
        if (
            event.kind is _K.EMBARGO_START
            and event.replaces_embargo_id == in_force
            and event.embargo_id is not None
        ):
            in_force = event.embargo_id
        elif event.kind is _K.EMBARGO_EXIT and event.embargo_id == in_force:
            return event
    return None


def _outlive(
    history: CaseEventHistory,
    report: SignalReport,
    close: CaseEvent | None,
    allowance: timedelta,
) -> EmbargoOutlive | None:
    """How long the embargo in force at *report* outlived it, or ``None``
    when no embargo was in force (ADR-0226).

    The exit is the first at or after the report's entry that ends the
    embargo or a revision continuing it (:func:`_exit_of`).  With no exit, a case close
    cuts the reading off, and without one it runs to the ledger's end.
    """
    if report.embargo_id is None:
        return None
    start = report.committed_at
    exit_ = _exit_of(history, report.embargo_id, report.log_index)
    as_of = history.last_committed_at
    if as_of is None:  # CaseEventHistory refuses this; narrowed for typing
        raise ValueError("a signal report with no ledger end to measure to")
    cut = close if exit_ is None else None
    if exit_ is not None:
        form, stop = IntervalForm.DONE, exit_.committed_at
    elif cut is not None:
        form, stop = IntervalForm.CUT_OFF, cut.committed_at
    else:
        form, stop = IntervalForm.OPEN, as_of
    ending = exit_ or cut
    end_time = report.embargo_end_time
    return EmbargoOutlive(
        report=report,
        form=form,
        exit=exit_,
        close=cut,
        as_of=as_of,
        # A close recorded before the report left the embargo no time to
        # outlive it in: 0, never negative, as CEH-07 cuts an interval off.
        delta=max(stop - start, timedelta(0)),
        time_left=None if end_time is None else end_time - start,
        allowance=allowance,
        gaps=() if ending is None else tuple(ending.gaps),
    )


def _embargo_roots(history: CaseEventHistory) -> dict[str, str]:
    """Each started embargo's first embargo, through every revision.

    A revision continues the embargo it replaces, as the outlive and
    duration readings take it (:func:`_exit_of`), so an embargo revised
    while P stood is breached once.
    """
    roots: dict[str, str] = {}
    for start in history.of_kind(_K.EMBARGO_START):
        if start.embargo_id is None:  # CaseEvent refuses this; for typing
            continue
        replaced = start.replaces_embargo_id
        roots[start.embargo_id] = (
            roots.get(replaced, replaced) if replaced else start.embargo_id
        )
    return roots


def _breaches(history: CaseEventHistory) -> list[EmbargoBreach]:
    """Each embargo that P or X reached while in force, once (CEH-08-007).

    A signal breaches only the embargo in force when the case first
    observed it: information already public when a later embargo starts
    breaks none.  Every observation of P or X received while a breached
    embargo was in force is a perspective on its one breach, and none is
    chosen over another or counted against anyone (CEH-08-008,
    CEH-08-009): "even if participant A says 'I posted it', that's still
    just one of the facts of the evidence for 'it's public'" (maintainer,
    2026-12-08).
    """
    roots = _embargo_roots(history)

    def chain(embargo: str | None) -> str | None:
        return None if embargo is None else roots.get(embargo, embargo)

    first_chain: dict[CSEvent, str | None] = {}
    for observation in history.observations:
        first_chain.setdefault(
            observation.signal, chain(observation.embargo_id)
        )
    #: Each breached chain's signals: those it was in force for when the
    #: case first observed them.
    breaching: dict[str, list[CSEvent]] = {}
    for signal in BREACH_SIGNALS:
        root = first_chain.get(signal)
        if root is not None:
            breaching.setdefault(root, []).append(signal)
    perspectives: dict[str, list[PublicStateObservation]] = {}
    for observation in history.observations:
        root = chain(observation.embargo_id)
        if observation.signal in BREACH_SIGNALS and root in breaching:
            perspectives.setdefault(root, []).append(observation)
    breaches: list[EmbargoBreach] = []
    for root, kept in perspectives.items():
        signals = breaching[root]
        first = next(p for p in kept if p.signal in signals)
        if first.embargo_id is None:  # its chain is a root; for typing
            continue
        breaches.append(
            EmbargoBreach(
                embargo_id=first.embargo_id,
                signals=signals,
                first_reported_at=first.committed_at,
                first_log_index=first.log_index,
                perspectives=kept,
            )
        )
    return breaches


def path_preferences(
    history: CaseEventHistory,
    reached: ReachedState,
    *,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
) -> PathPreferences:
    """Count the path preferences of the case *history* records.

    Read-only.  Every participant the history names gets its counts, a
    reporter or a coordinator as much as a vendor (ADR-0182).  A
    history with a hole gives wrong counts, not imprecise ones, so a caller
    refuses one first, as the standing record does (CEH-02-006).

    Args:
        history: One case's event history, as
            :func:`~vultron.measure.history.case_event_history` derives it.
        reached: The states the same walk reached, as
            :func:`~vultron.measure.history.derive_case` returns them beside
            *history*: the history records no roles, and the case's
            deployers are read from them (:func:`case_deployers`).
        outlive_allowance: The time after the first report of public
            awareness, a public exploit or observed attacks within which an
            embargo in force must end to meet the outlive goal; the protocol default is
            :data:`~vultron.measure.preferences.EMBARGO_OUTLIVE_ALLOWANCE`
            (CEH-08-002).

    Returns:
        One :class:`ParticipantPathCounts` per participant, in the order the
        history first names each, and the case's :class:`CasePathCounts`.
        Each participant's counts and the case's say where the first
        observed attacks fall: after its report closure, and after every
        deployer of the case had deployed (ADR-0229).

    Raises:
        ValueError: *outlive_allowance* is negative.
    """
    if outlive_allowance < timedelta(0):
        raise ValueError(
            f"the outlive allowance {outlive_allowance} is negative"
        )
    closes = history.of_kind(_K.CASE_CLOSED)
    close = closes[0] if closes else None
    participants = history.participants()
    revisions = _revisions(history)
    attack = _first_attack(history)
    report_closes = _first_events(history, _K.REPORT_CLOSED)
    counts = PathPreferences(
        case_id=history.case_id,
        participants=[
            _participant(history, p, close, report_closes.get(p), attack)
            for p in participants
        ],
        case=CasePathCounts(
            default_replaced=revisions.default_replaced,
            revisions=revisions.count,
            revisions_by_proposer=revisions.by_proposer,
            unactivated_proposals=_unactivated_proposals(history),
            duration=_duration(history, close),
            outlive=[
                reading
                for report in history.signal_reports
                if (
                    reading := _outlive(
                        history, report, close, outlive_allowance
                    )
                )
                is not None
            ],
            embargo_breaches=_breaches(history),
            attacks_after_deployment=_attacks_after_deployment(
                history, reached, attack
            ),
        ),
    )
    logger.debug(
        "Case %s: path preferences counted for %d participants",
        history.case_id,
        len(counts.participants),
    )
    return counts
