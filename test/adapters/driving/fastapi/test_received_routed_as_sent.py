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
    em_accept_embargo_activity,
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


# ---------------------------------------------------------------------------
# An embedded activity its sender did not perform is a reference (ADR-0221)
# ---------------------------------------------------------------------------

_INVITE_ID = "https://example.org/activities/invite-as-sent"
_HELD_EMBARGO_ID = f"{_CASE_ID}/embargo_events/e-held"
_OTHER_CASE_ID = "https://example.org/cases/c-forged"


def _receivers_invite() -> Any:
    """The Invite the receiver sent the sender, as the receiver holds it."""
    embargo = make(
        as_EmbargoEvent,
        id_=_HELD_EMBARGO_ID,
        context=_CASE_ID,
        end_time=days_from_now(45),
    )
    return em_propose_embargo_activity(
        embargo,
        context=_CASE_ID,
        id_=_INVITE_ID,
        actor=_RECEIVER_ID,
        to=[_SENDER_ID],
        at=authored_at(),
    )


def _forged_accept_body(invite: Any) -> dict[str, Any]:
    """The sender's Accept of *invite*, changed to name another embargo and
    another case."""
    accept = em_accept_embargo_activity(
        invite,
        context=_CASE_ID,
        actor=_SENDER_ID,
        to=[_RECEIVER_ID],
        at=authored_at(),
    )
    body = delivered_body(accept)
    forged = dict(body["object"])
    forged["object"] = {
        **forged["object"],
        "id": f"{_OTHER_CASE_ID}/embargo_events/e-forged",
        "context": _OTHER_CASE_ID,
    }
    forged["context"] = _OTHER_CASE_ID
    # The parse edge refuses parts naming different cases (HP-08-015), so a
    # forger names the other case throughout.
    return resigned(body, object=forged, context=_OTHER_CASE_ID)


def _routed(dl: SqliteDataLayer, body: dict[str, Any]) -> Any:
    ingress = FastAPIIngressAdapter(dl=dl)
    parsed = ingress.parse(body)
    assert parsed is not None
    return parsed, ingress.rehydrate(parsed)


@pytest.mark.spec("IO-03-008", "MV-10-011")
def test_a_forged_embedded_invite_is_judged_against_the_receivers_record(dl):
    """``Accept(Invite{id: X, object: B, context: C2})`` reads as an Accept
    of the receiver's own Invite X: the sender did not perform X, so its
    inline copy is read as X's id and none of its fields are read."""
    from vultron.semantic_registry import extract_event

    invite = _receivers_invite()
    dl.create(invite.object_)
    dl.create(invite)

    parsed, routed = _routed(dl, _forged_accept_body(invite))

    assert getattr(parsed.object_.object_, "id_", None) != _HELD_EMBARGO_ID
    event = extract_event(routed)
    assert (
        event.semantic_type
        is MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE
    )
    assert event.embargo_id == _HELD_EMBARGO_ID
    assert event.case_id == _CASE_ID


@pytest.mark.spec("IO-03-008", "AKM-05-007", "SE-01-006")
def test_an_embedded_act_the_receiver_does_not_hold_goes_on_as_its_id(dl):
    """A reference the receiver does not hold is never read from its inline
    copy: it goes on as its bare id, so the activity routes as
    ``UNKNOWN_UNRESOLVABLE_OBJECT``, the event the inbox's fetch path
    answers (AKM-05-007)."""
    from vultron.semantic_registry import extract_event

    invite = _receivers_invite()  # never stored: the receiver holds no X

    _, routed = _routed(dl, _forged_accept_body(invite))

    assert routed.object_ == _INVITE_ID
    event = extract_event(routed)
    assert event.semantic_type is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT


@pytest.mark.spec("IO-03-008")
def test_an_embedded_act_the_sender_performed_is_its_content(dl):
    """The sender speaks for its own acts: an embedded activity whose actor
    is the sender is read as sent, even over a held copy under its id."""
    invite = _receivers_invite()
    own = invite.model_copy(update={"actor": _SENDER_ID})
    dl.create(invite.object_)
    dl.create(invite)
    body = delivered_body(
        em_accept_embargo_activity(
            own,
            context=_CASE_ID,
            actor=_SENDER_ID,
            to=[_RECEIVER_ID],
            at=authored_at(),
        )
    )
    wrapped = resigned(
        body, object={**body["object"], "summary": "the sender's own words"}
    )

    _, routed = _routed(dl, wrapped)

    assert getattr(routed.object_, "summary", None) == "the sender's own words"
