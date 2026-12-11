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

"""The 2021 report's baselines of its twelve desiderata, for the pages that show it.

The 2021 report took each of its twelve desiderata's chance from the
indifference walk over the six-event case-state model
(:data:`~vultron.measure.baselines.case_state.CASE_STATE_MODEL`).  No measure
takes chance from that model now: every desideratum, the twelve included,
takes it from the current model (ADR-0234).  This module keeps the report's
numbers for two readers only, the page that shows the report's walk as the
report wrote it and the page that sets each of the twelve's 2021 baseline
beside its current one (:func:`baseline_comparisons`).
"""

from collections.abc import Mapping
from fractions import Fraction
from functools import cache
from types import MappingProxyType
from typing import NamedTuple

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines.case_state import CASE_STATE_MODEL
from vultron.measure.baselines.catalog import Desideratum, Query
from vultron.measure.baselines.desiderata import (
    JOINT_TO_CS,
    ORIGINAL,
    baseline,
)
from vultron.measure.baselines.events import Event
from vultron.measure.baselines.walk import (
    FirstOf,
    Ordering,
    OrderingQuery,
    frequency,
)


def case_state_query(query: Query) -> OrderingQuery[CSEvent]:
    """*query* restated over the six-event model's events.

    The query must name only vendor 1's and the case's six case-state
    events, as every :data:`~vultron.measure.baselines.ORIGINAL`
    desideratum's does.

    Raises:
        KeyError: *query* names an event the six-event model does not have.
    """
    return OrderingQuery(
        tuple(_case_state_ordering(o) for o in query.orderings),
        frozenset(JOINT_TO_CS[e] for e in query.given),
        tuple(_case_state_ordering(o) for o in query.given_orderings),
    )


def _case_state_ordering(ordering: Ordering[Event]) -> Ordering[CSEvent]:
    """*ordering* over the six-event model's events, its flags kept."""
    return Ordering(
        _case_state_side(ordering.before),
        JOINT_TO_CS[ordering.after],
        ordering.if_before_occurs,
        ordering.strict,
    )


def _case_state_side(
    side: Event | FirstOf[Event],
) -> CSEvent | FirstOf[CSEvent]:
    """An ordering's left side, one event or a group, over the six-event model."""
    if isinstance(side, FirstOf):
        return FirstOf(frozenset(JOINT_TO_CS[e] for e in side.members))
    return JOINT_TO_CS[side]


@cache
def report_2021_baselines() -> Mapping[Desideratum, Fraction]:
    """Each of the twelve original desiderata's baseline in the 2021 report.

    Its chance frequency in the six-event walk, in the report's order.
    """
    return MappingProxyType(
        {
            d: frequency(CASE_STATE_MODEL, case_state_query(d.query))
            for d in ORIGINAL
        }
    )


class BaselineComparison(NamedTuple):
    """One of the twelve with its 2021 baseline beside its current one."""

    desideratum: Desideratum
    report_2021: Fraction
    current: Fraction

    @property
    def ratio(self) -> Fraction:
        """The current baseline over the 2021 one: below 1 when the
        desideratum is rarer by chance in the current model."""
        return self.current / self.report_2021


def baseline_comparisons() -> tuple[BaselineComparison, ...]:
    """The twelve, in the report's order, each with both baselines."""
    return tuple(
        BaselineComparison(d, f, baseline(d))
        for d, f in report_2021_baselines().items()
    )


__all__ = [
    "BaselineComparison",
    "baseline_comparisons",
    "case_state_query",
    "report_2021_baselines",
]
