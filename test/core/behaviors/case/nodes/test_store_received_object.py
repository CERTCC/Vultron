"""Tests for ``StoreReceivedObjectNode``'s outcomes (HP-01-003).

The node runs as an effect after intake: it stores the object, or reports it
as already held, absent, or a bare reference, and intake archives the activity
in every case.
"""

import logging

import pytest
from py_trees.common import Status

from test.core.behaviors.case.note_delivery import add_note_delivery
from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.store_received_object import (
    StoreReceivedObjectNode,
)
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.case.receive_stages.tree import (
    ReceivedActivityTree,
)
from vultron.core.behaviors.case.received_run import find_node
from vultron.core.models.base import CoreObject
from vultron.core.models.events import AnyReceivedEvent
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.use_case_result import HandlerDisposition


def _run(
    datalayer: SqliteDataLayer,
    actor_id: str,
    event: AnyReceivedEvent,
    store_node: StoreReceivedObjectNode,
) -> tuple[ReceivedActivityTree, BTExecutionResult]:
    tree = create_receive_activity_tree(
        name="StoreReceivedObjectTest",
        case_id=None,
        precondition_guards=[],
        replica_effects=[store_node],
    )
    result = run_tree(
        BTBridge(datalayer=datalayer),
        tree=tree,
        actor_id=actor_id,
        activity=event,
    )
    return tree, result


def _node(
    event: AnyReceivedEvent,
    obj: PersistableModel | None = None,
    id_key: str | None = None,
) -> StoreReceivedObjectNode:
    stored = obj if obj is not None else event.object_
    assert stored is None or isinstance(stored, CoreObject)
    return StoreReceivedObjectNode(
        event.object_type, id_key or event.object_id, stored, "Note"
    )


@pytest.mark.spec("HP-01-003")
def test_stores_the_object_and_archives_the_activity(
    datalayer: SqliteDataLayer, actor_id: str
) -> None:
    note, activity, event = add_note_delivery(actor_id)

    tree, result = _run(datalayer, actor_id, event, _node(event))

    assert result.status == Status.SUCCESS
    node = find_node(tree, StoreReceivedObjectNode)
    assert node is not None
    assert node.outcome is not None
    assert node.outcome.disposition is HandlerDisposition.APPLIED
    assert datalayer.read(note.id_) is not None
    assert isinstance(
        datalayer.read(ReceivedActivityRecord.build_id(activity.id_)),
        ReceivedActivityRecord,
    )


@pytest.mark.spec("HP-01-003")
def test_an_object_already_held_is_skipped(
    datalayer: SqliteDataLayer, actor_id: str
) -> None:
    note, _, event = add_note_delivery(actor_id)
    datalayer.create(note)

    tree, result = _run(datalayer, actor_id, event, _node(event))

    node = find_node(tree, StoreReceivedObjectNode)
    assert result.status == Status.SUCCESS
    assert node is not None
    assert node.outcome is not None
    assert node.outcome.disposition is HandlerDisposition.SKIPPED
    assert "already stored" in (node.outcome.reason or "")


@pytest.mark.spec("HP-01-003")
def test_a_missing_object_is_skipped_not_failed(
    datalayer: SqliteDataLayer, actor_id: str
) -> None:
    _, activity, event = add_note_delivery(actor_id)
    node = StoreReceivedObjectNode("Note", "urn:x:absent", None, "Note")

    _, result = _run(datalayer, actor_id, event, node)

    assert result.status == Status.SUCCESS
    assert node.outcome is not None
    assert node.outcome.disposition is HandlerDisposition.SKIPPED
    # Intake still recorded the activity that carried nothing storable.
    assert (
        datalayer.read(ReceivedActivityRecord.build_id(activity.id_))
        is not None
    )


@pytest.mark.spec("BTND-01-008")
def test_a_missing_object_warning_names_the_activity_on_the_blackboard(
    datalayer: SqliteDataLayer, actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The activity the warning names is the received event on
    ``/activity``, not a constructor argument (BTND-01-008)."""
    _, _, event = add_note_delivery(actor_id)
    node = StoreReceivedObjectNode("Note", "urn:x:absent", None, "Note")

    with caplog.at_level(logging.WARNING):
        _run(datalayer, actor_id, event, node)

    assert any(
        "no Note object for event" in r.getMessage()
        and event.activity_id in r.getMessage()
        for r in caplog.records
    )


def test_a_missing_object_with_no_activity_on_the_blackboard_still_skips(
    datalayer: SqliteDataLayer, actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """``/activity`` is an optional read: with no received event the warning
    names no activity and the node still succeeds, as a node built with no
    ``activity_id`` did before the port (BTND-01-008)."""
    node = StoreReceivedObjectNode("Note", "urn:x:absent", None, "Note")

    with caplog.at_level(logging.WARNING):
        result = run_tree(
            BTBridge(datalayer=datalayer), tree=node, actor_id=actor_id
        )

    assert result.status == Status.SUCCESS
    assert node.outcome is not None
    assert node.outcome.disposition is HandlerDisposition.SKIPPED
    assert any(
        "no Note object for event 'None'" in r.getMessage()
        for r in caplog.records
    )
