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
"""The embargo accept, reject, withdraw and terminate triggers' one tree.

Each builds its tree from the request alone (BT-25-009): a store any use of
which fails the test is all it holds while it does.  The tree has the same
shape for every request of its kind, whoever asks and whatever it names
(BT-25), so which act runs is decided when the tree ticks, never when it is
built.  Its lookups run first, then the in-tree answer to a pending repeat
(SYNC-11-002), then the case clock decisions (BT-15-003).
"""

from datetime import UTC, datetime
from typing import NoReturn

import py_trees
import pytest

from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.core.behaviors.act_key_scope import unscoped
from vultron.core.behaviors.embargo.trigger_lookups import (
    FOUND_EMBARGO_TARGET_KEY,
    ChooseTriggerTerminationNode,
    FindEmbargoAcceptTargetNode,
    FindEmbargoRejectTargetNode,
    FindEmbargoToWithdrawNode,
    FoundEmbargoTermination,
)
from vultron.core.behaviors.trigger_lookups import (
    RequireExecutingActorNode,
    RequireTriggerCaseNode,
)
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    EndTimeReachedCause,
    FixDeployedCause,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.use_cases.triggers._base import SvcFoundEmbargoTriggerBase
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcRejectEmbargoUseCase,
    SvcTerminateEmbargoUseCase,
    SvcWithdrawEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    RejectEmbargoTriggerRequest,
    TerminateEmbargoTriggerRequest,
    WithdrawEmbargoTriggerRequest,
)
from vultron.errors import VultronWiringError

CASE_ID = "https://example.org/cases/case-fixed-tree"
OWNER_ID = "https://example.org/actors/vendor"
FINDER_ID = "https://example.org/actors/finder"
PROPOSAL_ID = "https://example.org/activities/invite-1"


class _UnreadableStore:
    """A store any use of which fails the test: the use case only holds it."""

    def __getattr__(self, name: str) -> NoReturn:
        raise AssertionError(f"the use case read the store: .{name}")


#: Each trigger, and the requests whose trees must share one shape: the
#: case owner's and a participant's, naming a proposal and naming none, an
#: early cause and the end time.
_REQUESTS: dict[
    str,
    tuple[type[SvcFoundEmbargoTriggerBase], list[object]],
] = {
    "accept": (
        SvcAcceptEmbargoUseCase,
        [
            AcceptEmbargoTriggerRequest(actor_id=OWNER_ID, case_id=CASE_ID),
            AcceptEmbargoTriggerRequest(
                actor_id=FINDER_ID, case_id=CASE_ID, proposal_id=PROPOSAL_ID
            ),
        ],
    ),
    "reject": (
        SvcRejectEmbargoUseCase,
        [
            RejectEmbargoTriggerRequest(actor_id=OWNER_ID, case_id=CASE_ID),
            RejectEmbargoTriggerRequest(
                actor_id=FINDER_ID, case_id=CASE_ID, proposal_id=PROPOSAL_ID
            ),
        ],
    ),
    "withdraw": (
        SvcWithdrawEmbargoUseCase,
        [
            WithdrawEmbargoTriggerRequest(actor_id=OWNER_ID, case_id=CASE_ID),
            WithdrawEmbargoTriggerRequest(actor_id=FINDER_ID, case_id=CASE_ID),
        ],
    ),
    "terminate": (
        SvcTerminateEmbargoUseCase,
        [
            TerminateEmbargoTriggerRequest(actor_id=OWNER_ID, case_id=CASE_ID),
            TerminateEmbargoTriggerRequest(
                actor_id=FINDER_ID,
                case_id=CASE_ID,
                cause=FixDeployedCause(),
            ),
            TerminateEmbargoTriggerRequest(
                actor_id=OWNER_ID,
                case_id=CASE_ID,
                cause=EndTimeReachedCause(),
            ),
        ],
    ),
}

#: The lookup that finds each trigger's target, after the actor and case.
_TARGET_LOOKUP: dict[str, type[py_trees.behaviour.Behaviour]] = {
    "accept": FindEmbargoAcceptTargetNode,
    "reject": FindEmbargoRejectTargetNode,
    "withdraw": FindEmbargoToWithdrawNode,
    "terminate": ChooseTriggerTerminationNode,
}


def _built_tree(
    use_case_class: type[SvcFoundEmbargoTriggerBase], request: object
) -> py_trees.behaviour.Behaviour:
    """The tree the use case runs, set up as ``execute()`` sets it up."""
    store = _UnreadableStore()
    use_case = use_case_class(
        store,  # type: ignore[arg-type]
        request,
        trigger_activity=object(),  # type: ignore[arg-type]
        clock=SystemClock(),
        **use_case_ports(store),  # type: ignore[arg-type]
    )
    use_case._at = datetime(2026, 12, 5, tzinfo=UTC)
    use_case._captured = {}
    use_case._result_out = {}
    use_case._prepare()
    use_case._factory = use_case._trigger_activity  # type: ignore[assignment]
    return use_case._composed_tree()


def _shape(node: py_trees.behaviour.Behaviour) -> tuple[object, ...]:
    """The node's type and name, then each child's shape, in order."""
    return (
        type(node).__name__,
        node.name,
        tuple(_shape(child) for child in node.children),
    )


def _cases() -> list[tuple[str, type[SvcFoundEmbargoTriggerBase], object]]:
    return [
        (trigger, use_case_class, request)
        for trigger, (use_case_class, requests) in _REQUESTS.items()
        for request in requests
    ]


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize(("trigger", "use_case_class", "request_"), _cases())
def test_the_use_case_reads_no_store_to_build_its_tree(
    trigger: str,
    use_case_class: type[SvcFoundEmbargoTriggerBase],
    request_: object,
) -> None:
    """``_prepare()`` copies the request; the tree finds everything else."""
    _built_tree(use_case_class, request_)


@pytest.mark.spec("BTND-01-008")
@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize("trigger", sorted(_REQUESTS))
def test_every_request_gets_the_same_tree(trigger: str) -> None:
    """Owner or participant, a proposal named or not, early or end time:
    one shape, so the act is chosen when the tree ticks."""
    use_case_class, requests = _REQUESTS[trigger]
    shapes = [
        _shape(_built_tree(use_case_class, request)) for request in requests
    ]
    assert len(shapes) > 1
    assert all(shape == shapes[0] for shape in shapes[1:])


@pytest.mark.spec("BT-25-009")
@pytest.mark.spec("SYNC-11-002")
@pytest.mark.parametrize("trigger", sorted(_REQUESTS))
def test_lookups_then_the_pending_repeat_answer_then_the_rest(
    trigger: str,
) -> None:
    """The actor, the case and the target are found first; a repeat still
    pending is answered next, ahead of the case clock decisions."""
    use_case_class, requests = _REQUESTS[trigger]
    root = _built_tree(use_case_class, requests[0])

    *lookups, rest = root.children
    assert [type(unscoped(node)) for node in lookups] == [
        RequireExecutingActorNode,
        RequireTriggerCaseNode,
        _TARGET_LOOKUP[trigger],
    ]
    assert rest.name == "AskUnlessPendingRepeat"


#: The fork between the case owner's decision and a participant's answer.
_FORK = {
    "accept": "AcceptOrActivateEmbargo",
    "reject": "RejectEmbargoOrProposal",
}


def _forks(root: py_trees.behaviour.Behaviour) -> list[str]:
    return [
        node.name
        for node in root.iterate()
        if isinstance(node, py_trees.composites.Sequence)
        and node.name in _FORK.values()
    ]


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize("trigger", sorted(_FORK))
def test_the_owner_and_participant_acts_are_both_in_the_tree(
    trigger: str,
) -> None:
    """The case owner's decision and a participant's answer are two arms of
    one fork, whichever actor asks."""
    use_case_class, requests = _REQUESTS[trigger]
    for request in requests:
        assert _forks(_built_tree(use_case_class, request)) == [_FORK[trigger]]


@pytest.mark.spec("BT-15-003")
def test_terminate_takes_the_end_time_path_inside_its_one_tree() -> None:
    """The end-time answer is a node of the terminate tree, never a second
    tree built for an end-time request."""
    use_case_class, requests = _REQUESTS["terminate"]
    for request in requests:
        names = {
            node.name
            for node in _built_tree(use_case_class, request).iterate()
        }
        assert "EndEmbargoUnlessAlreadyEnded" in names


def test_a_request_that_names_no_case_is_a_wiring_fault() -> None:
    """The driving adapter only builds these triggers from case requests."""
    store = _UnreadableStore()
    use_case = SvcWithdrawEmbargoUseCase(
        store,  # type: ignore[arg-type]
        object(),
        trigger_activity=object(),  # type: ignore[arg-type]
        clock=SystemClock(),
        **use_case_ports(store),  # type: ignore[arg-type]
    )
    with pytest.raises(VultronWiringError, match="case-scoped"):
        use_case._prepare()


def test_only_an_answer_names_the_proposal_it_answers() -> None:
    use_case_class, requests = _REQUESTS["withdraw"]
    store = _UnreadableStore()
    use_case = use_case_class(
        store,  # type: ignore[arg-type]
        requests[0],
        trigger_activity=object(),  # type: ignore[arg-type]
        clock=SystemClock(),
        **use_case_ports(store),  # type: ignore[arg-type]
    )
    with pytest.raises(VultronWiringError, match="accept or reject"):
        use_case._answering_requested_proposal(
            py_trees.behaviours.Success(name="Lookup")
        )


def test_a_termination_built_with_no_embargo_found_is_a_wiring_fault() -> None:
    """The tree's guards refuse a case with no embargo in force before the
    commit node builds the ``Update``; reaching the builder without one
    means the tree is composed wrongly."""
    use_case_class, requests = _REQUESTS["terminate"]
    store = _UnreadableStore()
    use_case = use_case_class(
        store,  # type: ignore[arg-type]
        requests[0],
        trigger_activity=object(),  # type: ignore[arg-type]
        clock=SystemClock(),
        **use_case_ports(store),  # type: ignore[arg-type]
    )
    use_case._prepare()
    use_case._result_out = {
        FOUND_EMBARGO_TARGET_KEY: FoundEmbargoTermination(
            asserted_type=MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value,
            subject_id=None,
            embargo_id=None,
            termination=EmbargoTermination.end_time_reached(),
        )
    }
    assert isinstance(use_case, SvcTerminateEmbargoUseCase)
    with pytest.raises(VultronWiringError, match="no embargo in force"):
        use_case._termination_activity(None)
