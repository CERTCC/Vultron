#!/usr/bin/env python
"""Through the real inbox, a handler acts on the activity as its sender sent it.

Ingress routes the parsed activity with its inline objects as sent, and
resolves references only (ADR-0224).  So an object the receiver already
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

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import archive_received, delivered_body
from test.support.signing import resigned
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    FastAPIDispatchAdapter,
    FastAPIIngressAdapter,
)
from vultron.core.behaviors.inbox import (
    InboxOutcome,
    InboxOutcomeStatus,
    process_payload,
)
from vultron.core.dispatcher import DirectActivityDispatcher
from vultron.core.models.events import MessageSemantics
from vultron.core.models.use_case_result import HandlerResult
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    add_note_to_case_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    reject_embargo_proposal_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
    as_TransitiveActivity,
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
        def __init__(self, dl: object, request: object) -> None:
            recorded.requests.append(request)

        def execute(self) -> HandlerResult:
            return HandlerResult.applied()

    return DirectActivityDispatcher(
        use_case_map={semantics: _Recording for semantics in MessageSemantics}
    )


def _process(dl: SqliteDataLayer, body: dict[str, Any]) -> _Recorded:
    recorded, _ = _process_with_outcome(dl, body)
    return recorded


def _process_with_outcome(
    dl: SqliteDataLayer, body: dict[str, Any]
) -> tuple[_Recorded, InboxOutcome]:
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
    return recorded, outcome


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
def test_the_handler_gets_the_inline_object_as_sent_over_a_held_copy(
    dl: SqliteDataLayer,
) -> None:
    """The receiver holds another copy under the id; the handler gets the
    sender's, and the held copy is left as it was."""
    dl.create(make(as_Note, id_=_NOTE_ID, content="held", context=_CASE_ID))

    recorded = _process(dl, _add_note_body("sender's"))

    [request] = recorded.requests
    assert request.semantic_type is MessageSemantics.ADD_NOTE_TO_CASE
    assert request.note.content == "sender's"
    assert getattr(dl.read(_NOTE_ID), "content", None) == "held"


@pytest.mark.spec("MV-10-011", "SE-01-006")
def test_a_typed_reference_never_routes_as_a_held_object_of_another_type(
    dl: SqliteDataLayer,
) -> None:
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
    dl: SqliteDataLayer,
) -> None:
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
# Another actor's embedded act is read as sent (ADR-0224, SIG-03-006)
# ---------------------------------------------------------------------------

_INVITE_ID = "https://example.org/activities/invite-as-sent"
_HELD_EMBARGO_ID = f"{_CASE_ID}/embargo_events/e-held"


def _receivers_invite() -> as_Invite:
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


def _accept_body(invite: as_Invite, **embedded: Any) -> dict[str, Any]:
    """The sender's Accept of *invite*, its embedded Invite carrying
    *embedded* over what the receiver holds."""
    body = delivered_body(
        em_accept_embargo_activity(
            invite,
            context=_CASE_ID,
            actor=_SENDER_ID,
            to=[_RECEIVER_ID],
            at=authored_at(),
        )
    )
    if not embedded:
        return body
    return resigned(body, object={**body["object"], **embedded})


def _routed(
    dl: SqliteDataLayer, body: dict[str, Any]
) -> as_TransitiveActivity:
    ingress = FastAPIIngressAdapter(dl=dl)
    parsed = ingress.parse(body)
    assert parsed is not None
    routed = ingress.rehydrate(parsed)
    assert isinstance(routed, as_TransitiveActivity)
    return routed


def _hold_invite(dl: SqliteDataLayer, invite: as_Invite) -> None:
    """Hold *invite* and the embargo it proposes, as its sender does."""
    embargo = invite.object_
    assert isinstance(embargo, as_EmbargoEvent)
    dl.create(embargo)
    dl.create(invite)


@pytest.mark.spec("IO-03-008", "SIG-03-006")
def test_another_actors_embedded_act_is_read_as_sent_over_a_held_copy(
    dl: SqliteDataLayer,
) -> None:
    """The embedded Invite is the receiver's own act, and the receiver holds
    it; the copy the Accept carries is still the one routed.  Its author's
    proof is verified at the inbox before parsing (SIG-03-006), so no held
    record stands in for it and no disagreement check runs."""
    invite = _receivers_invite()
    _hold_invite(dl, invite)

    routed = _routed(dl, _accept_body(invite, summary="as carried"))

    assert isinstance(routed.object_, as_Invite)
    assert routed.object_.id_ == _INVITE_ID
    assert getattr(routed.object_, "summary", None) == "as carried"
    assert getattr(dl.read(_INVITE_ID), "summary", None) is None


@pytest.mark.spec("IO-03-008", "SIG-03-006")
def test_another_actors_embedded_act_the_receiver_does_not_hold_routes(
    dl: SqliteDataLayer,
) -> None:
    """An embedded act the receiver holds no record of is routed as sent,
    never reduced to its id: the Accept routes as the embargo acceptance."""
    from vultron.semantic_registry import extract_event

    invite = _receivers_invite()  # never stored: the receiver holds no X

    routed = _routed(dl, _accept_body(invite))

    assert isinstance(routed.object_, as_Invite)
    assert routed.object_.id_ == _INVITE_ID
    event = extract_event(routed)
    assert (
        event.semantic_type
        is MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE
    )
    assert event.embargo_id == _HELD_EMBARGO_ID


# ---------------------------------------------------------------------------
# An answered act is the other side's act, under its own id (#6819)
# ---------------------------------------------------------------------------

_THIRD_ID = "https://example.org/actors/third-as-sent"


def _forged_accept(invite: as_Invite, invite_actor: str) -> dict[str, Any]:
    """The sender's Accept of *invite*, its embedded Invite naming
    *invite_actor* and another embargo and case than the held Invite X."""
    other_case = "https://example.org/cases/c-forged"
    body = _accept_body(invite)

    def forge(copy: dict[str, Any]) -> None:
        inner = copy["object"]
        inner.pop("proof", None)
        inner["actor"] = invite_actor
        inner["context"] = other_case
        inner["object"] = {
            **inner["object"],
            "id": f"{other_case}/embargo_events/e-forged",
            "context": other_case,
        }
        copy["context"] = other_case

    return resigned(body, alter=forge)


@pytest.mark.spec("IE-10-006")
def test_an_accept_of_an_invite_forged_as_the_senders_own_never_runs(
    dl: SqliteDataLayer,
) -> None:
    """``Accept(Invite{id: X, actor: sender, object: B, context: C2})``: the
    sender's own proof covers the embedded Invite, so SIG-03-006 admits it,
    but the receiver holds X as its own act, so the embedded act is not X:
    the delivery is refused, no handler runs and nothing is stored."""
    invite = _receivers_invite()
    _hold_invite(dl, invite)
    before = dl.count_all()

    recorded, outcome = _process_with_outcome(
        dl, _forged_accept(invite, _SENDER_ID)
    )

    assert recorded.requests == []
    assert outcome.status is InboxOutcomeStatus.REJECTED
    assert "IE-10-006" in (outcome.failure_reason or "")
    assert dl.count_all() == before


@pytest.mark.spec("IE-10-006")
def test_an_embedded_act_under_another_actors_act_id_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """The embedded Invite takes the id of the receiver's own Invite X but
    names a third actor: it is not X, so the delivery is refused before any
    handler runs, and nothing is stored (ID-01-001)."""
    invite = _receivers_invite()
    _hold_invite(dl, invite)
    before = dl.count_all()

    recorded, outcome = _process_with_outcome(
        dl, _forged_accept(invite, _THIRD_ID)
    )

    assert recorded.requests == []
    assert outcome.status is InboxOutcomeStatus.REJECTED
    assert "IE-10-006" in (outcome.failure_reason or "")
    assert dl.count_all() == before


@pytest.mark.spec("IE-10-006")
def test_an_embedded_act_naming_its_held_actor_routes(
    dl: SqliteDataLayer,
) -> None:
    """The control: the Accept embedding X as its actor made it routes."""
    invite = _receivers_invite()
    _hold_invite(dl, invite)

    recorded = _process(dl, _accept_body(invite))

    assert [r.semantic_type for r in recorded.requests] == [
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE
    ]


def _third_actors_invite() -> as_Invite:
    """An Invite a third actor sent the receiver, which the receiver holds
    only as a received record (DL-06-006), never under its id."""
    embargo = make(
        as_EmbargoEvent,
        id_=f"{_CASE_ID}/embargo_events/e-third",
        context=_CASE_ID,
        end_time=days_from_now(45),
    )
    return em_propose_embargo_activity(
        embargo,
        context=_CASE_ID,
        id_="https://example.org/activities/invite-from-third",
        actor=_THIRD_ID,
        to=[_RECEIVER_ID],
        at=authored_at(),
    )


@pytest.mark.spec("IE-10-006")
def test_an_embedded_act_misnaming_a_received_acts_actor_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """The receiver holds X as a third actor's received act, by its record's
    sender: an Accept embedding X as the sender's own is not X, so it is
    refused before any handler runs, and nothing is stored."""
    invite = _third_actors_invite()
    archive_received(dl, invite)
    assert dl.read(invite.id_) is None  # held only as a received record
    before = dl.count_all()

    recorded, outcome = _process_with_outcome(
        dl, _forged_accept(invite, _SENDER_ID)
    )

    assert recorded.requests == []
    assert outcome.status is InboxOutcomeStatus.REJECTED
    assert "IE-10-006" in (outcome.failure_reason or "")
    assert dl.count_all() == before


@pytest.mark.spec("IE-10-006")
def test_an_embedded_act_naming_a_received_acts_sender_routes(
    dl: SqliteDataLayer,
) -> None:
    """The control: embedding X as the third actor that sent it routes."""
    invite = _third_actors_invite()
    archive_received(dl, invite)

    recorded = _process(dl, _accept_body(invite))

    assert len(recorded.requests) == 1


# A SimpleNamespace stand-in for a routed activity: no activity class fits it.
def _sealed(document: dict[str, Any], actor: str | None = _SENDER_ID) -> Any:  # noqa: ANN401
    """A stand-in routed activity carrying *document* as its sealed body."""
    import json
    from types import SimpleNamespace

    return SimpleNamespace(
        id_=document.get("id", "urn:act"),
        actor=actor,
        received_evidence_json=json.dumps(document),
    )


@pytest.mark.spec("IE-10-006")
@pytest.mark.parametrize(
    "activity",
    [
        pytest.param(
            _sealed({"id": "urn:a", "actor": _SENDER_ID}, actor=None),
            id="no-actor-to-walk-from",
        ),
        pytest.param(
            _sealed(
                {
                    "id": "urn:a",
                    "actor": _SENDER_ID,
                    "object": {"type": "Invite", "actor": _THIRD_ID},
                }
            ),
            id="embedded-act-with-no-id",
        ),
        pytest.param(
            _sealed(
                {
                    "id": "urn:a",
                    "actor": _SENDER_ID,
                    "object": {"id": _INVITE_ID, "actor": ""},
                }
            ),
            id="embedded-act-whose-author-cannot-be-read",
        ),
    ],
)
def test_the_id_rule_leaves_what_it_cannot_read_to_verification(
    dl: SqliteDataLayer, activity: as_Activity
) -> None:
    """With no signer, no embedded act id, or an embedded act whose author
    cannot be read, the id rule compares nothing; the verification stage
    refuses an unreadable author (SIG-05-005)."""
    from vultron.adapters.driving.fastapi.inbox_orchestration.ingress import (
        _refuse_a_misattributed_embedded_act,
    )

    invite = _receivers_invite()
    _hold_invite(dl, invite)

    _refuse_a_misattributed_embedded_act(activity, dl)


@pytest.mark.spec("IE-10-006")
def test_the_id_rule_reads_nothing_from_an_unsealed_activity(
    dl: SqliteDataLayer,
) -> None:
    from vultron.adapters.driving.fastapi.inbox_orchestration.ingress import (
        _refuse_a_misattributed_embedded_act,
    )

    parsed = FastAPIIngressAdapter(dl=dl).parse(
        _forged_accept(_receivers_invite(), _THIRD_ID)
    )
    assert parsed is not None
    invite = _receivers_invite()
    _hold_invite(dl, invite)

    _refuse_a_misattributed_embedded_act(parsed.unsealed_copy(), dl)


@pytest.mark.spec("IE-10-006")
def test_an_embedded_act_misnaming_a_refused_acts_sender_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """A receipt stub keeps no body, so the act's actor is the sender the
    stub recorded (CLP-10-018): an Accept embedding X as the sender's own,
    where X was a third actor's refused act, is refused."""
    from vultron.core.models.received_activity_record import (
        ReceivedActivityRecord,
        ReceivedStage,
    )

    invite = _third_actors_invite()
    dl.create(
        ReceivedActivityRecord(
            activity_id=invite.id_,
            stage=ReceivedStage.REFUSED,
            sender_id=_THIRD_ID,
            refusal_reason="refused for the test",
            body_hash="0" * 64,
            received_at=authored_at(),
        )
    )

    recorded, outcome = _process_with_outcome(
        dl, _forged_accept(invite, _SENDER_ID)
    )

    assert recorded.requests == []
    assert outcome.status is InboxOutcomeStatus.REJECTED
    assert "IE-10-006" in (outcome.failure_reason or "")


# ---------------------------------------------------------------------------
# The Case Owner's Update reaches the patterns with the status it sets
# (ADR-0199, ADR-0224)
# ---------------------------------------------------------------------------

_DECIDED_EMBARGO_ID = f"{_CASE_ID}/embargo_events/e-decided"


@pytest.mark.spec("IO-03-004", "IO-03-008", "VAM-05-008", "VAM-05-009")
@pytest.mark.parametrize(
    ("factory", "semantics", "status"),
    [
        (
            activate_embargo_activity,
            MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
            "ACTIVE",
        ),
        (
            reject_embargo_proposal_activity,
            MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE,
            "REJECTED",
        ),
    ],
)
def test_the_owners_update_routes_by_the_status_it_sets_over_a_held_copy(
    dl: SqliteDataLayer,
    factory: Callable[..., as_Activity],
    semantics: MessageSemantics,
    status: str,
) -> None:
    """The receiver holds the embargo as proposed, with no status of its own
    to give; the Owner's ``Update`` routes by the status it carries, and the
    held record is left as it was (ADR-0224)."""
    embargo = make(
        as_EmbargoEvent,
        id_=_DECIDED_EMBARGO_ID,
        context=_CASE_ID,
        end_time=days_from_now(45),
    )
    dl.create(embargo)
    body = delivered_body(
        factory(
            embargo,
            in_reply_to=_INVITE_ID,
            context=_CASE_ID,
            actor=_SENDER_ID,
            to=[_RECEIVER_ID],
            at=authored_at(),
        )
    )

    recorded = _process(dl, body)

    [request] = recorded.requests
    assert request.semantic_type is semantics
    assert request.embargo.status == status
    assert getattr(dl.read(_DECIDED_EMBARGO_ID), "status", None) == "PROPOSED"
