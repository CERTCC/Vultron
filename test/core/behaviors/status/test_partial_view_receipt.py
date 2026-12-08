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

"""A receiver judges a reported state on the partial view it holds (VP-01-003).

A receiver that missed some of a participant's messages holds a state
several steps behind the one the participant now reports.  The report is
still accepted when it moves forward: the receiver does not need to have
seen the states in between.  Each test below takes every forward move that
skips a state, derived from the transition tables rather than from the
acceptance rules under test, so the set grows with the state machines
rather than with a hand-picked list.  The deployment path has two states,
so no deployment move skips one.

The RM moves are judged with no vendor or deployer path, the fix-readiness
moves at RM Accepted for a Vendor, and the P/X/A moves at RM Accepted with no
path, so no cross-machine entailment or role gate can refuse them and any
refusal is the skip's.

``test/support/rm_declaration.py`` holds hand-picked RM rows that the
received-path suites run end to end; the sets here are derived, so they hold
every skip.
"""

from collections.abc import Callable, Sequence

import pytest

from test.support.objects import make
from test.support.rm_declaration import current_status
from vultron.core.behaviors.status.nodes.case_status_acceptance import (
    case_status_refusals,
)
from vultron.core.behaviors.status.nodes.participant_status_acceptance import (
    participant_status_refusals,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import EmDimension, PxaDimension
from vultron.core.states.cs import (
    CS_pxa,
    CS_vf,
    is_valid_pxa_transition,
    is_valid_vf_transition,
)
from vultron.core.states.em import EM
from vultron.core.states.rm import (
    RM,
    RMDeclaration,
    classify_rm_declaration,
    is_valid_rm_transition,
)
from vultron.enums.roles import CVDRole


def _skips[S](
    states: Sequence[S], is_step: Callable[[S, S], bool]
) -> list[tuple[S, S]]:
    """Every move a run of legal steps makes that no single step makes.

    The set comes from the transition table alone, not from the acceptance
    rules under test, so narrowing those rules cannot shrink it.
    """
    skips: list[tuple[S, S]] = []
    for held in states:
        reached = {held}
        frontier = [held]
        while frontier:
            here = frontier.pop()
            for there in states:
                if there not in reached and is_step(here, there):
                    reached.add(there)
                    frontier.append(there)
        skips.extend(
            (held, reported)
            for reported in states
            if reported in reached
            and reported != held
            and not is_step(held, reported)
        )
    return skips


_RM_SKIPS = _skips(list(RM), is_valid_rm_transition)
_VF_SKIPS = _skips(list(CS_vf), is_valid_vf_transition)
_PXA_SKIPS = _skips(list(CS_pxa), is_valid_pxa_transition)


def _move_id(
    pair: tuple[RM, RM] | tuple[CS_vf, CS_vf] | tuple[CS_pxa, CS_pxa],
) -> str:
    held, reported = pair
    return f"{held.name}->{reported.name}"


def test_each_state_machine_has_moves_that_skip_a_state() -> None:
    """The parametrized tests below are not empty."""
    assert _RM_SKIPS
    assert _VF_SKIPS
    assert _PXA_SKIPS


@pytest.mark.spec("VP-01-003")
@pytest.mark.parametrize("move", _RM_SKIPS, ids=_move_id)
def test_the_case_manager_accepts_an_rm_skip(move: tuple[RM, RM]) -> None:
    """A received status that skips RM states is not refused."""
    held, reported = move
    history = [current_status(held, None, CS_pxa.pxa)]
    asserted = current_status(reported, None, CS_pxa.pxa)

    refusals = participant_status_refusals(
        history, asserted, recorded_roles=[]
    )

    assert refusals == []


@pytest.mark.spec("VP-01-003")
@pytest.mark.parametrize("move", _RM_SKIPS, ids=_move_id)
def test_the_rm_declaration_rule_accepts_an_rm_skip(
    move: tuple[RM, RM],
) -> None:
    """The shared received-side RM rule (RSH-06-006) classes it as a gap."""
    held, reported = move

    assert classify_rm_declaration(held, reported) is RMDeclaration.GAP


@pytest.mark.spec("VP-01-003")
@pytest.mark.parametrize("move", _VF_SKIPS, ids=_move_id)
def test_the_case_manager_accepts_a_fix_readiness_skip(
    move: tuple[CS_vf, CS_vf],
) -> None:
    """A Vendor's received status that skips fix-readiness states is not refused."""
    held, reported = move
    history = [current_status(RM.ACCEPTED, held, CS_pxa.pxa)]
    asserted = current_status(RM.ACCEPTED, reported, CS_pxa.pxa)

    refusals = participant_status_refusals(
        history, asserted, recorded_roles=[CVDRole.VENDOR]
    )

    assert refusals == []


@pytest.mark.spec("VP-01-003")
@pytest.mark.parametrize("move", _PXA_SKIPS, ids=_move_id)
def test_the_case_manager_accepts_a_pxa_skip(
    move: tuple[CS_pxa, CS_pxa],
) -> None:
    """A received status that skips P/X/A states is not refused."""
    held, reported = move
    history = [current_status(RM.ACCEPTED, None, held)]
    asserted = current_status(RM.ACCEPTED, None, reported)

    refusals = participant_status_refusals(
        history, asserted, recorded_roles=[]
    )

    assert refusals == []


@pytest.mark.spec("VP-01-003")
@pytest.mark.parametrize("move", _PXA_SKIPS, ids=_move_id)
def test_a_participant_accepts_a_pxa_skip_in_a_case_status(
    move: tuple[CS_pxa, CS_pxa],
) -> None:
    """A participant's check of a received ``CaseStatus`` refuses nothing."""
    held, reported = move
    asserted = make(
        CaseStatus,
        id_="https://example.org/cases/case-2235/statuses/reported",
        context="https://example.org/cases/case-2235",
        em=EmDimension(state=EM.NONE),
        pxa=PxaDimension(state=reported),
    )

    assert case_status_refusals(EM.NONE, held, asserted) == []
