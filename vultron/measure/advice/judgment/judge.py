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

"""Judging each open option on every goal of the case (ADR-0235).

:func:`judge_options` reads, for each open option and each goal of the
case (:func:`case_goal_keys`), the
:class:`~vultron.measure.advice.goals.GoalJudgment` after it, and compares
the options (:mod:`.compare`).  Every view judges the whole case's goals; a
view picks only whose options are listed.  It writes nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence, Set as AbstractSet

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice.goals import judge_goal, judge_invite
from vultron.measure.advice.invite_goals import (
    GoalKey,
    InviteGoal,
    invite_goals,
)
from vultron.measure.advice.judgment.compare import (
    CaseJudgment,
    OptionJudgment,
    advise_judgments,
)
from vultron.measure.advice.needed import (
    NeededEvent,
    Viewer,
    holds,
    needed_events,
    option_controller,
)
from vultron.measure.advice.options import (
    Option,
    open_options,
    option_after,
    option_label,
    owner_row,
)
from vultron.measure.advice.premises import asserted_goals
from vultron.measure.baselines import (
    VendorDesideratum,
    desiderata_readings,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.baselines.values import CasePrefix, deployers
from vultron.measure.standing.consent import CaseConsent


def case_desiderata(
    vendor_count: int, deployers: AbstractSet[int] = frozenset()
) -> tuple[VendorDesideratum, ...]:
    """Every desideratum the case is judged on: each scope desideratum of
    each vendor, vendor 1 first, *deployers* numbering those that also
    deploy (:func:`~vultron.measure.baselines.scope_desiderata`).  Every
    view judges the whole case's desiderata; a view picks only whose
    options are listed.

    Raises:
        ValueError: *vendor_count* is less than one.
    """
    if vendor_count < 1:
        raise ValueError(f"a case needs at least one vendor: {vendor_count}")
    return tuple(
        VendorDesideratum(d, number)
        for number in range(1, vendor_count + 1)
        for d in scope_desiderata(number in deployers)
    )


def case_goal_keys(
    vendor_count: int,
    consent: CaseConsent | None = None,
    deployers: AbstractSet[int] = frozenset(),
) -> tuple[GoalKey, ...]:
    """Every goal the case is judged on: each vendor's desiderata
    (:func:`case_desiderata`, *deployers* numbering those that also
    deploy), then the goal of each embargo Invite in *consent*, for its
    invitee (:func:`~.invite_goals.invite_goals`).

    Raises:
        ValueError: *vendor_count* is less than one.
    """
    return (
        *case_desiderata(vendor_count, deployers),
        *invite_goals(consent),
    )


def judge_option(
    prefix: CasePrefix,
    option: Option,
    desiderata: Sequence[GoalKey],
    unobservable: frozenset[CSEvent] = frozenset(),
    consent: CaseConsent | None = None,
) -> OptionJudgment:
    """*option*, judged on each of *desiderata* (SHD-03-007).

    Each desideratum's state is the classifier's at *prefix* extended by
    *option*, with the Case Owner's row from *consent* held
    (:func:`~.options.owner_row`); each Invite goal's is read from the
    Invites in *consent* (:func:`~.goals.judge_invite`).

    Raises:
        ValueError: *option* is not open from ``prefix.state``,
            *desiderata* names a vendor the case does not hold, or an
            Invite that *consent* does not.
    """
    after, after_row = option_after(prefix, option, consent)
    before_row = owner_row(prefix, consent)
    before_readings = desiderata_readings(prefix, before_row)
    after_readings = desiderata_readings(after, after_row)
    goals = []
    needed: list[NeededEvent] = []
    for key in desiderata:
        if isinstance(key, InviteGoal):
            if consent is None:
                raise ValueError(
                    f"{key.participant}'s Invite on {key.embargo_id} is"
                    " judged with no consent rows"
                )
            goal = judge_invite(key, option, consent)
        elif key not in before_readings:
            raise ValueError(
                f"vendor {key.vendor} is not a vendor of the case"
            )
        else:
            goal = judge_goal(
                key,
                before_readings[key],
                after_readings[key],
                unknown=bool(
                    ordered_cs_events(key.desideratum) & unobservable
                ),
            )
        goals.append(goal)
        if goal.zone is not None:
            needed += needed_events(key, after)
    judged = asserted_goals(option, goals, frees_start=after_row != before_row)
    return OptionJudgment(option, judged, tuple(needed))


def controls(viewer: Viewer | None, option: Option) -> bool:
    """Whether *viewer* controls *option*; the whole case's view, *viewer*
    ``None``, controls every one (SHD-03-019)."""
    return holds(viewer, option_controller(option))


def compare_judgments(
    desiderata: Sequence[GoalKey],
    judgments: Iterable[OptionJudgment],
    viewer: Viewer | None = None,
) -> CaseJudgment:
    """*viewer*'s advice over *judgments*, each in its group (SHD-03-011).

    Raises:
        ValueError: a judgment is not on *desiderata*.
    """
    keys = list(desiderata)
    found = list(judgments)
    for judgment in found:
        if [g.key for g in judgment.goals] != keys:
            raise ValueError(
                f"{option_label(judgment.option)} is not judged on the case's"
                " desiderata"
            )
    return CaseJudgment(tuple(keys), viewer, advise_judgments(found))


def view_judgments(
    desiderata: Sequence[GoalKey],
    judgments: Iterable[OptionJudgment],
    viewer: Viewer | None = None,
) -> CaseJudgment:
    """*viewer*'s advice over those of *judgments* it controls
    (SHD-03-019), compared among themselves (:func:`compare_judgments`).

    The options are judged once, on the whole case's *desiderata*, for
    every view: a view picks only whose options are listed.

    Raises:
        ValueError: a judgment is not on *desiderata*.
    """
    return compare_judgments(
        desiderata,
        (j for j in judgments if controls(viewer, j.option)),
        viewer,
    )


def judge_each(
    prefix: CasePrefix,
    options: Iterable[Option],
    unobservable: frozenset[CSEvent] = frozenset(),
    consent: CaseConsent | None = None,
) -> tuple[tuple[GoalKey, ...], tuple[OptionJudgment, ...]]:
    """Every goal of the case (:func:`case_goal_keys`), and each of
    *options* judged on them from *prefix* with *consent*
    (:func:`judge_option`).

    Raises:
        ValueError: an option is not open from ``prefix.state``.
    """
    state = prefix.state
    desiderata = case_goal_keys(len(state.vendors), consent, deployers(state))
    return desiderata, tuple(
        judge_option(prefix, m, desiderata, unobservable, consent)
        for m in options
    )


def judge_options(
    prefix: CasePrefix,
    options: Iterable[Option] | None = None,
    *,
    viewer: Viewer | None = None,
    unobservable: frozenset[CSEvent] = frozenset(),
    consent: CaseConsent | None = None,
) -> CaseJudgment:
    """The goal-by-goal advice over *options* from *prefix* (ADR-0235).

    Every option is judged on every goal of the case
    (:func:`case_goal_keys`), whoever's view it is.

    Args:
        prefix: Where the case stands in its joint model.
        options: The options to judge and compare.  When ``None``, every
            open option (:func:`~vultron.measure.advice.open_options`) that
            *viewer* controls, or every open option in the whole case's view.
        viewer: The participant whose view it is, by the controllers it
            holds: the needed events are sorted for it, and the asks come
            from it.  ``None`` is the whole case's view.
        unobservable: The case-state events the case's source cannot
            observe: each desideratum that orders one is unknown
            (CRD-02-005), shown and left out of every comparison.
        consent: The case's consent rows: each answer to an open Invite is
            an option, the Case Owner's row for a proposal is held by
            the chance model (:func:`judge_option`), and each Invite is a
            goal of its invitee; ``None`` for none.

    Raises:
        ValueError: an option is not open from ``prefix.state``.
    """
    if options is not None:
        found = tuple(options)
    else:
        found = tuple(
            m for m in open_options(prefix, consent) if controls(viewer, m)
        )
    return compare_judgments(
        *judge_each(prefix, found, unobservable, consent), viewer
    )
