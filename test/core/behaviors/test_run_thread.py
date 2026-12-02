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
"""The run's thread: the first commit starts it, nested runs share it (RF-08-005)."""

from collections.abc import Iterator

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.run_thread import (
    RUN_THREAD_KEY,
    RunThread,
    current_run_thread,
    note_committed_act,
    own_run_thread,
    thread_starter,
)

_ACTOR = "https://example.org/actors/manager"
_OTHER = "https://example.org/actors/other"


@pytest.fixture(autouse=True)
def _no_thread() -> Iterator[None]:
    storage = py_trees.blackboard.Blackboard.storage
    for key in (RUN_THREAD_KEY, f"/{RUN_THREAD_KEY}"):
        storage.pop(key, None)
    yield
    for key in (RUN_THREAD_KEY, f"/{RUN_THREAD_KEY}"):
        storage.pop(key, None)


class _Commit(py_trees.behaviour.Behaviour):
    """Note a commit of *act_id*, as ``PersistLogEntryNode`` does."""

    def __init__(self, act_id: str, *, nested: bool = False) -> None:
        super().__init__(name=f"Commit-{act_id}")
        self._act_id = act_id
        self._nested = nested
        self.seen_starter: str | None = None

    def update(self) -> Status:
        self.seen_starter = thread_starter(_ACTOR)
        if self._nested:
            run_tree(
                BTBridge(
                    datalayer=SqliteDataLayer(
                        "sqlite:///:memory:", actor_id=_ACTOR
                    )
                ),
                tree=_Commit(self._act_id),
                actor_id=_ACTOR,
            )
        else:
            note_committed_act(_ACTOR, self._act_id)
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
def test_the_first_commit_starts_the_thread_every_later_step_reads() -> None:
    first, second, third = _Commit("urn:a"), _Commit("urn:b"), _Commit("urn:c")

    _run(first, second, third)

    assert first.seen_starter is None
    assert second.seen_starter == "urn:a"
    assert third.seen_starter == "urn:a"
    assert current_run_thread() is None, "the thread outlived its run"


@pytest.mark.spec("RF-08-005")
def test_a_nested_runs_commit_starts_the_outer_runs_thread() -> None:
    nested, after = _Commit("urn:nested", nested=True), _Commit("urn:after")

    _run(nested, after)

    assert after.seen_starter == "urn:nested"


def test_each_actor_has_its_own_thread() -> None:
    thread = RunThread()
    thread.note(_ACTOR, "urn:a")
    thread.note(_OTHER, "urn:b")
    thread.note(_ACTOR, "urn:c")

    assert thread.starter(_ACTOR) == "urn:a"
    assert thread.starter(_OTHER) == "urn:b"


def test_outside_a_run_nothing_is_noted() -> None:
    note_committed_act(_ACTOR, "urn:a")

    assert thread_starter(_ACTOR) is None


@pytest.mark.spec("RF-08-005")
def test_an_own_thread_is_fresh_and_puts_the_runs_back() -> None:
    storage = py_trees.blackboard.Blackboard.storage
    outer = RunThread()
    outer.note(_ACTOR, "urn:outer")
    storage[RUN_THREAD_KEY] = storage[f"/{RUN_THREAD_KEY}"] = outer

    with pytest.raises(RuntimeError):
        with own_run_thread():
            assert thread_starter(_ACTOR) is None
            note_committed_act(_ACTOR, "urn:inner")
            raise RuntimeError("the block broke")

    assert current_run_thread() is outer
    assert thread_starter(_ACTOR) == "urn:outer"
