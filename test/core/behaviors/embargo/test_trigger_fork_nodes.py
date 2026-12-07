#!/usr/bin/env python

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
"""The conditions the embargo trigger trees fork on when they tick (BT-25-007).

The accept and reject trees fork on the act their lookup found; the
terminate tree answers an embargo already ended once its termination is the
end time's (BT-15-003); and a repeat still pending is answered in the tree
(SYNC-11-002).  Each reads what the lookup recorded or published, never the
store.
"""

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, TERMINATION
from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_ACTIVATION_SEMANTIC_TYPE,
)
from vultron.core.behaviors.embargo.trigger_lookups import (
    FOUND_EMBARGO_TARGET_KEY,
    EmbargoTriggerAssertsNode,
    EmbargoTriggerRepeatIsPendingNode,
    FoundEmbargoAnswer,
    FoundEmbargoTarget,
    FoundEmbargoWithdrawal,
    TerminationEndsAtEndTimeNode,
    fork_on_embargo_act,
    found_embargo_target,
)
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.base import MessageSemantics
from vultron.errors import VultronWiringError

_CASE_ID = "https://example.org/cases/case-fork"
_EMBARGO_ID = "https://example.org/cases/case-fork/embargoes/e1"
_INVITE_ID = "https://example.org/activities/invite-1"
_ACCEPT = MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE.value


def _answer(semantic_type: str) -> FoundEmbargoAnswer:
    return FoundEmbargoAnswer(
        asserted_type=semantic_type,
        subject_id=_INVITE_ID,
        invite_id=_INVITE_ID,
        embargo_id=_EMBARGO_ID,
    )


class _Counts(py_trees.behaviour.Behaviour):
    def __init__(self, name: str, status: Status = Status.SUCCESS) -> None:
        super().__init__(name=name)
        self._status = status
        self.ticks = 0

    def update(self) -> Status:
        self.ticks += 1
        return self._status


# --- What the lookup recorded ---------------------------------------------------


def test_the_recorded_target_is_read_back_as_its_kind() -> None:
    found = _answer(_ACCEPT)
    out: dict[str, object] = {FOUND_EMBARGO_TARGET_KEY: found}

    assert found_embargo_target(out, FoundEmbargoAnswer) is found
    assert found_embargo_target(out, FoundEmbargoTarget) is found


@pytest.mark.parametrize(
    "out",
    [
        {},
        {
            FOUND_EMBARGO_TARGET_KEY: FoundEmbargoWithdrawal(
                asserted_type="x", subject_id=None, embargo_id=_EMBARGO_ID
            )
        },
    ],
)
def test_a_missing_or_other_target_is_a_wiring_fault(
    out: dict[str, object],
) -> None:
    """The tree is composed wrongly; never an answer to the client."""
    with pytest.raises(VultronWiringError, match="FoundEmbargoAnswer"):
        found_embargo_target(out, FoundEmbargoAnswer)


# --- The accept and reject fork ---------------------------------------------------


@pytest.mark.spec("BT-25-007")
@pytest.mark.parametrize(
    ("semantic_type", "holds"),
    [(EMBARGO_ACTIVATION_SEMANTIC_TYPE, True), (_ACCEPT, False)],
)
def test_the_condition_reads_the_act_the_lookup_found(
    bt_scenario: BTTestScenario, semantic_type: str, holds: bool
) -> None:
    out: dict[str, object] = {FOUND_EMBARGO_TARGET_KEY: _answer(semantic_type)}
    result = bt_scenario.run(
        EmbargoTriggerAssertsNode(out, EMBARGO_ACTIVATION_SEMANTIC_TYPE)
    )
    assert result.status == (Status.SUCCESS if holds else Status.FAILURE)


@pytest.mark.spec("BT-25-007")
@pytest.mark.parametrize(
    ("semantic_type", "owner_runs"),
    [(EMBARGO_ACTIVATION_SEMANTIC_TYPE, True), (_ACCEPT, False)],
)
def test_one_tree_runs_the_owners_decision_or_the_participants_answer(
    bt_scenario: BTTestScenario, semantic_type: str, owner_runs: bool
) -> None:
    out: dict[str, object] = {FOUND_EMBARGO_TARGET_KEY: _answer(semantic_type)}
    owner, participant = _Counts("Owner"), _Counts("Participant")
    tree = fork_on_embargo_act(
        "AcceptOrActivate",
        out,
        EMBARGO_ACTIVATION_SEMANTIC_TYPE,
        when_asserted=owner,
        otherwise=participant,
    )

    bt_scenario.assert_success(bt_scenario.run(tree))
    assert (owner.ticks, participant.ticks) == (
        (1, 0) if owner_runs else (0, 1)
    )


@pytest.mark.spec("BT-25-007")
def test_a_failing_arm_fails_the_tree_and_the_other_never_runs(
    bt_scenario: BTTestScenario,
) -> None:
    out: dict[str, object] = {
        FOUND_EMBARGO_TARGET_KEY: _answer(EMBARGO_ACTIVATION_SEMANTIC_TYPE)
    }
    owner = _Counts("Owner", Status.FAILURE)
    participant = _Counts("Participant")
    tree = fork_on_embargo_act(
        "AcceptOrActivate",
        out,
        EMBARGO_ACTIVATION_SEMANTIC_TYPE,
        when_asserted=owner,
        otherwise=participant,
    )

    result = bt_scenario.run(tree)

    assert result.status == Status.FAILURE
    assert (owner.ticks, participant.ticks) == (1, 0)


# --- The terminate tree's end-time answer --------------------------------------------


@pytest.mark.spec("BT-15-003")
@pytest.mark.parametrize(
    ("termination", "holds"),
    [
        (EmbargoTermination.end_time_reached(), True),
        (EmbargoTermination.other(), False),
    ],
)
def test_the_end_time_answer_reads_the_published_termination(
    bt_scenario: BTTestScenario,
    termination: EmbargoTermination,
    holds: bool,
) -> None:
    result = bt_scenario.run(
        with_act_keys(
            TerminationEndsAtEndTimeNode(), {TERMINATION: termination}
        )
    )
    assert result.status == (Status.SUCCESS if holds else Status.FAILURE)


# --- The pending-repeat answer ---------------------------------------------------------


@pytest.mark.spec("SYNC-11-002")
def test_a_target_with_no_subject_is_never_a_repeat(
    bt_scenario: BTTestScenario,
) -> None:
    """The tree's own guard refuses it, so the check goes on."""
    out: dict[str, object] = {
        FOUND_EMBARGO_TARGET_KEY: FoundEmbargoTarget(
            asserted_type=MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value,
            subject_id=None,
            embargo_id=None,
        )
    }
    result = bt_scenario.run(
        with_act_keys(
            EmbargoTriggerRepeatIsPendingNode(out), {CASE_ID: _CASE_ID}
        )
    )
    assert result.status == Status.FAILURE
    assert not result.internal_error
    assert "pending_repeat" not in out


@pytest.mark.spec("SYNC-11-002")
def test_nothing_pending_is_no_repeat(bt_scenario: BTTestScenario) -> None:
    out: dict[str, object] = {FOUND_EMBARGO_TARGET_KEY: _answer(_ACCEPT)}
    result = bt_scenario.run(
        with_act_keys(
            EmbargoTriggerRepeatIsPendingNode(out), {CASE_ID: _CASE_ID}
        )
    )
    assert result.status == Status.FAILURE
    assert not result.internal_error
    assert "pending_repeat" not in out


def test_a_termination_tree_with_no_builder_names_its_termination() -> None:
    """Only the trigger's tree, which builds its own activity, reads
    ``/termination``; a cascade that names none is composed wrongly."""
    with pytest.raises(VultronWiringError, match="names its termination"):
        terminate_embargo_bt(case_id=_CASE_ID, result_out={}, termination=None)
