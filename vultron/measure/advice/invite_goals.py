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

"""Each embargo Invite as an order goal of its invitee: the answer comes
before the timeout (#7043, ADR-0235).

A participant with no vendor path, such as a reporter or a coordinator,
holds no vendor desideratum, so without a goal of its own it has nothing at
stake in case advice.  Each embargo Invite of the case
(:attr:`~vultron.measure.standing.CaseConsent.invites`) is one
:class:`InviteGoal` of its invitee, judged with the vendors' desiderata.
After an option the goal is:

* **met** when the invitee has answered, agree or decline: an answer before
  any timeout (``embargo_desiderata.md`` § "Invites answered before their
  deadline");
* **broken** when the Invite timed out at its RSVP deadline;
* **no longer applies** when the Invite ends uncounted: the case's close
  timed it out before its deadline (CM-23-014), or its embargo is gone,
  rejected, cancelled, replaced or ended, before the invitee answered;
* **in play** while it is open, with the likelihood
  :data:`INVITE_ANSWER_CHANCE`, 2/3, a toss-up.

The likelihood is the same from every point: while an Invite is open, the
three steps that end it and count it (agree, decline and timeout) are
equally likely, and two are answers, whatever else the case holds
(``path_preference_chance.md`` § "Answered Invites: 2/3").  So an option
that leaves it open marks it ``=``, and an option that answers it meets
it.  An agreement meets the goal and is taken as given to advance the
embargo goals as well (:mod:`.premises`), so for the invitee an agreement
ranks above a decline, and a decline above leaving the Invite open.

A late answer after a timeout does not re-open the goal: each Invite ends
once, by its first answer or timeout (EMB-17-003).  It writes nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from types import MappingProxyType
from typing import NamedTuple

from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.measure.advice.options import Option
from vultron.measure.baselines import Event, EventKind, VendorDesideratum
from vultron.measure.baselines.consent import ConsentKind
from vultron.measure.preferences import EmbargoInvite, InviteEnd
from vultron.measure.standing import (
    CaseConsent,
    DesideratumStatus,
    PECOption,
)

INVITE_ANSWER_CHANCE = Fraction(2, 3)
"""The chance an open embargo Invite is answered before it times out, from
any point of the case: the answered-Invite share of both invitee models
(:attr:`~vultron.measure.baselines.PathCounts.answered_share`), which a
test holds equal to this value."""

INVITE_ANSWERED = ConsentKind.ANSWERED
"""The goal's first event: the invitee's answer, agree or decline."""

INVITE_TIMED_OUT = ConsentKind.TIMED_OUT
"""The goal's second event: the Invite's timeout at its RSVP deadline."""

INVITE_GOAL_NOTATION = f"{INVITE_ANSWERED.value} ≺ {INVITE_TIMED_OUT.value}"
"""The goal in event letters: the answer before the timeout."""

ENDING_EM: frozenset[EM] = frozenset({EM.NONE, EM.EXITED})
"""The EM states a joint step reaches when it leaves no embargo proposed or
in force: every proposal rejected or cancelled, or the embargo ended.  An
Invite still open there has no embargo left to answer."""

_END_STATE: Mapping[InviteEnd, DesideratumStatus] = MappingProxyType(
    {
        InviteEnd.ANSWERED: DesideratumStatus.MET,
        InviteEnd.TIMED_OUT: DesideratumStatus.BROKEN,
        InviteEnd.CLOSED_OUT: DesideratumStatus.NO_LONGER_APPLIES,
    }
)


class InviteGoal(NamedTuple):
    """One embargo Invite, as the order goal of its invitee.

    Fields:
        participant: The invitee, whom the goal concerns.
        embargo_id: The embargo its consent row is for.
        invited_at: The log index of the event that opened the Invite, which
            tells two Invites on one row apart.
    """

    participant: str
    embargo_id: str
    invited_at: int

    @classmethod
    def of(cls, invite: EmbargoInvite) -> InviteGoal:
        """The goal of *invite*."""
        return cls(invite.participant, invite.embargo_id, invite.invited_at)


type GoalKey = VendorDesideratum | InviteGoal
"""What one goal of case advice is about: a desideratum of one vendor, or
one embargo Invite of one participant."""


class InviteEvent(NamedTuple):
    """One event of an Invite goal, for the participant it concerns: its
    answer, or its timeout."""

    kind: ConsentKind
    participant: str


type GoalEvent = Event | InviteEvent
"""An event a goal orders: a joint-model event, or an Invite goal's own."""

type GoalEventKind = EventKind | ConsentKind
"""The kind of an event a goal orders: a joint-model event's, or
:data:`INVITE_ANSWERED` and :data:`INVITE_TIMED_OUT` for an Invite goal."""


def invite_goals(consent: CaseConsent | None) -> tuple[InviteGoal, ...]:
    """The goal of each embargo Invite in *consent*, in its order; none
    with no consent rows."""
    if consent is None:
        return ()
    return tuple(InviteGoal.of(invite) for invite in consent.invites)


def _invite(goal: InviteGoal, consent: CaseConsent) -> EmbargoInvite:
    for invite in consent.invites:
        if InviteGoal.of(invite) == goal:
            return invite
    raise ValueError(
        f"{goal.participant} has no Invite on {goal.embargo_id} opened at"
        f" log index {goal.invited_at}"
    )


def invite_status(goal: InviteGoal, consent: CaseConsent) -> DesideratumStatus:
    """*goal*'s state where the case stands.

    An ended Invite is met, broken or no longer applies, by how it first
    ended.  An open one is in play while its row is still asked, and no
    longer applies once its embargo is gone, which leaves the row no Invite
    to answer.

    Raises:
        ValueError: *consent* holds no such Invite.
    """
    invite = _invite(goal, consent)
    if invite.end is not None:
        return _END_STATE[invite.end]
    row = consent.row(goal.participant, goal.embargo_id)
    if row is EmbargoConsentState.INVITED:
        return DesideratumStatus.IN_PLAY
    return DesideratumStatus.NO_LONGER_APPLIES


def invite_status_after(
    goal: InviteGoal, before: DesideratumStatus, option: Option
) -> DesideratumStatus:
    """*goal*'s state after *option*, from its state *before* it.

    Only an in-play goal moves.  The invitee's own answer to it, agree or
    decline, meets it.  A joint step that leaves no embargo proposed or in
    force (:data:`ENDING_EM`) leaves the Invite uncounted, so the goal no
    longer applies.  Every other option leaves it in play: a settled
    revision included, which the joint model takes as one step whether it
    activates the revision or rejects it.
    """
    if before is not DesideratumStatus.IN_PLAY:
        return before
    if isinstance(option, PECOption):
        answers = (option.participant, option.embargo_id) == (
            goal.participant,
            goal.embargo_id,
        )
        return DesideratumStatus.MET if answers else before
    if option.state.em in ENDING_EM:
        return DesideratumStatus.NO_LONGER_APPLIES
    return before


__all__ = [
    "ENDING_EM",
    "INVITE_ANSWERED",
    "INVITE_ANSWER_CHANCE",
    "INVITE_GOAL_NOTATION",
    "INVITE_TIMED_OUT",
    "GoalEvent",
    "GoalEventKind",
    "GoalKey",
    "InviteEvent",
    "InviteGoal",
    "invite_goals",
    "invite_status",
    "invite_status_after",
]
