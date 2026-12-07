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
"""RM closure edges: ``R → C`` is permitted, ``V → C`` stays forbidden.

ADR-0114 adds the ``RECEIVED → CLOSED`` edge so a ``Reject`` sent from RM
*Received* is an ordinary transition (RMB-14-004, #4044), while *Valid*
keeps no close edge (VP-02-004).  The closure paths that ``RMClosureWriter``
walks (RMB-14-005) are pinned here against the transition table.  See
``notes/case-joining.md``.
"""

from itertools import pairwise

import pytest

from vultron.core.states.rm import (
    RM,
    RM_CLOSABLE,
    RM_CLOSURE_RUNGS,
    create_rm_machine,
    is_rm_write_permitted,
    is_valid_rm_transition,
    rm_closure_path,
)


@pytest.mark.spec("RMB-14-004")
@pytest.mark.spec("RMB-14-008")
def test_rm_closes_from_received_but_not_from_valid() -> None:
    """``R → C`` joins ``I → C``, ``A → C`` and ``D → C``; ``V → C`` does not."""
    assert is_valid_rm_transition(RM.RECEIVED, RM.CLOSED)
    for source in (RM.INVALID, RM.ACCEPTED, RM.DEFERRED):
        assert is_valid_rm_transition(source, RM.CLOSED), source
    assert not is_valid_rm_transition(RM.VALID, RM.CLOSED)

    machine = create_rm_machine()
    machine.set_state(RM.RECEIVED)
    assert RM.CLOSED in {
        t.dest
        for trigger in machine.get_triggers(RM.RECEIVED)
        for t in machine.get_transitions(trigger, source=RM.RECEIVED)
    }


@pytest.mark.spec("VP-02-004")
def test_rm_never_closes_from_valid() -> None:
    """A participant at RM *Valid* cannot close; it engages or defers first.

    Neither the transition predicate nor the state machine offers a
    ``VALID → CLOSED`` edge, and every close edge that does exist leaves a
    state other than *Valid*.
    """
    assert not is_valid_rm_transition(RM.VALID, RM.CLOSED)

    machine = create_rm_machine()
    close_sources = {
        t.source
        for t in machine.get_transitions(trigger="close")
        if t.dest == RM.CLOSED
    }
    assert close_sources, "the RM machine must define some close edge"
    assert RM.VALID not in close_sources
    # V reaches C only by way of D (or A): V -> D -> C.
    assert is_valid_rm_transition(RM.VALID, RM.DEFERRED)
    assert is_valid_rm_transition(RM.DEFERRED, RM.CLOSED)


@pytest.mark.spec("RMB-14-004")
def test_rm_closable_names_exactly_the_close_edge_sources() -> None:
    """``RM_CLOSABLE`` is the set of states with a close edge: R, I, D, A."""
    machine = create_rm_machine()
    close_sources = {
        t.source
        for t in machine.get_transitions(trigger="close")
        if t.dest == RM.CLOSED
    }
    assert close_sources == set(RM_CLOSABLE)
    assert set(RM_CLOSABLE) == {
        RM.RECEIVED,
        RM.INVALID,
        RM.DEFERRED,
        RM.ACCEPTED,
    }
    for state in RM:
        assert is_valid_rm_transition(state, RM.CLOSED) is (
            state in RM_CLOSABLE
        ), state


@pytest.mark.spec("RMB-14-005")
@pytest.mark.parametrize("source", list(RM))
def test_rm_closure_path_is_a_chain_of_ordinary_transitions(
    source: RM,
) -> None:
    """Every closure path is a run of legal RM transitions ending at CLOSED."""
    path = rm_closure_path(source)
    if source == RM.CLOSED:
        assert path == ()
        return
    assert path[-1] == RM.CLOSED
    rungs = (source, *path)
    for prev, nxt in pairwise(rungs):
        assert is_valid_rm_transition(prev, nxt), (prev, nxt)
    assert set(path) <= set(RM_CLOSURE_RUNGS)


@pytest.mark.spec("RMB-14-005")
@pytest.mark.spec("VP-02-004")
@pytest.mark.spec("RMB-14-009")
def test_rm_closure_path_from_valid_passes_through_deferred() -> None:
    """A Leave from *Valid* is recorded as ``V → D → C``, never ``V → C``."""
    assert rm_closure_path(RM.VALID) == (RM.DEFERRED, RM.CLOSED)


@pytest.mark.spec("RMB-14-005")
@pytest.mark.parametrize("source", list(RM_CLOSABLE), ids=str)
def test_rm_closure_path_from_closable_state_is_one_step(source: RM) -> None:
    """From R, I, A or D a closure is the single transition to CLOSED."""
    assert rm_closure_path(source) == (RM.CLOSED,)


@pytest.mark.spec("RMB-14-006")
@pytest.mark.parametrize("target", list(RM), ids=str)
def test_rm_closed_is_terminal_no_valid_transitions_out(target: RM) -> None:
    """RM.CLOSED is terminal: no valid RM transition exists from CLOSED to any state.

    RMB-14-006 forbids any outbound transition from RM.CLOSED.
    ``is_valid_rm_transition(CLOSED, X)`` MUST return False for every X,
    including CLOSED itself (same-state is not a state-machine edge; the
    participant-status write refuses a restated CLOSED, CM-04-007).
    """
    assert not is_valid_rm_transition(RM.CLOSED, target), (
        f"Expected no valid transition from RM.CLOSED to {target!s}"
    )


@pytest.mark.spec("RMB-14-007")
def test_rm_deferred_is_resumable_accepted_transition_exists() -> None:
    """RM.DEFERRED is resumable: DEFERRED → ACCEPTED is a valid RM transition.

    RMB-14-007 SHOULD guidance: a participant that may return to active
    coordination should prefer RM.DEFERRED (which can resume via
    DEFERRED → ACCEPTED) over RM.CLOSED (terminal, no transition out).
    """
    assert is_valid_rm_transition(RM.DEFERRED, RM.ACCEPTED), (
        "DEFERRED → ACCEPTED must be a valid RM transition (resumable state)"
    )
    assert not is_valid_rm_transition(RM.CLOSED, RM.ACCEPTED), (
        "CLOSED → ACCEPTED must NOT be valid (RM.CLOSED is terminal)"
    )


@pytest.mark.spec("RMB-15-001")
@pytest.mark.parametrize(
    ("current", "target", "permitted"),
    [
        (RM.RECEIVED, RM.CLOSED, True),
        (RM.CLOSED, RM.CLOSED, True),
        (RM.VALID, RM.VALID, True),
        (RM.VALID, RM.DEFERRED, True),
        (RM.VALID, RM.CLOSED, False),
        (RM.START, RM.CLOSED, False),
        (RM.CLOSED, RM.RECEIVED, False),
    ],
    ids=lambda v: v.name if isinstance(v, RM) else str(v),
)
def test_rm_write_is_permitted_for_a_table_edge_or_a_confirmation(
    current: RM, target: RM, permitted: bool
) -> None:
    """A write keeps the state or follows an edge of the RM table; nothing else."""
    assert is_rm_write_permitted(current, target) is permitted
