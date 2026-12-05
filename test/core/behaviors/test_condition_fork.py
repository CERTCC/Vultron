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
"""A fork inside a tree: exactly one arm runs, chosen when the tree ticks.

BT-25-007: the tree's shape is fixed at construction, so a choice that
depends on a run-time value is a condition node, and a failure in the arm
that runs fails the fork with its own reason.
"""

import py_trees
import pytest
from py_trees.common import Status

from vultron.core.behaviors.condition_fork import fork_on


class _Fixed(py_trees.behaviour.Behaviour):
    """Answers *status*; counts its ticks."""

    def __init__(self, name: str, status: Status) -> None:
        super().__init__(name=name)
        self._status = status
        self.ticks = 0

    def update(self) -> Status:
        self.ticks += 1
        self.feedback_message = f"{self.name} answered {self._status}"
        return self._status


def _tick(root: py_trees.behaviour.Behaviour) -> Status:
    root.tick_once()
    return root.status


@pytest.mark.spec("BT-25-007")
@pytest.mark.parametrize("holds", [True, False])
def test_exactly_the_arm_the_condition_picks_runs(holds: bool) -> None:
    when_true = _Fixed("WhenTrue", Status.SUCCESS)
    when_false = _Fixed("WhenFalse", Status.SUCCESS)
    root = fork_on(
        "Fork",
        lambda name: _Fixed(name, Status.SUCCESS if holds else Status.FAILURE),
        when_true=[when_true],
        when_false=[when_false],
    )

    assert _tick(root) == Status.SUCCESS
    assert (when_true.ticks, when_false.ticks) == ((1, 0) if holds else (0, 1))


@pytest.mark.spec("BT-25-007")
@pytest.mark.parametrize("holds", [True, False])
def test_a_failing_arm_fails_the_fork_and_the_other_never_runs(
    holds: bool,
) -> None:
    """A failure is neither answered by the other arm nor masked as a skip."""
    when_true = _Fixed("WhenTrue", Status.FAILURE if holds else Status.SUCCESS)
    when_false = _Fixed(
        "WhenFalse", Status.SUCCESS if holds else Status.FAILURE
    )
    root = fork_on(
        "Fork",
        lambda name: _Fixed(name, Status.SUCCESS if holds else Status.FAILURE),
        when_true=[when_true],
        when_false=[when_false],
    )

    assert _tick(root) == Status.FAILURE
    ran, skipped = (
        (when_true, when_false) if holds else (when_false, when_true)
    )
    assert ran.ticks == 1
    assert skipped.ticks == 0


@pytest.mark.spec("BT-25-007")
def test_the_condition_is_built_once_per_arm() -> None:
    """A node has one parent, so each arm holds its own condition node."""
    names: list[str] = []

    def condition(name: str) -> py_trees.behaviour.Behaviour:
        names.append(name)
        return _Fixed(name, Status.SUCCESS)

    fork_on("Fork", condition, when_true=[], when_false=[])

    assert names == ["ForkHolds", "ForkHoldsSoSkip"]
