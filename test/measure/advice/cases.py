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

"""Synthetic joint states for the pathology cases of #6450.

Each :class:`Case` is a point in a case of two to four vendors, reached by a
history of joint-model steps, with mixed vendor readiness, with or without
an active embargo.  The vendors are numbered as in
:attr:`~vultron.measure.baselines.JointState.vendors`:

* *unaware*: the vendor has not received the report;
* *unready*: the vendor has validated and accepted the report, no fix;
* *ready*: the vendor's fix is ready, not deployed;
* *deployed*: the vendor's fix is ready and deployed.

The cases name their vendors in that order, most advanced first, and none
is public yet.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache

from vultron.core.states.em import EM
from vultron.measure.advice import open_options
from vultron.measure.advice.options import Option as OpenOption
from vultron.measure.baselines import (
    Event,
    EventKind,
    JointState,
    Step,
    WalkPrefix,
)
from vultron.measure.baselines.values import CasePrefix, case_model
from vultron.measure.standing import PECOption

type Option = Step[JointState, Event]
"""One step of a case's joint model: an option."""


def step_of(option: OpenOption) -> Option:
    """*option* as the joint step it is: a case judged with no consent rows
    lists no answer to an embargo Invite.

    Raises:
        AssertionError: *option* is an answer, not a joint step.
    """
    assert not isinstance(option, PECOption), f"{option.name} is no step"
    return option


_K = EventKind

_READINESS: dict[str, tuple[EventKind, ...]] = {
    "unaware": (),
    "unready": (_K.V, _K.VALIDATED, _K.ACCEPTED),
    "ready": (_K.V, _K.VALIDATED, _K.ACCEPTED, _K.F),
    "deployed": (_K.V, _K.VALIDATED, _K.ACCEPTED, _K.F, _K.D),
}


@dataclass(frozen=True)
class Case:
    """One synthetic point of a case, and the options the advice is asked about.

    ``only``, when set, keeps only the options of those kinds, as a page that
    shows one participant's options would.
    """

    name: str
    readiness: tuple[str, ...]
    embargo: bool
    only: frozenset[EventKind] | None = field(default=None)

    @property
    def vendor_count(self) -> int:
        return len(self.readiness)

    @property
    def prefix(self) -> CasePrefix:
        return _prefix(self.readiness, self.embargo)

    def option(
        self, kind: EventKind, vendor: int | None = None
    ) -> Step[JointState, Event]:
        """The case's one open option of *kind*, for *vendor* if given."""
        (found,) = [m for m in self.options if m.event == Event(kind, vendor)]
        return found

    def has(self, kind: EventKind, vendor: int | None = None) -> bool:
        return any(m.event == Event(kind, vendor) for m in self.options)

    @property
    def options(self) -> tuple[Step[JointState, Event], ...]:
        found = open_options(self.prefix)
        if self.only is None:
            return found
        return tuple(m for m in found if m.event.kind in self.only)

    def __str__(self) -> str:
        return self.name


def then_event(prefix: CasePrefix, kind: EventKind) -> CasePrefix:
    """*prefix* extended by its case's one step of the shared event *kind*."""
    model = case_model(len(prefix.state.vendors))
    (step,) = [s for s in model.steps(prefix.state) if s.event == Event(kind)]
    return prefix.then(step)


def _events(readiness: Iterable[str], embargo: bool) -> list[Event]:
    events = [
        Event(kind, vendor)
        for vendor, ready in enumerate(readiness, start=1)
        for kind in _READINESS[ready]
    ]
    if embargo:
        events += [Event(_K.EMBARGO_PROPOSED), Event(_K.EMBARGO_START)]
    return events


@cache
def _prefix(readiness: tuple[str, ...], embargo: bool) -> CasePrefix:
    model = case_model(len(readiness))
    prefix: CasePrefix = WalkPrefix(model.initial)
    for event in _events(readiness, embargo):
        (step,) = [
            s
            for s in model.steps(prefix.state)
            if s.event == event
            and (event.kind is not _K.EMBARGO_START or s.state.em is EM.ACTIVE)
        ]
        prefix = prefix.then(step)
    return prefix


def _case(*readiness: str, embargo: bool) -> Case:
    name = "-".join(readiness) + (" embargo" if embargo else " no-embargo")
    return Case(name, readiness, embargo)


CASES: tuple[Case, ...] = tuple(
    _case(*readiness, embargo=embargo)
    for readiness in (
        ("ready", "unready"),
        ("unready", "unready"),
        ("ready", "unready", "unaware"),
        ("deployed", "ready", "unready", "unaware"),
    )
    for embargo in (True, False)
)
"""The cases every pathology runs over: two to four vendors, mixed readiness,
with and without an active embargo."""

NO_NO_HARM = Case(
    "ready-unready embargo, three coordinator options",
    ("ready", "unready"),
    True,
    frozenset({_K.P, _K.REVISION_PROPOSED, _K.EXIT_OTHER}),
)
"""A view of the case in which no shown option should be a no-harm option
(P6)."""

ALL_CASES: tuple[Case, ...] = (*CASES, NO_NO_HARM)
"""Every case a pathology runs over."""
