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

"""``NamedSubtree`` answers with its subtree's status and failed step."""

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.named_subtree import NamedSubtree


class _Fails(py_trees.behaviour.Behaviour):
    def update(self) -> Status:
        self.feedback_message = "the step's own reason"
        return Status.FAILURE


def _tick(node: py_trees.behaviour.Behaviour) -> None:
    for _ in node.tick():
        pass


def test_a_failed_step_names_the_node_failure() -> None:
    node = NamedSubtree(
        py_trees.composites.Sequence(
            name="Steps",
            memory=False,
            children=[py_trees.behaviours.Success(name="Ok"), _Fails("Bad")],
        ),
        name="Named",
    )

    _tick(node)

    assert node.status == Status.FAILURE
    assert node.feedback_message == "the step's own reason"


def test_success_passes_through() -> None:
    node = NamedSubtree(py_trees.behaviours.Success(name="Ok"), name="Named")

    _tick(node)

    assert node.status == Status.SUCCESS
    assert node.name == "Named"
