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
"""The work-list loop ticks one subtree per item and leaves no item behind.

BT-25-002 (one tick per item, stop at the first failure, succeed on an
empty list) and BT-25-003 (the subtree reads its item from the blackboard).
The item key is also restored on every outcome, as the bridge restores the
keys it writes under BT-17-007; that requirement governs the bridge, so
those tests carry no spec marker.
"""

from collections.abc import Callable, Iterator, Sequence

import py_trees
import pytest
from py_trees.common import Access, Status

from vultron.core.behaviors.bridge.bt_bridge import BTBridge
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.errors import VultronWiringError

_LIST = "pending_items"
_ITEM = "current_item"
_ABSENT = "<absent>"


def _storage() -> dict[str, object]:
    return py_trees.blackboard.Blackboard.storage


def _item_now() -> object:
    return _storage().get(f"/{_ITEM}", _ABSENT)


class _Recorder(py_trees.behaviour.Behaviour):
    """Reads the item from the blackboard and answers from *script*.

    *script* maps an item to the status to return for it (``SUCCESS`` when
    absent), or to a callable run on the tick that returns one.
    """

    def __init__(
        self,
        script: dict[object, Status | Callable[[], Status]] | None = None,
    ) -> None:
        super().__init__(name="Recorder")
        self._script = script or {}
        self.seen: list[object] = []

    def setup(self, **kwargs: object) -> None:
        self._bb = self.attach_blackboard_client(name=self.name)
        self._bb.register_key(key=_ITEM, access=Access.READ)

    def update(self) -> Status:
        item = self._bb.get(_ITEM)
        self.seen.append(item)
        answer = self._script.get(item, Status.SUCCESS)
        status = answer() if callable(answer) else answer
        if status == Status.FAILURE:
            self.feedback_message = f"refused {item}"
        return status


def _loop(
    child: py_trees.behaviour.Behaviour, work_list: object = None
) -> WorkListLoop:
    loop = WorkListLoop(child, work_list_key=_LIST, item_key=_ITEM)
    loop.setup_with_descendants()
    if work_list is not None:
        _storage()[f"/{_LIST}"] = work_list
    return loop


def _tick(root: py_trees.behaviour.Behaviour) -> None:
    for _ in root.tick():
        pass


# --- BT-25-002: once per item, first failure, empty list --------------------


@pytest.mark.spec("BT-25-002")
@pytest.mark.spec("BT-25-003")
def test_the_child_is_ticked_once_per_item_with_that_item() -> None:
    child = _Recorder()
    loop = _loop(child, ["a", "b", "c"])

    _tick(loop)

    assert loop.status == Status.SUCCESS
    assert child.seen == ["a", "b", "c"]
    assert loop.stopped_at is None


@pytest.mark.spec("BT-25-002")
def test_the_loop_stops_at_the_first_failed_item() -> None:
    child = _Recorder({"b": Status.FAILURE})
    loop = _loop(child, ["a", "b", "c"])

    _tick(loop)

    assert loop.status == Status.FAILURE
    assert child.seen == ["a", "b"]
    assert child.status == Status.FAILURE
    assert loop.feedback_message == "item 2 of 3: refused b"
    # The node holding the loop names the failed item by its index.
    assert loop.stopped_at == 1
    # The run's reason is the failed item's, as the bridge reads it.
    assert BTBridge.get_failure_reason(loop) == "refused b"


class _Silent(py_trees.behaviour.Behaviour):
    """Fails with no feedback message."""

    def update(self) -> Status:
        return Status.FAILURE


def test_a_failed_item_without_feedback_names_the_child() -> None:
    loop = _loop(_Silent(name="Quiet"), ["a"])

    _tick(loop)

    assert loop.status == Status.FAILURE
    assert loop.feedback_message == "item 1 of 1: Quiet"


@pytest.mark.spec("BT-25-002")
@pytest.mark.parametrize("empty", [[], ()], ids=["list", "tuple"])
def test_an_empty_work_list_succeeds_without_ticking_the_child(
    empty: Sequence[object],
) -> None:
    child = _Recorder()
    loop = _loop(child, empty)

    _tick(loop)

    assert loop.status == Status.SUCCESS
    assert child.seen == []
    assert child.status == Status.INVALID


@pytest.mark.spec("BT-25-002")
def test_one_built_loop_runs_each_run_over_that_runs_list() -> None:
    """The work list is read on each fresh run, never kept from the last."""
    child = _Recorder()
    loop = _loop(child, ["a"])
    _tick(loop)
    _storage()[f"/{_LIST}"] = ["b", "c"]

    _tick(loop)

    assert child.seen == ["a", "b", "c"]


@pytest.mark.spec("BT-25-002")
def test_the_list_is_fixed_when_the_run_starts() -> None:
    """A subtree that rewrites the list mid-run does not change the visit."""

    def rewrite() -> Status:
        _storage()[f"/{_LIST}"] = ["z"]
        return Status.SUCCESS

    child = _Recorder({"a": rewrite})
    loop = _loop(child, ["a", "b"])

    _tick(loop)

    assert child.seen == ["a", "b"]


@pytest.mark.spec("BT-25-002")
def test_a_running_item_is_a_wiring_error() -> None:
    """A subtree that answers RUNNING is a composition fault, not resumed."""
    child = _Recorder({"b": Status.RUNNING})
    loop = _loop(child, ["a", "b", "c"])

    with pytest.raises(VultronWiringError, match="RUNNING on item 2 of 3"):
        _tick(loop)

    assert child.seen == ["a", "b"]
    assert loop.status != Status.RUNNING
    assert _item_now() == _ABSENT


# --- the item key is restored on every outcome ------------------------------


class _Raises(py_trees.behaviour.Behaviour):
    def update(self) -> Status:
        raise RuntimeError("boom")


def _run_to_success() -> WorkListLoop:
    loop = _loop(_Recorder(), ["a", "b"])
    _tick(loop)
    assert loop.status == Status.SUCCESS
    return loop


def _run_to_failure() -> WorkListLoop:
    loop = _loop(_Recorder({"a": Status.FAILURE}), ["a", "b"])
    _tick(loop)
    assert loop.status == Status.FAILURE
    return loop


def _run_to_running() -> WorkListLoop:
    loop = _loop(_Recorder({"a": Status.RUNNING}), ["a", "b"])
    with pytest.raises(VultronWiringError, match="RUNNING"):
        _tick(loop)
    return loop


def _run_to_raise() -> WorkListLoop:
    loop = _loop(_Raises(name="Raises"), ["a"])
    with pytest.raises(RuntimeError, match="boom"):
        _tick(loop)
    return loop


def _run_to_parent_stop() -> WorkListLoop:
    """A parent drops the tick while the child is on its first item."""

    def check_and_continue() -> Status:
        assert _item_now() == "a"
        return Status.SUCCESS

    loop = _loop(_Recorder({"a": check_and_continue}), ["a", "b"])
    ticking: Iterator[py_trees.behaviour.Behaviour] = loop.tick()
    next(ticking)  # the child's first tick, on item "a"
    ticking.close()  # type: ignore[attr-defined]
    return loop


@pytest.mark.parametrize(
    "outcome",
    [
        _run_to_success,
        _run_to_failure,
        _run_to_running,
        _run_to_raise,
        _run_to_parent_stop,
    ],
    ids=["success", "failure", "running", "raises", "parent-stops"],
)
@pytest.mark.parametrize(
    "before",
    [_ABSENT, None, "outer item"],
    ids=["absent", "none", "value"],
)
def test_the_item_key_is_restored_on_every_outcome(
    outcome: Callable[[], WorkListLoop], before: object
) -> None:
    if before != _ABSENT:
        _storage()[f"/{_ITEM}"] = before

    outcome()

    assert _item_now() == before


def test_a_nested_loop_on_the_same_key_leaves_the_outer_item() -> None:
    """An inner loop's items never replace the item its parent is on."""
    inner_child = _Recorder()
    inner = WorkListLoop(
        inner_child, work_list_key="inner_items", item_key=_ITEM
    )
    after_inner = _Recorder()
    outer = WorkListLoop(
        py_trees.composites.Sequence(
            name="PerOuterItem",
            memory=False,
            children=[inner, after_inner],
        ),
        work_list_key=_LIST,
        item_key=_ITEM,
    )
    outer.setup_with_descendants()
    _storage()[f"/{_LIST}"] = ["A", "B"]
    _storage()["/inner_items"] = [1, 2]

    _tick(outer)

    assert outer.status == Status.SUCCESS
    assert inner_child.seen == [1, 2, 1, 2]
    assert after_inner.seen == ["A", "B"]
    assert _item_now() == _ABSENT


# --- composition faults -----------------------------------------------------


@pytest.mark.parametrize(
    "work_list",
    [_ABSENT, None, "ab", b"ab", 3, {"a": 1}],
    ids=["absent", "none", "str", "bytes", "int", "dict"],
)
def test_no_work_list_is_a_wiring_error(work_list: object) -> None:
    child = _Recorder()
    loop = _loop(child)
    if work_list != _ABSENT:
        _storage()[f"/{_LIST}"] = work_list

    with pytest.raises(VultronWiringError, match=_LIST):
        _tick(loop)

    assert child.seen == []
    assert _item_now() == _ABSENT


def test_a_tick_before_setup_is_a_wiring_error() -> None:
    loop = WorkListLoop(_Recorder(), work_list_key=_LIST, item_key=_ITEM)
    _storage()[f"/{_LIST}"] = ["a"]
    with pytest.raises(VultronWiringError, match="setup"):
        _tick(loop)


@pytest.mark.parametrize(
    ("work_list_key", "item_key"),
    [
        ("", _ITEM),
        (_LIST, ""),
        (_LIST, "  "),
        (f"/{_LIST}", _ITEM),
        (_LIST, f"/{_ITEM}"),
        (_ITEM, _ITEM),
    ],
    ids=[
        "empty-list",
        "empty-item",
        "blank-item",
        "slash-list",
        "slash-item",
        "same-key",
    ],
)
def test_a_bad_key_is_refused_at_construction(
    work_list_key: str, item_key: str
) -> None:
    with pytest.raises(ValueError, match="key"):
        WorkListLoop(
            _Recorder(), work_list_key=work_list_key, item_key=item_key
        )


@pytest.mark.spec("BTND-03-001")
def test_setup_declares_the_list_read_and_the_item_write() -> None:
    loop = _loop(_Recorder())
    (client,) = loop.blackboards
    assert client.read == {f"/{_LIST}"}
    assert client.write == {f"/{_ITEM}"}
    assert (loop.work_list_key, loop.item_key) == (_LIST, _ITEM)
