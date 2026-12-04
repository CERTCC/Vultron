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

"""Structure of the embargo trigger trees.

Per RSH-04-002 every EM mutation BT node MUST be followed by a CaseStatus
declaration via ``EmitCaseStatusUpdateNode`` (issue #2175).  A trigger writes
shared EM state only as the CASE_MANAGER (EP-09-008), so the mutation, its
ledger commit (#4085) and the declaration all sit in the CASE_MANAGER arm,
in that order, and the other arm declares nothing.
"""

from collections.abc import Callable
from typing import Any

import py_trees
import pytest

from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.core.behaviors.case.nodes.conditions import CheckIsCaseManagerNode
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.case_status_snapshot import (
    EmitCaseStatusUpdateNode,
)
from vultron.core.behaviors.embargo.nodes import (
    AbandonEmbargoProposalsLifecycleNode,
    AcceptEmbargoLifecycleNode,
    CommitAndApplyEmbargoTerminationNode,
    CommitEmbargoDecisionNode,
    CommitEmbargoProposalNode,
    CommitOwnConsentDecisionNode,
    LeaveAbandonmentToCaseManagerNode,
    ProposeEmbargoLifecycleNode,
    ReadOpenEmbargoProposalsNode,
    RejectEmbargoLifecycleNode,
    SendTerminateEmbargoActivityNode,
)
from vultron.core.behaviors.embargo.nodes.lifecycle import (
    _EmbargoLifecycleNode,
)
from vultron.core.behaviors.embargo.trigger_tree import (
    ABANDONMENT_LEFT_TO_CASE_MANAGER,
    accept_embargo_trigger_bt,
    propose_embargo_revision_trigger_bt,
    propose_embargo_trigger_bt,
    reject_embargo_trigger_bt,
    reject_proposed_embargo_bt,
    terminate_embargo_bt,
)
from vultron.core.behaviors.sender.nodes import (
    ConstructActivitiesNode,
    ResolveCaseManagerNode,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

CASE_ID = "https://example.org/cases/case-trigger-tree"
ACTOR_ID = "https://example.org/actors/proposer"
EMBARGO_ID = "https://example.org/cases/case-trigger-tree/embargos/e1"


def _collect_nodes(
    node: py_trees.behaviour.Behaviour,
) -> list[py_trees.behaviour.Behaviour]:
    result = [node]
    for child in getattr(node, "children", []):
        result.extend(_collect_nodes(child))
    return result


def _child_types(
    node: py_trees.behaviour.Behaviour,
) -> list[str]:
    return [type(c).__name__ for c in getattr(node, "children", [])]


def _top_level_children(
    root: py_trees.behaviour.Behaviour,
) -> list[py_trees.behaviour.Behaviour]:
    return list(getattr(root, "children", []))


@pytest.fixture
def dummy_embargo() -> as_EmbargoEvent:
    return make(
        as_EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(45),
    )


@pytest.fixture
def result_out() -> dict:
    return {}


@pytest.fixture
def activity_builder() -> Callable[[Any], tuple[str, str]]:
    return lambda _to: ("", "")


def _arm(
    tree: py_trees.behaviour.Behaviour, suffix: str
) -> list[py_trees.behaviour.Behaviour]:
    """Pre-order descendants of the one role arm whose name ends *suffix*."""
    arms = [n for n in _collect_nodes(tree) if n.name.endswith(suffix)]
    assert len(arms) == 1, [n.name for n in arms]
    return _collect_nodes(arms[0])


def _assert_manager_arm_order(
    tree: py_trees.behaviour.Behaviour,
    lifecycle_type: type,
    commit_type: type = CommitEmbargoDecisionNode,
    other_suffix: str = "AskCaseManager",
) -> None:
    """Decide → commit (then apply) → declare, as the CASE_MANAGER only."""
    manager = _arm(tree, "AsCaseManager")
    index = {type(n): i for i, n in reversed(list(enumerate(manager)))}
    for needed in (lifecycle_type, commit_type, EmitCaseStatusUpdateNode):
        assert needed in index, f"{needed.__name__} missing from manager arm"
    assert (
        index[lifecycle_type]
        < index[commit_type]
        < index[EmitCaseStatusUpdateNode]
    ), "the EM write is committed before it is declared"
    other = _arm(tree, other_suffix)
    assert not any(
        isinstance(n, (lifecycle_type, commit_type, EmitCaseStatusUpdateNode))
        for n in other
    ), "a non-manager writes, commits and declares nothing (EP-09-008)"


@pytest.mark.spec("RSH-04-002")
@pytest.mark.spec("EP-09-008")
class TestProposeEmbargoTriggerBt:
    def test_manager_arm_writes_commits_then_declares(
        self,
        dummy_embargo: EmbargoEvent,
        result_out: dict[Any, Any],
        activity_builder: Callable[[Any], tuple[str, str]],
    ) -> None:
        tree = propose_embargo_trigger_bt(
            case_id=CASE_ID,
            actor_id=ACTOR_ID,
            embargo=dummy_embargo,
            result_out=result_out,
            activity_builder=activity_builder,
        )
        _assert_manager_arm_order(
            tree,
            ProposeEmbargoLifecycleNode,
            commit_type=CommitEmbargoProposalNode,
        )


@pytest.mark.spec("RSH-04-002")
@pytest.mark.spec("EP-09-008")
class TestProposeEmbargoRevisionTriggerBt:
    def test_manager_arm_writes_commits_then_declares(
        self,
        dummy_embargo: EmbargoEvent,
        result_out: dict[Any, Any],
        activity_builder: Callable[[Any], tuple[str, str]],
    ) -> None:
        tree = propose_embargo_revision_trigger_bt(
            case_id=CASE_ID,
            actor_id=ACTOR_ID,
            embargo=dummy_embargo,
            result_out=result_out,
            activity_builder=activity_builder,
        )
        _assert_manager_arm_order(
            tree,
            ProposeEmbargoLifecycleNode,
            commit_type=CommitEmbargoProposalNode,
        )


@pytest.mark.spec("RSH-04-002")
@pytest.mark.spec("EP-09-008")
class TestAcceptEmbargoTriggerBt:
    def test_manager_arm_writes_commits_then_declares(
        self,
        result_out: dict[Any, Any],
        activity_builder: Callable[[Any], tuple[str, str]],
    ) -> None:
        tree = accept_embargo_trigger_bt(
            case_id=CASE_ID,
            embargo_id=EMBARGO_ID,
            result_out=result_out,
            activity_builder=activity_builder,
        )
        _assert_manager_arm_order(tree, AcceptEmbargoLifecycleNode)


@pytest.mark.spec("RSH-04-002")
@pytest.mark.spec("EP-09-008")
class TestRejectEmbargoTriggerBt:
    def test_manager_arm_writes_commits_then_declares(
        self,
        result_out: dict[Any, Any],
        activity_builder: Callable[[Any], tuple[str, str]],
    ) -> None:
        tree = reject_embargo_trigger_bt(
            case_id=CASE_ID,
            embargo_id=EMBARGO_ID,
            result_out=result_out,
            activity_builder=activity_builder,
        )
        # The CASE_MANAGER's own Reject is its row's Update, never a Reject
        # (MSM-07-017, ADR-0152).
        _assert_manager_arm_order(
            tree,
            RejectEmbargoLifecycleNode,
            commit_type=CommitOwnConsentDecisionNode,
        )


@pytest.mark.spec("RSH-04-002")
@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("EMB-16-001")
class TestRejectProposedEmbargoBt:
    @pytest.mark.spec("CLP-07-013")
    def test_manager_arm_commits_and_writes_in_one_node_then_declares(
        self, result_out: dict[Any, Any]
    ) -> None:
        """Each ER commits before its cancel, inside one node (#4442).

        The commit and the write interleave per proposal, so there is no
        separate commit node after the write to order against.
        """
        tree = reject_proposed_embargo_bt(
            case_id=CASE_ID,
            result_out=result_out,
        )
        manager = _arm(tree, "AsCaseManager")
        index = {type(n): i for i, n in reversed(list(enumerate(manager)))}
        assert (
            index[AbandonEmbargoProposalsLifecycleNode]
            < index[EmitCaseStatusUpdateNode]
        )
        assert not any(
            isinstance(n, _CommitCaseManagerActivityBase) for n in manager
        ), "no commit node runs after the write it would record"
        other = _arm(tree, ABANDONMENT_LEFT_TO_CASE_MANAGER)
        assert not any(
            isinstance(
                n,
                (
                    AbandonEmbargoProposalsLifecycleNode,
                    EmitCaseStatusUpdateNode,
                ),
            )
            for n in other
        ), "a non-manager writes, commits and declares nothing (EP-09-008)"

    @pytest.mark.spec("EMB-16-002")
    def test_non_manager_arm_neither_writes_nor_asks(
        self, result_out: dict[Any, Any]
    ) -> None:
        tree = reject_proposed_embargo_bt(
            case_id=CASE_ID,
            result_out=result_out,
        )
        assert not any(
            n.name.endswith("AskCaseManager") for n in _collect_nodes(tree)
        ), "the non-manager arm asks nothing, and is not named as if it did"
        other = _arm(tree, ABANDONMENT_LEFT_TO_CASE_MANAGER)
        assert any(
            isinstance(n, LeaveAbandonmentToCaseManagerNode) for n in other
        )
        assert not any(
            isinstance(n, ReadOpenEmbargoProposalsNode) for n in other
        ), "only the manager reads the proposals it answers"
        manager = _arm(tree, "AsCaseManager")
        assert any(
            isinstance(n, ReadOpenEmbargoProposalsNode) for n in manager
        )


@pytest.mark.spec("RSH-04-002")
@pytest.mark.spec("EP-09-008")
class TestTerminateEmbargoBt:
    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.parametrize("use_builder", [True, False])
    def test_manager_arm_commits_and_applies_in_one_node_then_declares(
        self,
        result_out: dict[Any, Any],
        activity_builder: Callable[[Any], tuple[str, str]],
        use_builder: bool,
    ) -> None:
        """The ``Remove`` commits before its step applies, inside one node
        (ADR-0124, #4714): no lifecycle write runs ahead of the commit."""
        tree = terminate_embargo_bt(
            case_id=CASE_ID,
            result_out=result_out,
            termination=EmbargoTermination.other(),
            activity_builder=activity_builder if use_builder else None,
        )
        manager = _arm(tree, "AsCaseManager")
        index = {type(n): i for i, n in reversed(list(enumerate(manager)))}
        assert (
            index[CommitAndApplyEmbargoTerminationNode]
            < index[EmitCaseStatusUpdateNode]
        )
        assert [
            n for n in manager if isinstance(n, _CommitCaseManagerActivityBase)
        ] == [
            n
            for n in manager
            if isinstance(n, CommitAndApplyEmbargoTerminationNode)
        ], "the termination is the arm's only commit"
        assert not any(isinstance(n, _EmbargoLifecycleNode) for n in manager)

    @pytest.mark.parametrize("use_builder", [True, False])
    def test_the_ask_resolves_the_manager_it_addresses(
        self,
        result_out: dict[Any, Any],
        activity_builder: Callable[[Any], tuple[str, str]],
        use_builder: bool,
    ) -> None:
        """The ask's reader of ``/case_actor_id`` follows a resolve in its
        own arm, with no role guard between them: a reader of an undeclared
        multi-publisher key follows its own publisher
        (``notes/bt-integration.md``, #6667)."""
        tree = terminate_embargo_bt(
            case_id=CASE_ID,
            result_out=result_out,
            termination=EmbargoTermination.other(),
            activity_builder=activity_builder if use_builder else None,
        )
        ask = _arm(tree, "AskCaseManager")
        reader = (
            ConstructActivitiesNode
            if use_builder
            else SendTerminateEmbargoActivityNode
        )
        types = [type(n) for n in ask]
        assert ResolveCaseManagerNode in types
        assert types.index(ResolveCaseManagerNode) < types.index(reader)
        between = ask[
            types.index(ResolveCaseManagerNode) + 1 : types.index(reader)
        ]
        assert not any(isinstance(n, CheckIsCaseManagerNode) for n in between)

    def test_emit_node_present_without_activity_builder(
        self, result_out: dict[Any, Any]
    ) -> None:
        tree = terminate_embargo_bt(
            case_id=CASE_ID,
            result_out=result_out,
            termination=EmbargoTermination.other(),
        )
        all_nodes = _collect_nodes(tree)
        node_types = [type(n).__name__ for n in all_nodes]
        assert "EmitCaseStatusUpdateNode" in node_types, (
            "EmitCaseStatusUpdateNode must be present in terminate_embargo_bt"
            " even without an activity_builder (cascade path)"
        )
