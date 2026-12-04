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

"""Unit tests for ReadEmStateNode (em_state.py)."""

from unittest.mock import MagicMock, PropertyMock

import py_trees
import pytest

from test.core.behaviors.embargo.nodes.conftest import (
    make_case_and_embargo,
    setup_blackboard,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.embargo.nodes.em_state import (
    ReadEmStateNode,
    read_case_em_state,
)
from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.states.em import EM
from vultron.errors import BtNodePreconditionError
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)


class TestReadEmStateNodeInheritance:
    """ReadEmStateNode follows the DataLayerCondition base class pattern (AC-2)."""

    def test_is_data_layer_condition(self) -> None:
        """ReadEmStateNode inherits from DataLayerConditionWithPorts."""
        node = ReadEmStateNode(
            case_id="https://example.org/cases/test",
            result_out={},
        )
        assert isinstance(node, DataLayerConditionWithPorts)


class TestReadEmStateNode:
    """ReadEmStateNode reads em_state from a case and stores it in result_out."""

    def test_returns_success_and_populates_em_before(self) -> None:
        """SUCCESS when case found with valid em_state; stores EM in result_out."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("rsn1", em_state=EM.ACTIVE)
        dl.create(case)
        setup_blackboard(dl)

        result_out: dict = {}
        node = ReadEmStateNode(case_id=case.id_, result_out=result_out)
        bt = py_trees.trees.BehaviourTree(root=node)
        bt.setup()
        bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert result_out["em_before"] == EM.ACTIVE

    def test_reads_revise_state(self) -> None:
        """SUCCESS when em_state is REVISE; returns EM.REVISE in result_out."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("rsn2", em_state=EM.REVISE)
        dl.create(case)
        setup_blackboard(dl)

        result_out: dict = {}
        node = ReadEmStateNode(case_id=case.id_, result_out=result_out)
        bt = py_trees.trees.BehaviourTree(root=node)
        bt.setup()
        bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert result_out["em_before"] == EM.REVISE

    def test_reads_none_state(self) -> None:
        """SUCCESS when em_state is NONE; returns EM.NONE in result_out."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("rsn3", em_state=EM.NONE)
        dl.create(case)
        setup_blackboard(dl)

        result_out: dict = {}
        node = ReadEmStateNode(case_id=case.id_, result_out=result_out)
        bt = py_trees.trees.BehaviourTree(root=node)
        bt.setup()
        bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert result_out["em_before"] == EM.NONE

    def test_returns_failure_when_case_missing(self) -> None:
        """FAILURE when case_id is not in the DataLayer."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        setup_blackboard(dl)

        result_out: dict = {}
        node = ReadEmStateNode(
            case_id="https://example.org/cases/nonexistent",
            result_out=result_out,
        )
        bt = py_trees.trees.BehaviourTree(root=node)
        bt.setup()
        bt.tick()

        assert node.status == py_trees.common.Status.FAILURE
        assert "error" in result_out

    def test_returns_failure_when_datalayer_not_set(self) -> None:
        """FAILURE when datalayer is None (direct invocation without BTBridge)."""
        result_out: dict = {}
        node = ReadEmStateNode(
            case_id="https://example.org/cases/any",
            result_out=result_out,
        )
        node.datalayer = None  # explicitly unset

        status = node.update()

        assert status == py_trees.common.Status.FAILURE


class TestReadCaseEmState:
    """``read_case_em_state`` returns the EM state or raises (BT-HELPER-01)."""

    @staticmethod
    def _dl() -> SqliteDataLayer:
        return SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )

    def test_returns_em_state_and_fills_result_out(self) -> None:
        dl = self._dl()
        case, _ = make_case_and_embargo("rces1", em_state=EM.REVISE)
        dl.create(case)

        result_out: dict[str, object] = {}
        assert read_case_em_state(dl, case.id_, result_out) == EM.REVISE
        assert result_out["em_before"] == EM.REVISE

    def test_result_out_is_optional(self) -> None:
        dl = self._dl()
        case, _ = make_case_and_embargo("rces2", em_state=EM.EXITED)
        dl.create(case)

        assert read_case_em_state(dl, case.id_) == EM.EXITED

    def test_missing_case_raises_and_records_error(self) -> None:
        dl = self._dl()
        absent = "https://example.org/cases/absent"
        result_out: dict[str, object] = {}

        with pytest.raises(BtNodePreconditionError, match=absent):
            read_case_em_state(dl, absent, result_out)
        assert "error" in result_out

    def test_stale_em_before_does_not_mask_a_failed_read(self) -> None:
        """A shared dict still holding an earlier tick's state must not turn
        a failed read into a success."""
        dl = self._dl()
        result_out: dict[str, object] = {"em_before": EM.ACTIVE}

        with pytest.raises(BtNodePreconditionError):
            read_case_em_state(
                dl, "https://example.org/cases/absent", result_out
            )


class TestReadEmStateNodeErrors:
    """Only an underivable register is the node's FAILURE (BTND-09-004)."""

    @staticmethod
    def _node_reading(error: Exception) -> tuple[ReadEmStateNode, dict]:
        """The node over a held case whose ``em_state`` read raises *error*."""
        from vultron.core.models.case import VulnerabilityCase

        mock_case = MagicMock(spec=VulnerabilityCase)
        type(mock_case).em_state = PropertyMock(side_effect=error)
        mock_dl = MagicMock()
        mock_dl.read_case.return_value = mock_case
        result_out: dict = {}
        node = ReadEmStateNode(
            case_id="https://example.org/cases/any", result_out=result_out
        )
        node.datalayer = mock_dl
        return node, result_out

    def test_an_underivable_register_fails(self) -> None:
        """``derive_em``'s refusal of a broken register is a FAILURE."""
        from vultron.errors import VultronInvalidStateTransitionError

        node, result_out = self._node_reading(
            VultronInvalidStateTransitionError("register breaks invariants")
        )

        assert node.update() == py_trees.common.Status.FAILURE
        assert "no derivable EM state" in str(result_out["error"])

    @pytest.mark.spec("BTND-09-004")
    @pytest.mark.parametrize(
        "bug",
        [
            TypeError("'NoneType' object is not iterable"),
            KeyError("status"),
        ],
        ids=["type-error", "key-error"],
    )
    def test_a_broken_read_leaves_the_node(self, bug: Exception) -> None:
        """A bug in the read escapes ``update()``, never a FAILURE.

        Escaping ``update()`` is what ``BTBridge`` classifies as internal.
        (An ``AttributeError`` cannot be shown on this mock: a property that
        raises one falls back to the mock's ``__getattr__``.)
        """
        node, result_out = self._node_reading(bug)

        with pytest.raises(type(bug)):
            node.update()
        assert "error" not in result_out
