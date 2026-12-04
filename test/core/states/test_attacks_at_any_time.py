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

"""Attacks are an event that can occur at any time.

These tests check the first half of VP-14-004.  They carry no spec marker
because the requirement joins that rule to a judgment no test can check
("adapt their process as needed"); #6988 splits it, and the attack half's
new ID then marks these tests.

The case-state model admits the attack event **A** from every state in
which no attacks have been observed yet, whatever the vendor, fix, public and
exploit dimensions say.  The two ephemeral states are the only exceptions:
``vP`` must be followed by **V** and ``pX`` by **P** (CSB-17), so they last
no longer than one event and an attack observed there is recorded once that
event fires.  A participant's own RM state does not stand in the way of
recording the attack either.
"""

import pytest

from vultron.core.states.cs import CS, CS_pxa
from vultron.core.states.cs_invariants import is_valid_cs_transition
from vultron.core.states.cs_invariants.transitions import (
    is_ephemeral_cs_state,
)
from vultron.core.states.participant_transitions import (
    participant_transition_violations,
)
from vultron.core.states.rm import RM

_UNATTACKED_CS = [
    state
    for state in CS
    if state.name.endswith("a") and not is_ephemeral_cs_state(state)
]
_UNATTACKED_PXA = [state for state in CS_pxa if state.name.endswith("a")]


def _attacked(name: str) -> str:
    """The state name with the attack dimension set (``a`` → ``A``)."""
    return f"{name[:-1]}A"


@pytest.mark.parametrize("source", _UNATTACKED_CS, ids=lambda s: s.name)
def test_the_attack_event_is_legal_from_every_unattacked_state(
    source: CS,
) -> None:
    """**A** is a legal next CS transition from every lasting state."""
    assert is_valid_cs_transition(source, CS[_attacked(source.name)])


@pytest.mark.parametrize("rm_state", list(RM), ids=lambda s: s.name)
@pytest.mark.parametrize("current", _UNATTACKED_PXA, ids=lambda s: s.name)
def test_a_participant_may_record_attacks_in_any_rm_state(
    rm_state: RM, current: CS_pxa
) -> None:
    """Recording the attack breaks no rule, at any RM state."""
    violations = participant_transition_violations(
        current_rm=rm_state,
        current_vf=None,
        current_d=None,
        current_pxa=current,
        requested_pxa=CS_pxa[_attacked(current.name)],
    )

    assert violations == []
