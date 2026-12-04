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
"""The run's cause record: each act names its immediate cause (RF-08-005).

A node that commits an act its later sibling nodes follow declares it; a
node reads the declared act, else the received activity.  Nothing becomes a
cause by being committed first.
"""

from collections.abc import Iterator

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.run_cause import (
    RUN_CAUSE_KEY,
    RunCause,
    current_run_cause,
    declare_cause,
    declared_cause,
    own_run_cause,
)

_ACTOR = "https://example.org/actors/manager"
_OTHER = "https://example.org/actors/other"


@pytest.fixture(autouse=True)
def _no_record() -> Iterator[None]:
    storage = py_trees.blackboard.Blackboard.storage
    for key in (RUN_CAUSE_KEY, f"/{RUN_CAUSE_KEY}"):
        storage.pop(key, None)
    yield
    for key in (RUN_CAUSE_KEY, f"/{RUN_CAUSE_KEY}"):
        storage.pop(key, None)


class _Act(py_trees.behaviour.Behaviour):
    """Read the declared cause; optionally declare its own act, or nest."""

    def __init__(
        self, act_id: str, *, declares: bool = False, nested: bool = False
    ) -> None:
        super().__init__(name=f"Act-{act_id}")
        self._act_id = act_id
        self._declares = declares
        self._nested = nested
        self.named: str | None = None

    def update(self) -> Status:
        self.named = declared_cause(_ACTOR)
        if self._nested:
            run_tree(
                BTBridge(
                    datalayer=SqliteDataLayer(
                        "sqlite:///:memory:", actor_id=_ACTOR
                    )
                ),
                tree=_Act(self._act_id, declares=True),
                actor_id=_ACTOR,
            )
        elif self._declares:
            declare_cause(_ACTOR, self._act_id)
        return Status.SUCCESS


def _run(*children: py_trees.behaviour.Behaviour) -> None:
    run_tree(
        BTBridge(
            datalayer=SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR)
        ),
        tree=py_trees.composites.Sequence(
            name="Run", memory=False, children=list(children)
        ),
        actor_id=_ACTOR,
    )


@pytest.mark.spec("RF-08-005")
def test_a_chain_names_each_immediate_cause() -> None:
    """C is caused by B, B by A: C names B and B names A, never A twice."""
    a = _Act("urn:a", declares=True)
    b = _Act("urn:b", declares=True)
    c = _Act("urn:c")

    _run(a, b, c)

    assert (a.named, b.named, c.named) == (None, "urn:a", "urn:b")
    assert current_run_cause() is None, "the record outlived its run"


@pytest.mark.spec("RF-08-005")
def test_a_fan_out_names_the_one_cause() -> None:
    """B and C are each caused by A: both name A."""
    a = _Act("urn:a", declares=True)
    b = _Act("urn:b")
    c = _Act("urn:c")

    _run(a, b, c)

    assert (b.named, c.named) == ("urn:a", "urn:a")


@pytest.mark.spec("RF-08-005")
def test_a_commit_that_declares_nothing_is_no_ones_cause() -> None:
    """Being committed first makes no act a cause."""
    first = _Act("urn:first")
    later = _Act("urn:later")

    _run(first, later)

    assert later.named is None


@pytest.mark.spec("RF-08-005")
def test_a_nested_runs_declaration_reaches_the_outer_run() -> None:
    nested, after = _Act("urn:nested", nested=True), _Act("urn:after")

    _run(nested, after)

    assert after.named == "urn:nested"


def test_each_actor_has_its_own_cause() -> None:
    record = RunCause()
    record.declare(_ACTOR, "urn:a")
    record.declare(_OTHER, "urn:b")

    assert record.cause(_ACTOR) == "urn:a"
    assert record.cause(_OTHER) == "urn:b"


def test_outside_a_run_nothing_is_declared() -> None:
    declare_cause(_ACTOR, "urn:a")

    assert declared_cause(_ACTOR) is None


@pytest.mark.spec("RF-08-005")
def test_an_own_record_is_fresh_and_puts_the_runs_back() -> None:
    storage = py_trees.blackboard.Blackboard.storage
    outer = RunCause()
    outer.declare(_ACTOR, "urn:outer")
    storage[RUN_CAUSE_KEY] = storage[f"/{RUN_CAUSE_KEY}"] = outer

    # PT012: the body runs in the context manager under test.
    with pytest.raises(RuntimeError):  # noqa: PT012
        with own_run_cause():
            assert declared_cause(_ACTOR) is None
            declare_cause(_ACTOR, "urn:inner")
            raise RuntimeError("the block broke")

    assert current_run_cause() is outer
    assert declared_cause(_ACTOR) == "urn:outer"
