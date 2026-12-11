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

"""Grading the step an entry took goal by goal: the entry's hindsight mark
(#6672, #6888, ADR-0235), a participant's own deliberate publication by
whether the embargo in force bound it (ADR-0236), and a published
mitigation or detection by the option that publishes it (ADR-0228, #7328).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.measure.advice.hindsight.beaten import (
    JudgedPoint,
    judged_point,
    point_goals,
)
from vultron.measure.advice.hindsight.chance import (
    forced_by_exploit,
    made_chance,
    made_public,
    unchosen_publicity,
)
from vultron.measure.advice.hindsight.mark import (
    BOUND_PUBLISHER,
    CHANCE_EVENT,
    CONSENT_ONLY,
    KEEPS_EVERY_STATE,
    NO_ADVICE,
    NO_ADVISED_OPTION,
    NO_STATE_CHANGE,
    REGISTER_PROBLEM,
    UNBOUND_PUBLISHER,
    VERDICT_MARKS,
    HindsightMark,
    NarrativeMark,
    advice_gap,
    no_step,
)
from vultron.measure.advice.hindsight.publisher import (
    BOUND,
    OwnPublication,
    PublisherStanding,
)
from vultron.measure.advice.hindsight.taken import (
    Machine,
    first_changed,
    reached_em,
    taken_option,
)
from vultron.measure.advice.options import is_chance_option
from vultron.measure.baselines import EventKind
from vultron.measure.history import (
    CaseEventHistory,
    CaseEventKind,
    EventKind as HistoryKind,
    ReachedState,
)
from vultron.measure.history.kinds import CONSENT_KINDS
from vultron.measure.scoring import RECORDED_DEFENSE_EVENTS
from vultron.measure.standing import (
    DEFENSE_OPTION_FACTS,
    CasePoint,
    PECOption,
    ScoredOption,
    StandingGap,
)


class PointBefore(NamedTuple):
    """Where the case stood just before an entry: the options its standing
    record allows, any of which the entry may have taken, and its open
    options judged goal by goal.

    Fields:
        options: Every allowed option there, in the record's order.
        gap: The holes that keep the ledger there from a reading, or
            ``None``.
        judged: The open options, judged (:func:`~.beaten.judged_point`);
            ``None`` when the case has no joint point there.
    """

    options: tuple[ScoredOption, ...]
    gap: StandingGap | None
    judged: JudgedPoint | None

    @classmethod
    def of(cls, point: CasePoint) -> PointBefore:
        """*point*'s options, with its open options judged goal by goal."""
        record = point.record
        return cls(tuple(record.options), record.gap, judged_point(point))


def ungraded_reason(scored: ScoredOption) -> str | None:
    """Why a step that took *scored* grades nothing: it keeps every state, the
    chance model holds no step for it, or no participant chooses it;
    ``None`` for an open option, which is graded."""
    if scored.advice:
        return KEEPS_EVERY_STATE
    if scored.unscored is not None:
        return scored.unscored
    if is_chance_option(scored.option):
        return CHANCE_EVENT
    return None


def _graded(
    log_index: int, taken: ScoredOption, point: PointBefore
) -> NarrativeMark:
    """*taken* graded goal by goal against every option open at *point*.

    Raises:
        ValueError: *point* has no joint point, which an open option, scored
            from one, always has.
    """
    if point.judged is None:
        raise ValueError("an open option is scored from a joint point")
    listed = (s.option for s in point.options if ungraded_reason(s) is None)
    goals = point_goals(point.judged, taken.option, listed)
    return NarrativeMark(
        log_index=log_index,
        mark=VERDICT_MARKS[goals.verdict],
        option=taken.option,
        goals=goals,
    )


def _ungraded(
    log_index: int, taken: ScoredOption, reason: str
) -> NarrativeMark:
    if reason == KEEPS_EVERY_STATE:
        mark, note = HindsightMark.NEUTRAL, reason
    elif reason == CHANCE_EVENT:
        mark, note = HindsightMark.CHANCE, reason
    else:
        mark, note = HindsightMark.NOT_GRADED, no_step(reason)
    return NarrativeMark(
        log_index=log_index, mark=mark, option=taken.option, note=note
    )


def _taken_mark(
    log_index: int,
    taken: ScoredOption | None,
    point: PointBefore,
    chance: bool,
) -> NarrativeMark:
    """The mark of the step that took *taken*: graded goal by goal, or by
    why it grades nothing; with no option, chance for an X or A change, or
    not graded."""
    if taken is None:
        return NarrativeMark(
            log_index=log_index,
            mark=HindsightMark.CHANCE if chance else HindsightMark.NOT_GRADED,
            note=CHANCE_EVENT if chance else NO_ADVISED_OPTION,
        )
    reason = ungraded_reason(taken)
    if reason is not None:
        return _ungraded(log_index, taken, reason)
    return _graded(log_index, taken, point)


def _broken_embargo(
    log_index: int,
    before: ReachedState,
    after: ReachedState,
    point: PointBefore | None,
    publisher: str,
) -> NarrativeMark:
    """The mark of a bound publisher's own deliberate publication: bad,
    whatever the options open (SHD-09-028, ADR-0236).

    The line names the publisher's own option open before the entry that
    makes the publication, when there is one, and no option otherwise, as
    for a Reporter, which holds no such option: no other participant's
    option names the step, so none is blamed for it.
    """
    own = (
        None
        if point is None or point.gap is not None
        else taken_option(
            point.options,
            before,
            after,
            publisher,
            ungraded_reason,
            own_only=True,
        )
    )
    return NarrativeMark(
        log_index=log_index,
        mark=HindsightMark.BAD,
        option=None if own is None else own.option,
        note=BOUND_PUBLISHER,
    )


def _publication_rule(
    before: ReachedState,
    after: ReachedState,
    ended_on_own_terms: bool,
    publication: OwnPublication | None,
) -> tuple[str | None, OwnPublication | None]:
    """Why a public-state entry is chance, or ``None``, and the publication
    it is, when it is a participant's own deliberate publication that is
    graded, or ``None``.

    A public exploit forcing P comes first (SHD-09-013), and an entry that
    also makes an exploit public or attacks observed is left to that chance
    event.  A participant's own deliberate publication is then graded by
    its standing (ADR-0236): chance while an embargo it had not agreed to
    was in force, bad while one bound it, and goal by goal with none in
    force.  Any other P keeps the order rule (:func:`unchosen_publicity`).
    """
    deliberate = (
        publication is not None
        and made_public(before, after)
        and not made_chance(before, after)
        and not forced_by_exploit(before, after)
    )
    if publication is None or not deliberate:
        return unchosen_publicity(before, after, ended_on_own_terms), None
    if publication.standing is PublisherStanding.NOT_BOUND:
        return UNBOUND_PUBLISHER, None
    return None, publication


class RecordedAnswer(NamedTuple):
    """A participant's answer to an embargo Invite, as an entry records it:
    whose row, for which embargo, and whether it agreed or declined."""

    participant: str
    embargo_id: str
    trigger: PEC_Trigger


#: The consent events that record an answer, and the answer each is.
_ANSWER_TRIGGERS: dict[CaseEventKind, PEC_Trigger] = {
    HistoryKind.CONSENT_AGREED: PEC_Trigger.AGREE,
    HistoryKind.CONSENT_DECLINED: PEC_Trigger.DECLINE,
}


def recorded_answers(
    history: CaseEventHistory, log_index: int
) -> tuple[RecordedAnswer, ...]:
    """Each consent answer the entry at *log_index* records, in history
    order (CEH-04-008)."""
    return tuple(
        RecordedAnswer(event.participant, event.embargo_id, trigger)
        for event in history.events
        if event.log_index == log_index
        and (trigger := _ANSWER_TRIGGERS.get(event.kind)) is not None
        and event.participant is not None
        and event.embargo_id is not None
    )


def _open_answer(
    answers: tuple[RecordedAnswer, ...],
    actor: str | None,
    judged: JudgedPoint,
) -> PECOption | None:
    """The one open answer of *judged* that *answers* records, given by its
    own participant, the entry's *actor*; ``None`` when the entry records
    no single such answer."""
    if len(answers) != 1:
        return None
    (recorded,) = answers
    if recorded.participant != actor:
        return None
    for option in judged.consent.answers():
        if (option.participant, option.embargo_id, option.trigger) == recorded:
            return option
    return None


def _consent_mark(
    log_index: int,
    answers: tuple[RecordedAnswer, ...],
    actor: str | None,
    point_before: Callable[[], PointBefore | None],
) -> NarrativeMark:
    """The mark of an entry that changes only embargo consent: graded goal
    by goal when it is its participant's own answer to an Invite open before
    it (#6677), and otherwise not graded."""

    def not_graded(note: str) -> NarrativeMark:
        return NarrativeMark(
            log_index=log_index, mark=HindsightMark.NOT_GRADED, note=note
        )

    if not answers:
        return not_graded(CONSENT_ONLY)
    point = point_before()
    if point is not None and point.gap is not None:
        return not_graded(advice_gap(point.gap))
    if point is None or point.judged is None:
        return not_graded(NO_ADVICE)
    judged = point.judged
    taken = _open_answer(answers, actor, judged)
    if taken is None:
        return not_graded(CONSENT_ONLY)
    listed = (s.option for s in point.options if ungraded_reason(s) is None)
    goals = point_goals(judged, taken, listed)
    return NarrativeMark(
        log_index=log_index,
        mark=VERDICT_MARKS[goals.verdict],
        option=taken,
        goals=goals,
    )


def recorded_defense_facts(
    history: CaseEventHistory,
) -> dict[int, frozenset[EventKind]]:
    """The facts a published defense causes that each entry of *history*
    records, by log index, as the joint model's optional events
    (:data:`~vultron.measure.standing.DEFENSE_OPTION_FACTS`, CEH-04-029,
    CEH-04-030, CEH-04-032, ADR-0228); an entry that records none is not
    listed.

    The history records each fact only at its first entry, so a later
    publication of the same kind records none.  A published mitigation or
    detection with no available one before it records both, the available
    one implied by the publication.  A fix published is no option's fact,
    so it is left out: an entry that records only it changes nothing a mark
    grades.
    """
    found: dict[int, set[EventKind]] = {}
    for event in history.events:
        fact = RECORDED_DEFENSE_EVENTS.get(event.kind)
        if fact is not None and fact in DEFENSE_OPTION_FACTS:
            found.setdefault(event.log_index, set()).add(fact)
    return {index: frozenset(facts) for index, facts in found.items()}


def consent_entries(history: CaseEventHistory) -> frozenset[int]:
    """The log indices of the entries that change a participant's embargo
    consent: each caused an embargo invitation, a consent answer or a
    timed-out invitation in *history* (CEH-04-008, CEH-04-017)."""
    return frozenset(
        event.log_index
        for event in history.events
        if event.kind in CONSENT_KINDS
    )


def hindsight_mark(
    log_index: int,
    before: ReachedState,
    after: ReachedState,
    point_before: Callable[[], PointBefore | None],
    actor: str | None = None,
    *,
    ended_on_own_terms: bool = False,
    changes_consent: bool = False,
    answers: tuple[RecordedAnswer, ...] = (),
    publication: OwnPublication | None = None,
    defenses: frozenset[EventKind] = frozenset(),
) -> NarrativeMark:
    """The hindsight mark of the entry at *log_index* (#6672, #6888,
    ADR-0235).

    Every entry gets a mark: a step that took an open option is not beaten
    or beaten by the options open before it (SHD-09-024), one that changes
    no state is neutral, and one whose change the case advice does not
    grade is chance or not graded, with why.

    Args:
        log_index: The entry's log index.
        before: The states the case had reached just before the entry.
        after: The states it reached with the entry.
        point_before: Gives where the case stood just before the entry
            (:meth:`PointBefore.of`), or ``None`` before the case's first
            entry.  It is called only for an entry that changes a state the
            advice weighs, since judging the options costs far more than
            the mark of an entry that changes none.
        actor: The entry's acting actor, whose own option is preferred when
            several participants' options make the same change.
        ended_on_own_terms: Whether the case's embargo had ended on its own
            terms at or before the entry (:func:`~.chance.embargo_ended_on_own_terms`):
            the one case in which the vul becoming public, with no public
            exploit before it, is graded as a participant's publication.
        changes_consent: Whether the entry changes a participant's embargo
            consent (:func:`consent_entries`).  An entry that changes no
            other state is then graded as its participant's answer to an
            open Invite, or not graded, rather than neutral.
        answers: The consent answers the entry records
            (:func:`recorded_answers`).  An entry that changes only
            consent, and records one answer that its own sender, *actor*,
            gives to an Invite open before it, is graded goal by goal by
            the options open there; any other consent-only entry is not
            graded (#6677).
        publication: A participant's own statement, at or before the
            entry, that it made the vul public deliberately, with how the
            embargo in force then stood to it
            (:func:`~.publisher.own_publication`).  For an entry that makes
            the public aware, it replaces the order rule: bad while that
            embargo bound the publisher, whatever the options open, chance
            while it had not agreed to it, and graded by the publisher's own
            options with no embargo in force (SHD-09-027 to SHD-09-030).
            A public exploit forcing the awareness still makes it chance
            (SHD-09-013).
        defenses: The defensive facts the entry records, as a published
            defense causes them (:func:`recorded_defense_facts`); a fix
            published is none of them.  An entry that changes no other
            state the advice weighs is graded by the published defense
            that causes exactly these facts, the option of a participant
            that holds the coordinator's controller, and is otherwise not
            graded (SHD-09-032).  Publishing never makes the case public
            (CEH-12-009), so it is never a public-state change.

    Raises:
        ValueError: *point_before* gives no joint point for a step that took
            an open option, which only an option scored from one is.
    """

    def with_no_option(mark: HindsightMark, note: str) -> NarrativeMark:
        return NarrativeMark(log_index=log_index, mark=mark, note=note)

    machine = first_changed(before, after, defenses)
    if machine is None:
        if changes_consent:
            return _consent_mark(log_index, answers, actor, point_before)
        return with_no_option(HindsightMark.NEUTRAL, NO_STATE_CHANGE)
    public = machine is Machine.PUBLIC
    unchosen, graded_publication = (
        _publication_rule(before, after, ended_on_own_terms, publication)
        if public
        else (None, None)
    )
    if unchosen is not None:
        return with_no_option(HindsightMark.CHANCE, unchosen)
    if graded_publication is not None and graded_publication.standing in BOUND:
        return _broken_embargo(
            log_index,
            before,
            after,
            point_before(),
            graded_publication.publisher,
        )
    # X or A is chance whatever the advice; the record only names its option.
    chance = public and made_chance(before, after)
    point = point_before()
    gap = None if point is None else point.gap
    if point is None or gap is not None:
        if chance:
            return with_no_option(HindsightMark.CHANCE, CHANCE_EVENT)
        return with_no_option(
            HindsightMark.NOT_GRADED,
            NO_ADVICE if gap is None else advice_gap(gap),
        )
    if machine is Machine.EMBARGO and reached_em(after) is None:
        return with_no_option(HindsightMark.NOT_GRADED, REGISTER_PROBLEM)
    # A deliberate publication is named only by its publisher's own option
    # (ADR-0236).
    taken = taken_option(
        point.options,
        before,
        after,
        actor if graded_publication is None else graded_publication.publisher,
        ungraded_reason,
        own_only=graded_publication is not None,
        defenses=defenses,
    )
    return _taken_mark(log_index, taken, point, chance)


__all__ = [
    "PointBefore",
    "RecordedAnswer",
    "consent_entries",
    "hindsight_mark",
    "recorded_answers",
    "recorded_defense_facts",
    "ungraded_reason",
]
