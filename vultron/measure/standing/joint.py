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
"""Where a case stands in its joint model, and the step each option takes there.

The expected desiderata outcomes are read from a point of the case's joint
walk (:mod:`vultron.measure.baselines.values`, #6449), so a standing is mapped
onto a :class:`~vultron.measure.baselines.WalkPrefix` here, and nowhere
else (:func:`case_prefix`).

* **The vendors** are the participants with a case-state sequence, numbered
  from 1 in the sequences' vendor-awareness order (:func:`vendor_numbers`).
  Each stands at its own report-management state and at the fix path and
  deployment its sequence reaches; every vendor's sequence reaches the same
  public state.  A vendor not yet notified, at RM Start, is a vendor too,
  numbered after them, with no fix and no deployment (SHD-03-001).
* **The embargo** stands at the case's EM state, and an exited one at the
  cause its exit records: its end time, or fixes ready or deployed, is its
  own terms, a threat signal is a threat signal, and any other cause is
  ``OTHER``.
* **The history** is one step per event, in the order the case reached them:
  each vendor's ``V``, ``F`` and ``D`` and the case's ``P``, ``X`` and ``A``
  where the vendor's sequence places them (CEH-05-009), each vendor's other
  report-management options, each embargo start, revision and exit, and
  each defensive fact (ADR-0228) where the history records it.  The history
  records no embargo proposal; no desideratum reads one.

An option is scored by the joint step it names (:func:`joint_step`): the step
whose event the option's event or report-management option is, for an EM
option the step to the option's EM state, and for a published defense the
step that causes its fact (:func:`defense_step`).  An embargo end is an
own-terms exit once every vendor has its fix ready, and an ``OTHER`` exit
before that.  A
option by a participant that is not a vendor, an EM option that keeps the EM
state, and an option the joint model does not allow from here name no joint
step, and :class:`NoJointStep` says which.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.cs_invariants import (
    CS_EVENT_TO_PXA_TRIGGER,
    CSEvent,
    cs_dimensions,
    replay_cs_history,
)
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.baselines import (
    RM_EVENTS,
    EmbargoEnd,
    Event,
    EventKind,
    JointState,
    Step,
    VendorPath,
    WalkPrefix,
    case_model,
)
from vultron.measure.history import (
    RM_EVENT_KINDS,
    CaseEvent,
    CaseEventHistory,
    EventKind as HistoryKind,
)
from vultron.measure.scoring import (
    RECORDED_DEFENSE_EVENTS,
    NotAJointStateError,
    joint_state_problems,
    recorded_defenses,
    recorded_vendor_path,
    vendor_deploys,
)
from vultron.measure.sequences import CaseStateSequence, Placement
from vultron.measure.standing.defense import (
    DEFENSE_TRIGGER_EVENTS,
    DefenseOption,
)
from vultron.measure.standing.options import EMOption, RMOption, StepOption

type CasePrefix = WalkPrefix[JointState, Event]

#: The case-state events that move the case's public state, which the joint
#: model holds once for the case rather than per vendor.
_CASE_WIDE: frozenset[CSEvent] = frozenset(CS_EVENT_TO_PXA_TRIGGER)

#: What a recorded termination cause means for the joint model's exit:
#: fixes ready or deployed end the embargo on its own terms, a threat signal
#: ends it for that signal (``what_a_case_records.md`` § "Splitting
#: embargo exit by cause").  Any other cause is ``OTHER``.
_END_OF_CAUSE: dict[TerminationCauseKind, EmbargoEnd] = {
    TerminationCauseKind.FIX_READY: EmbargoEnd.OWN_TERMS,
    TerminationCauseKind.FIX_DEPLOYED: EmbargoEnd.OWN_TERMS,
    TerminationCauseKind.THREAT_SIGNAL: EmbargoEnd.THREAT_SIGNAL,
}


class NoJointStep(ValueError):
    """An option the case's joint model holds no step for; the message says
    why."""


def vendor_numbers(
    sequences: Iterable[CaseStateSequence], unaware: Iterable[str] = ()
) -> dict[str, int]:
    """Each vendor's number in the joint model, by participant: its place,
    from 1, in vendor-awareness order, then each *unaware* vendor in the
    order given.  The one numbering every reader of the joint model uses."""
    order = [*(s.participant for s in sequences), *unaware]
    return {participant: n for n, participant in enumerate(order, start=1)}


def vendors_by_number(numbers: dict[str, int]) -> dict[int, str]:
    """Each vendor's participant, by its number in the joint model: the
    inverse of :func:`vendor_numbers`."""
    return {n: participant for participant, n in numbers.items()}


#: The history kind of each report-management option, by the state it enters.
_RM_OF_KIND: dict[HistoryKind, RM] = {
    kind: rm for rm, kind in RM_EVENT_KINDS.items()
}

#: A step's place in the case's order: the log index and position in the
#: history of the event it follows, and how many placed events precede it
#: there (CEH-05-009).
type _Key = tuple[int, int, int]


def _keyed_sequence(
    sequence: CaseStateSequence, history: CaseEventHistory
) -> list[tuple[_Key, CSEvent]]:
    """Each member of *sequence*, keyed where the sequence places it."""
    keyed: list[tuple[_Key, CSEvent]] = []
    previous: _Key = (-1, -1, 0)
    for member in sequence.events:
        if member.placement is Placement.RECORDED:
            key = (
                member.log_index,
                history.events.index(member.event),
                0,
            )
        else:
            key = (previous[0], previous[1], previous[2] + 1)
        keyed.append((key, CSEvent(member.kind)))
        previous = key
    return keyed


def embargo_end(exit_: CaseEvent | None) -> EmbargoEnd:
    """Why the case's embargo exited, from its exit event.

    An embargo that reached its end time ends on its own terms.  An early
    end takes the meaning of its recorded cause (:data:`_END_OF_CAUSE`).  An
    exit the history does not record, as when a carried register holds an
    ended entry, has no recorded cause: ``OTHER``.
    """
    if exit_ is None:
        return EmbargoEnd.OTHER
    if exit_.ended_at_end_time:
        return EmbargoEnd.OWN_TERMS
    kind = (exit_.exit_cause or {}).get("kind")
    for cause, end in _END_OF_CAUSE.items():
        if kind == cause.value:
            return end
    return EmbargoEnd.OTHER


def _exit_events(end: EmbargoEnd) -> frozenset[Event]:
    kinds = {
        EmbargoEnd.OWN_TERMS: EventKind.EXIT_OWN_TERMS,
        EmbargoEnd.THREAT_SIGNAL: EventKind.EXIT_THREAT,
        EmbargoEnd.OTHER: EventKind.EXIT_OTHER,
    }
    return frozenset({Event(EventKind.EXIT), Event(kinds[end])})


def _case_steps(
    history: CaseEventHistory, numbers: dict[str, int]
) -> list[tuple[_Key, frozenset[Event]]]:
    """The steps the history records other than the case-state events."""
    steps: list[tuple[_Key, frozenset[Event]]] = []
    active = False
    for position, event in enumerate(history.events):
        key = (event.log_index, position, 0)
        found = _case_step(event, numbers, active)
        if event.kind is HistoryKind.EMBARGO_START:
            active = True
        elif event.kind is HistoryKind.EMBARGO_EXIT:
            active = False
        if found:
            steps.append((key, found))
    return steps


def _case_step(
    event: CaseEvent, numbers: dict[str, int], active: bool
) -> frozenset[Event]:
    """The joint events one non-case-state history event is, if any."""
    rm = (
        _RM_OF_KIND.get(event.kind)
        if isinstance(event.kind, HistoryKind)
        else None
    )
    if rm is not None:
        vendor = numbers.get(event.participant or "")
        # Entering RECEIVED is the vendor's V, which its sequence places.
        if vendor is None or rm is RM.RECEIVED:
            return frozenset()
        return frozenset({Event(RM_EVENTS[rm], vendor)})
    if event.kind is HistoryKind.EMBARGO_START:
        kind = (
            EventKind.REVISION_SETTLED if active else EventKind.EMBARGO_START
        )
        return frozenset({Event(kind)})
    defense = RECORDED_DEFENSE_EVENTS.get(event.kind)
    if defense is not None:
        return frozenset({Event(defense)})
    return frozenset()


def _recorded_case_wide(
    history: CaseEventHistory,
) -> list[tuple[_Key, frozenset[Event]]]:
    """The case's P, X and A where the history records them: their place
    when no vendor's sequence places them."""
    return [
        ((event.log_index, position, 0), frozenset({Event(EventKind(kind))}))
        for position, event in enumerate(history.events)
        if (kind := event.kind) in _CASE_WIDE
    ]


def _vendor_paths(
    history: CaseEventHistory,
    vendors: Sequence[CaseStateSequence],
    rm_of: dict[str, RM],
    unaware: Sequence[str],
    pxa: CS_pxa | None,
) -> tuple[tuple[VendorPath, ...], CS_pxa]:
    """Each vendor's path, and the case's public state: the one every
    vendor's sequence reaches, or *pxa* when no vendor has a sequence."""
    paths = []
    public = pxa
    for sequence in vendors:
        paths.append(
            recorded_vendor_path(
                history, sequence, rm_of[sequence.participant]
            )
        )
        # Every vendor's sequence holds the case's P, X and A alike, so each
        # reaches the same public state, and it places the case's.
        public = cs_dimensions(replay_cs_history(sequence.kinds))[2]
    paths.extend(
        VendorPath(
            RM.START,
            CS_vf.vf,
            CS_d.d,
            accepted=False,
            deployer=vendor_deploys(history, vendor),
        )
        for vendor in unaware
    )
    if public is None:
        raise ValueError(
            "a case whose vendors are all unnotified needs its public state"
        )
    if problems := joint_state_problems(paths):
        raise NotAJointStateError(problems)
    return tuple(paths), public


def case_prefix(
    history: CaseEventHistory,
    sequences: Iterable[CaseStateSequence],
    rm_of: dict[str, RM],
    em: EM,
    unaware: Sequence[str] = (),
    pxa: CS_pxa | None = None,
) -> CasePrefix | None:
    """Where the case stands in its joint model; ``None`` with no vendor.

    Args:
        history: The case's event history.
        sequences: Its vendors' case-state sequences, in vendor-awareness
            order; their order numbers the vendors.
        rm_of: Each vendor's report-management state, by participant.
        em: The case's EM state.
        unaware: The vendors not yet notified, numbered after the others:
            each stands at RM Start with no fix and no deployment
            (SHD-03-001: a scope is any vendor, notified or not).
        pxa: The case's public state, which the joint state takes when no
            vendor has a sequence to place it; required then.

    Raises:
        NotAJointStateError: a vendor stands where the walk has no state,
            as :meth:`~vultron.measure.scoring.CaseRecord.state` refuses it.
        ValueError: *unaware* vendors and no sequence, with no *pxa*.
    """
    vendors = list(sequences)
    if not vendors and not unaware:
        return None
    numbers = vendor_numbers(vendors, unaware)
    keyed: dict[_Key, set[Event]] = {}
    for number, sequence in enumerate(vendors, start=1):
        for key, cs_event in _keyed_sequence(sequence, history):
            case_wide = cs_event in _CASE_WIDE
            if case_wide and number != 1:
                continue  # every vendor's sequence places them alike
            keyed.setdefault(key, set()).add(
                Event(EventKind(cs_event.value), None if case_wide else number)
            )
    steps = _case_steps(history, numbers)
    if not vendors:
        steps.extend(_recorded_case_wide(history))
    for key, events in steps:
        keyed[key] = keyed.get(key, set()) | events
    end = None
    if em is EM.EXITED:
        exits = history.of_kind(HistoryKind.EMBARGO_EXIT)
        exit_ = exits[-1] if exits else None
        end = embargo_end(exit_)
        if exit_ is not None:
            position = history.events.index(exit_)
            key = (exit_.log_index, position, 0)
            keyed[key] = keyed.get(key, set()) | _exit_events(end)
    paths, public = _vendor_paths(history, vendors, rm_of, unaware, pxa)
    state = JointState(paths, public, em, end, recorded_defenses(history))
    return WalkPrefix(
        state, tuple(frozenset(keyed[key]) for key in sorted(keyed))
    )


def defense_step(
    prefix: CasePrefix, kind: EventKind
) -> Step[JointState, Event]:
    """The joint step from *prefix*'s state that causes the optional
    defensive fact *kind* (ADR-0228).

    Raises:
        NoJointStep: the case's joint model holds no such step from here:
            the fact is already published, or the state requires one event
            next (CEH-12-011).
    """
    state = prefix.state
    wanted = Event(kind)
    for step in case_model(len(state.vendors)).steps(state):
        if step.event == wanted:
            return step
    raise NoJointStep(f"the case's joint model allows no {kind} from here")


def joint_step(
    prefix: CasePrefix,
    numbers: dict[str, int],
    option: StepOption,
) -> Step[JointState, Event]:
    """The joint step *option* names from *prefix*'s state.

    An embargo end is the joint model's own-terms exit when every vendor has
    its fix ready (``what_a_case_records.md`` § "Splitting embargo exit
    by cause": fixes ready end an embargo on its own terms), and its other
    exit before that.

    A published defense is the step that causes its fact
    (:func:`defense_step`), whoever makes it.

    Raises:
        NoJointStep: when the joint model holds no step for *option*: an EM
            option that keeps the EM state, a non-vendor's report-management
            or case-state option, or a step the joint model does not allow
            from here (as in an ephemeral state, where only the event it
            requires may come next).
    """
    if isinstance(option, DefenseOption):
        return defense_step(prefix, DEFENSE_TRIGGER_EVENTS[option.trigger])
    state = prefix.state
    steps = case_model(len(state.vendors)).steps(state)
    if isinstance(option, EMOption):
        if option.destination is option.source:
            raise NoJointStep(f"{option.name} keeps the case's EM state")
        wanted_end = None
        if option.destination is EM.EXITED:
            fixes_ready = all(v.vf is CS_vf.VF for v in state.vendors)
            wanted_end = (
                EmbargoEnd.OWN_TERMS if fixes_ready else EmbargoEnd.OTHER
            )
        matches = [
            s
            for s in steps
            if s.state.em is option.destination
            and s.state.vendors == state.vendors
            and s.state.pxa is state.pxa
            and s.state.embargo_end is wanted_end
        ]
    else:
        vendor = numbers.get(option.participant)
        if vendor is None:
            raise NoJointStep(
                f"{option.name} by {option.participant} changes no vendor's state"
                " in the case's joint model"
            )
        if isinstance(option, RMOption):
            wanted = Event(RM_EVENTS[option.destination], vendor)
        else:
            case_wide = option.event in _CASE_WIDE
            wanted = Event(
                EventKind(option.event.value), None if case_wide else vendor
            )
        matches = [s for s in steps if s.event == wanted]
    if not matches:
        raise NoJointStep(
            f"the case's joint model allows no {option.name} by"
            f" {option.participant} from here"
        )
    if len(matches) > 1:
        raise LookupError(
            f"{option.name} by {option.participant} names {len(matches)} joint"
            " steps; an option names at most one"
        )
    return matches[0]
