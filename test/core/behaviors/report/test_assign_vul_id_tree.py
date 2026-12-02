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
"""Tests for the assign-VUL-ID behavior tree (Phase 1 stub).

Verifies BT-18-004/BT-23-003: bundle parameter is accepted and used;
DETERMINISTIC default produces AlwaysSucceed nodes; STOCHASTIC bundle
produces the correct fuzzer classes.
"""

from collections.abc import Callable
from typing import Any

import py_trees

from test.core.behaviors.case.test_received_path_branch import _Marker
from vultron.core.behaviors.call_out import unwrap_call_out
from vultron.core.behaviors.call_out.answer import CallOutAnswer
from vultron.core.behaviors.call_out.backend import CallOutBackend
from vultron.core.behaviors.call_out.nodes import AlwaysSucceed
from vultron.core.behaviors.report.assign_vul_id_tree import (
    create_assign_vul_id_tree,
)
from vultron.demo.fuzzer.bundles.assign_vul_id import (
    ASSIGN_VUL_ID_DETERMINISTIC,
    ASSIGN_VUL_ID_STOCHASTIC,
    AssignVulIdCallOutBundle,
)
from vultron.demo.fuzzer.report_management.assign_vul_id import (
    IdAssignable,
    InScope,
)

CASE_ID = "https://example.org/cases/test-001"


def _marker_factory(label) -> Callable[[Any], _Marker]:
    def factory(name) -> _Marker:
        class _Marker(CallOutBackend):
            def answer(self) -> CallOutAnswer:
                return CallOutAnswer.yes()

        return _Marker(name=label)

    return factory


def test_create_assign_vul_id_tree_returns_behaviour() -> None:
    tree = create_assign_vul_id_tree(case_id=CASE_ID)
    assert isinstance(tree, py_trees.behaviour.Behaviour)


def test_create_assign_vul_id_tree_root_name() -> None:
    tree = create_assign_vul_id_tree(case_id=CASE_ID)
    assert tree.name == "AssignVulIDBT"


def test_default_children_are_deterministic() -> None:
    """Default (no bundle) produces DETERMINISTIC AlwaysSucceed nodes (BT-23-002)."""
    tree = create_assign_vul_id_tree(case_id=CASE_ID)
    assert len(tree.children) == 2
    assert isinstance(unwrap_call_out(tree.children[0]), AlwaysSucceed)
    assert isinstance(unwrap_call_out(tree.children[1]), AlwaysSucceed)


def test_stochastic_bundle_children_are_fuzzer_nodes() -> None:
    """STOCHASTIC bundle produces the correct fuzzer-class nodes."""
    tree = create_assign_vul_id_tree(
        case_id=CASE_ID, call_out=ASSIGN_VUL_ID_STOCHASTIC
    )
    assert len(tree.children) == 2
    assert isinstance(unwrap_call_out(tree.children[0]), InScope)
    assert isinstance(unwrap_call_out(tree.children[1]), IdAssignable)


def test_id_assignable_factory_used() -> None:
    sentinel = {"called": False}

    def custom_factory(name) -> _Marker:
        sentinel["called"] = True

        class _Marker(CallOutBackend):
            def answer(self) -> CallOutAnswer:
                return CallOutAnswer.yes()

        return _Marker(name="CustomIdAssignable")

    bundle = AssignVulIdCallOutBundle(
        id_assignable_factory=custom_factory,  # type: ignore[arg-type]
    )
    tree = create_assign_vul_id_tree(case_id=CASE_ID, call_out=bundle)
    assert sentinel["called"]
    assert "CustomIdAssignable" in py_trees.display.ascii_tree(tree)


def test_in_scope_factory_used() -> None:
    sentinel = {"called": False}

    def custom_factory(name) -> _Marker:
        sentinel["called"] = True

        class _Marker(CallOutBackend):
            def answer(self) -> CallOutAnswer:
                return CallOutAnswer.yes()

        return _Marker(name="CustomInScope")

    bundle = AssignVulIdCallOutBundle(
        in_scope_factory=custom_factory,  # type: ignore[arg-type]
    )
    tree = create_assign_vul_id_tree(case_id=CASE_ID, call_out=bundle)
    assert sentinel["called"]
    assert "CustomInScope" in py_trees.display.ascii_tree(tree)


def test_both_factories_replaceable() -> None:
    bundle = AssignVulIdCallOutBundle(
        id_assignable_factory=_marker_factory("IA"),  # type: ignore[arg-type]
        in_scope_factory=_marker_factory("IS"),  # type: ignore[arg-type]
    )
    tree = create_assign_vul_id_tree(case_id=CASE_ID, call_out=bundle)
    tree_str = py_trees.display.ascii_tree(tree)
    assert "IA" in tree_str
    assert "IS" in tree_str


def test_deterministic_singleton_accepted() -> None:
    tree = create_assign_vul_id_tree(
        case_id=CASE_ID, call_out=ASSIGN_VUL_ID_DETERMINISTIC
    )
    assert isinstance(tree, py_trees.behaviour.Behaviour)
