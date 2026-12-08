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

These tests check VP-14-004.  Adapting a process to what is known about
attacks is a participant's own judgment, which no test can check, and
VP-14-017 states it apart.

The case-state model admits the attack event **A** from every state in
which no attacks have been observed yet, whatever the vendor, fix, public and
exploit dimensions say.  The two ephemeral states are the only exceptions:
``vP`` must be followed by **V** and ``pX`` by **P** (CSB-17), so they last
no longer than one event and an attack observed there is recorded once that
event fires.  A participant's own RM state does not stand in the way of
recording the attack either, unless it is ``CLOSED``: a closed participant has
ended its work on the case, and no status it sends is recorded.  Every status
states an RM state (RSH-09-003), so each check below states one too.
"""

import pytest

from vultron.core.states.cs import CS, CS_pxa, CS_vf
from vultron.core.states.cs_invariants import is_valid_cs_transition
from vultron.core.states.cs_invariants.transitions import (
    is_ephemeral_cs_state,
)
from vultron.core.states.participant_transitions import (
    participant_transition_violations,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import Violation

_UNATTACKED_CS = [
    state
    for state in CS
    if state.name.endswith("a") and not is_ephemeral_cs_state(state)
]
# A P/X/A half is ephemeral when every CS state that holds it is (``pX``).
_UNATTACKED_PXA = [
    state
    for state in CS_pxa
    if state.name.endswith("a")
    and not all(
        is_ephemeral_cs_state(cs) for cs in CS if cs.name.endswith(state.name)
    )
]
_OPEN_RM = [state for state in RM if state is not RM.CLOSED]


def _attacked(name: str) -> str:
    """The state name with the attack dimension set (``a`` → ``A``)."""
    return f"{name[:-1]}A"


def _violations(
    rm_state: RM,
    current_vf: CS_vf | None,
    current: CS_pxa,
    requested: CS_pxa | None,
) -> list[Violation]:
    """The rules a status at *rm_state* asserting *requested* breaks.

    A Vendor (*current_vf* set) is judged with its role, so the compound CS
    rules apply; a participant with no vendor path is judged on P/X/A alone.
    """
    return participant_transition_violations(
        current_rm=rm_state,
        current_vf=current_vf,
        current_d=None,
        current_pxa=current,
        requested_rm=rm_state,
        requested_pxa=requested,
        actor_roles=[CVDRole.VENDOR] if current_vf is not None else [],
    )


def _attack_violations(rm_state: RM, current: CS_pxa) -> list[Violation]:
    """The rules a status recording **A** at *rm_state* and *current* breaks."""
    return _violations(
        rm_state, None, current, CS_pxa[_attacked(current.name)]
    )


# A Vendor with no deployer path, at every open RM state and lasting
# unattacked CS state it can hold: a restatement of its status breaks no rule.
_VENDOR_CASES = [
    (rm_state, state)
    for rm_state in _OPEN_RM
    for state in _UNATTACKED_CS
    if state.name[2] == "d"
    and not _violations(
        rm_state, CS_vf[state.name[:2]], CS_pxa[state.name[3:]], None
    )
]


def test_the_attack_cases_are_not_empty() -> None:
    """The parametrized tests below are not empty, and each open RM state
    has a Vendor case."""
    assert _UNATTACKED_CS
    assert _UNATTACKED_PXA
    assert {rm_state for rm_state, _ in _VENDOR_CASES} == set(_OPEN_RM)


@pytest.mark.spec("VP-14-004")
@pytest.mark.parametrize("source", _UNATTACKED_CS, ids=lambda s: s.name)
def test_the_attack_event_is_legal_from_every_unattacked_state(
    source: CS,
) -> None:
    """**A** is a legal next CS transition from every lasting state."""
    assert is_valid_cs_transition(source, CS[_attacked(source.name)])


@pytest.mark.spec("VP-14-004")
@pytest.mark.parametrize("rm_state", _OPEN_RM, ids=lambda s: s.name)
@pytest.mark.parametrize("current", _UNATTACKED_PXA, ids=lambda s: s.name)
def test_a_participant_may_record_attacks_in_any_open_rm_state(
    rm_state: RM, current: CS_pxa
) -> None:
    """Recording the attack breaks no rule, at any RM state but CLOSED."""
    assert _attack_violations(rm_state, current) == []


@pytest.mark.spec("VP-14-004")
@pytest.mark.parametrize(
    ("rm_state", "state"),
    _VENDOR_CASES,
    ids=[f"{rm_state.name}-{state.name}" for rm_state, state in _VENDOR_CASES],
)
def test_a_vendor_may_record_attacks_in_any_open_rm_state(
    rm_state: RM, state: CS
) -> None:
    """A Vendor's attack record breaks no rule, the compound CS rules too."""
    pxa = CS_pxa[state.name[3:]]
    violations = _violations(
        rm_state, CS_vf[state.name[:2]], pxa, CS_pxa[_attacked(pxa.name)]
    )

    assert violations == []


@pytest.mark.spec("VP-14-004")
@pytest.mark.parametrize("current", _UNATTACKED_PXA, ids=lambda s: s.name)
def test_a_closed_participant_records_nothing_more(current: CS_pxa) -> None:
    """CLOSED is the one RM state in which the attack is not recorded.

    The RM rule refuses the status, and no other: a restated ``CLOSED`` is
    terminal (CM-04-007), whatever P/X/A value it carries.
    """
    violations = _attack_violations(RM.CLOSED, current)

    assert [violation.dimensions for violation in violations] == [("rm",)]
