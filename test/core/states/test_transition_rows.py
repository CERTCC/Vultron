"""Each core transition table read as typed rows (#6674).

A tool that draws a machine reads its table through these accessors, never
its private list; each holds every row of its table, in table order.
"""

from collections.abc import Callable
from typing import Any

import pytest

from vultron.core.states.cs import (
    d_transition_rows,
    pxa_transition_rows,
    vf_transition_rows,
)
from vultron.core.states.cs.transitions import (
    _d_transitions,
    _pxa_transitions,
    _vf_transitions,
)
from vultron.core.states.participant_embargo_consent import (
    _TRANSITIONS as _pec_transitions,
    EmbargoConsentState,
    PEC_Trigger,
    pec_transition_rows,
)
from vultron.core.states.rm import _transitions, rm_transition_rows


@pytest.mark.parametrize(
    ("rows", "table"),
    [
        (rm_transition_rows, _transitions),
        (vf_transition_rows, _vf_transitions),
        (d_transition_rows, _d_transitions),
        (pxa_transition_rows, _pxa_transitions),
    ],
    ids=["rm", "vf", "d", "pxa"],
)
def test_the_rows_are_the_table_in_order(
    rows: Callable[..., Any], table: list
) -> None:
    assert [row.model_dump() for row in rows()] == table


def test_the_pec_rows_are_the_consent_table() -> None:
    assert {
        (row.trigger, row.source, row.dest) for row in pec_transition_rows()
    } == {
        (trigger, source, dest)
        for trigger, moves in _pec_transitions.items()
        for source, dest in moves.items()
    }
    assert len(pec_transition_rows()) == sum(
        len(moves) for moves in _pec_transitions.values()
    )


def test_the_pec_rows_follow_trigger_then_state_order() -> None:
    triggers, states = list(PEC_Trigger), list(EmbargoConsentState)
    keys = [
        (triggers.index(row.trigger), states.index(row.source))
        for row in pec_transition_rows()
    ]
    assert keys == sorted(keys)
