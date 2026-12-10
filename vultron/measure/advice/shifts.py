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

"""Each vendor's scope, and an option's outcome shift in it (ADR-0200).

A scope is one vendor of the case, notified or not.  It holds the
desiderata about that vendor, of every theme, each weighted ``1 − f_d`` as
the case scores weigh them
(:func:`~vultron.measure.baselines.desiderata.weight`).  Two are left out:
``V_i ≺ F_j`` because it is contested (#6502), and ``F_i ≺ P`` because the
original ``F ≺ P`` already holds it for the vendor.

Each scope has two parts.  The *end* part sums the end desiderata, every
desideratum of the scope but those whose theme is Embargo; the *embargo*
part sums those of the Embargo theme.  A scope's chance value is these
sums over the expected outcomes from where the case stands
(:func:`.expected_outcomes`), and an option's outcome shift is the same
sums over its change in expected outcome (:func:`.outcome_change`): each
desideratum is taken in the one-vendor model, a scope never entered
counts as met, and a desideratum whose scope the option takes out of reach
adds nothing.
"""

from collections.abc import Iterable, Mapping
from fractions import Fraction
from functools import cache
from typing import NamedTuple

from vultron.measure.baselines import (
    OPTIONAL_EVENTS,
    Desideratum,
    Event,
    EventKind,
    JointState,
    Step,
    Theme,
    VendorDesideratum,
    expected_outcomes,
    outcome_change,
    scope_desiderata,
)
from vultron.measure.baselines.desiderata import weight
from vultron.measure.baselines.values import CasePrefix, case_model
from vultron.measure.baselines.walk import StepRef
from vultron.measure.standing.options import CSOption

CHANCE_EVENTS: frozenset[EventKind] = frozenset({EventKind.X, EventKind.A})
"""Events that no participant chooses, so no open option is one of them.

Public awareness is left in: publication is a participant's option.
"""


def is_chance_option(option: object) -> bool:
    """Whether *option* is an event that no participant chooses: a public
    exploit or observed attacks (:data:`CHANCE_EVENTS`)."""
    return (
        isinstance(option, CSOption)
        and EventKind(option.event) in CHANCE_EVENTS
    )


class ScopeParts(NamedTuple):
    """One vendor's end part and embargo part."""

    end: Fraction
    embargo: Fraction


type ScopeShift = tuple[ScopeParts, ...]
"""One :class:`ScopeParts` for each vendor of the case, vendor 1 first."""


@cache
def _scope() -> frozenset[Desideratum]:
    """The desiderata each vendor's scope sums
    (:func:`~vultron.measure.baselines.scope_desiderata`), as a set."""
    return frozenset(scope_desiderata())


@cache
def _weight(key: VendorDesideratum) -> Fraction:
    return weight(key.desideratum)


def _in_scope(key: VendorDesideratum) -> bool:
    return key.desideratum in _scope()


def scope_shift(
    readings: Mapping[VendorDesideratum, Fraction], vendor_count: int
) -> ScopeShift:
    """*readings* summed into each vendor's end and embargo parts, each weighted.

    A reading of a desideratum outside the vendor's scope, or one equivalent
    to a desideratum before it, is left out
    (:func:`~vultron.measure.baselines.scope_desiderata`).
    """
    end = [Fraction(0)] * vendor_count
    embargo = [Fraction(0)] * vendor_count
    for key, reading in readings.items():
        if not _in_scope(key):
            continue
        weighted = _weight(key) * reading
        if key.desideratum.theme is Theme.EMBARGO:
            embargo[key.vendor - 1] += weighted
        else:
            end[key.vendor - 1] += weighted
    return tuple(ScopeParts(e, m) for e, m in zip(end, embargo, strict=True))


def chance_values(prefix: CasePrefix) -> ScopeShift:
    """Each vendor's chance value from *prefix*: its weighted expected outcomes.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
    """
    return scope_shift(expected_outcomes(prefix), len(prefix.state.vendors))


def outcome_shift(
    prefix: CasePrefix, option: StepRef[JointState, Event]
) -> ScopeShift:
    """Each vendor's outcome shift from the step *option* names.

    The expected outcome after the step minus the chance value, in each
    vendor's end and embargo parts.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
        VultronInvalidStateTransitionError: *option* is not one allowed step
            (:func:`.outcome_change`).
    """
    return scope_shift(
        outcome_change(prefix, option), len(prefix.state.vendors)
    )


UNOFFERED_EVENTS: frozenset[EventKind] = CHANCE_EVENTS | OPTIONAL_EVENTS
"""Events no open option is: the :data:`CHANCE_EVENTS`, and the optional
defensive facts (ADR-0228).

A participant does publish a mitigation, a detection or a fix, by offering
a case reference, but case advice does not yet weigh that act as an
option, so the walk takes these steps only as chance does.
"""


def open_options(prefix: CasePrefix) -> tuple[Step[JointState, Event], ...]:
    """Every step a participant can take from *prefix*.

    The allowed steps of the case's joint model, less those of the
    :data:`UNOFFERED_EVENTS`.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
    """
    steps = case_model(len(prefix.state.vendors)).steps(prefix.state)
    return tuple(s for s in steps if s.event.kind not in UNOFFERED_EVENTS)


def option_shifts(
    prefix: CasePrefix, options: Iterable[Step[JointState, Event]]
) -> dict[Step[JointState, Event], ScopeShift]:
    """Each of *options*' outcome shift from *prefix* (:func:`outcome_shift`)."""
    return {option: outcome_shift(prefix, option) for option in options}
