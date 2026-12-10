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

"""The one-vendor and two-vendor joint models of ADR-0182.

A joint state holds, for each vendor, its report management (RM) state and its
vendor fix path (``CS_vf``) and fix deployment (``CS_d``); for the case, the
public, exploit and attack flags (``CS_pxa``) and the embargo management (EM)
state, with the cause of the embargo's exit once it has one.

Every rule comes from :mod:`vultron.core.states`, never restated here:

* **RM steps** follow the RM transition table
  (:func:`~vultron.core.states.rm.is_valid_rm_transition`).
* **CS steps** follow CSB-17: a vendor's six-event projection
  ``(vf, d, pxa)`` must move by a legal transition
  (:func:`~vultron.core.states.cs_invariants.is_valid_cs_transition`), and a
  projection in an ephemeral state (``vP`` or ``pX``) restricts the next step
  to an event it requires
  (:func:`~vultron.core.states.cs_invariants.required_next_cs_events`).  With
  two vendors, a step must satisfy at least one ephemeral projection, so two
  vendors unaware at publication learn of it one after the other.
* **Every reached state satisfies the composite invariants**: RM↔VF, RM↔D and
  VF↔D (:func:`~vultron.core.states.composite_state_invariants\
.composite_state_violations`, CSB-18-001 — a fix needs the report Accepted,
  Deferred or Closed), and PXA↔EM
  (:func:`~vultron.core.states.composite_state_invariants\
.violation_pxa_em_entailment`, CSB-18-002 to CSB-18-004 — no active embargo
  beside public awareness, a public exploit or observed attacks).
* **A fix follows the report's history** (CSB-18-001's rationale).  The state
  check above is sound but not complete: a report Deferred or Closed passes it
  whether or not it was ever Accepted.  So each vendor's path records whether
  its report has passed through ``ACCEPTED`` (:attr:`VendorPath.accepted`),
  and ``F`` is allowed only once it has (:func:`path_violations`).  This is a
  rule of the walk's chance model; the protocol's runtime check is unchanged.
* **EM steps** follow :data:`~vultron.core.states.em.EM_TRANSITIONS`.

Four couplings join the tables, from
``docs/topics/process_models/model_interactions/rm_em_cs.md`` and EMB-16-001:

* **Vendor awareness is report receipt.**  The RM step ``START → RECEIVED``
  and the CS event ``V`` are one step (§ "Vendor Notification").
* **A threat signal ends the embargo.**  When ``P``, ``X`` or ``A`` would put
  the case in breach of the PXA↔EM invariant, the same step exits the embargo
  with the cause :attr:`EmbargoEnd.THREAT_SIGNAL` (§ "Public Awareness",
  "Exploit Public", "Attacks Observed": an existing embargo terminates).
* **A threat signal cancels a pending proposal.**  ``P``, ``X`` or ``A``
  while EM is ``PROPOSED`` cancels every open proposal in the same step, so EM
  derives ``NONE`` (EMB-16-001).
* **No embargo is sought that could never start.**  Once the PXA↔EM
  invariant would refuse an active embargo, no new proposal is made (§ "Public
  Awareness": "New embargoes SHALL NOT be sought").

Five optional case events join the tables (ADR-0228): mitigation available
(``M``) and published (``Mpub``), detection available (``Dt``) and published
(``Dtpub``), and fix published (``Fpub``).  A complete history may never hold
them (:class:`Defenses`):

* **A published fact makes its available fact true.**  ``Mpub`` with no
  ``M`` before it emits ``M`` in the same step, and likewise ``Dtpub`` and
  ``Dt``.  A mitigation or detection published does not need ``P``, so
  either can come before it.
* **Fix published needs a fix and the public.**  ``Fpub`` is allowed once
  some vendor's fix is ready (``F``) and the public is aware (``P``).
* **An optional event never keeps a walk going.**  It is allowed only from
  a state with some other step, and never while an ephemeral projection
  restricts the next step, so a walk ends where the six-event, RM and EM
  rules end it, with or without the optional events.

No other step reads the optional facts, and each of the three defenses
(mitigation, detection, fix published) reads only its own fact and the
other rules' state.  So the walk's other events come in the same order
with chance the same whether a defense's steps are in the model or not: a
query that watches none of a defense's events has the same value in a
model without that defense (:func:`defenses_for`), which is how a
query is solved over as few states as it needs.

An embargo that ends without a threat signal ends on its own terms
(:attr:`EmbargoEnd.OWN_TERMS`: its end time, or fixes ready or deployed) or
otherwise (:attr:`EmbargoEnd.OTHER`), as ``what_a_case_records.md``
§ "Splitting embargo exit by cause" splits it.  The two are distinct steps,
equally likely by indifference.

No rule that the protocol states only as a SHOULD constrains the walk: the
desiderata measure exactly those preferences, so chance must be free to break
them.  The models leave out Participant Embargo Consent and joining, because
no ordering desideratum names those events; :mod:`.consent` adds them for the
path preferences.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import NamedTuple

from vultron.core.states.composite_state_invariants import (
    RM_STATES_CONSISTENT_WITH_FIX,
    composite_state_violations,
    violation_pxa_em_entailment,
    violation_pxa_em_move,
)
from vultron.core.states.cs import (
    CS,
    CS_d,
    CS_pxa,
    CS_vf,
    PublicAwareness,
    is_valid_d_transition,
    is_valid_pxa_transition,
    is_valid_vf_transition,
)
from vultron.core.states.cs_invariants import (
    CSEvent,
    cs_from_dimensions,
    cs_transition_event,
    is_valid_cs_transition,
    required_next_cs_events,
)
from vultron.core.states.em import EM, EM_EMBARGO_ACTIVE, EM_TRANSITIONS
from vultron.core.states.rm import RM, is_valid_rm_transition
from vultron.errors import VultronInvalidStateTransitionError
from vultron.measure.baselines.walk import Step, find_step


class EmbargoEnd(StrEnum):
    """Why the embargo exited.

    ``what_a_case_records.md`` § "Splitting embargo exit by cause".
    """

    OWN_TERMS = "OWN_TERMS"
    THREAT_SIGNAL = "THREAT_SIGNAL"
    OTHER = "OTHER"


class EventKind(StrEnum):
    """The kinds of event a joint-model step emits.

    The symbols are those of ``docs/topics/measuring_cvd/_case_events.md``.
    """

    V = "V"
    """Vendor awareness, which is also report receipt."""
    F = "F"
    """Fix readiness."""
    D = "D"
    """Fix deployment."""
    P = "P"
    """Public awareness."""
    X = "X"
    """Exploit public."""
    A = "A"
    """Attacks observed."""
    INVALIDATED = "I"
    """The report moves to RM Invalid."""
    VALIDATED = "Va"
    """The report moves to RM Valid (report validation)."""
    DEFERRED = "Df"
    """The report moves to RM Deferred."""
    ACCEPTED = "Ac"
    """The report moves to RM Accepted (report acceptance)."""
    CLOSED = "C"
    """The report moves to RM Closed (report closure)."""
    EMBARGO_PROPOSED = "Ep"
    """An embargo is proposed while none is active."""
    EMBARGO_REJECTED = "Er"
    """Every pending proposal is rejected while none is active."""
    EMBARGO_CANCELLED = "Ec"
    """A threat signal cancels every pending proposal while none is active."""
    EMBARGO_START = "E"
    """An embargo becomes active."""
    REVISION_PROPOSED = "Rp"
    """A revision of the active embargo is proposed."""
    REVISION_SETTLED = "Rs"
    """Every pending revision is accepted or rejected."""
    EXIT = "Ex"
    """The embargo exits, whatever the cause."""
    EXIT_OWN_TERMS = "ExOwn"
    """The embargo exits on its own terms."""
    EXIT_THREAT = "ExThreat"
    """A threat signal ends the embargo."""
    EXIT_OTHER = "ExOther"
    """The embargo exits early for another reason, or none recorded."""
    MITIGATION = "M"
    """A mitigation is available to the case (mitigation available)."""
    MITIGATION_PUBLISHED = "Mpub"
    """A mitigation is public (mitigation published)."""
    DETECTION = "Dt"
    """A detection is available to the case (detection available)."""
    DETECTION_PUBLISHED = "Dtpub"
    """A detection is public (detection published)."""
    FIX_PUBLISHED = "Fpub"
    """The vul and a fix for it are both public (fix published)."""


class Availability(StrEnum):
    """How far a mitigation or a detection has come in a case (ADR-0228)."""

    NONE = "none"
    """The case holds none."""
    AVAILABLE = "available"
    """The case holds one, and none is public."""
    PUBLISHED = "published"
    """One is public."""


class Defenses(NamedTuple):
    """The case's optional defensive facts (ADR-0228).

    A published fact implies its available one, so each of mitigation and
    detection is one :class:`Availability`; ``fix_published`` is whether the
    vul and a fix for it are both public.
    """

    mitigation: Availability = Availability.NONE
    detection: Availability = Availability.NONE
    fix_published: bool = False


NO_DEFENSES = Defenses()
"""A case with no mitigation, no detection and no published fix."""


class Defense(StrEnum):
    """One defense whose optional steps a joint model holds (:class:`Defenses`)."""

    MITIGATION = "mitigation"
    """Mitigation available and mitigation published."""
    DETECTION = "detection"
    """Detection available and detection published."""
    FIX_PUBLISHED = "fix_published"
    """Fix published."""


class _Availability(NamedTuple):
    """A defense that becomes available, then published: its available
    event and its published event.  Its :class:`Defenses` field is named
    for the defense."""

    defense: Defense
    available: EventKind
    published: EventKind


_AVAILABILITIES: tuple[_Availability, ...] = (
    _Availability(
        Defense.MITIGATION,
        EventKind.MITIGATION,
        EventKind.MITIGATION_PUBLISHED,
    ),
    _Availability(
        Defense.DETECTION, EventKind.DETECTION, EventKind.DETECTION_PUBLISHED
    ),
)

#: Each defense's optional events.
DEFENSE_EVENTS: dict[Defense, frozenset[EventKind]] = {
    **{
        a.defense: frozenset({a.available, a.published})
        for a in _AVAILABILITIES
    },
    Defense.FIX_PUBLISHED: frozenset({EventKind.FIX_PUBLISHED}),
}

OPTIONAL_EVENTS: frozenset[EventKind] = frozenset().union(
    *DEFENSE_EVENTS.values()
)
"""The case events a complete history may never hold (:class:`Defenses`)."""

EVERY_DEFENSE: frozenset[Defense] = frozenset(Defense)
"""Every defense: the optional steps of the models every measure reads."""


def defenses_for(events: Iterable[Event]) -> frozenset[Defense]:
    """The defenses whose steps a query watching *events* needs.

    A defense none of whose events is watched changes no watched event's
    chance, so a model without it gives the query the same value.
    """
    kinds = {event.kind for event in events}
    return frozenset(d for d, held in DEFENSE_EVENTS.items() if held & kinds)


class Event(NamedTuple):
    """One event: its kind, and the vendor it belongs to (``None`` for a case event)."""

    kind: EventKind
    vendor: int | None = None

    def __str__(self) -> str:
        return (
            self.kind.value
            if self.vendor is None
            else f"{self.kind.value}_{self.vendor}"
        )


class VendorPath(NamedTuple):
    """One vendor's report-management state, fix path and fix deployment.

    ``accepted`` is whether its report has passed through ``ACCEPTED``: true
    at ``ACCEPTED``, and kept through a later ``DEFERRED`` or ``CLOSED``.
    """

    rm: RM
    vf: CS_vf
    d: CS_d
    accepted: bool


#: The RM states a report reaches only before it is ever Accepted: every
#: state that cannot hold a fix (CSB-18-001).
_BEFORE_ACCEPTED = frozenset(RM) - RM_STATES_CONSISTENT_WITH_FIX


def path_violations(path: VendorPath) -> list[str]:
    """Why *path* is no vendor path of the walk; empty when it is one.

    The composite invariants (CSB-18-001), plus the history rule they leave
    out: a fix needs a report that has passed through ``ACCEPTED``.
    """
    problems = [
        v.message for v in composite_state_violations(path.rm, path.vf, path.d)
    ]
    if path.accepted and path.rm in _BEFORE_ACCEPTED:
        problems.append(
            f"a report at {path.rm.name} has never passed through ACCEPTED"
        )
    if not path.accepted and path.rm is RM.ACCEPTED:
        problems.append("a report at ACCEPTED is marked as never accepted")
    if not path.accepted and path.vf is CS_vf.VF:
        problems.append(
            "a fix is ready although the report never passed through ACCEPTED"
        )
    return problems


class JointState(NamedTuple):
    """A state of a joint model.

    ``vendors[i]`` belongs to vendor ``i + 1``.  ``embargo_end`` is set
    exactly when ``em`` is ``EXITED``.  ``defenses`` holds the case's
    optional defensive facts.
    """

    vendors: tuple[VendorPath, ...]
    pxa: CS_pxa
    em: EM
    embargo_end: EmbargoEnd | None = None
    defenses: Defenses = NO_DEFENSES


#: The event a vendor's report-management step into each state is; entering
#: ``RECEIVED`` is vendor awareness, one step with report receipt.
RM_EVENTS: dict[RM, EventKind] = {
    RM.RECEIVED: EventKind.V,
    RM.INVALID: EventKind.INVALIDATED,
    RM.VALID: EventKind.VALIDATED,
    RM.DEFERRED: EventKind.DEFERRED,
    RM.ACCEPTED: EventKind.ACCEPTED,
    RM.CLOSED: EventKind.CLOSED,
}

_PXA_EVENT: dict[CSEvent, EventKind] = {
    CSEvent.P: EventKind.P,
    CSEvent.X: EventKind.X,
    CSEvent.A: EventKind.A,
}

_EXITS: tuple[tuple[EmbargoEnd, EventKind], ...] = (
    (EmbargoEnd.OWN_TERMS, EventKind.EXIT_OWN_TERMS),
    (EmbargoEnd.OTHER, EventKind.EXIT_OTHER),
)


def _projection(vendor: VendorPath, pxa: CS_pxa) -> CS:
    """The vendor's six-event case state."""
    return cs_from_dimensions(vendor.vf, vendor.d, pxa)


def _consistent(vendor: VendorPath) -> bool:
    return not path_violations(vendor)


def _em_event(source: EM, dest: EM) -> EventKind:
    """The event an EM step other than an exit is."""
    if dest in EM_EMBARGO_ACTIVE and source not in EM_EMBARGO_ACTIVE:
        return EventKind.EMBARGO_START
    if dest is EM.REVISE:
        return EventKind.REVISION_PROPOSED
    if dest is EM.ACTIVE:
        return EventKind.REVISION_SETTLED
    if dest is EM.PROPOSED:
        return EventKind.EMBARGO_PROPOSED
    return EventKind.EMBARGO_REJECTED


class JointModel:
    """The joint model for ``vendor_count`` vendors sharing one case.

    A :class:`~vultron.measure.baselines.walk.ChanceModel` over
    :class:`JointState` with :class:`Event` labels.  It holds the optional
    steps of each of *defenses*; a model without a defense still takes a
    state that holds its fact, and leaves the fact as it is.
    """

    def __init__(
        self, vendor_count: int, defenses: frozenset[Defense] = EVERY_DEFENSE
    ) -> None:
        if vendor_count < 1:
            raise ValueError(
                f"a joint model needs at least one vendor, not {vendor_count}"
            )
        self.vendor_count = vendor_count
        self.defenses = defenses
        self._memo: dict[JointState, tuple[Step[JointState, Event], ...]] = {}

    @property
    def initial(self) -> JointState:
        """No vendor aware, nothing public, no embargo."""
        start = VendorPath(RM.START, CS_vf.vf, CS_d.d, accepted=False)
        return JointState((start,) * self.vendor_count, CS_pxa.pxa, EM.NONE)

    def steps(self, state: JointState) -> tuple[Step[JointState, Event], ...]:
        """Every step the rules allow from *state*, each to a distinct state."""
        known = self._memo.get(state)
        if known is None:
            known = self._memo[state] = self._allowed(state)
        return known

    def _allowed(
        self, state: JointState
    ) -> tuple[Step[JointState, Event], ...]:
        candidates = [
            *self._vendor_steps(state),
            *self._pxa_steps(state),
            *self._em_steps(state),
        ]
        required = self.required(state)
        if required:
            candidates = [s for s in candidates if s.event in required]
        elif candidates:
            candidates += _defense_steps(state, self.defenses)
        found: dict[JointState, Step[JointState, Event]] = {}
        for step in candidates:
            known = found.get(step.state)
            if known is not None and known.events != step.events:
                raise VultronInvalidStateTransitionError(
                    f"two steps from {state} reach {step.state} as different"
                    f" events: {known.events} and {step.events}"
                )
            found.setdefault(step.state, step)
        return tuple(found.values())

    def apply(self, state: JointState, event: Event) -> JointState:
        """The state the step *event* reaches from *state*.

        Raises:
            VultronInvalidStateTransitionError: the rules allow no step
                *event* from *state*, or more than one (accepting one of
                several pending proposals starts the embargo as ``ACTIVE``
                or as ``REVISE``).
        """
        return find_step(self, state, event).state

    def required(self, state: JointState) -> frozenset[Event]:
        """The events an ephemeral vendor projection requires next.

        Empty when no projection is ephemeral.  Otherwise only a step whose
        event is one of these is allowed from *state*, so a model built on
        this one blocks its own steps there too (:mod:`.consent`).
        """
        required: set[Event] = set()
        for number, vendor in enumerate(state.vendors, start=1):
            for cs_event in required_next_cs_events(
                _projection(vendor, state.pxa)
            ):
                if cs_event is CSEvent.V:
                    required.add(Event(EventKind.V, number))
                else:
                    required.add(Event(_PXA_EVENT[cs_event]))
        return frozenset(required)

    def _vendor_steps(
        self, state: JointState
    ) -> list[Step[JointState, Event]]:
        found = []
        for number, vendor in enumerate(state.vendors, start=1):
            moved = [
                vendor._replace(
                    rm=dest, accepted=vendor.accepted or dest is RM.ACCEPTED
                )
                for dest in RM
                if is_valid_rm_transition(vendor.rm, dest)
                and vendor.rm is not RM.START
            ]
            if vendor.rm is RM.START and is_valid_vf_transition(
                vendor.vf, CS_vf.Vf
            ):
                moved.append(vendor._replace(rm=RM.RECEIVED, vf=CS_vf.Vf))
            moved += [
                vendor._replace(vf=dest)
                for dest in CS_vf
                if vendor.vf is CS_vf.Vf
                and is_valid_vf_transition(vendor.vf, dest)
            ]
            moved += [
                vendor._replace(d=dest)
                for dest in CS_d
                if is_valid_d_transition(vendor.d, dest)
            ]
            for after in moved:
                step = self._vendor_step(state, number, vendor, after)
                if step is not None:
                    found.append(step)
        return found

    def _vendor_step(
        self,
        state: JointState,
        number: int,
        before: VendorPath,
        after: VendorPath,
    ) -> Step[JointState, Event] | None:
        """The step moving vendor *number* from *before* to *after*, if the rules allow it."""
        if not _consistent(after):
            return None
        source, dest = (
            _projection(before, state.pxa),
            _projection(after, state.pxa),
        )
        if source is not dest and not is_valid_cs_transition(source, dest):
            return None
        if after.rm is not before.rm:
            kind = RM_EVENTS[after.rm]
        else:
            cs_event = cs_transition_event(source, dest)
            assert cs_event is not None
            kind = EventKind(cs_event.value)
        vendors = list(state.vendors)
        vendors[number - 1] = after
        return Step(
            Event(kind, number), state._replace(vendors=tuple(vendors))
        )

    def _pxa_steps(self, state: JointState) -> list[Step[JointState, Event]]:
        found = []
        for dest in CS_pxa:
            if not is_valid_pxa_transition(state.pxa, dest):
                continue
            if not all(
                is_valid_cs_transition(
                    _projection(v, state.pxa), _projection(v, dest)
                )
                for v in state.vendors
            ):
                continue
            first = _projection(state.vendors[0], state.pxa)
            cs_event = cs_transition_event(
                first, _projection(state.vendors[0], dest)
            )
            assert cs_event is not None
            event = Event(_PXA_EVENT[cs_event])
            if state.em is EM.PROPOSED:
                cancelled = state._replace(pxa=dest, em=EM.NONE)
                also = frozenset({Event(EventKind.EMBARGO_CANCELLED)})
                found.append(Step(event, cancelled, also))
                continue
            if violation_pxa_em_entailment(dest, state.em) is None:
                found.append(Step(event, state._replace(pxa=dest)))
                continue
            ended = state._replace(
                pxa=dest, em=EM.EXITED, embargo_end=EmbargoEnd.THREAT_SIGNAL
            )
            also = frozenset(
                {Event(EventKind.EXIT), Event(EventKind.EXIT_THREAT)}
            )
            found.append(Step(event, ended, also))
        return found

    def _em_steps(self, state: JointState) -> list[Step[JointState, Event]]:
        found = []
        for trigger, pairs in EM_TRANSITIONS.items():
            # Sorted: a set's order follows the string hash seed, and the
            # step order fixes the walk order a generated table reads.
            for source, dest in sorted(pairs):
                if source is not state.em or dest is source:
                    continue
                if dest is EM.EXITED:
                    for end, kind in _EXITS:
                        found.append(
                            Step(
                                Event(kind),
                                state._replace(em=dest, embargo_end=end),
                                frozenset({Event(EventKind.EXIT)}),
                            )
                        )
                    continue
                if violation_pxa_em_move(state.pxa, trigger, dest) is not None:
                    continue
                found.append(
                    Step(
                        Event(_em_event(source, dest)),
                        state._replace(em=dest),
                    )
                )
        return found


def _publicly_fixed(state: JointState) -> bool:
    """Whether the public is aware and some vendor's fix is ready."""
    public = state.pxa.value.public_awareness is PublicAwareness.PUBLIC_AWARE
    return public and any(v.vf is CS_vf.VF for v in state.vendors)


def _defense_steps(
    state: JointState, held_by_model: frozenset[Defense]
) -> list[Step[JointState, Event]]:
    """The optional steps of *held_by_model* from *state* (:class:`Defenses`).

    A mitigation or a detection becomes available, or published, which
    makes it available in the same step when it was not; a fix becomes
    published once :func:`_publicly_fixed`.
    """
    defenses = state.defenses
    found = []
    for defense, available, published in _AVAILABILITIES:
        field = defense.value
        held: Availability = getattr(defenses, field)
        if defense not in held_by_model or held is Availability.PUBLISHED:
            continue
        publish = defenses._replace(**{field: Availability.PUBLISHED})
        also = frozenset({Event(available)})
        if held is Availability.NONE:
            made = defenses._replace(**{field: Availability.AVAILABLE})
            found.append(Step(Event(available), state._replace(defenses=made)))
        else:
            also = frozenset()
        found.append(
            Step(Event(published), state._replace(defenses=publish), also)
        )
    if (
        Defense.FIX_PUBLISHED in held_by_model
        and not defenses.fix_published
        and _publicly_fixed(state)
    ):
        fixed = defenses._replace(fix_published=True)
        found.append(
            Step(
                Event(EventKind.FIX_PUBLISHED), state._replace(defenses=fixed)
            )
        )
    return found


ONE_VENDOR_MODEL = JointModel(1)
"""One vendor with the case's shared events and the embargo."""

TWO_VENDOR_MODEL = JointModel(2)
"""Two vendors with the case's shared events and the embargo."""

ONE_VENDOR_CORE_MODEL = JointModel(1, frozenset())
"""The one-vendor model without the optional defensive steps.

Every query that watches no defensive event has the same value here as in
:data:`ONE_VENDOR_MODEL`, over a tenth of its states (:func:`defenses_for`).
"""
