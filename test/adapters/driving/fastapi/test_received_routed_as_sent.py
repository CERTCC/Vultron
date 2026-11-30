#!/usr/bin/env python
"""Through the real inbox, a handler acts on the activity as its sender sent it.

Ingress routes the parsed activity with its inline objects as sent, and
resolves references only (ADR-0221).  So an object the receiver already
holds under an inline object's id never stands in for it, a typed reference
is never read as a held object of another type (MV-10-011), and an inline
object of a type the wire does not name keeps that type (VM-06-013).  These
drive the real ingress and dispatch adapters, the inbox BT and the
dispatcher, with only the use case replaced by one that records what it got.
"""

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

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from test.support.signing import resigned
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    FastAPIDispatchAdapter,
    FastAPIIngressAdapter,
)
from vultron.core.behaviors.inbox import InboxOutcome, process_payload
from vultron.core.dispatcher import DirectActivityDispatcher
from vultron.core.models.events import MessageSemantics
from vultron.core.models.use_case_result import HandlerResult
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    em_propose_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_SENDER_ID = "https://example.org/actors/sender-as-sent"
_RECEIVER_ID = "https://example.org/actors/receiver-as-sent"
_CASE_ID = "https://example.org/cases/c-as-sent"
_NOTE_ID = "https://example.org/notes/n-as-sent"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """The receiving actor's own store (ADR-0073)."""
    db = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER_ID)
    yield db
    db.close()


@pytest.fixture(autouse=True)
def clear_actor_locks() -> Iterator[None]:
    from vultron.adapters.driving.fastapi.inbox_orchestration import pipeline

    pipeline._actor_inbox_locks.clear()
    yield
    pipeline._actor_inbox_locks.clear()


class _Recorded:
    """What the recording use case was handed, one entry per run."""

    def __init__(self) -> None:
        self.requests: list[Any] = []


def _recording_dispatcher(recorded: _Recorded) -> DirectActivityDispatcher:
    class _Recording:
        def __init__(self, dl: Any, request: Any) -> None:
            recorded.requests.append(request)

        def execute(self) -> HandlerResult:
            return HandlerResult.applied()

    return DirectActivityDispatcher(
        use_case_map={semantics: _Recording for semantics in MessageSemantics}
    )


def _process(dl: SqliteDataLayer, body: dict[str, Any]) -> _Recorded:
    recorded = _Recorded()
    outcome: InboxOutcome = process_payload(
        body,
        FastAPIIngressAdapter(dl=dl),
        FastAPIDispatchAdapter(
            dl=dl,
            actor_id=_RECEIVER_ID,
            dispatcher=_recording_dispatcher(recorded),
        ),
        arrived_at=SystemClock().now(),
    )
    assert outcome is not None
    return recorded


def _add_note_body(content: str) -> dict[str, Any]:
    note = make(as_Note, id_=_NOTE_ID, content=content, context=_CASE_ID)
    return delivered_body(
        add_note_to_case_activity(
            note,
            target=_CASE_ID,
            context=_CASE_ID,
            actor=_SENDER_ID,
            to=[_RECEIVER_ID],
            at=authored_at(),
        )
    )


@pytest.mark.spec("IO-03-004", "IO-03-008", "HP-08-006")
def test_the_handler_gets_the_inline_object_as_sent_over_a_held_copy(dl):
    """The receiver holds another copy under the id; the handler gets the
    sender's, and the held copy is left as it was."""
    dl.create(make(as_Note, id_=_NOTE_ID, content="held", context=_CASE_ID))

    recorded = _process(dl, _add_note_body("sender's"))

    [request] = recorded.requests
    assert request.semantic_type is MessageSemantics.ADD_NOTE_TO_CASE
    assert request.note.content == "sender's"
    assert getattr(dl.read(_NOTE_ID), "content", None) == "held"


@pytest.mark.spec("MV-10-011", "SE-01-006")
def test_a_typed_reference_never_routes_as_a_held_object_of_another_type(dl):
    """A reference naming an ``EmbargoEvent`` is not the held ``Note`` (#6632).

    The held object is of another type than the reference names, so it is
    not the object named: the activity goes on with a bare object, which no
    pattern's object accepts, and is never routed as the note's ``Add``.
    """
    dl.create(make(as_Note, id_=_NOTE_ID, content="held", context=_CASE_ID))
    body = resigned(
        _add_note_body("unused"),
        object={"id": _NOTE_ID, "type": "EmbargoEvent"},
    )

    recorded = _process(dl, body)

    routed = [r.semantic_type for r in recorded.requests]
    assert MessageSemantics.ADD_NOTE_TO_CASE not in routed
    assert routed in ([], [MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT])


def _invite_body(target: dict[str, Any]) -> dict[str, Any]:
    embargo = make(
        as_EmbargoEvent,
        id_=f"{_CASE_ID}/embargo_events/e-as-sent",
        context=_CASE_ID,
        end_time=days_from_now(45),
    )
    invite = em_propose_embargo_activity(
        embargo,
        context=_CASE_ID,
        actor=_SENDER_ID,
        to=[_RECEIVER_ID],
        at=authored_at(),
    )
    return resigned(delivered_body(invite), target=target)


@pytest.mark.spec("VM-06-013", "SE-08-001")
def test_an_inline_target_of_a_type_the_wire_names_not_routes_no_actor_pattern(
    dl,
):
    """An inline ``target`` typed ``CoreActor`` is not an actor (#6632).

    The same Invite naming an ``Organization`` routes as the embargo
    proposal, so the target's type is what decides it.  Read through a store,
    the target collapsed to a bare id, which the lenient ``target_`` of the
    actor-target pattern accepts.
    """
    as_actor = _process(
        dl,
        _invite_body(
            {"id": _RECEIVER_ID, "type": "Organization", "name": "receiver"}
        ),
    )
    as_core = _process(
        dl,
        resigned(
            _invite_body(
                {"id": _RECEIVER_ID, "type": "CoreActor", "name": "receiver"}
            ),
            id="https://example.org/activities/invite-core-target",
        ),
    )

    assert [r.semantic_type for r in as_actor.requests] == [
        MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    ]
    assert MessageSemantics.INVITE_TO_EMBARGO_ON_CASE not in [
        r.semantic_type for r in as_core.requests
    ]
