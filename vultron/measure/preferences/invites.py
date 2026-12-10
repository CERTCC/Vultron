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

"""Each embargo Invite of a case, read from its event history, with how it
ended (``embargo_desiderata.md`` § "Invites answered before their deadline").

:func:`participant_invites` reads one participant's Invites: each opens at
its row's ``CONSENT_INVITED`` event and ends at the row's next answer or
timeout.  The answered-Invite ratio counts them
(:func:`~vultron.measure.preferences.path_preferences`), and case advice
gives each one a goal of its invitee
(:mod:`vultron.measure.advice.invite_goals`), so both read one list.  It
writes nothing (CEH-01-002).
"""

from __future__ import annotations

from enum import StrEnum
from typing import NamedTuple

from vultron.measure.history import CaseEvent, CaseEventHistory, EventKind

_K = EventKind
_ANSWERS = frozenset({_K.CONSENT_AGREED, _K.CONSENT_DECLINED})


class InviteEnd(StrEnum):
    """How an embargo Invite first ended."""

    #: An answer, agree or decline, before any timeout: counted, answered.
    ANSWERED = "answered"
    #: A timeout at the RSVP deadline, a pocket veto: counted, not answered.
    TIMED_OUT = "timed out"
    #: The Case Owner's close timed it out before its RSVP deadline
    #: (CM-23-014): not counted, since the participant still had time.
    CLOSED_OUT = "timed out by the close"


class EmbargoInvite(NamedTuple):
    """One embargo Invite to one participant.

    Fields:
        participant: The invitee.
        embargo_id: The embargo its consent row is for.
        invited_at: The log index of the ``CONSENT_INVITED`` event that
            opened it, which tells two Invites on one row apart.
        end: How it first ended; ``None`` while it is open.  An open Invite
            whose embargo was rejected, cancelled, replaced or ended is in
            no count: no Invite was left to answer.
    """

    participant: str
    embargo_id: str
    invited_at: int
    end: InviteEnd | None = None


def closed_out(timeout: CaseEvent, close: CaseEvent | None) -> bool:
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


def case_close(history: CaseEventHistory) -> CaseEvent | None:
    """The case's close in *history*, the first ``CASE_CLOSED`` event, or
    ``None``."""
    closes = history.of_kind(_K.CASE_CLOSED)
    return closes[0] if closes else None


def participant_invites(
    history: CaseEventHistory, participant: str, close: CaseEvent | None
) -> tuple[EmbargoInvite, ...]:
    """*participant*'s embargo Invites, in the order they opened, each with
    how it first ended.

    An Invite is open from its row's ``CONSENT_INVITED`` event until the
    row's next answer or timeout, which ends it.  A row invited again while
    its Invite is open keeps that Invite; a row invited again after a
    timeout opens a new one (CM-18-003, EMB-17-003).  A late answer, or a
    changed one, ends nothing: each Invite ends once, by how it first ended.

    Any agreement that ends an open Invite counts as answered: the
    participant's own reply, and also the Case Owner's agreement when it
    activates the embargo, and a signatory carried over to a revision that
    ends no later (CM-10-001).  The history records no actor on a consent
    event, so those cannot be told from a reply.
    """
    opened: dict[str, int] = {}
    found: dict[int, EmbargoInvite] = {}
    for event in history.for_participant(participant):
        row = event.embargo_id
        if row is None:
            continue
        if event.kind is _K.CONSENT_INVITED:
            if row not in opened:
                opened[row] = event.log_index
                found[event.log_index] = EmbargoInvite(
                    participant, row, event.log_index
                )
            continue
        start = opened.pop(row, None)
        if start is None:
            continue
        # Only a consent event carries a row (CEH-04-009): past the
        # invitation, it is an answer or a timeout, and either ends it.
        if event.kind in _ANSWERS:
            end = InviteEnd.ANSWERED
        elif closed_out(event, close):
            end = InviteEnd.CLOSED_OUT
        else:
            end = InviteEnd.TIMED_OUT
        found[start] = found[start]._replace(end=end)
    return tuple(found.values())


def case_invites(history: CaseEventHistory) -> tuple[EmbargoInvite, ...]:
    """Every participant's embargo Invites in *history*: each participant in
    the order the history first names it, then its Invites in the order
    they opened (:func:`participant_invites`)."""
    close = case_close(history)
    return tuple(
        invite
        for participant in history.participants()
        for invite in participant_invites(history, participant, close)
    )


__all__ = [
    "EmbargoInvite",
    "InviteEnd",
    "case_close",
    "case_invites",
    "closed_out",
    "participant_invites",
]
