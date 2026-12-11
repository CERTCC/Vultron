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

"""The consent rows case advice reads where a case stands (#6677).

:func:`case_consent` reads a case's event history: the embargoes still
available (each open proposal and the embargo in force), each participant's
consent row for them as the history records it (CEH-04-008), and who is the
Case Owner (CEH-04-028).  :class:`CaseConsent` then gives:

* the answers open to each participant: agree or decline, on each row the
  case has invited it to answer (:meth:`CaseConsent.answers`);
* the Case Owner's row for a proposal of an embargo not yet started, as the
  chance model holds it (:meth:`CaseConsent.owner_row`): a declined row
  keeps the proposal from starting, and an open or timed-out one can still
  be declined (MSM-07-037, :mod:`vultron.measure.baselines.answers`);
* every embargo Invite of the case, with how it first ended
  (:attr:`CaseConsent.invites`), each a goal of its invitee in case advice
  (#7043).

A row the history records no event for is ``UNINVITED`` (CM-18-001,
CM-18-019).  It writes nothing (CEH-01-002).
"""

from __future__ import annotations

from typing import NamedTuple

from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.measure.baselines.answers import held_row
from vultron.measure.history import CaseEventHistory, CaseEventKind, EventKind
from vultron.measure.history.kinds import CONSENT_EVENT_KINDS
from vultron.measure.preferences.invites import EmbargoInvite, case_invites
from vultron.measure.standing.options import PECOption, answer_options

_PEC = EmbargoConsentState

#: The row state each consent event records.
_STATE_OF: dict[CaseEventKind, EmbargoConsentState] = {
    kind: state for state, kind in CONSENT_EVENT_KINDS.items()
}


class ConsentRow(NamedTuple):
    """One participant's consent row for one available embargo."""

    participant: str
    embargo_id: str
    state: EmbargoConsentState


class CaseConsent(NamedTuple):
    """The consent rows of the embargoes still available in a case.

    Fields:
        proposals: The open proposals, by register entry, in the order they
            were proposed.
        in_force: The embargo in force, or ``None``.
        rows: Each participant's row for each of those embargoes that the
            history records an event for, in participant order, then the
            embargoes' order (the embargo in force first).
        owners: The participants that hold the Case Owner role.
        invites: Every embargo Invite of the case, ended or open, each
            with how it first ended
            (:func:`~vultron.measure.preferences.case_invites`).
    """

    proposals: tuple[str, ...] = ()
    in_force: str | None = None
    rows: tuple[ConsentRow, ...] = ()
    owners: frozenset[str] = frozenset()
    invites: tuple[EmbargoInvite, ...] = ()

    def row(self, participant: str, embargo_id: str) -> EmbargoConsentState:
        """*participant*'s row for *embargo_id*: ``UNINVITED`` when the
        history records none (CM-18-001)."""
        for found in self.rows:
            if (found.participant, found.embargo_id) == (
                participant,
                embargo_id,
            ):
                return found.state
        return _PEC.UNINVITED

    def answers(self) -> tuple[PECOption, ...]:
        """Every participant's answers to its open Invites, in row order:
        agree, then decline, on each ``INVITED`` row (:func:`answer_options`)."""
        return tuple(
            option for found in self.rows for option in answer_options(*found)
        )

    def owner_row(self) -> EmbargoConsentState | None:
        """The Case Owner's row for the open proposals, as the chance model
        holds it, or ``None`` when some proposal can start whatever its
        Case Owner answers.

        A declined Case Owner row keeps its proposal from starting
        (MSM-07-037), and an open or timed-out one can still be declined; a
        proposal whose row is agreed or uninvited can start.  So the row is
        held only when every Case Owner's row for every open proposal is
        ``INVITED``, ``TIMED_OUT`` or ``DECLINED``: an open row comes before
        a declined one, since the walk shares one row among proposals, as it
        shares one EM state.
        """
        held = [
            held_row(self.row(owner, proposal))
            for owner in sorted(self.owners)
            for proposal in self.proposals
        ]
        if not held or None in held:
            return None
        for state in (_PEC.INVITED, _PEC.TIMED_OUT):
            if state in held:
                return state
        return _PEC.DECLINED

    def after(self, option: PECOption) -> CaseConsent:
        """These rows with *option*'s answer taken.

        Raises:
            ValueError: *option* is not one of :meth:`answers`.
        """
        if option not in self.answers():
            raise ValueError(
                f"{option.name} by {option.participant} on {option.embargo_id}"
                " is not an open answer here"
            )
        rows = tuple(
            found._replace(state=option.destination)
            if (found.participant, found.embargo_id)
            == (option.participant, option.embargo_id)
            else found
            for found in self.rows
        )
        return self._replace(rows=rows)


def _owners(history: CaseEventHistory) -> frozenset[str]:
    """The participants whose latest case roles in *history* hold the Case
    Owner role (CEH-04-028)."""
    latest: dict[str, tuple[str, ...]] = {}
    for change in history.participant_roles:
        latest[change.participant] = change.roles
    return frozenset(
        participant
        for participant, roles in latest.items()
        if CVDRole.CASE_OWNER.name in roles
    )


def case_consent(history: CaseEventHistory) -> CaseConsent:
    """The consent rows of the embargoes still available after *history*,
    and every embargo Invite it records.

    The open proposals and the embargo in force are read from its embargo
    events, each row from its consent events, the last one for each
    participant and embargo (CEH-04-008), the Case Owners from its
    participants' latest case roles (CEH-04-028), and the Invites by
    :func:`~vultron.measure.preferences.case_invites`.  The rows come in the
    order each participant first answers or is asked, the embargo in force
    first for each.
    """
    proposals: dict[str, None] = {}
    in_force: str | None = None
    states: dict[tuple[str, str], EmbargoConsentState] = {}
    for event in history.events:
        embargo = event.embargo_id
        if embargo is None:
            continue
        kind = event.kind
        state = _STATE_OF.get(kind)
        if state is not None and event.participant is not None:
            states[(event.participant, embargo)] = state
        elif kind is EventKind.EMBARGO_PROPOSED:
            proposals[embargo] = None
        elif kind in (EventKind.EMBARGO_REJECTED, EventKind.EMBARGO_CANCELLED):
            proposals.pop(embargo, None)
        elif kind is EventKind.EMBARGO_START:
            proposals.pop(embargo, None)
            in_force = embargo
        elif kind is EventKind.EMBARGO_EXIT and embargo == in_force:
            in_force = None
    available = ([] if in_force is None else [in_force]) + list(proposals)
    participants = dict.fromkeys(p for p, _ in states)
    rows = tuple(
        ConsentRow(participant, embargo, states[(participant, embargo)])
        for participant in participants
        for embargo in available
        if (participant, embargo) in states
    )
    return CaseConsent(
        proposals=tuple(proposals),
        in_force=in_force,
        rows=rows,
        owners=_owners(history),
        invites=case_invites(history),
    )


__all__ = [
    "CaseConsent",
    "ConsentRow",
    "case_consent",
]
