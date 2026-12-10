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

"""Embargo consent and joining, added to a joint model, for the path preferences.

A path preference is a count or ratio, not an ordering (ADR-0182,
``embargo_desiderata.md``).  Its chance value is the count's expected total
under the indifference walk (:class:`~.walk.ExpectedCounts`), solved over the
smallest model that holds the events the count reads.  This module builds
those models on a :class:`~.joint.JointModel`, the spike of #6462:

* **The revision count** reads which revisions the Case Owner activates.  The
  joint model takes a settled revision (EM ``REVISE → ACTIVE``) as one step,
  because the EM table reaches ``ACTIVE`` by an accept and by a reject alike.
  :class:`ConsentModel` splits that step into an activation and a rejection,
  two steps equally likely by indifference, as the joint model splits an
  embargo's exit by its cause.  The state a settlement reaches marks how it
  settled, so the two steps reach two distinct states, and the next step
  clears the mark, so no state after them is doubled.
* **The answered-Invite ratio** reads one participant's embargo Invites.
  :class:`ConsentModel` adds one invitee with no vendor path, such as a
  reporter or a coordinator: whether it has joined the case, its consent row
  for the embargo in force, and its row for the pending proposal or revision.

Every consent step comes from the PEC table
(:func:`~vultron.core.states.participant_embargo_consent.consent_after`).
The couplings to the embargo are these:

* An embargo proposal or revision invites a joined invitee: its row for the
  new terms is ``INVITED`` (EP-09-004).
* A proposal rejected or cancelled, a revision rejected, and an embargo
  exited each drop the row for those terms.  An Invite open on a dropped row
  is in no count: no Invite was left to answer.
* An activated proposal or revision makes its row the row for the embargo in
  force.
* A stub Invite still open when an embargo is activated or revised is
  re-issued with a deadline (CM-11-016), so it opens a counted Invite on the
  row for the embargo now in force.  The first stub Invite has no deadline
  and is not counted (CM-23-014).
* Joining while an embargo is in force agrees to it (CM-11-001), and a
  joiner is invited to a pending proposal or revision once it joins
  (CM-17-014).
* A step the joint model forces next (an ephemeral state) blocks the
  invitee's own steps too.

Three simplifications keep the model small, each stated where the research
page gives the results:

* Several pending proposals, or revisions, share one row, as EM shares one
  state for them.  Accepting one of several proposals (``PROPOSED →
  REVISE``) leaves the others' row as it was.
* The model holds no embargo terms, so no activation carries consent over
  (``CARRY_OVER``, EP-05-003), and no late Accept naming terms no longer
  available is invited afresh (EMB-17-003).
* The case never closes, so no Invite is timed out by a close (CM-23-014).
  The ratio leaves those Invites out anyway.
"""

from enum import StrEnum
from fractions import Fraction
from functools import cache
from typing import NamedTuple

from vultron.core.states.em import EM, EM_EMBARGO_ACTIVE
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_after,
    consent_trigger_is_legal,
)
from vultron.measure.baselines.events import Event
from vultron.measure.baselines.joint import (
    ONE_VENDOR_CORE_MODEL,
    JointModel,
    JointState,
)
from vultron.measure.baselines.walk import ExpectedCounts, Step

_PEC = EmbargoConsentState


class Join(StrEnum):
    """Where the invitee stands toward the case."""

    INVITED = "INVITED"
    """A stub Invite to the case is open; the invitee is not a participant yet."""
    JOINED = "JOINED"
    """The invitee accepted a stub Invite, or the case seated it at creation."""
    REFUSED = "REFUSED"
    """The invitee rejected the stub Invite; the walk holds nothing more of it."""


class RevisionOutcome(StrEnum):
    """How a revision settled, marked on the state the settlement reaches."""

    ACTIVATED = "ACTIVATED"
    REJECTED = "REJECTED"


class Invitee(NamedTuple):
    """One participant with no vendor path: its join state and two consent rows.

    ``active`` is the row for the embargo in force and ``pending`` the row
    for the pending proposal or revision; ``None`` when there are no such
    terms, or the invitee holds no row for them.
    """

    join: Join
    active: EmbargoConsentState | None = None
    pending: EmbargoConsentState | None = None


class ConsentState(NamedTuple):
    """A joint state, with the invitee.

    ``revision`` is set only on the state a settled revision reaches, so the
    activation and the rejection are distinct steps; every other step clears
    it.
    """

    base: JointState
    invitee: Invitee | None = None
    revision: RevisionOutcome | None = None


class Row(StrEnum):
    """Which of the invitee's two rows an event is about."""

    ACTIVE = "active"
    PENDING = "pending"


class ConsentKind(StrEnum):
    """The kinds of event a consent-model step adds to the joint model's."""

    JOIN = "J"
    """The invitee accepts the stub Invite and joins the case (``J_i``)."""
    REFUSE = "Jr"
    """The invitee rejects the stub Invite."""
    AGREE = "S"
    """A row steps to ``AGREED`` (embargo agreement, ``S_i``)."""
    DECLINE = "Sd"
    """A row steps to ``DECLINED``."""
    TIME_OUT = "St"
    """A row's RSVP deadline passes with no answer."""
    REVISION_ACTIVATED = "Ra"
    """The Case Owner activates a pending revision."""
    REVISION_REJECTED = "Rr"
    """The Case Owner rejects every pending revision."""
    ANSWERED = "Ia"
    """A counted Invite ends with an answer before any timeout."""
    TIMED_OUT = "It"
    """A counted Invite ends with a timeout at its RSVP deadline."""


class ConsentEvent(NamedTuple):
    """One consent-model event, and the row it is about (``None`` for neither)."""

    kind: ConsentKind
    row: Row | None = None

    def __str__(self) -> str:
        return (
            self.kind.value
            if self.row is None
            else f"{self.kind.value}[{self.row.value}]"
        )


type WalkEvent = Event | ConsentEvent
"""An event of the consent model: the joint model's, or one of its own."""

type ConsentStep = Step[ConsentState, WalkEvent]

_ANSWERS: dict[PEC_Trigger, ConsentKind] = {
    PEC_Trigger.AGREE: ConsentKind.AGREE,
    PEC_Trigger.DECLINE: ConsentKind.DECLINE,
    PEC_Trigger.TIME_OUT: ConsentKind.TIME_OUT,
}


def _ended_invite(
    before: EmbargoConsentState | None, trigger: PEC_Trigger, row: Row
) -> frozenset[WalkEvent]:
    """The count marker of a row step: an open Invite answered or timed out."""
    if before is not _PEC.INVITED:
        return frozenset()
    kind = (
        ConsentKind.TIMED_OUT
        if trigger is PEC_Trigger.TIME_OUT
        else ConsentKind.ANSWERED
    )
    return frozenset({ConsentEvent(kind, row)})


def _in_force(em: EM) -> bool:
    return em in EM_EMBARGO_ACTIVE


def _pending(em: EM) -> bool:
    return em in (EM.PROPOSED, EM.REVISE)


def _follow(
    invitee: Invitee,
    source: EM,
    dest: EM,
    revision: RevisionOutcome | None,
) -> Invitee:
    """The invitee after the joint model's EM transition *source* → *dest*.

    *revision* says how a settled revision (``REVISE → ACTIVE``) settled; it
    is ``None`` for every other transition.
    """
    if source is dest or invitee.join is Join.REFUSED:
        return invitee
    activated = (source is EM.PROPOSED and _in_force(dest)) or (
        revision is RevisionOutcome.ACTIVATED
    )
    if invitee.join is Join.INVITED:
        if activated:
            # CM-11-016: the open stub is re-issued with a deadline.
            return invitee._replace(active=_PEC.INVITED)
        if dest is EM.EXITED:
            return invitee._replace(active=None)
        return invitee
    if dest is EM.EXITED:
        return invitee._replace(active=None, pending=None)
    if source is EM.PROPOSED and dest is EM.REVISE:
        # One of several proposals starts; the others stay pending.
        return invitee._replace(active=invitee.pending)
    if activated:
        return invitee._replace(active=invitee.pending, pending=None)
    if _pending(dest):
        return invitee._replace(pending=_PEC.INVITED)
    return invitee._replace(pending=None)


class ConsentModel:
    """A joint model with settled revisions split, and optionally one invitee.

    A :class:`~vultron.measure.baselines.walk.ChanceModel` over
    :class:`ConsentState` with :data:`WalkEvent` labels.  With no invitee it
    is the smallest model of the revision count; with one, the smallest
    model of the answered-Invite ratio.
    """

    def __init__(
        self, base: JointModel, invitee: Invitee | None = None
    ) -> None:
        if invitee is not None and (invitee.active or invitee.pending):
            raise ValueError(
                "an invitee starts with no consent row: the walk starts"
                " with no embargo"
            )
        self.base = base
        self.start_invitee = invitee
        self._memo: dict[ConsentState, tuple[ConsentStep, ...]] = {}

    @property
    def initial(self) -> ConsentState:
        """The joint model's start, with the invitee as given."""
        return ConsentState(self.base.initial, self.start_invitee)

    def steps(self, state: ConsentState) -> tuple[ConsentStep, ...]:
        """Every step the rules allow from *state*, each to a distinct state."""
        known = self._memo.get(state)
        if known is None:
            known = self._memo[state] = (
                *self._base_steps(state),
                *self._invitee_steps(state),
            )
        return known

    def _base_steps(self, state: ConsentState) -> list[ConsentStep]:
        found: list[ConsentStep] = []
        source = state.base.em
        for step in self.base.steps(state.base):
            dest = step.state.em
            if source is EM.REVISE and dest is EM.ACTIVE:
                found += [
                    self._settled(state, step, outcome)
                    for outcome in RevisionOutcome
                ]
                continue
            invitee = (
                None
                if state.invitee is None
                else _follow(state.invitee, source, dest, None)
            )
            found.append(
                Step(
                    step.event,
                    ConsentState(step.state, invitee),
                    frozenset(step.also),
                )
            )
        return found

    def _settled(
        self,
        state: ConsentState,
        step: Step[JointState, Event],
        outcome: RevisionOutcome,
    ) -> ConsentStep:
        """The settled revision *step*, as an activation or a rejection."""
        kind = (
            ConsentKind.REVISION_ACTIVATED
            if outcome is RevisionOutcome.ACTIVATED
            else ConsentKind.REVISION_REJECTED
        )
        invitee = (
            None
            if state.invitee is None
            else _follow(state.invitee, EM.REVISE, EM.ACTIVE, outcome)
        )
        return Step(
            ConsentEvent(kind),
            ConsentState(step.state, invitee, outcome),
            frozenset({step.event}),
        )

    def _invitee_steps(self, state: ConsentState) -> list[ConsentStep]:
        invitee = state.invitee
        if invitee is None or self.base.required(state.base):
            return []
        if invitee.join is Join.INVITED:
            return self._stub_steps(state, invitee)
        if invitee.join is Join.REFUSED:
            return []
        found: list[ConsentStep] = []
        for row, current in (
            (Row.ACTIVE, invitee.active),
            (Row.PENDING, invitee.pending),
        ):
            if current is None:
                continue
            for trigger, kind in _ANSWERS.items():
                if not consent_trigger_is_legal(current, trigger):
                    continue
                after = consent_after(current, trigger)
                moved = (
                    invitee._replace(active=after)
                    if row is Row.ACTIVE
                    else invitee._replace(pending=after)
                )
                found.append(
                    Step(
                        ConsentEvent(kind, row),
                        ConsentState(state.base, moved),
                        _ended_invite(current, trigger, row),
                    )
                )
        return found

    def _stub_steps(
        self, state: ConsentState, invitee: Invitee
    ) -> list[ConsentStep]:
        """Joining, refusing, and the timeout of a re-issued stub's deadline."""
        row = invitee.active
        # An open stub holds a row exactly while an embargo is in force: the
        # row is set when the stub is re-issued at an activation and dropped
        # at the exit (CM-11-016).  So joining agrees to that row, and with
        # no row there is no embargo to agree to (CM-11-001).
        joined = Invitee(
            Join.JOINED,
            active=None
            if row is None
            else consent_after(row, PEC_Trigger.AGREE),
            pending=_PEC.INVITED if _pending(state.base.em) else None,
        )
        found: list[ConsentStep] = [
            Step(
                ConsentEvent(ConsentKind.JOIN),
                ConsentState(state.base, joined),
                _ended_invite(row, PEC_Trigger.AGREE, Row.ACTIVE),
            ),
            Step(
                ConsentEvent(ConsentKind.REFUSE),
                ConsentState(state.base, Invitee(Join.REFUSED)),
                _ended_invite(row, PEC_Trigger.DECLINE, Row.ACTIVE),
            ),
        ]
        if row is _PEC.INVITED:
            found.append(
                Step(
                    ConsentEvent(ConsentKind.TIME_OUT, Row.ACTIVE),
                    ConsentState(
                        state.base, invitee._replace(active=_PEC.TIMED_OUT)
                    ),
                    _ended_invite(row, PEC_Trigger.TIME_OUT, Row.ACTIVE),
                )
            )
        return found


class PathCounts(NamedTuple):
    """The expected totals of the counts a path preference reads.

    Fields:
        answered: Counted Invites answered before any timeout.
        timed_out: Counted Invites timed out at their RSVP deadline.
        revisions: Revisions the Case Owner activates.
    """

    answered: Fraction
    timed_out: Fraction
    revisions: Fraction

    @property
    def answered_share(self) -> Fraction | None:
        """``answered / (answered + timed_out)``; ``None`` with no counted Invite.

        The share of counted Invites a walk answers, pooled over walks: the
        chance value of the answered-Invite ratio (:func:`path_counts`).
        """
        counted = self.answered + self.timed_out
        return self.answered / counted if counted else None


def _counts(step: ConsentStep) -> tuple[int, int, int]:
    """What *step* adds to each of :class:`PathCounts`'s counts."""
    kinds = [e.kind for e in step.events if isinstance(e, ConsentEvent)]
    return (
        kinds.count(ConsentKind.ANSWERED),
        kinds.count(ConsentKind.TIMED_OUT),
        kinds.count(ConsentKind.REVISION_ACTIVATED),
    )


@cache
def path_count_values(
    model: ConsentModel,
) -> ExpectedCounts[ConsentState, WalkEvent]:
    """The expected path counts from any state of *model*, solved on demand.

    Each value is a tuple in :class:`PathCounts`'s field order.  One table
    serves each model for the life of the process, so the research page and
    every caller share one solution.
    """
    return ExpectedCounts(model, _counts, width=len(PathCounts._fields))


def path_counts(
    model: ConsentModel, state: ConsentState | None = None
) -> PathCounts:
    """The expected path counts of a walk on *model*, from *state* or the start.

    The chance value of a count is its expected total.  The chance value of
    the answered-Invite ratio is :attr:`PathCounts.answered_share`, the
    pooled share, not the expected ratio of one walk: a walk with no counted
    Invite has no ratio, and the pooled share is what the ratio of many
    cases tends to.
    """
    values = path_count_values(model)
    return PathCounts(*values.at(model.initial if state is None else state))


REVISION_MODEL = ConsentModel(ONE_VENDOR_CORE_MODEL)
"""The one-vendor model with settled revisions split: the revision count's model.

Built on the model without the defensive steps: no count reads a defensive
fact, and those steps change no other event's chance (:mod:`.joint`).
"""

SEATED_INVITEE_MODEL = ConsentModel(
    ONE_VENDOR_CORE_MODEL, Invitee(Join.JOINED)
)
"""The revision model with an invitee the case seated at creation, as a reporter."""

STUB_INVITEE_MODEL = ConsentModel(ONE_VENDOR_CORE_MODEL, Invitee(Join.INVITED))
"""The revision model with an invitee holding an open stub Invite, as a coordinator."""
