#!/usr/bin/env python
"""Ingress routes a delivery as received and stores none of it (#3763, #6819).

The routed activity is the parsed one, its references resolved and its
inline objects as the sender sent them (ADR-0224).  Nothing from it reaches
the receiver's store (DL-06-006, IO-03-004), and a deferred activity is held
as its sealed body alone, only until its replay re-parses it (IO-03-009).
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

import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from test.support.case_owner import CASE_OWNER_ID, INBOUND_CASE_OWNERSHIP
from test.support.objects import authored_at, make
from test.support.signing import resigned, signed_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    FastAPIIngressAdapter,
    FastAPIQueuePort,
)
from vultron.adapters.driving.fastapi.inbox_pending_queue import (
    _expire_pending_case_activities,
)
from vultron.adapters.driving.fastapi.inbox_queue_drain import (
    StoredActivityIngressAdapter,
)
from vultron.adapters.inbox_holding import InboxHolding
from vultron.core.models._helpers import now_utc
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.services.received_activity import sealed_body_of
from vultron.errors import VultronWiringError
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import add_note_to_case_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.typed_reference import is_case_reference
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_SENDER_ID = "https://example.org/actors/sender-holding"
_RECEIVER_ID = "https://example.org/actors/receiver-holding"
_CASE_ID = "https://example.org/cases/c-holding"
_NOTE_ID = "https://example.org/notes/n-holding"
_ACTOR_URI = "https://example.org/actors/alice"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """The receiving actor's own store (ADR-0073)."""
    db = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER_ID)
    yield db
    db.close()


def _add_note_body(content: str = "carried") -> dict[str, Any]:
    note = make(as_Note, id_=_NOTE_ID, content=content, context=_CASE_ID)
    activity = add_note_to_case_activity(
        note,
        target=_CASE_ID,
        context=_CASE_ID,
        actor=_SENDER_ID,
        to=[_RECEIVER_ID],
        at=authored_at(),
    )
    return signed_body(
        activity.model_dump(mode="json", by_alias=True, exclude_none=True)
    )


def _routed(
    dl: SqliteDataLayer, body: dict[str, Any], **kwargs: Any
) -> as_TransitiveActivity:
    ingress = FastAPIIngressAdapter(dl=dl, **kwargs)
    parsed = ingress.parse(body)
    assert parsed is not None
    routed = ingress.rehydrate(parsed)
    assert isinstance(routed, as_TransitiveActivity)
    return routed


@pytest.mark.spec("CLP-10-017", "IO-03-004", "DL-06-006")
def test_rehydrate_routes_the_inline_object_without_storing_it(
    dl: SqliteDataLayer,
) -> None:
    routed = _routed(dl, _add_note_body())
    assert isinstance(routed, as_TransitiveActivity)

    assert getattr(routed.object_, "id_", None) == _NOTE_ID
    assert getattr(routed.object_, "content", None) == "carried"
    assert dl.read(_NOTE_ID) is None
    assert dl.read(routed.id_) is None, "nor is the activity itself"
    assert sum(dl.count_all().values()) == 0, "nothing at all is written"


@pytest.mark.spec("VM-06-013", "SE-01-006")
@pytest.mark.parametrize("type_", ["CoreActor", "VultronPerson", "NoSuchType"])
def test_an_inline_object_of_a_type_the_wire_names_not_routes_as_no_object(
    dl: SqliteDataLayer, type_: str
) -> None:
    """An inline object whose ``type`` names no wire class routes no pattern.

    ``CoreActor`` is a core class name, not an AS2 type.  Read as that core
    class, it would fill ``Offer``'s object as an actor, so the Offer would
    route as an actor recommendation no sender stated.  Routed as sent, the
    object keeps the type its sender gave it, which no pattern's object_
    names.  The same Offer naming an ``Organization`` routes as the
    recommendation.
    """
    import vultron.wire.as2.vocab.examples.actor as examples
    from vultron.core.models.events import MessageSemantics
    from vultron.semantic_registry import find_matching_semantics

    body = examples.recommend_actor().model_dump(
        by_alias=True, mode="json", exclude_none=True
    )

    def routed(object_type: str) -> MessageSemantics:
        inline = {"id": f"{_ACTOR_URI}/{object_type}", "type": object_type}
        return find_matching_semantics(
            _routed(dl, signed_body({**body, "object": inline}))
        )

    assert routed("Organization") == MessageSemantics.OFFER_ACTOR_TO_CASE
    assert routed(type_) == MessageSemantics.UNKNOWN


@pytest.mark.spec("IO-03-004")
@pytest.mark.spec("IO-03-008")
def test_rehydrate_routes_the_inline_object_as_sent_over_a_held_copy(
    dl: SqliteDataLayer,
) -> None:
    """A held object under the inline object's id never takes its place."""
    dl.create(make(as_Note, id_=_NOTE_ID, content="held", context=_CASE_ID))

    routed = _routed(dl, _add_note_body(content="sender's"))
    assert isinstance(routed, as_TransitiveActivity)

    assert getattr(routed.object_, "content", None) == "sender's"
    held = dl.read(_NOTE_ID)
    assert getattr(held, "content", None) == "held", "the held copy stays"


@pytest.mark.spec("IO-03-008")
def test_rehydrate_resolves_a_bare_reference_from_the_receivers_store(
    dl: SqliteDataLayer,
) -> None:
    """A bare id names an object and carries nothing, so the held one fills it."""
    dl.create(make(as_Note, id_=_NOTE_ID, content="held", context=_CASE_ID))
    bare = resigned(
        _add_note_body(),
        id="https://example.org/activities/bare-add-held",
        object=_NOTE_ID,
    )

    routed = _routed(dl, bare)

    assert getattr(routed.object_, "content", None) == "held"


@pytest.mark.spec("IO-03-004", "CBT-03-001", "DL-06-006", "VM-08-002")
@pytest.mark.spec("IO-03-009")
def test_deferred_activity_replays_with_its_inline_object(
    dl: SqliteDataLayer,
) -> None:
    holding = InboxHolding(dl)
    queue = FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding)
    body = _add_note_body()
    routed = _routed(dl, body, holding=holding)
    queue.queue(activity_id=routed.id_, case_id=_CASE_ID, at=now_utc())
    held = dl.read(ReceivedActivityRecord.build_id(routed.id_))
    assert isinstance(held, ReceivedActivityRecord)
    assert held.stage is ReceivedStage.HELD
    assert held.replay_owed
    assert held.awaiting_case_id == _CASE_ID
    assert json.loads(sealed_body_of(held)) == body, "held as it arrived"
    assert dl.read(routed.id_) is None, "never under the sender's id"

    dl.create(
        make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=_CASE_ID,
            name="arrived",
        )
    )
    queue.replay(_CASE_ID, at=now_utc())
    replay_id = dl.inbox_pop()
    assert replay_id == routed.id_
    replayed = StoredActivityIngressAdapter(dl=dl, holding=holding).parse(
        replay_id
    )

    assert replayed is not None
    assert getattr(getattr(replayed, "object_", None), "content", None) == (
        "carried"
    )
    assert replayed.received_evidence == body, "the first delivery's evidence"
    assert dl.read(_NOTE_ID) is None
    # Never archived, so the record the replay released goes entirely
    # (CLP-10-018).
    assert dl.read(ReceivedActivityRecord.build_id(routed.id_)) is None


@pytest.mark.spec("IO-03-009", "IO-03-008")
def test_a_replay_routes_the_inline_object_as_sent_over_a_copy_held_since(
    dl: SqliteDataLayer,
) -> None:
    """A copy stored between the hold and the replay never replaces the
    carried one: the replay re-parses the body and nothing else."""
    holding = InboxHolding(dl)
    routed = _routed(dl, _add_note_body(content="sender's"), holding=holding)
    assert holding.hold_for_replay(routed.id_, received_at=now_utc())
    dl.create(make(as_Note, id_=_NOTE_ID, content="held", context=_CASE_ID))

    replayed: Any = InboxHolding(dl).rehydrate_deferred(routed.id_)

    assert replayed is not None
    assert getattr(replayed.object_, "content", None) == "sender's"
    assert getattr(dl.read(_NOTE_ID), "content", None) == "held"


@pytest.mark.spec("IO-03-004", "CBT-03-003")
@pytest.mark.spec("IO-03-009")
def test_expired_queue_drops_the_inline_objects_held_for_replay(
    dl: SqliteDataLayer,
) -> None:
    holding = InboxHolding(dl)
    queue = FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding)
    routed = _routed(dl, _add_note_body(), holding=holding)
    queue.queue(activity_id=routed.id_, case_id=_CASE_ID, at=now_utc())
    pending = dl.read(VultronPendingCaseInbox.build_id(_CASE_ID))
    assert isinstance(pending, VultronPendingCaseInbox)
    dl.save(
        pending.model_copy(
            update={"queued_at": datetime.now(UTC) - timedelta(days=30)}
        )
    )

    expired = _expire_pending_case_activities(
        case_id=_CASE_ID, queue_dl=dl, timeout_seconds=1, at=now_utc()
    )

    assert expired is True
    assert dl.read(ReceivedActivityRecord.build_id(routed.id_)) is None


@pytest.mark.spec("IO-03-004")
def test_a_later_bare_reference_does_not_see_an_earlier_inline_object(
    dl: SqliteDataLayer,
) -> None:
    """One sender's inline object never routes another delivery."""
    first = _add_note_body()
    _routed(dl, first)
    bare = resigned(
        first, id="https://example.org/activities/bare-add", object=_NOTE_ID
    )

    routed = _routed(dl, bare)
    assert isinstance(routed, as_TransitiveActivity)

    assert routed.object_ == _NOTE_ID


@pytest.mark.spec("IO-03-004", "CBT-03-003")
def test_the_held_record_is_released_when_the_replay_routing_raises(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The replay already left the queue, so its held record goes regardless."""
    holding = InboxHolding(dl)
    queue = FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding)
    routed = _routed(dl, _add_note_body(), holding=holding)
    queue.queue(activity_id=routed.id_, case_id=_CASE_ID, at=now_utc())
    held_id = ReceivedActivityRecord.build_id(routed.id_)
    assert dl.read(held_id) is not None

    def _fail(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("routing failed")

    monkeypatch.setattr(holding, "_route", _fail)
    with pytest.raises(RuntimeError, match="routing failed"):
        holding.rehydrate_deferred(routed.id_)

    assert dl.read(held_id) is None


# ---------------------------------------------------------------------------
# The routed copy holds what the parser produced (MV-11-005, ADR-0224)
# ---------------------------------------------------------------------------
#
# Each drives a raw body through ``parse_activity`` — the only door inbound
# data enters by — and asserts that routing hands on the parsed object, and
# writes nothing.

_PUBLISHED = "2026-03-04T05:06:07+00:00"


def _parsed_announce(inline: dict[str, Any]) -> as_Announce:
    activity = parse_activity(_announce_body(inline))
    assert isinstance(activity, as_Announce)
    return activity


def _announce_body(inline: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Announce",
        "id": "https://example.org/activities/announce-1",
        "actor": _ACTOR_URI,
        "published": _PUBLISHED,
        "object": inline,
    }


def _routed_parsed(
    datalayer: SqliteDataLayer, activity: as_Announce
) -> as_TransitiveActivity:
    routed = InboxHolding(datalayer).rehydrate_parsed(activity)
    assert isinstance(routed, as_TransitiveActivity)
    return routed


@pytest.mark.spec("MV-11-005", "IO-03-004")
def test_the_routed_case_is_the_parsed_inline_case(
    datalayer: SqliteDataLayer,
) -> None:
    """A full inline case is routed as the ``VulnerabilityCase`` parsed."""
    activity = _parsed_announce(
        {
            **INBOUND_CASE_OWNERSHIP,
            "type": "VulnerabilityCase",
            "published": _PUBLISHED,
            "id": "urn:uuid:case-parsed-001",
            "name": "Parsed Case",
        }
    )

    routed = _routed_parsed(datalayer, activity)

    assert type(routed.object_) is as_VulnerabilityCase
    assert routed.object_ == activity.object_
    assert datalayer.read("urn:uuid:case-parsed-001") is None


@pytest.mark.spec("IO-03-004", "EMB-18-003")
def test_an_inline_embargo_a_case_names_is_routed_and_not_stored(
    datalayer: SqliteDataLayer,
) -> None:
    """The embargo a case carries is routed with it, and nothing is written.

    The handler that saves the case stores the embargo first (EMB-18-003);
    receipt writes neither (CLP-10-038).
    """
    case_id = "urn:uuid:case-embargo-001"
    embargo_id = f"{case_id}/embargo_events/e1"
    activity = _parsed_announce(
        {
            **INBOUND_CASE_OWNERSHIP,
            "type": "VulnerabilityCase",
            "published": _PUBLISHED,
            "id": case_id,
            "name": "Embargoed Case",
            "embargoRegister": [
                {
                    "type": "EmbargoEvent",
                    "published": _PUBLISHED,
                    "id": embargo_id,
                    "context": case_id,
                    "startTime": _PUBLISHED,
                    "endTime": "2099-01-01T00:00:00+00:00",
                    "status": "ACTIVE",
                }
            ],
        }
    )

    routed = _routed_parsed(datalayer, activity)

    case = routed.object_
    assert isinstance(case, as_VulnerabilityCase)
    register = case.embargo_register
    assert [getattr(e, "id_", e) for e in register] == [embargo_id]
    assert isinstance(register[0], EmbargoEvent)
    assert datalayer.read(embargo_id) is None
    assert datalayer.read(case_id) is None


@pytest.mark.spec("AKM-03-004")
def test_a_case_reference_is_routed_as_it_arrived(
    datalayer: SqliteDataLayer,
) -> None:
    """A Join's case reference names a case, and stays a reference (ADR-0165)."""
    case_id = "urn:uuid:case-reference-001"
    activity = parse_activity(
        {
            "type": "Join",
            "id": "https://example.org/activities/join-1",
            "actor": _ACTOR_URI,
            "published": _PUBLISHED,
            "object": {"id": case_id, "type": "VulnerabilityCase"},
        }
    )
    assert is_case_reference(getattr(activity, "object_", None))

    routed: Any = InboxHolding(datalayer).rehydrate_parsed(activity)

    assert is_case_reference(routed.object_)
    assert sum(datalayer.count_all().values()) == 0


@pytest.mark.spec("MV-10-002")
def test_a_case_stub_never_reaches_routing_as_an_object() -> None:
    """A case stub as an activity's ``object`` is refused at the parse.

    A stub sits only as the preview of a stub Invite's case reference
    (MV-10-002, ADR-0205), so no stub is ever routed as an object (#5770).
    """
    with pytest.raises(VultronParseValidationError, match="MV-10-002"):
        _parsed_announce(
            {
                "type": "CasePreview",
                "attributedTo": "https://example.org/actors/vendor",
                "id": "urn:uuid:case-stub-001",
                "summary": "Security issue — details shared after acceptance",
            }
        )


@pytest.mark.spec("MV-11-005")
@pytest.mark.spec("MV-11-003")
def test_the_routed_case_keeps_its_class_after_a_set_aside_key(
    datalayer: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """A set-aside foreign key does not demote the routed class (#3922).

    The parse edge sets the key aside; routing hands on the parsed case, which
    carries no trace of the key, and the key survives only in the received
    evidence (VM-08-002).
    """
    import logging

    activity = _parsed_announce(
        {
            **INBOUND_CASE_OWNERSHIP,
            "type": "VulnerabilityCase",
            "published": _PUBLISHED,
            "id": "urn:uuid:case-foreign-001",
            "name": "Case With A Foreign Key",
            "fooBar": 1,
        }
    )

    with caplog.at_level(logging.DEBUG):
        routed = _routed_parsed(datalayer, activity)

    assert type(routed.object_) is as_VulnerabilityCase
    assert "fooBar" not in routed.object_.model_dump(by_alias=True)
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    evidence = activity.received_evidence
    assert evidence is not None
    assert evidence["object"]["fooBar"] == 1


@pytest.mark.spec("VM-06-008", "VM-06-013")
def test_an_inline_object_of_a_core_only_name_is_routed_as_no_core_class(
    datalayer: SqliteDataLayer,
) -> None:
    """Routing makes no core object of an inline ``{"type": "CoreActor"}``.

    ``CoreActor`` is registered only in the core map (ISSUE-3565).  The
    routed object stays the generic object the parse produced, and nothing
    is written.
    """
    activity: Any = _parsed_announce(
        {"id": "urn:uuid:core-only-store", "type": "CoreActor"}
    )

    routed = _routed_parsed(datalayer, activity)

    assert type(routed.object_) is type(activity.object_)
    assert getattr(routed.object_, "type_", None) == "CoreActor"
    assert datalayer.read("urn:uuid:core-only-store") is None


def test_routing_leaves_the_parsed_activity_and_its_evidence_as_they_were(
    datalayer: SqliteDataLayer,
) -> None:
    """The routed copy is a copy: the parse keeps its evidence, the copy none."""
    activity: Any = parse_activity(_add_note_body())

    routed: Any = InboxHolding(datalayer).rehydrate_parsed(activity)

    assert routed is not activity
    assert routed.object_ is not activity.object_
    assert activity.received_evidence_json is not None
    assert routed.received_evidence_json is None
    assert routed.verified_proofs == ()


@pytest.mark.spec("IO-03-004", "DL-06-006")
def test_deferring_an_activity_with_no_inline_object_holds_it_alone(
    dl: SqliteDataLayer,
) -> None:
    holding = InboxHolding(dl)
    queue = FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding)
    note = make(
        as_Note, id_=_NOTE_ID, content="by reference", context=_CASE_ID
    )
    activity = add_note_to_case_activity(
        note,
        target=_CASE_ID,
        context=_CASE_ID,
        actor=_SENDER_ID,
        to=[_RECEIVER_ID],
        at=authored_at(),
    )
    body = signed_body(
        {
            **activity.model_dump(
                mode="json", by_alias=True, exclude_none=True
            ),
            "object": _NOTE_ID,
        }
    )
    routed = _routed(dl, body, holding=holding)

    queue.queue(activity_id=routed.id_, case_id=_CASE_ID, at=now_utc())

    held = dl.read(ReceivedActivityRecord.build_id(routed.id_))
    assert isinstance(held, ReceivedActivityRecord)
    assert held.replay_owed
    replayed = StoredActivityIngressAdapter(dl=dl, holding=holding).parse(
        routed.id_
    )
    assert replayed is not None
    assert getattr(replayed, "object_", None) == _NOTE_ID


@pytest.mark.spec("DL-06-006")
def test_replaying_an_activity_nothing_holds_finds_nothing(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """With no record, nothing under the sender's id is read in its place."""
    with caplog.at_level(logging.WARNING):
        assert (
            InboxHolding(dl).rehydrate_deferred("urn:uuid:never-held") is None
        )
    assert "urn:uuid:never-held" in caplog.text


@pytest.mark.spec("IE-10-001", "DL-06-006")
def test_a_redelivery_nothing_holds_routes_no_held_copy(
    dl: SqliteDataLayer,
) -> None:
    """With no record of the id, neither redelivery route has a held copy
    to route in the delivery's place."""
    holding = InboxHolding(dl)

    assert holding.rehydrate_held("urn:uuid:never-held") is None
    assert holding.rehydrate_archived("urn:uuid:never-held") is None


@pytest.mark.spec("CLP-10-018", "IE-10-001")
def test_a_receipt_stub_has_no_archived_copy_to_route(
    dl: SqliteDataLayer,
) -> None:
    """A refusal gave the body up, so there is no archived copy to route."""
    from vultron.core.services.received_activity import (
        held_received_record,
    )

    parsed = parse_activity(_add_note_body())
    holding = InboxHolding(dl)
    holding.rehydrate_parsed(parsed)
    holding.hold_for_replay(parsed.id_, received_at=now_utc())
    record = held_received_record(dl, parsed.id_)
    assert record is not None
    dl.save(
        record.model_copy(
            update={
                "received_body": None,
                "body_hash": "0" * 64,
                "refusal_reason": "refused",
                "replay_owed": False,
            }
        )
    )

    assert holding.rehydrate_archived(parsed.id_) is None


@pytest.mark.spec("VM-08-002", "VM-08-010")
def test_a_routing_copy_given_no_evidence_carries_none() -> None:
    """With no evidence to carry, the routing copy is left with none and no
    proofs, so it is never taken for a delivery (VM-08-010)."""
    from vultron.adapters.inbox_holding import carry_received_evidence

    copy = parse_activity(_add_note_body()).unsealed_copy()

    carried = carry_received_evidence(copy, None, ())

    assert carried is copy
    assert carried.received_evidence_json is None
    assert tuple(carried.verified_proofs) == ()


@pytest.mark.spec("DL-06-006")
def test_a_row_under_the_senders_id_is_not_replayed(
    dl: SqliteDataLayer,
) -> None:
    """A row of the activity's type under its id is never the held copy."""
    parsed = parse_activity(_add_note_body())
    dl.create(parsed)

    assert InboxHolding(dl).rehydrate_deferred(parsed.id_) is None


@pytest.mark.spec("IO-03-004", "IE-10-001")
def test_a_redelivery_of_a_deferred_activity_is_not_held_again(
    dl: SqliteDataLayer,
) -> None:
    """The held body is kept; the redelivered one is not held again.

    A redelivery is the same body (IE-10-002 refuses a different one), so
    the record written by the first delivery is the one kept.
    """
    holding = InboxHolding(dl)
    first = _add_note_body(content="first")
    routed = _routed(dl, first, holding=holding)
    assert holding.hold_for_replay(routed.id_, received_at=now_utc())
    held_before = holding.held(routed.id_)

    again = InboxHolding(dl)
    _routed(dl, json.loads(json.dumps(first)), holding=again)

    assert again.hold_for_replay(routed.id_, received_at=now_utc()) is False
    held = holding.held(routed.id_)
    assert held == held_before
    assert held is not None
    assert json.loads(sealed_body_of(held)) == first


@pytest.mark.spec("IO-03-004", "CBT-03-003")
def test_a_released_activity_queued_again_is_held_as_first_held(
    dl: SqliteDataLayer,
) -> None:
    """A replay deferred again keeps the body it was first held with."""
    holding = InboxHolding(dl)
    body = _add_note_body()
    routed = _routed(dl, body, holding=holding)
    assert holding.hold_for_replay(routed.id_, received_at=now_utc())

    replaying = InboxHolding(dl)
    assert replaying.rehydrate_deferred(routed.id_) is not None
    assert replaying.held(routed.id_) is None
    assert replaying.hold_for_replay(routed.id_, received_at=now_utc())

    held = replaying.held(routed.id_)
    assert held is not None
    assert json.loads(sealed_body_of(held)) == body


@pytest.mark.spec("VM-08-002", "DL-06-006", "ARCH-15-001")
def test_an_activity_with_no_sealed_body_cannot_be_held(
    dl: SqliteDataLayer,
) -> None:
    """A deferred record holds only a sealed body, and every delivery is
    sealed at its parse, so an unsealed one is a wiring fault (#5019)."""
    parsed = parse_activity(_add_note_body())
    built = parsed.model_copy(deep=True)
    built._received_evidence = None
    holding = InboxHolding(dl)
    holding.rehydrate_parsed(built)

    with pytest.raises(VultronWiringError, match="no sealed body"):
        holding.hold_for_replay(built.id_, received_at=now_utc())
    assert holding.held(built.id_) is None
    assert sum(dl.count_all().values()) == 0, "nothing is written"


@pytest.mark.spec("DL-06-006")
def test_holding_what_was_never_routed_is_a_wiring_fault(
    dl: SqliteDataLayer,
) -> None:
    """A queue port with its own holding would queue an id holding nothing."""
    holding = InboxHolding(dl)

    assert holding.can_hold("urn:uuid:x") is False
    with pytest.raises(VultronWiringError, match="share one"):
        holding.hold_for_replay("urn:uuid:x", received_at=now_utc())
    assert sum(dl.count_all().values()) == 0


@pytest.mark.spec("DL-06-006")
def test_hold_again_holds_only_what_this_holding_released(
    dl: SqliteDataLayer,
) -> None:
    """A re-queue holds the released record again, and is a no-op for an id
    this holding never routed."""
    parsed = parse_activity(_add_note_body())
    holder = InboxHolding(dl)
    holder.rehydrate_parsed(parsed)
    holder.hold_for_replay(parsed.id_, received_at=now_utc())
    holding = InboxHolding(dl)

    assert holding.hold_again(parsed.id_, received_at=now_utc()) is False
    assert holding.rehydrate_deferred(parsed.id_) is not None
    assert holding.held(parsed.id_) is None, "precondition: released"

    assert holding.hold_again(parsed.id_, received_at=now_utc()) is True
    assert holding.held(parsed.id_) is not None


@pytest.mark.spec("DL-06-006", "CBT-03-001")
def test_a_failed_hold_queues_nothing(dl: SqliteDataLayer) -> None:
    """The record is held before the id is queued, so a hold that raises
    leaves no queued id with nothing behind it."""
    queue = FastAPIQueuePort(
        dl=dl,
        actor_dl=dl,
        holding=InboxHolding(dl),
    )

    with pytest.raises(VultronWiringError):
        queue.queue(
            activity_id="urn:uuid:unstaged", case_id=_CASE_ID, at=now_utc()
        )

    assert dl.read(VultronPendingCaseInbox.build_id(_CASE_ID)) is None
