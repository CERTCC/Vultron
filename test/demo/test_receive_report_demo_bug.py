#!/usr/bin/env python
"""
Test for bug: 'str' object has no attribute 'id_' in receive_report_demo.py

The bug occurs when inbox items are stored as string URIs instead of full objects.
When the demo tries to access item.id_ on a string, it fails.

Per ActivityStreams spec, collection items can be:
- Full objects (with id_ attribute)
- Links (with id_ attribute)
- String URIs (no id_ attribute)
- None (for optional fields)

The demo code needs to handle all these cases.
"""

from pydantic import BaseModel

from test.support.objects import make, with_times
from vultron.core.models.base import CoreObject
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.base.objects.base import as_Object
from vultron.wire.as2.vocab.base.objects.collections import (
    as_OrderedCollection,
)


def _alice_inbox() -> as_OrderedCollection:
    """The inbox of an actor whose profile states one."""
    actor = as_Actor.model_validate(
        with_times(
            as_Actor,
            {
                "id": "https://example.org/alice",
                "name": "Alice",
                "inbox": "https://example.org/alice/inbox",
            },
        )
    )
    assert actor.inbox is not None
    return actor.inbox


def test_inbox_items_can_be_strings() -> None:
    """Test that inbox items can be string URIs (per ActivityStreams spec)."""
    inbox = _alice_inbox()

    # Add a string URI to inbox (this is valid per ActivityStreams spec)
    activity_uri = "https://example.org/activities/123"
    inbox.items.append(activity_uri)

    # This should not raise an error
    assert len(inbox.items) == 1
    assert inbox.items[0] == activity_uri

    # Accessing id_ on a string should fail (this is the bug)
    # We need to handle this gracefully
    item = inbox.items[0]
    # A string IS the ID; an object carries it as id_.
    item_id = item if isinstance(item, str) else getattr(item, "id_", None)

    assert item_id == activity_uri


def test_inbox_items_can_be_objects() -> None:
    """Test that inbox items can be full objects."""
    inbox = _alice_inbox()

    # Add a full activity object to inbox
    activity = make(
        as_Activity,
        id_="https://example.org/activities/123",
        actor="https://example.org/bob",
    )
    inbox.items.append(activity)

    # This should work
    assert len(inbox.items) == 1
    assert isinstance(inbox.items[0], as_Activity)
    assert inbox.items[0].id_ == activity.id_


def test_inbox_items_mixed_types() -> None:
    """Test that inbox can contain both strings and objects."""
    inbox = _alice_inbox()

    # Add both strings and objects
    uri1 = "https://example.org/activities/123"
    activity2 = make(
        as_Activity,
        id_="https://example.org/activities/456",
        actor="https://example.org/bob",
    )
    uri3 = "https://example.org/activities/789"

    inbox.items.append(uri1)
    inbox.items.append(activity2)
    inbox.items.append(uri3)

    assert len(inbox.items) == 3

    # Helper function to extract ID from any item type
    def get_item_id(item: CoreObject | BaseModel | str | None) -> str:
        if isinstance(item, str):
            return item
        assert isinstance(item, (CoreObject, as_Object))
        return item.id_

    assert get_item_id(inbox.items[0]) == uri1
    assert get_item_id(inbox.items[1]) == activity2.id_
    assert get_item_id(inbox.items[2]) == uri3
