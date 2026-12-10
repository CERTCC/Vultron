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

"""The Case Owner's open answer to a proposed embargo, added to a joint
model, so that case advice can judge a consent answer (ADR-0235, #6677).

A participant's answer to its own embargo Invite sets only whether that
participant is bound (CM-18-001).  It changes the embargo in one way only:
the CASE_MANAGER refuses the Case Owner's activation of a proposal while the
Case Owner's own row for it is ``DECLINED`` (MSM-07-037).  So the walk holds
one row: the Case Owner's row for the proposal of an embargo not yet started
(EM ``PROPOSED``), while that row is open (``INVITED`` or ``TIMED_OUT``) or
refuses the proposal (``DECLINED``):

* While the row is ``DECLINED``, no step starts the embargo
  (:attr:`~.joint.EventKind.EMBARGO_START`); every other step of the joint
  model is allowed.
* The Case Owner's own answer is a step of the walk, equally likely with
  every other, as the consent table allows it (``AGREE``, ``DECLINE`` and
  ``TIME_OUT``, :func:`~vultron.core.states.participant_embargo_consent.consent_after`).
  An ``AGREED`` row refuses nothing, so the walk drops it and goes on as the
  joint model does.
* A step that leaves EM ``PROPOSED`` drops the row: the proposal started,
  was rejected or was cancelled.

Every other row is left out, because it changes no step of the joint model:
the rows of the other participants, the Case Owner's row for a revision
(the joint model takes a revision's activation and its rejection as one
step, :attr:`~.joint.EventKind.REVISION_SETTLED`), and a row for the embargo
in force.  A walk with such a row, and with the steps that answer it,
reaches the joint model's events in the same order with the same chances,
so every desideratum reads as it does without it: the walk reads an answer
on such a row as moving nothing.  What it leaves out of an agreement, case
advice takes as given (:mod:`vultron.measure.advice.premises`, SHD-03-029).

Two simplifications keep the walk the joint model wherever it holds no row:

* A new proposal holds no row for the Case Owner, as the joint model
  assumes its consent: an embargo proposed later can start.
* An ``AGREED`` row is not followed further: the walk does not see a Case
  Owner that agrees and then declines.

So from any point with no row, every reading equals the joint model's, the
baselines of ADR-0182 included.
"""

from __future__ import annotations

from functools import cache
from typing import NamedTuple

from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_after,
    consent_trigger_is_legal,
)
from vultron.measure.baselines.consent import (
    ConsentEvent,
    ConsentKind,
    Row,
    WalkEvent,
)
from vultron.measure.baselines.joint import (
    Event,
    EventKind,
    JointModel,
    JointState,
)
from vultron.measure.baselines.walk import Step

_PEC = EmbargoConsentState

HOLDING_EM = EM.PROPOSED
"""The one EM state at which the walk holds the Case Owner's row: a proposal
of an embargo not yet started, the only one a declined row refuses
(MSM-07-037).  At a revision the embargo in force stays whatever the Case
Owner answers, so no row is held there."""

#: The rows the walk holds: open, or refusing the proposal.
HELD_ROWS: frozenset[EmbargoConsentState] = frozenset(
    {_PEC.INVITED, _PEC.TIMED_OUT, _PEC.DECLINED}
)

#: The answers the Case Owner's row can take in the walk, as consent-model
#: events.
_ANSWERS: dict[PEC_Trigger, ConsentKind] = {
    PEC_Trigger.AGREE: ConsentKind.AGREE,
    PEC_Trigger.DECLINE: ConsentKind.DECLINE,
    PEC_Trigger.TIME_OUT: ConsentKind.TIME_OUT,
}


def held_row(row: EmbargoConsentState | None) -> EmbargoConsentState | None:
    """*row* as the walk holds it: ``None`` for a row that refuses nothing
    and is not open (``UNINVITED`` or ``AGREED``)."""
    return row if row in HELD_ROWS else None


def require_held_row(state: JointState, row: EmbargoConsentState) -> None:
    """Raise unless the walk can hold *row* at *state*.

    Raises:
        ValueError: *state* has no proposal of an embargo not yet started
            (EM ``PROPOSED``), or *row* is not one the walk holds
            (:data:`HELD_ROWS`).
    """
    if state.em is not HOLDING_EM:
        raise ValueError(
            f"the walk holds the Case Owner's row only at EM PROPOSED, not"
            f" {state.em}"
        )
    if row not in HELD_ROWS:
        raise ValueError(
            f"the walk holds no {row} row: only an open or a declined one"
        )


class AnswerState(NamedTuple):
    """A joint state, with the Case Owner's row for the proposal.

    ``owner`` is set only at EM ``PROPOSED``, and only to one of
    :data:`HELD_ROWS`.
    """

    base: JointState
    owner: EmbargoConsentState | None = None


def follow(row: EmbargoConsentState | None, after: JointState) -> AnswerState:
    """The answer state a joint step to *after* reaches from a state with
    *row*: the row is kept while EM stays ``PROPOSED``."""
    return AnswerState(after, row if after.em is HOLDING_EM else None)


def _blocked(
    row: EmbargoConsentState | None, step: Step[JointState, Event]
) -> bool:
    return row is _PEC.DECLINED and step.event.kind is EventKind.EMBARGO_START


class AnswerModel:
    """A joint model with the Case Owner's open answer to a proposal.

    A :class:`~vultron.measure.baselines.walk.ChanceModel` over
    :class:`AnswerState` with :data:`~.consent.WalkEvent` labels.  Its start
    holds no row, so every walk from the start is a walk of the joint model.
    """

    def __init__(self, base: JointModel) -> None:
        self.base = base
        self._memo: dict[
            AnswerState, tuple[Step[AnswerState, WalkEvent], ...]
        ] = {}

    @property
    def initial(self) -> AnswerState:
        """The joint model's start, with no row."""
        return AnswerState(self.base.initial)

    def joint_steps(
        self, base: JointState, row: EmbargoConsentState | None
    ) -> tuple[Step[JointState, Event], ...]:
        """The joint model's steps from *base* that *row* allows: every one,
        but an embargo start while the row is ``DECLINED``."""
        return tuple(s for s in self.base.steps(base) if not _blocked(row, s))

    def steps(
        self, state: AnswerState
    ) -> tuple[Step[AnswerState, WalkEvent], ...]:
        """Every step the rules allow from *state*, each to a distinct state."""
        known = self._memo.get(state)
        if known is None:
            known = self._memo[state] = self._allowed(state)
        return known

    def _allowed(
        self, state: AnswerState
    ) -> tuple[Step[AnswerState, WalkEvent], ...]:
        row = state.owner
        found: list[Step[AnswerState, WalkEvent]] = [
            Step(step.event, follow(row, step.state), frozenset(step.also))
            for step in self.joint_steps(state.base, row)
        ]
        if row is None or self.base.required(state.base):
            return tuple(found)
        for trigger, kind in _ANSWERS.items():
            if consent_trigger_is_legal(row, trigger):
                after = held_row(consent_after(row, trigger))
                found.append(
                    Step(
                        ConsentEvent(kind, Row.PENDING),
                        AnswerState(state.base, after),
                    )
                )
        return tuple(found)


@cache
def answer_model(base: JointModel) -> AnswerModel:
    """The answer model over *base*, shared, so its solved tables are."""
    return AnswerModel(base)


__all__ = [
    "HELD_ROWS",
    "HOLDING_EM",
    "AnswerModel",
    "AnswerState",
    "answer_model",
    "follow",
    "held_row",
    "require_held_row",
]
