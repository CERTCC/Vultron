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

"""A node that ticks children it holds stops them when it is stopped."""

from collections.abc import Callable

import py_trees
import pytest
from py_trees.common import Status

from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
    ExpireOverdueInvitesNode,
)
from vultron.core.behaviors.held_children import HoldsChildren
from vultron.core.behaviors.sync.commit_entries import ComposesLedgerCommits


class _Holder(HoldsChildren):
    def __init__(self) -> None:
        super().__init__(name="Holder")
        self.children = [
            py_trees.behaviours.Success(name="Held"),
            py_trees.behaviours.Success(name="AlreadyInvalid"),
        ]
        for child in self.children:
            child.parent = self

    def update(self) -> Status:
        return Status.SUCCESS


@pytest.mark.spec("BT-25-001")
def test_stopping_the_node_at_invalid_stops_each_held_child() -> None:
    node = _Holder()
    held, already = node.children
    held.status = Status.SUCCESS
    already.stop(Status.INVALID)

    node.stop(Status.INVALID)

    assert held.status == Status.INVALID
    assert already.status == Status.INVALID
    assert node.status == Status.INVALID


def test_stopping_the_node_at_a_verdict_leaves_its_children_alone() -> None:
    node = _Holder()
    held = node.children[0]
    held.status = Status.SUCCESS

    node.stop(Status.SUCCESS)

    assert held.status == Status.SUCCESS


@pytest.mark.parametrize(
    "make_node",
    [
        pytest.param(ExpireOverdueInvitesNode, id="invitation-expiry"),
        pytest.param(
            lambda: ComposesLedgerCommits(name="Commits"), id="ledger-commits"
        ),
    ],
)
def test_a_work_list_holder_stops_its_loop(
    make_node: Callable[[], py_trees.behaviour.Behaviour],
) -> None:
    """The expiry and the commit nodes hold their loop as a child."""
    node = make_node()
    (loop,) = node.children
    loop.status = Status.SUCCESS

    node.stop(Status.INVALID)

    assert loop.status == Status.INVALID
