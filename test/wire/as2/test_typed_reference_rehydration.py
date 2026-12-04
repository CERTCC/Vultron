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
"""A typed reference is never read as the object (MV-10-011, ADR-0198).

Rehydration puts the object the receiver holds in a reference's place, or
reduces a reference to an object it does not hold to its bare id, so the inbox
fetches the object before any handler reads it (AKM-05-007).  A stored
reference reads back as one, never as a hollow object of its type.
"""

import logging
from datetime import UTC, datetime
from typing import Any

import pytest

from test.support.case_manager import (
    CASE_MANAGER_ID,
    make_case_with_case_manager,
)
from test.support.objects import make
from test.support.received import TEST_SENDER_POSITION
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.db_record import (
    object_to_record,
    record_to_object,
)
from vultron.core.models.case_participant.participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events import MessageSemantics
from vultron.core.models.note import VultronNote
from vultron.semantic_registry import find_matching_semantics
from vultron.wire.as2.extractor._pattern import bare_object_id
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.rehydration import (
    MAX_REHYDRATION_DEPTH,
    rehydrate,
    resolve_received_references,
)
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)

_PUBLISHED = "2026-10-26T12:00:00Z"
_RECEIVER = "https://example.org/actors/vendor"


def _remove(case_id: str, reference: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Remove",
        "id": "https://example.org/activities/remove-1",
        "published": _PUBLISHED,
        "actor": CASE_MANAGER_ID,
        "object": reference,
        "target": case_id,
        "context": case_id,
        "ledgerPosition": TEST_SENDER_POSITION.model_dump(by_alias=True),
    }


def _undo(inner: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Undo",
        "id": "https://example.org/activities/undo-1",
        "published": _PUBLISHED,
        "actor": CASE_MANAGER_ID,
        "object": inner,
        "ledgerPosition": TEST_SENDER_POSITION.model_dump(by_alias=True),
    }


@pytest.fixture
def held() -> tuple[SqliteDataLayer, str, CaseParticipant]:
    """A receiver's store holding a case and its one participant."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)
    case = make_case_with_case_manager(dl)
    (participant_id,) = case.case_participants
    assert isinstance(participant_id, str)
    participant = dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    return dl, case.id_, participant


@pytest.mark.spec("MV-10-011")
def test_a_reference_to_a_held_object_is_replaced_by_it(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
) -> None:
    dl, case_id, participant = held
    activity = parse_activity(
        _remove(case_id, {"id": participant.id_, "type": "CaseParticipant"})
    )

    rehydrated = rehydrate(activity, dl=dl)

    assert isinstance(rehydrated, as_TransitiveActivity)
    assert isinstance(rehydrated.object_, CaseParticipant)
    assert rehydrated.object_.case_roles == participant.case_roles


@pytest.mark.spec("MV-10-011")
@pytest.mark.spec("AKM-05-007")
def test_a_reference_to_an_object_not_held_goes_on_as_its_bare_id(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
) -> None:
    dl, case_id, _ = held
    missing = "https://example.org/participants/not-held"
    activity = parse_activity(
        _remove(case_id, {"id": missing, "type": "CaseParticipant"})
    )

    rehydrated = rehydrate(activity, dl=dl)

    assert isinstance(rehydrated, as_TransitiveActivity)
    assert rehydrated.object_ == missing
    assert bare_object_id(rehydrated) == missing


@pytest.mark.spec("MV-10-011")
def test_a_reference_to_an_object_of_another_type_is_not_read_as_it(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A held object that is not the type the reference names is not the
    object it names: the reference goes on as its bare id."""
    dl, case_id, participant = held
    activity = parse_activity(
        _remove(case_id, {"id": participant.id_, "type": "EmbargoEvent"})
    )

    with caplog.at_level(logging.WARNING):
        rehydrated = rehydrate(activity, dl=dl)

    assert isinstance(rehydrated, as_TransitiveActivity)
    assert rehydrated.object_ == participant.id_
    assert any(
        "MV-10-011" in r.getMessage() and participant.id_ in r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING
    )


@pytest.mark.spec("MV-10-011")
@pytest.mark.spec("VAM-01-009")
def test_a_nested_reference_not_held_ends_the_chain_as_its_bare_id(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
) -> None:
    dl, case_id, _ = held
    missing = "https://example.org/participants/not-held"
    activity = parse_activity(
        _undo(_remove(case_id, {"id": missing, "type": "CaseParticipant"}))
    )

    rehydrated = rehydrate(activity, dl=dl)

    assert isinstance(rehydrated, as_TransitiveActivity)
    assert bare_object_id(rehydrated) == missing
    inner = rehydrated.object_
    assert isinstance(inner, as_TransitiveActivity)
    assert inner.object_ == missing


@pytest.mark.spec("MV-10-011")
def test_a_stored_reference_reads_back_as_a_reference(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
) -> None:
    """A reference kept inline in a stored activity is never rebuilt as a
    hollow object of its type, with that class's defaults (#5265)."""
    _, case_id, _ = held
    reference = {
        "id": "https://example.org/participants/p1",
        "type": "CaseParticipant",
    }
    activity = parse_activity(_undo(_remove(case_id, reference)))

    read_back = record_to_object(object_to_record(activity))

    inner = getattr(read_back, "object_", None)
    assert isinstance(inner, as_TransitiveActivity)
    assert isinstance(inner.object_, as_TypedReference)
    assert inner.object_.id_ == reference["id"]


@pytest.mark.spec("MV-10-011")
def test_a_reference_to_a_held_note_is_replaced_by_it(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The store holds the core note while the reference resolves the wire
    class, so the held object's own ``type`` decides (no spurious refusal)."""
    dl, case_id, _ = held
    note = make(VultronNote, content="the vendor confirmed", context=case_id)
    dl.create(note)
    activity = parse_activity(
        _remove(case_id, {"id": note.id_, "type": "Note"})
    )

    with caplog.at_level(logging.WARNING):
        rehydrated = rehydrate(activity, dl=dl)

    assert isinstance(rehydrated, as_TransitiveActivity)
    # Read as a bare id's held note is: cast to the wire note, content kept.
    assert not isinstance(rehydrated.object_, as_TypedReference)
    assert getattr(rehydrated.object_, "content", None) == note.content
    assert not [r for r in caplog.records if "MV-10-011" in r.getMessage()]


@pytest.mark.spec("MV-10-011")
def test_a_reference_by_base_type_to_a_held_subtype_is_replaced_by_it(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A held core ``EmbargoEvent`` answers an ``{id, type: Event}`` reference.

    The core class does not subclass the wire ``as_Event``, but it is an AS2
    subtype of ``Event`` (ADR-0201), so rehydration reads the held embargo
    for the reference, not refuse it as another type (MV-10-011).  Before
    rehydration the reference names only an ``Event``, which no embargo
    pattern matches (ADR-0201): the receiver must read the object first.
    """
    dl, case_id, _ = held
    embargo = make(
        EmbargoEvent,
        context=case_id,
        end_time=datetime(2026, 12, 1, tzinfo=UTC),
    )
    dl.create(embargo)
    activity = parse_activity(
        {
            "type": "Invite",
            "id": "https://example.org/activities/invite-1",
            "published": _PUBLISHED,
            "actor": CASE_MANAGER_ID,
            "object": {"id": embargo.id_, "type": "Event"},
            "target": case_id,
            "context": case_id,
        }
    )
    assert (
        find_matching_semantics(activity)
        == MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    )

    with caplog.at_level(logging.WARNING):
        rehydrated = rehydrate(activity, dl=dl)

    assert isinstance(rehydrated, as_TransitiveActivity)
    assert isinstance(rehydrated.object_, EmbargoEvent)
    assert rehydrated.object_.id_ == embargo.id_
    assert (
        find_matching_semantics(rehydrated)
        == MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    )
    assert not [r for r in caplog.records if "MV-10-011" in r.getMessage()]


# ---------------------------------------------------------------------------
# resolve_received_references: references resolved, inline objects as sent
# (ADR-0224)
# ---------------------------------------------------------------------------


@pytest.mark.spec("MV-10-011", "IO-03-008")
@pytest.mark.parametrize(
    ("type_", "held_in_place"),
    [("CaseParticipant", True), ("EmbargoEvent", False)],
)
def test_a_received_typed_reference_is_resolved_only_to_its_named_type(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
    type_: str,
    held_in_place: bool,
) -> None:
    """Nested in an inline activity, a reference takes the held object only
    when it is of the type the reference names; otherwise its bare id."""
    dl, case_id, participant = held
    activity = parse_activity(
        _undo(_remove(case_id, {"id": participant.id_, "type": type_}))
    )

    routed = resolve_received_references(activity, dl)

    assert isinstance(routed, as_TransitiveActivity)
    inner = routed.object_
    assert isinstance(inner, as_TransitiveActivity)
    if held_in_place:
        assert isinstance(inner.object_, CaseParticipant)
    else:
        assert inner.object_ == participant.id_
    assert isinstance(activity, as_TransitiveActivity)
    assert isinstance(activity.object_, as_TransitiveActivity)
    assert isinstance(activity.object_.object_, as_TypedReference), (
        "the parsed activity is left as it arrived"
    )


@pytest.mark.spec("IO-03-008")
def test_a_received_inline_object_is_kept_over_the_held_one(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
) -> None:
    """An inline object under a held id stays as sent, nested or not."""
    dl, case_id, participant = held
    carried = participant.model_dump(mode="json", by_alias=True)
    carried["name"] = "as the sender sent it"
    activity = parse_activity(_undo(_remove(case_id, carried)))

    routed = resolve_received_references(activity, dl)

    assert isinstance(routed, as_TransitiveActivity)
    inner = routed.object_
    assert isinstance(inner, as_TransitiveActivity)
    assert getattr(inner.object_, "name", None) == "as the sender sent it"
    assert getattr(dl.read(participant.id_), "name", None) != (
        "as the sender sent it"
    )


@pytest.mark.spec("IO-03-008")
def test_received_references_nested_too_deep_are_refused(
    held: tuple[SqliteDataLayer, str, CaseParticipant],
) -> None:
    dl, case_id, participant = held
    body = _remove(case_id, {"id": participant.id_, "type": "CaseParticipant"})
    for _ in range(MAX_REHYDRATION_DEPTH + 1):
        body = _undo(body)
    activity = parse_activity(body)

    with pytest.raises(RecursionError):
        resolve_received_references(activity, dl)
