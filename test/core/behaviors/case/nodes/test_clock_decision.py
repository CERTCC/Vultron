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
"""``ClockDecision`` hides ``/activity`` and the run's causes, then puts them back.

A clock decision acts from the deadline, so nothing the run declared is its cause
(RF-08-005, CLP-10-025); the received run it sits in keeps its activity and
its cause record on every outcome, a raise included.
"""

from collections.abc import Iterator

import py_trees
import pytest
from py_trees.common import Status

from vultron.core.behaviors.case.nodes.clock_decision_stage import (
    ClockDecision,
)
from vultron.core.behaviors.run_cause import (
    RUN_CAUSE_KEY,
    RunCause,
    current_run_cause,
)

_ACTIVITY = object()


class _Probe(py_trees.behaviour.Behaviour):
    """Record what the decision sees, then succeed or raise."""

    def __init__(self, *, raises: bool = False) -> None:
        super().__init__(name="Probe")
        self._raises = raises
        self.saw_activity: object | None = None
        self.saw_cause: RunCause | None = None

    def update(self) -> Status:
        storage = py_trees.blackboard.Blackboard.storage
        self.saw_activity = storage.get("/activity", storage.get("activity"))
        self.saw_cause = current_run_cause()
        if self._raises:
            raise RuntimeError("the decision broke")
        return Status.SUCCESS


@pytest.fixture
def received_run() -> Iterator[RunCause]:
    """A received run's ``/activity`` and cause record, removed afterwards."""
    storage = py_trees.blackboard.Blackboard.storage
    record = RunCause()
    record.declare("https://example.org/actors/manager", "urn:act:received")
    keys = ("activity", "/activity", RUN_CAUSE_KEY, f"/{RUN_CAUSE_KEY}")
    for key in keys[:2]:
        storage[key] = _ACTIVITY
    for key in keys[2:]:
        storage[key] = record
    yield record
    for key in keys:
        storage.pop(key, None)


def _assert_restored(record: RunCause) -> None:
    storage = py_trees.blackboard.Blackboard.storage
    assert storage["activity"] is _ACTIVITY
    assert storage["/activity"] is _ACTIVITY
    assert current_run_cause() is record


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CLP-10-025")
def test_a_clock_decision_sees_no_activity_and_a_thread_of_its_own(
    received_run: RunCause,
) -> None:
    probe = _Probe()
    decision = ClockDecision(name="Decision", child=probe)

    decision.tick_once()

    assert decision.status == Status.SUCCESS
    assert probe.saw_activity is None
    assert probe.saw_cause is not None
    assert probe.saw_cause is not received_run
    assert probe.saw_cause.causes == {}
    _assert_restored(received_run)


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CLP-10-025")
def test_a_raising_clock_decision_still_puts_the_run_back(
    received_run: RunCause,
) -> None:
    probe = _Probe(raises=True)
    decision = ClockDecision(name="Decision", child=probe)

    with pytest.raises(RuntimeError, match="the decision broke"):
        decision.tick_once()

    _assert_restored(received_run)


def test_a_clock_decision_outside_a_received_run_leaves_no_key() -> None:
    storage = py_trees.blackboard.Blackboard.storage
    for key in ("activity", "/activity", RUN_CAUSE_KEY, f"/{RUN_CAUSE_KEY}"):
        storage.pop(key, None)

    ClockDecision(name="Decision", child=_Probe()).tick_once()

    assert "activity" not in storage
    assert "/activity" not in storage
    assert current_run_cause() is None
