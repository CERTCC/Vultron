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

"""One case's goal-by-goal advice, ready for each view (ADR-0235).

:func:`case_goals` judges every open option of a case once, on the whole
case's desiderata, and names the participants of the case who hold each
controller of the joint model: each vendor by its number, and the
coordinator by each participant with a coordinator's role
(:data:`COORDINATOR_ROLES`).  A participant that
holds both, as a vendor that coordinates its own case does, holds both, and
every participant holds its own controller, for its answers to its embargo
Invites (#6677), and each Invite is a goal of its invitee, judged in every
view (#7043).  :meth:`CaseGoals.view` then picks whose options are listed: the whole
case's, or one participant's (SHD-03-019).  It writes nothing
(CEH-01-002).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import NamedTuple

from vultron.enums.roles import CVDRole
from vultron.measure.advice.invite_goals import GoalKey
from vultron.measure.advice.judgment import (
    CaseJudgment,
    OptionJudgment,
    judge_each,
    view_judgments,
)
from vultron.measure.advice.needed import (
    COORDINATOR,
    Controller,
    participant_controller,
    vendor_controller,
)
from vultron.measure.advice.options import open_options
from vultron.measure.history import CaseEventHistory
from vultron.measure.scoring import NotAJointStateError
from vultron.measure.standing import (
    CaseConsent,
    StandingRecord,
    case_consent,
    standing_prefix,
)

COORDINATOR_ROLES: frozenset[CVDRole] = frozenset(
    {CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER}
)
"""The roles that hold the coordinator's controller of the joint model."""

NO_VENDOR = "The case has no vendor, so no option can be judged."
"""Why a case with no vendor has no option judged."""


def _coordinators(record: StandingRecord) -> frozenset[str]:
    """The participants of *record* with a coordinator's role."""
    return frozenset(
        p.participant
        for p in record.participants
        if COORDINATOR_ROLES.intersection(p.cvd_roles)
    )


class CaseGoals(NamedTuple):
    """Every open option of one case, judged goal by goal, and who holds
    each controller.

    Fields:
        case_id: The case.
        desiderata: Every goal of the case: each desideratum with its
            vendor number, and each embargo Invite with its invitee
            (:func:`~vultron.measure.advice.case_goal_keys`).
        judgments: Every open option of the case, judged on *desiderata*.
        seats: The controllers each participant of the case holds, in the
            record's participant order: its own, for its answers to its
            embargo Invites, and a vendor's or the coordinator's where it
            holds one.
        vendors: The participant that is each vendor, vendor 1 first.
        unjudged: Why no option is judged, or ``None``.
        consent: The consent rows the options were judged with
            (:func:`~vultron.measure.standing.case_consent`).
    """

    case_id: str
    desiderata: tuple[GoalKey, ...] = ()
    judgments: tuple[OptionJudgment, ...] = ()
    seats: Mapping[str, frozenset[Controller]] = MappingProxyType({})
    vendors: tuple[str, ...] = ()
    unjudged: str | None = None
    consent: CaseConsent = CaseConsent()

    def view(self, participant: str | None = None) -> CaseJudgment:
        """The advice over *participant*'s options, or over every option
        for the whole case, ``None`` (SHD-03-019).

        Every view judges the whole case's desiderata.

        Raises:
            KeyError: *participant* is not a participant of the case.
        """
        if participant is None:
            return view_judgments(self.desiderata, self.judgments)
        if participant not in self.seats:
            raise KeyError(f"{participant} is not a participant of the case")
        return view_judgments(
            self.desiderata, self.judgments, self.seats[participant]
        )

    def holders(self, held: Controller) -> tuple[str, ...]:
        """The participants that hold *held*, in participant order; none
        for nobody, or for a controller no participant holds."""
        return tuple(p for p, seats in self.seats.items() if held in seats)


def _seats(record: StandingRecord) -> dict[str, frozenset[Controller]]:
    numbers = {v: n for n, v in enumerate(record.vendors, start=1)}
    coordinators = _coordinators(record)
    seats: dict[str, frozenset[Controller]] = {}
    for p in record.participants:
        held: set[Controller] = {participant_controller(p.participant)}
        if p.participant in numbers:
            held.add(vendor_controller(numbers[p.participant]))
        if p.participant in coordinators:
            held.add(COORDINATOR)
        seats[p.participant] = frozenset(held)
    return seats


def case_goals(record: StandingRecord, history: CaseEventHistory) -> CaseGoals:
    """Every open option of the case *record* reads, judged goal by goal
    (ADR-0235).

    Each option is judged once, from where the case stands
    (:func:`~vultron.measure.standing.standing_prefix`), with the case's
    consent rows (:func:`~vultron.measure.standing.case_consent`): each
    participant's answers to its open embargo Invites are options too
    (#6677).  A desideratum that orders an event the record's source cannot
    observe is unknown (CRD-02-005).

    Args:
        record: The case's standing record, with no gap.
        history: The event history *record* was read from.

    Returns:
        The judgments and who holds each controller; with no judgment and
        the reason when the case has no vendor, or when a vendor stands
        where the joint model has no state.

    Raises:
        ValueError: *record* has a gap.
    """
    seats = MappingProxyType(_seats(record))
    vendors = tuple(record.vendors)
    try:
        prefix = standing_prefix(record, history)
    except NotAJointStateError as exc:
        return CaseGoals(
            record.case_id, seats=seats, vendors=vendors, unjudged=str(exc)
        )
    if prefix is None:
        return CaseGoals(
            record.case_id, seats=seats, vendors=vendors, unjudged=NO_VENDOR
        )
    assert record.case is not None, "a record with no gap has a case"
    consent = case_consent(history)
    desiderata, judgments = judge_each(
        prefix,
        open_options(prefix, consent),
        record.case.unobservable,
        consent,
    )
    return CaseGoals(
        record.case_id, desiderata, judgments, seats, vendors, None, consent
    )
