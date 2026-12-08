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

"""The six-event walk of the 2021 report: its history and prefix probabilities.

No measure takes chance from it (ADR-0234).  The report's baselines, and their
comparison with the current ones, are tested in ``test_report_2021.py``.
"""

from fractions import Fraction

import pytest

from vultron.core.states.cs_invariants import CSEvent, valid_cs_histories
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)
from vultron.measure.baselines import (
    CASE_STATE_MODEL,
    frequency,
    history_probability,
    ordering,
    prefix_probability,
    step_probability,
)
from vultron.measure.baselines.case_state import START


def test_the_walk_has_exactly_the_seventy_valid_histories() -> None:
    assert sum(history_probability(h) for h in valid_cs_histories()) == 1


def test_a_history_probability_is_the_product_of_its_steps() -> None:
    # random_walk.md's table: vfdpxa, Vfdpxa and VFdpxa each allow four
    # events, VFDpxa three, VFDPxa two and VFDPXa one.
    assert history_probability("VFDPXA") == Fraction(1, 4 * 4 * 4 * 3 * 2)


def test_a_prefix_probability_sums_its_completions() -> None:
    prefix = (CSEvent.V, CSEvent.P)
    assert prefix_probability(prefix) == sum(
        history_probability(h) for h in valid_cs_histories() if h[:2] == prefix
    )


def test_the_frequency_equals_the_sum_over_histories() -> None:
    by_histories = sum(
        history_probability(h)
        for h in valid_cs_histories()
        if h.index(CSEvent.F) < h.index(CSEvent.P)
    )
    assert by_histories == frequency(
        CASE_STATE_MODEL, ordering(CSEvent.F, CSEvent.P)
    )


@pytest.mark.parametrize("bad", ["F", "VV", "XA", "Q"])
def test_an_invalid_prefix_is_refused(bad: str) -> None:
    with pytest.raises(
        (VultronValidationError, VultronInvalidStateTransitionError)
    ):
        prefix_probability(bad)


def test_an_incomplete_history_has_no_history_probability() -> None:
    with pytest.raises(
        (VultronValidationError, VultronInvalidStateTransitionError)
    ):
        history_probability("VF")


def test_a_step_probability_is_one_over_the_events_allowed() -> None:
    assert step_probability(START, "V") == Fraction(1, 4)


def test_a_step_the_state_does_not_allow_has_no_probability() -> None:
    with pytest.raises(VultronInvalidStateTransitionError):
        step_probability(START, "F")
