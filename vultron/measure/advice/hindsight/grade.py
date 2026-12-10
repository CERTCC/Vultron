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

"""Grading the step an entry took by its option's band and layer: the
entry's hindsight mark (#6672, #6888), and a participant's own deliberate
publication by whether the embargo in force bound it (ADR-0236).
"""

from __future__ import annotations

from collections.abc import Callable

from vultron.measure.advice.bands import BAND_ORDER, Band, deepest_layer
from vultron.measure.advice.case import (
    CHANCE_EVENT,
    KEEPS_EVERY_STATE,
    AdvisedOption,
    CaseAdvice,
    UnbandedOption,
)
from vultron.measure.advice.hindsight.beaten import (
    JudgedPoint,
    StepGoals,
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
    CONSENT_ONLY,
    DID_AS_WELL,
    NO_ADVICE,
    NO_ADVISED_OPTION,
    NO_STATE_CHANGE,
    REGISTER_PROBLEM,
    UNBOUND_PUBLISHER,
    UNLISTED_CHANCE,
    HindsightMark,
    NarrativeMark,
    advice_gap,
    no_band,
)
from vultron.measure.advice.hindsight.publisher import (
    BOUND,
    OwnPublication,
    PublisherStanding,
)
from vultron.measure.advice.hindsight.taken import (
    Machine,
    TakenOption,
    first_changed,
    reached_em,
    taken_option,
)
from vultron.measure.history import CaseEventHistory, ReachedState
from vultron.measure.history.kinds import CONSENT_KINDS


def _best_band(advice: CaseAdvice) -> Band | None:
    """The first shaded band, harm-free then trade-off, holding any option."""
    for band in BAND_ORDER:
        if band is not Band.UNHELPFUL and advice.band(band).options:
            return band
    return None


def _goals(
    advised: AdvisedOption,
    advice: CaseAdvice,
    point_before: Callable[[], JudgedPoint | None] | None,
) -> StepGoals | None:
    """*advised* graded goal by goal from the point *point_before* gives;
    ``None`` with no point reader.

    Raises:
        ValueError: the reader gives no point, which a banded option, scored
            from one, always has.
    """
    if point_before is None:
        return None
    point = point_before()
    if point is None:
        raise ValueError("a banded option is scored from a joint point")
    return point_goals(
        point, advised.option, (m.option for m in advice.options)
    )


def _graded(
    log_index: int,
    advised: AdvisedOption,
    advice: CaseAdvice,
    point_before: Callable[[], JudgedPoint | None] | None,
) -> NarrativeMark:
    goals = _goals(advised, advice, point_before)
    if advised.band is Band.UNHELPFUL:
        return NarrativeMark(
            log_index=log_index,
            mark=HindsightMark.BAD if advised.harms else HindsightMark.NEUTRAL,
            option=advised.option,
            band=advised.band,
            goals=goals,
        )
    if advised.layer == 1 and advised.band is _best_band(advice):
        mark = HindsightMark.BEST
    elif advised.band is Band.HARM_FREE:
        mark = HindsightMark.GOOD
    else:
        mark = HindsightMark.SUB_OPTIMAL
    return NarrativeMark(
        log_index=log_index,
        mark=mark,
        option=advised.option,
        band=advised.band,
        layer=advised.layer,
        deepest_layer=deepest_layer(m.layer for m in advice.options),
        note=DID_AS_WELL if advised.dominated_by_harm_free else None,
        goals=goals,
    )


def _unbanded(log_index: int, unbanded: UnbandedOption) -> NarrativeMark:
    if unbanded.reason == KEEPS_EVERY_STATE:
        mark, note = HindsightMark.NEUTRAL, None
    elif unbanded.reason == CHANCE_EVENT:
        mark, note = HindsightMark.CHANCE, CHANCE_EVENT
    else:
        mark, note = HindsightMark.NOT_GRADED, no_band(unbanded.reason)
    return NarrativeMark(
        log_index=log_index, mark=mark, option=unbanded.option, note=note
    )


def _taken_mark(
    log_index: int,
    taken: TakenOption | None,
    advice: CaseAdvice,
    point_before: Callable[[], JudgedPoint | None] | None,
    chance: bool,
) -> NarrativeMark:
    """The mark of the step that took *taken*: graded by its band, or by
    why it has none; with no option, chance for an X or A change, or not
    graded."""
    if isinstance(taken, AdvisedOption):
        return _graded(log_index, taken, advice, point_before)
    if isinstance(taken, UnbandedOption):
        return _unbanded(log_index, taken)
    return NarrativeMark(
        log_index=log_index,
        mark=HindsightMark.CHANCE if chance else HindsightMark.NOT_GRADED,
        note=UNLISTED_CHANCE if chance else NO_ADVISED_OPTION,
    )


def _broken_embargo(
    log_index: int,
    before: ReachedState,
    after: ReachedState,
    advice: CaseAdvice | None,
    publisher: str,
) -> NarrativeMark:
    """The mark of a bound publisher's own deliberate publication: bad,
    whatever the advice (SHD-09-028, ADR-0236).

    The line names the publisher's own option of the advice that makes the
    publication, when the advice is open and lists it one, and no option
    otherwise, as for a Reporter, which holds no option of the advice: no
    other participant's option names the step, so none is blamed for it.
    """
    own = (
        None
        if advice is None or advice.gap is not None
        else taken_option(advice, before, after, publisher, own_only=True)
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
    it is, when it is a participant's own deliberate publication that the
    advice grades, or ``None``.

    A public exploit forcing P comes first (SHD-09-013), and an entry that
    also makes an exploit public or attacks observed is left to that chance
    event.  A participant's own deliberate publication is then graded by
    its standing (ADR-0236): chance while an embargo it had not agreed to
    was in force, bad while one bound it, and by the advice with none in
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


def _weighed_unchanged(log_index: int, changes_consent: bool) -> NarrativeMark:
    """The mark of an entry that changes no state the advice weighs: not
    graded when it changes a consent, which the advice does not weigh, and
    otherwise neutral, since it changes no state and shifts no outcome."""
    if changes_consent:
        mark, note = HindsightMark.NOT_GRADED, CONSENT_ONLY
    else:
        mark, note = HindsightMark.NEUTRAL, NO_STATE_CHANGE
    return NarrativeMark(log_index=log_index, mark=mark, note=note)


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
    advice_before: Callable[[], CaseAdvice | None],
    actor: str | None = None,
    *,
    ended_on_own_terms: bool = False,
    changes_consent: bool = False,
    point_before: Callable[[], JudgedPoint | None] | None = None,
    publication: OwnPublication | None = None,
) -> NarrativeMark:
    """The hindsight mark of the entry at *log_index* (#6672, #6888).

    Every entry gets a mark: one that changes no state is neutral, and one
    whose change the case advice does not grade is not graded, with why.

    Args:
        log_index: The entry's log index.
        before: The states the case had reached just before the entry.
        after: The states it reached with the entry.
        advice_before: Gives the case advice open just before the entry
            (:func:`~vultron.shadow.analysis.prefix_advice`), or ``None``
            before the case's first entry.  It is called only for an entry
            that changes a state the advice weighs, since working out the
            advice costs far more than the mark of an entry that changes
            none.
        actor: The entry's acting actor, whose own option is preferred when
            several participants' options make the same change.
        ended_on_own_terms: Whether the case's embargo had ended on its own
            terms at or before the entry (:func:`~.chance.embargo_ended_on_own_terms`):
            the one case in which the vul becoming public, with no public
            exploit before it, is graded as a participant's publication.
        changes_consent: Whether the entry changes a participant's embargo
            consent (:func:`consent_entries`).  An entry that changes no
            other state is then not graded, since the case advice weighs
            no consent, rather than neutral.
        point_before: Gives where the case stood just before the entry,
            the point *advice_before*'s advice was read from, with its open
            options judged (:func:`~.beaten.judged_point`).  When given, a
            line whose option has a band is also graded goal by goal:
            beaten or not beaten by the options open there, with what it
            gained and lost, and what a trade traded (SHD-09-024 to
            SHD-09-026).  It is called only for such a line.
        publication: A participant's own statement, at or before the
            entry, that it made the vul public deliberately, with how the
            embargo in force then stood to it
            (:func:`~.publisher.own_publication`).  For an entry that makes
            the public aware, it replaces the order rule: bad while that
            embargo bound the publisher, whatever the advice, chance while
            it had not agreed to it, and graded by the publisher's own
            options with no embargo in force (SHD-09-027 to SHD-09-030).
            A public exploit forcing the awareness still makes it chance
            (SHD-09-013).

    Raises:
        ValueError: *point_before* gives no joint point for a step whose
            option has a band, which only an option scored from one has.
    """

    def with_no_option(mark: HindsightMark, note: str) -> NarrativeMark:
        return NarrativeMark(log_index=log_index, mark=mark, note=note)

    machine = first_changed(before, after)
    if machine is None:
        return _weighed_unchanged(log_index, changes_consent)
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
            advice_before(),
            graded_publication.publisher,
        )
    # X or A is chance whatever the advice; the advice only names its option.
    chance = public and made_chance(before, after)
    advice = advice_before()
    gap = None if advice is None else advice.gap
    if advice is None or gap is not None:
        if chance:
            return with_no_option(HindsightMark.CHANCE, UNLISTED_CHANCE)
        return with_no_option(
            HindsightMark.NOT_GRADED,
            NO_ADVICE if gap is None else advice_gap(gap),
        )
    if machine is Machine.EMBARGO and reached_em(after) is None:
        return with_no_option(HindsightMark.NOT_GRADED, REGISTER_PROBLEM)
    taken = (
        taken_option(advice, before, after, actor)
        if graded_publication is None
        # The publisher's own step, named only by its own option (ADR-0236).
        else taken_option(
            advice, before, after, graded_publication.publisher, own_only=True
        )
    )
    return _taken_mark(log_index, taken, advice, point_before, chance)


__all__ = [
    "consent_entries",
    "hindsight_mark",
]
