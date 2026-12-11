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
"""Read a case ledger as a standing record (ADR-0190, level 1).

:func:`case_standing` composes the layers below it and adds no rule of its
own: the event history and the states reached come from one derivation
(:func:`~vultron.measure.history.derive_case`), the per-vendor sequences from
:func:`~vultron.measure.sequences.case_state_sequences`, and their scores
from :func:`~vultron.measure.scoring.score_case`, and its path-preference
counts from :func:`~vultron.measure.preferences.path_preferences`.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import timedelta
from typing import NamedTuple

from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import VultronInvalidStateTransitionError
from vultron.measure.baselines import (
    ordered_cs_events,
    outcome_change,
)
from vultron.measure.baselines.values import Outcomes
from vultron.measure.history import (
    CaseEventHistory,
    ReachedParticipant,
    ReachedState,
    derive_case,
)
from vultron.measure.ledger import CaseLedger
from vultron.measure.preferences import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    ExtensionShares,
    path_preferences,
)
from vultron.measure.scoring import (
    CaseScoreSummary,
    NotAJointStateError,
    recorded_defenses,
    score_case,
)
from vultron.measure.sequences import (
    CaseStateSequence,
    UnprojectableParticipant,
    UnprojectableReason,
    case_state_sequences,
)
from vultron.measure.standing.consent import CaseConsent, case_consent
from vultron.measure.standing.joint import (
    CasePrefix,
    NoJointStep,
    case_prefix,
    joint_step,
    vendor_numbers,
    vendors_by_number,
)
from vultron.measure.standing.model import (
    CaseStanding,
    DesideratumChange,
    ParticipantStanding,
    ScoredOption,
    StandingGap,
    StandingRecord,
)
from vultron.measure.standing.options import (
    CSOption,
    StepOption,
)

logger = logging.getLogger(__name__)


def _gapped(history: CaseEventHistory, gap: StandingGap) -> StandingRecord:
    """The record of a ledger with a hole: the gap, and no reading."""
    logger.warning(
        "Case %s: no standing record over a ledger with a hole: %s",
        history.case_id,
        gap.model_dump(exclude_defaults=True),
    )
    return StandingRecord(
        case_id=history.case_id, end_confirmed=history.end_confirmed, gap=gap
    )


def _unscored(
    participant: str, scores: CaseScoreSummary
) -> UnprojectableParticipant:
    """Why *participant* has no score.

    The projection names every participant with an event; one the ledger
    records with no event at all has none of its own case-state events.
    """
    for unprojectable in scores.unprojectable:
        if unprojectable.participant == participant:
            return unprojectable
    return UnprojectableParticipant(
        participant=participant,
        reason=UnprojectableReason.NO_CASE_STATE_EVENTS,
        detail="the participant has no event in the case event history",
    )


def _participant(
    reached: ReachedParticipant, case: CaseStanding, scores: CaseScoreSummary
) -> ParticipantStanding:
    vendor = scores.for_participant(reached.participant)
    return ParticipantStanding(
        participant=reached.participant,
        roles=reached.roles,
        joined=reached.joined,
        rm=reached.rm,
        case=case,
        sequence=None if vendor is None else vendor.sequence,
        scope=None if vendor is None else vendor.scope,
        unscored=None
        if vendor is not None
        else _unscored(reached.participant, scores),
    )


def _changes(
    outcomes: Outcomes, vendors: dict[int, str]
) -> tuple[DesideratumChange, ...]:
    """Each vendor's change in expected outcome, as *outcomes* holds it
    (:func:`~vultron.measure.baselines.outcome_change`)."""
    return tuple(
        DesideratumChange(
            vendor=vendors[key.vendor],
            other_vendor=None if key.other is None else vendors[key.other],
            notation=key.desideratum.notation,
            change=change,
        )
        for key, change in outcomes.items()
    )


def _unobservable_reason(
    option: StepOption,
    outcomes: Outcomes,
    unobservable: frozenset[CSEvent],
) -> str | None:
    """Why *option*'s change in expected outcome rests on an event the source
    cannot observe; ``None`` when it does not (CRD-02-005).

    It does when the option is such an event, which may already have happened,
    or when it changes the expected outcome of a desideratum that orders
    one, whose status the case cannot say.
    """
    if isinstance(option, CSOption) and option.event in unobservable:
        return (
            f"the source cannot observe {option.event.value} events, so this"
            " one may already have happened"
        )
    changed = {
        event
        for key, change in outcomes.items()
        if change
        for event in ordered_cs_events(key.desideratum) & unobservable
    }
    if not changed:
        return None
    names = ", ".join(event.value for event in CSEvent if event in changed)
    return (
        f"it changes the expected outcome of desiderata over {names},"
        " which the source cannot observe"
    )


def _unscored_option(option: StepOption, reason: str) -> ScoredOption:
    """*option* with *reason* in place of a number, as
    :func:`scored_option` gives it; an option that keeps its state needs no
    reason."""
    if option.source == option.destination:
        return ScoredOption(option=option)
    return ScoredOption(option=option, unscored=reason)


def scored_option(
    prefix: CasePrefix | None,
    numbers: dict[str, int],
    option: StepOption,
    unobservable: frozenset[CSEvent] = frozenset(),
) -> ScoredOption:
    """*option* with each vendor's change in expected outcome, if it has one.

    An option whose change rests on an event in *unobservable* carries the
    reason instead of a number (:func:`_unobservable_reason`).
    """
    if option.source == option.destination:
        return ScoredOption(option=option)
    if prefix is None:
        return ScoredOption(
            option=option,
            unscored="the case has no vendor to score an option for",
        )
    try:
        step = joint_step(prefix, numbers, option)
    except NoJointStep as exc:
        return ScoredOption(option=option, unscored=str(exc))
    outcomes = outcome_change(prefix, step)
    reason = _unobservable_reason(option, outcomes, unobservable)
    if reason is not None:
        return ScoredOption(option=option, unscored=reason)
    return ScoredOption(
        option=option, changes=_changes(outcomes, vendors_by_number(numbers))
    )


def _options_of(
    standing: ParticipantStanding,
) -> tuple[StepOption, ...]:
    """Every option *standing* allows, RM first, then CS, then EM, then a
    published defense."""
    return (
        *standing.rm_options,
        *standing.cs_options,
        *standing.em_options,
        *standing.defense_options,
    )


def _unaware_vendors(
    participants: Sequence[ParticipantStanding],
) -> list[str]:
    """The vendors not yet notified: the Vendor role, RM Start, no score."""
    return [
        p.participant
        for p in participants
        if CVDRole.VENDOR in p.cvd_roles
        and p.rm is RM.START
        and p.sequence is None
    ]


def _prefix(
    history: CaseEventHistory,
    sequences: Sequence[CaseStateSequence],
    participants: Sequence[ParticipantStanding],
    case: CaseStanding,
) -> CasePrefix | None:
    """Where the case stands in its joint model, from its participants'
    standings (:func:`~vultron.measure.standing.joint.case_prefix`).

    Raises:
        NotAJointStateError: a vendor stands where the walk has no state.
    """
    return case_prefix(
        history,
        sequences,
        {p.participant: p.rm for p in participants},
        case.em,
        _unaware_vendors(participants),
        case.pxa,
    )


def standing_prefix(
    record: StandingRecord, history: CaseEventHistory
) -> CasePrefix | None:
    """Where the case *record* reads stands in its joint model: the point
    its options are scored from, with its vendors numbered as
    :attr:`StandingRecord.vendors` lists them.  ``None`` with no vendor.

    Args:
        record: The case's standing record, with no gap.
        history: The event history *record* was read from.

    Raises:
        ValueError: *record* has a gap, so it holds no reading.
        NotAJointStateError: a vendor stands where the walk has no state.
    """
    if record.case is None:
        raise ValueError(
            f"case {record.case_id}'s record has a gap: no joint state"
        )
    sequences = case_state_sequences(history).sequences
    return _prefix(history, sequences, record.participants, record.case)


class CasePoint(NamedTuple):
    """Where a case stands at its last entry, and the joint model's point
    that its options are scored from.

    Fields:
        record: The standing record (:func:`case_standing`).
        prefix: The case's point in its joint model; ``None`` when the record
            has a gap, the case has no vendor, or a vendor stands where the
            joint model has no state.
        numbers: Each vendor's number in the joint model, by participant
            (:func:`~vultron.measure.standing.joint.vendor_numbers`); empty
            when the record has a gap.
        consent: The consent rows of the embargoes still available
            (:func:`~vultron.measure.standing.consent.case_consent`); none
            when the record has a gap.
    """

    record: StandingRecord
    prefix: CasePrefix | None
    numbers: dict[str, int]
    consent: CaseConsent = CaseConsent()


def case_standing(
    ledger: CaseLedger,
    unobservable: frozenset[CSEvent] = frozenset(),
    *,
    derived: tuple[CaseEventHistory, ReachedState] | None = None,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
    extension_shares: ExtensionShares | None = None,
) -> StandingRecord:
    """Where the case *ledger* records stands at its last entry: the record
    of :func:`case_point`, which documents each argument."""
    return case_point(
        ledger,
        unobservable,
        derived=derived,
        outlive_allowance=outlive_allowance,
        extension_shares=extension_shares,
    ).record


def case_point(
    ledger: CaseLedger,
    unobservable: frozenset[CSEvent] = frozenset(),
    *,
    derived: tuple[CaseEventHistory, ReachedState] | None = None,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
    extension_shares: ExtensionShares | None = None,
) -> CasePoint:
    """Where the case *ledger* records stands at its last entry.

    Args:
        ledger: One case's entries from the source a measure should trust,
            as :func:`vultron.measure.ledger.read_case_ledgers` selects it.
        unobservable: The case-state events the ledger's source cannot
            observe.  Each desideratum that orders one is unknown, and each
            option whose change in expected outcome rests on one carries the
            reason instead of a number (CRD-02-005).
        derived: :func:`~vultron.measure.history.derive_case` of *ledger*,
            when the caller has walked it already; walked here otherwise.
        outlive_allowance: The time after the first report of public
            awareness, a public exploit or observed attacks within which an
            embargo in force must end to meet the outlive goal; the protocol
            default is :data:`~vultron.measure.preferences.EMBARGO_OUTLIVE_ALLOWANCE`
            (CEH-08-002).
        extension_shares: The terms check's small-extension share and
            quorum share; ``None`` takes this codebase's values
            (CEH-09-030).

    Returns:
        The standing record: each participant's states, where each vendor's
        case stands on each desideratum, and the options allowed from here;
        with the joint model's point that scored the options, and the
        vendors' numbers there.  A ledger with a hole yields only the
        :class:`StandingGap` that names it, never a reading that hides it.
    """
    history, reached = derived if derived is not None else derive_case(ledger)
    try:
        em = reached.em()
    except VultronInvalidStateTransitionError as exc:
        register_gap = StandingGap.of(history, str(exc) or type(exc).__name__)
        assert register_gap is not None, "a register problem is a hole"
        return CasePoint(_gapped(history, register_gap), None, {})
    gap = StandingGap.of(history)
    if gap is not None:
        return CasePoint(_gapped(history, gap), None, {})
    sequences = case_state_sequences(history)
    scores = score_case(history)
    defenses = recorded_defenses(history)
    case = CaseStanding(
        em=em,
        pxa=reached.pxa,
        unobservable=unobservable,
        mitigation=defenses.mitigation,
        detection=defenses.detection,
    )
    participants = [
        _participant(p, case, scores) for p in reached.participants
    ]
    numbers = vendor_numbers(
        sequences.sequences, _unaware_vendors(participants)
    )
    options = [option for p in participants for option in _options_of(p)]
    try:
        prefix = _prefix(history, sequences.sequences, participants, case)
    except NotAJointStateError as exc:
        prefix = None
        scored = [_unscored_option(option, str(exc)) for option in options]
    else:
        scored = [
            scored_option(prefix, numbers, option, unobservable)
            for option in options
        ]
    record = StandingRecord(
        case_id=history.case_id,
        end_confirmed=history.end_confirmed,
        case=case,
        participants=participants,
        vendors=list(numbers),
        options=scored,
        path_preferences=path_preferences(
            history,
            outlive_allowance=outlive_allowance,
            extension_shares=extension_shares,
        ),
    )
    return CasePoint(record, prefix, numbers, case_consent(history))
