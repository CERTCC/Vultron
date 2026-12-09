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

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from test.support.act_clock import ACT_AT
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import register
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make, with_times
from vultron.adapters.driven.db_record import (
    Record,
    object_to_record,
    record_to_object,
)
from vultron.adapters.driven.db_record.codec import (
    _dehydrate_data,
    _rekey_wire_identity,
)
from vultron.adapters.driven.db_record.ref_fields import (
    _KEEP_INLINE_NESTED_TYPES,
    _inline_required_refs,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_proposal import CaseProposal
from vultron.core.models.case_reference import (
    CaseReference,
    CaseReferenceVisibility,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronValidationError,
)
from vultron.wire.as2.enums import (
    as_IntransitiveActivityType,
    as_TransitiveActivityType,
)
from vultron.wire.as2.factories import rm_submit_report_activity
from vultron.wire.as2.vocab.base.base import as_Base
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
    as_Offer,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note


# Fixtures for reused test objects
@pytest.fixture
def sample_record() -> Record:
    return Record(id_="123", type_="TestType", data_={"key": "value"})


@pytest.fixture
def base_object() -> as_Base:
    from vultron.wire.as2.vocab.base.base import as_Base

    return as_Base(id_="test-id", type_="BaseObject", name="Test Object")


@pytest.fixture
def note_object() -> as_Note:
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    return make(as_Note, content="Test Content")


# Tests (atomic and with descriptive names)
def test_record_has_id_type_and_data_attributes(sample_record: Record) -> None:
    assert sample_record.id_ == "123"
    assert sample_record.type_ == "TestType"
    assert sample_record.data_ == {"key": "value"}


def test_object_to_record_preserves_id_type_and_data_for_base_object(
    base_object: as_Base,
) -> None:
    record = object_to_record(base_object)
    assert record.id_ == base_object.id_
    assert record.type_ == base_object.type_
    # data_ carries wire-facing identity keys (ARCH-23-005)
    assert record.data_["id"] == base_object.id_
    assert record.data_["type"] == base_object.type_
    assert "id_" not in record.data_
    assert "type_" not in record.data_


def test_object_to_record_returns_Record_for_note_object(
    note_object: as_Note,
) -> None:
    record = object_to_record(note_object)
    assert isinstance(record, Record)


def test_record_to_object_reconstructs_note_and_preserves_id_type_and_data(
    note_object: as_Note,
) -> None:
    record = object_to_record(note_object)
    reconstructed = cast(Any, record_to_object(record))
    # ensure type and class are preserved
    assert reconstructed.id_ == note_object.id_
    assert reconstructed.type_ == note_object.type_
    # ensure content/fields are preserved via model dump
    assert reconstructed.model_dump() == note_object.model_dump()


# --- _dehydrate_data unit tests ---


def test_dehydrate_data_replaces_object_ref_field_with_id_string() -> None:
    """A qualifying field (``object_``) with a non-empty id_ is collapsed."""
    nested_id = "urn:uuid:abc123"
    data = {
        "id_": "urn:uuid:parent",
        "object_": {"id_": nested_id, "type_": "Note", "content": "hi"},
    }
    result = _dehydrate_data(data)
    assert result["object_"] == nested_id


def test_dehydrate_data_leaves_top_level_id_unchanged() -> None:
    """The top-level id_ of the record is never collapsed."""
    parent_id = "urn:uuid:parent"
    data = {"id_": parent_id, "type_": "Note"}
    result = _dehydrate_data(data)
    assert result["id_"] == parent_id


def test_dehydrate_data_leaves_string_values_unchanged() -> None:
    """Non-dict values (including actor strings) are passed through as-is."""
    data = {"id_": "urn:uuid:x", "actor": "https://example.org/alice"}
    result = _dehydrate_data(data)
    assert result["actor"] == "https://example.org/alice"


def test_dehydrate_data_leaves_none_values_unchanged() -> None:
    """None values on qualifying fields are passed through unchanged."""
    data = {"id_": "urn:uuid:x", "target": None}
    result = _dehydrate_data(data)
    assert result["target"] is None


def test_dehydrate_data_does_not_collapse_list_items() -> None:
    """Lists (e.g. embedded sub-objects) are always passed through unchanged."""
    id1 = "urn:uuid:item1"
    id2 = "urn:uuid:item2"
    data = {
        "id_": "urn:uuid:parent",
        "items": [
            {"id_": id1, "type_": "Note"},
            {"id_": id2, "type_": "Note"},
            "plain-string",
        ],
    }
    result = _dehydrate_data(data)
    # List is preserved entirely — items must not be collapsed to ID strings.
    assert result["items"] == [
        {"id_": id1, "type_": "Note"},
        {"id_": id2, "type_": "Note"},
        "plain-string",
    ]


def test_dehydrate_data_leaves_non_ref_field_dict_intact() -> None:
    """A nested dict on a non-reference field (e.g. ``inbox``) is not touched."""
    inbox_id = "urn:uuid:inbox1"
    data = {
        "id_": "urn:uuid:parent",
        "inbox": {"id_": inbox_id, "type_": "OrderedCollection"},
    }
    result = _dehydrate_data(data)
    # ``inbox`` is not a generic object-reference field; it must remain a dict.
    assert isinstance(result["inbox"], dict)
    assert result["inbox"]["id_"] == inbox_id


def test_dehydrate_data_leaves_dict_without_id_intact() -> None:
    """A nested dict without an id_ key is left as-is (not collapsed)."""
    data = {
        "id_": "urn:uuid:parent",
        "object_": {"type_": "Note"},
    }
    result = _dehydrate_data(data)
    assert isinstance(result["object_"], dict)


def test_dehydrate_data_ignores_empty_string_id() -> None:
    """A qualifying field whose id_ is an empty string is not collapsed."""
    data = {
        "id_": "urn:uuid:parent",
        "object_": {"id_": "", "type_": "Note"},
    }
    result = _dehydrate_data(data)
    assert isinstance(result["object_"], dict)


def test_dehydrate_data_dehydrates_all_object_ref_fields() -> None:
    """Every generic Activity object-reference field is a dehydration candidate."""
    from vultron.adapters.driven.db_record.ref_fields import (
        _activity_object_ref_properties,
    )

    obj_id = "urn:uuid:obj"
    for field_name in _activity_object_ref_properties():
        data = {
            "id_": "urn:uuid:parent",
            field_name: {"id_": obj_id, "type_": "Note"},
        }
        result = _dehydrate_data(data)
        assert result[field_name] == obj_id, (
            f"Expected {field_name!r} to be dehydrated to ID string"
        )


# --- object_to_record dehydration integration tests ---


def test_object_to_record_stores_nested_object_as_id_reference() -> None:
    """An activity with a nested object stores only the nested object's ID."""
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Test CVE",
        content="Details of the vulnerability",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    record = object_to_record(offer)
    stored_object_field = record.data_.get("object_")

    # The nested report must be stored as a plain ID string, not a full dict.
    assert isinstance(stored_object_field, str)
    assert stored_object_field == report.id_


def test_object_to_record_nested_report_not_duplicated_in_offer_data() -> None:
    """The stored offer data must not contain a full copy of the nested report."""
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Another CVE",
        content="More vulnerability details",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    record = object_to_record(offer)

    # Ensure the report's content field does NOT appear inside the stored
    # offer's data, confirming no inline copy is stored.
    import json

    serialised = json.dumps(record.data_)
    assert report.content is not None
    assert report.content not in serialised


# ---------------------------------------------------------------------------
# Wire/core shape guard on the write path (issue #2232)
# ---------------------------------------------------------------------------


def test_already_exists_and_validation_error_are_disjoint_types() -> None:
    """Neither duplicate-row nor projection-failure may catch the other.

    Guards the invariant the swallowing call sites depend on.  Both are
    ``ValueError`` subclasses so that older callers and Pydantic respectively
    keep working, which means subclassing is the only thing standing between
    "already stored" and "never stored, silently".
    """
    assert issubclass(VultronAlreadyExistsError, ValueError)
    assert issubclass(VultronValidationError, ValueError)
    assert not issubclass(VultronValidationError, VultronAlreadyExistsError)
    assert not issubclass(VultronAlreadyExistsError, VultronValidationError)


def test_object_to_record_still_accepts_wire_activities() -> None:
    """Activities have no core counterpart, so they must remain persistable."""
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="CVE-2232",
        content="details",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    record = object_to_record(offer)
    assert record.type_ == "Offer"


# ---------------------------------------------------------------------------
# _KEEP_INLINE_NESTED_TYPES derivation guard (issue #2218)
# ---------------------------------------------------------------------------


def test_keep_inline_nested_types_contains_all_transitive_activity_values() -> (
    None
):
    """_KEEP_INLINE_NESTED_TYPES must cover every as_TransitiveActivityType value."""
    for member in as_TransitiveActivityType:
        assert member.value in _KEEP_INLINE_NESTED_TYPES, (
            f"as_TransitiveActivityType.{member.name} ({member.value!r}) "
            "is missing from _KEEP_INLINE_NESTED_TYPES"
        )


def test_keep_inline_nested_types_contains_all_intransitive_activity_values() -> (
    None
):
    """_KEEP_INLINE_NESTED_TYPES must cover every as_IntransitiveActivityType value."""
    for member in as_IntransitiveActivityType:
        assert member.value in _KEEP_INLINE_NESTED_TYPES, (
            f"as_IntransitiveActivityType.{member.name} ({member.value!r}) "
            "is missing from _KEEP_INLINE_NESTED_TYPES"
        )


def test_keep_inline_nested_types_contains_case_ledger_entry() -> None:
    """_KEEP_INLINE_NESTED_TYPES must include the Vultron-specific CaseLedgerEntry."""
    assert "CaseLedgerEntry" in _KEEP_INLINE_NESTED_TYPES


def test_keep_inline_nested_types_matches_enum_union_exactly() -> None:
    """_KEEP_INLINE_NESTED_TYPES is both activity enums plus ``CaseLedgerEntry``.

    ``CaseLedgerEntry`` has no record of its own to be read back from.  The
    case's preview needs no entry: it travels only inside the typed reference
    that carries it, which dehydration keeps whole (ADR-0205).
    """
    expected = (
        frozenset(e.value for e in as_TransitiveActivityType)
        | frozenset(e.value for e in as_IntransitiveActivityType)
        | {"CaseLedgerEntry"}
    )
    assert expected == _KEEP_INLINE_NESTED_TYPES


# ---------------------------------------------------------------------------
# Round-trip normalization tests for the 8 types migrated in #2401 (DL-05-005)
# ---------------------------------------------------------------------------

_CASE_ID_2401 = "urn:uuid:case-2401-0000-0000-000000000000"
_LOG_OBJ_ID_2401 = "urn:uuid:logobj-2401-0000-000000000000"
_ACTOR_ID_2401 = "https://example.org/actors/finder-2401"


def _make_wire_vulnerability_report() -> VulnerabilityReport:
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    return make(
        as_VulnerabilityReport,
        name="CVE-2401-0001",
        content="details",
        attributed_to=_ACTOR_ID_2401,
    )


def _make_wire_vulnerability_case() -> VulnerabilityCase:
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    return make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="Case-2401"
    )


def _make_wire_embargo_event() -> EmbargoEvent:
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    return make(
        as_EmbargoEvent, context=_CASE_ID_2401, end_time=days_from_now(45)
    )


def _make_wire_case_status() -> CaseStatus:
    from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus

    return make(as_CaseStatus, context=_CASE_ID_2401)


def _make_wire_case_ledger_entry() -> CaseLedgerEntry:
    from vultron.wire.as2.vocab.objects.case_ledger_entry import (
        as_CaseLedgerEntry,
    )

    return make(
        as_CaseLedgerEntry,
        context=_CASE_ID_2401,
        log_object_id=_LOG_OBJ_ID_2401,
        semantic_type="RS",
        received_at=ACT_AT,
        published=ACT_AT,
    )


def _make_wire_case_reference() -> CaseReference:
    from vultron.wire.as2.vocab.objects.case_reference import as_CaseReference

    return make(
        as_CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        url={"href": "https://example.org/cases/ext-case-2401"},
    )


def _make_wire_embargo_policy() -> EmbargoPolicy:
    from datetime import timedelta

    from vultron.wire.as2.vocab.objects.embargo_policy import as_EmbargoPolicy

    return make(
        as_EmbargoPolicy,
        attributed_to=_ACTOR_ID_2401,
        preferred_duration=timedelta(days=90),
    )


def _make_wire_vulnerability_item() -> VulnerabilityItem:
    from vultron.wire.as2.vocab.objects.vulnerability_item import (
        as_VulnerabilityItem,
    )

    return make(
        as_VulnerabilityItem, ids=[VulnerabilityItemId.cve("CVE-2401-0001")]
    )


@pytest.mark.parametrize(
    ("make_wire_obj", "expected_type"),
    [
        (_make_wire_vulnerability_report, "VulnerabilityReport"),
        (_make_wire_vulnerability_case, "VulnerabilityCase"),
        (_make_wire_embargo_event, "EmbargoEvent"),
        (_make_wire_case_status, "CaseStatus"),
        (_make_wire_case_ledger_entry, "CaseLedgerEntry"),
        (_make_wire_case_reference, "CaseReference"),
        (_make_wire_embargo_policy, "EmbargoPolicy"),
        (_make_wire_vulnerability_item, "VulnerabilityItem"),
    ],
    ids=[
        "VulnerabilityReport",
        "VulnerabilityCase",
        "EmbargoEvent",
        "CaseStatus",
        "CaseLedgerEntry",
        "CaseReference",
        "EmbargoPolicy",
        "VulnerabilityItem",
    ],
)
def test_object_to_record_normalizes_migrated_wire_type(
    make_wire_obj: Callable[..., Any], expected_type: str
) -> None:
    """Wire instances of each type migrated in #2401 are stored in core shape.

    Regression for DL-05-005: these types were previously stored as-is in
    their wire shape, producing rows whose field names might not match what
    the core reader expected.  Each must now be stored with type_ equal to
    the core vocabulary entry name.
    """
    wire_obj = make_wire_obj()
    record = object_to_record(cast(Any, wire_obj))
    assert record.type_ == expected_type


def test_embargo_event_with_context_is_valid() -> None:
    """EmbargoEvent with context can be persisted.

    After ARCH-25-003 (ADR-0099), as_EmbargoEvent is an alias for the core
    EmbargoEvent class. EmbargoEvent.context is required (NonEmptyString).
    """
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    event = make(
        as_EmbargoEvent,
        context="urn:uuid:case-123",
        end_time=days_from_now(45),
    )
    assert event.context == "urn:uuid:case-123"

    record = object_to_record(cast(Any, event))
    assert record is not None


# ---------------------------------------------------------------------------
# CP-01-004: a ref field the model requires to be inline is never dehydrated
# ---------------------------------------------------------------------------


def _inline_proposal() -> CaseProposal:
    """An ``as_CaseProposal`` carrying its report inline, as CP-01-004 requires."""
    from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        id_="urn:uuid:rpt-cp01004-0000-0000-000000000001",
        name="CP-01-004-REPORT",
        content="the vulnerability being proposed for coordination",
        attributed_to="https://example.org/actors/finder-cp01004",
    )
    return make(
        as_CaseProposal,
        id_="urn:uuid:prop-cp01004-0000-0000-000000000001",
        attributed_to="https://example.org/actors/vendor-cp01004",
        object_=report,
        target="https://example.org/actors/case-actor-cp01004",
    )


def test_case_proposal_object_survives_storage_as_an_inline_report() -> None:
    """CP-01-004: storing a CaseProposal MUST NOT collapse its report to an id.

    Regression for #2482.  ``object_`` is a generic object-reference field, so it
    was dehydrated like any other reference — but CP-01-004 requires the report to be
    carried inline, and ingress stored only the *first* level of nesting, so the
    report had no record of its own to rehydrate from.  The by-ID re-read at
    delivery therefore handed the receiver a bare URI, and every consequence of
    the report (participant, ledger entries, signatory seed) degraded to a
    best-effort skip.  Nothing raised.
    """
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    proposal = _inline_proposal()
    record = object_to_record(cast(Any, proposal))

    stored = record.data_["object_"]
    assert isinstance(stored, dict), (
        "CP-01-004 requires the report inline; storage collapsed it to"
        f" {stored!r}, which no read can undo because the report was never"
        " given a record of its own"
    )
    report = proposal.object_
    assert isinstance(report, as_VulnerabilityReport)
    # data_ carries wire-facing identity keys (ARCH-23-005)
    assert stored["id"] == report.id_
    assert (
        stored["attributed_to"] == "https://example.org/actors/finder-cp01004"
    )


def test_case_proposal_round_trips_with_a_typed_report() -> None:
    """The report comes back typed, not as a dict or an id (#2482)."""
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    proposal = _inline_proposal()
    back = record_to_object(object_to_record(cast(Any, proposal)))
    restored = getattr(back, "object_", None)

    assert isinstance(restored, as_VulnerabilityReport), (
        f"expected a typed report on read-back, got {type(restored).__name__}"
    )
    assert restored.attributed_to == (
        "https://example.org/actors/finder-cp01004"
    ), (
        "the reporter must survive the round-trip — it is who becomes a participant"
    )
    assert restored.content == (
        "the vulnerability being proposed for coordination"
    )


def test_case_proposal_declares_object_as_an_inline_required_ref() -> None:
    """The invariant lives on the model, not in a storage-layer lookup table.

    ``_dehydrate_data`` consults this declaration, so a model that requires a
    ref inline says so once, next to the field, rather than being enumerated in
    the adapter that would otherwise collapse it.
    """
    from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal

    assert "object_" in as_CaseProposal.inline_required_refs


def _case_carrying_its_embargo() -> VulnerabilityCase:
    """An ``as_VulnerabilityCase`` with its ``active_embargo`` carried inline."""
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case_id = "urn:uuid:case-dl08000-0000-0000-000000000001"
    # ``context`` names the case the embargo is on; the core model requires it
    # (``EmbargoEvent.context: NonEmptyString``), so an embargo without one is
    # not a projectable domain object in the first place.
    embargo = make(
        as_EmbargoEvent,
        id_="urn:uuid:emb-dl08000-0000-0000-000000000001",
        summary="embargo carried with the case",
        context=case_id,
        end_time=days_from_now(45),
    )
    return make(
        as_VulnerabilityCase,
        id_=case_id,
        attributed_to="https://example.org/actors/case-actor-dl08",
        published=datetime(2026, 8, 24, tzinfo=UTC),
        embargo_register=register(active=embargo),
    )


def test_case_declares_active_embargo_as_an_inline_required_ref() -> None:
    """DL-08-002: the invariant is declared, not left to the annotation.

    ``as_EmbargoEventRef`` expands to include ``str``, so a flattened case
    type-checks and validates without complaint.  The declaration is the only
    machine-readable record that the object must be carried, and it is what the
    storage layer consults (DL-08-001).
    """
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    # The case's embargoes are its register entries (ADR-0122); each entry's
    # embargo is what must be carried inline.
    assert "embargo_register" in as_VulnerabilityCase.inline_required_refs


@pytest.mark.spec("AKM-02-004")
def test_case_active_embargo_survives_storage_as_an_inline_object() -> None:
    """AKM-02-004: storing a case MUST NOT collapse its embargo to an id.

    A recipient cannot dereference a URI it does not hold and no dereferencing
    mechanism is specified, so a bare id hands every replica a case pointing at
    an object it can never read — and the manager's own teardown then cannot
    announce itself, because ``terminate_embargo`` begins by reading the
    ``EmbargoEvent`` it is about.
    """
    case = _case_carrying_its_embargo()
    record = object_to_record(cast(Any, case))

    (stored,) = record.data_["embargo_register"]
    assert not isinstance(stored, str), (
        "AKM-02-004 requires the embargo inline; storage reduced it to"
        f" {stored!r}, which the receiver cannot resolve"
    )
    # data_ carries wire-facing identity keys (ARCH-23-005)
    assert stored["id"] == "urn:uuid:emb-dl08000-0000-0000-000000000001"


def test_case_carries_the_embargo_as_an_inline_object() -> None:
    """A case constructed with an inline EmbargoEvent keeps it as an object.

    After ARCH-25-003 (ADR-0099), as_VulnerabilityCase is an alias for the core
    VulnerabilityCase; there is no to_core() projection step.  The active_embargo
    field retains whatever type was set at construction — if an EmbargoEvent
    object was provided, it stays an object.
    """
    case = _case_carrying_its_embargo()

    assert not isinstance(case.active_embargo, str), (
        "active_embargo was reduced to an id; the declaration in"
        " inline_required_refs says it must be carried inline (DL-08-001)"
    )
    assert (
        case.active_embargo_id == "urn:uuid:emb-dl08000-0000-0000-000000000001"
    ), (
        "the id is still reachable via active_embargo_id when that is what is wanted"
    )


def test_case_refuses_a_bare_embargo_id() -> None:
    """The register holds each embargo whole, with its own status
    (ADR-0202), so a case naming one by bare id is refused."""
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    with pytest.raises(ValueError, match="embargo_register"):
        make(
            as_VulnerabilityCase,
            id_="urn:uuid:case-dl08001-0000-0000-000000000001",
            attributed_to="https://example.org/actors/case-actor-dl08",
            published=datetime(2026, 8, 24, tzinfo=UTC),
            embargo_register=["urn:uuid:emb-dl08001-0000-0000-000000000001"],
        )


# ---------------------------------------------------------------------------
# DL-08-003: an activity whose object_ names a peer actor
# ---------------------------------------------------------------------------

_PEER_ACTOR_ID = "http://vendor:7999/api/v2/actors/vendor-dl08003"
_CASE_ACTOR_ID = "http://coordinator:7999/api/v2/actors/case-actor"


def _invite_naming_a_peer() -> as_Invite:
    """An ``Invite(VulnerabilityCase preview)[target=Actor]`` as the Case Actor builds it
    for a peer.

    Built through the factory, not the internal vocab class, per the
    AF-05-001 boundary (``test/architecture/test_activity_factory_imports.py``).
    """
    from vultron.wire.as2.factories import rm_invite_to_case_activity
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    return rm_invite_to_case_activity(
        invitee=_PEER_ACTOR_ID,
        case=make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="urn:uuid:case-dl08003-0000-0000-000000000001",
            stub_summary="A case for a peer to join",
        ),
        id_="urn:uuid:inv-dl08003-0000-0000-000000000001",
        actor=_CASE_ACTOR_ID,
        to=[_PEER_ACTOR_ID],
        at=authored_at(),
    )


def _recommendation_naming_a_peer() -> as_Offer:
    """An ``Offer(Actor)[target=VulnerabilityCase]`` — the other activity that names a peer."""
    from vultron.wire.as2.factories import recommend_actor_activity

    return recommend_actor_activity(
        recommended=_PEER_ACTOR_ID,
        target="urn:uuid:case-dl08003-0000-0000-000000000001",
        id_="urn:uuid:rec-dl08003-0000-0000-000000000001",
        actor=_CASE_ACTOR_ID,
        at=authored_at(),
    )


def test_invite_keeps_the_invited_peer_inline() -> None:
    """The invitee must survive storage as an object, not an id (DL-08-003).

    Nothing in the sender's store can give this id a record: the invitee is a
    peer on another node, and under ADR-0073 a peer's record lives in the store
    of whichever actor knows it — which for an Invite emitted by the Case Actor
    is not the Case Actor's store. Dehydrating it therefore had nothing to read
    back from, so the stored Invite returned a bare string and outbox delivery
    refused it for AKM-03-003 after exhausting its retries. The invitation never
    arrived and the invitee's ``reject-case-invite`` answered 404 for an invite
    it had never been told about (#2548, rcv-reject).
    """
    invite = _invite_naming_a_peer()

    record = object_to_record(cast(Any, invite))
    stored = record.data_.get("target")

    assert isinstance(stored, dict), (
        f"the invitee collapsed to {stored!r}; nothing in this store can expand"
        " it again (DL-08-003)"
    )
    # data_ carries wire-facing identity keys (ARCH-23-005)
    assert stored.get("id") == _PEER_ACTOR_ID


def test_invited_peer_round_trips_as_an_object() -> None:
    """Read-back is what ``outbox_delivery`` re-serialises, so it is the gate."""
    back = record_to_object(
        object_to_record(cast(Any, _invite_naming_a_peer()))
    )
    restored = getattr(back, "target", None)

    assert not isinstance(restored, str), (
        "a bare string object_ is exactly what the AKM-03-003 gate rejects"
    )
    assert getattr(restored, "id_", None) == _PEER_ACTOR_ID


def _role_offer_naming_a_peer() -> as_Offer:
    """An ``Offer(CaseParticipantRole)[context=VulnerabilityCase]`` (ADR-0039).

    Names a peer in ``target`` rather than ``object_`` — same rule, other field.
    """
    from vultron.enums.roles import CVDRole
    from vultron.wire.as2.factories import (
        offer_case_participant_role_activity,
    )
    from vultron.wire.as2.vocab.base.objects.actors import as_Actor
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    return offer_case_participant_role_activity(
        role=CVDRole.VENDOR,
        target_actor=make(as_Actor, id_=_PEER_ACTOR_ID),
        case=make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="urn:uuid:case-dl08003-0000-0000-000000000001",
        ),
        id_="urn:uuid:role-dl08003-0000-0000-000000000001",
        actor=_CASE_ACTOR_ID,
        at=authored_at(),
    )


def _ownership_transfer_case() -> VulnerabilityCase:
    """The case :func:`_ownership_offer_naming_a_peer` names, as its store holds it."""
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    return make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="urn:uuid:case-dl08003-0000-0000-000000000001",
    )


def _ownership_offer_naming_a_peer() -> as_Offer:
    """An ``Offer(VulnerabilityCase)`` — the ownership transfer.

    Names the transferee in ``target`` by a bare id, as the trigger adapter
    passes it; the factory wraps it as an ``as_Actor`` (DL-08-003, #4843).  The
    case travels as its typed reference (ADR-0165).
    """
    from vultron.wire.as2.factories import (
        offer_case_ownership_transfer_activity,
    )

    return offer_case_ownership_transfer_activity(
        _ownership_transfer_case(),
        target=_PEER_ACTOR_ID,
        id_="urn:uuid:own-dl08003-0000-0000-000000000001",
        actor="http://vendor:7999/api/v2/actors/vendor-owner",
        to=[_CASE_ACTOR_ID],
        at=authored_at(),
    )


@pytest.mark.parametrize(
    ("builder", "fields"),
    [
        (_invite_naming_a_peer, {"target"}),
        (_recommendation_naming_a_peer, {"object_"}),
        (_role_offer_naming_a_peer, {"object_", "target"}),
        (_ownership_offer_naming_a_peer, {"target"}),
    ],
    ids=["invite", "recommendation", "role-offer", "ownership-offer"],
)
def test_peer_actor_ref_is_declared_inline_required(
    builder: Callable[..., Any], fields: set[str]
) -> None:
    """Every activity naming a *peer actor* in a ref field declares that field.

    These are the only four; the invite, the role offer and the ownership
    offer name their peer in ``target`` (the invite since ADR-0205).  Every
    other required-and-typed ``object_`` in the vocabulary is either an
    activity (kept inline by
    ``_KEEP_INLINE_NESTED_TYPES``) or a case/report/status/participant/embargo,
    all of which do have a record in the sending actor's own store.  An actor
    object is the one that never does — and the role offer's ``object_`` is the
    one other kind that never does, since the factory mints the
    ``CaseParticipantRole`` inline and no code path persists it (DL-08-001).

    Asserted on the class the *factory* returns rather than an imported vocab
    class, so it also pins the factory to a class that carries the declaration.
    """
    assert fields <= type(builder()).inline_required_refs


@pytest.mark.parametrize(
    ("builder", "semantic_cls_name"),
    [
        (_invite_naming_a_peer, "_RmInviteToCaseActivity"),
        (_recommendation_naming_a_peer, "_RecommendActorActivity"),
        (_role_offer_naming_a_peer, "_OfferCaseParticipantRoleActivity"),
    ],
    ids=["invite", "recommendation", "role-offer"],
)
def test_stored_activity_still_matches_its_semantic_class(
    builder: Callable[..., Any], semantic_cls_name: str
) -> None:
    """Storage must not cost an activity its semantics.

    ``coerce_to_semantic_class`` is what turns the base class read back out of
    storage into the specific one, and it needs the fields the matcher keys on to
    still be typed objects.  When they are not, the read-back is classified
    UNKNOWN and stays an ``as_Offer``/``as_Invite`` — which is not an error
    anywhere, it just means the receiver has no semantics to dispatch on and the
    protocol step silently never happens.
    """
    from vultron.adapters.driven.datalayer_sqlite.hydration import (
        coerce_to_semantic_class,
    )

    stored = record_to_object(object_to_record(cast(Any, builder())))
    coerced = coerce_to_semantic_class(cast(Any, stored))

    assert type(coerced).__name__ == semantic_cls_name


def _as_received(activity: as_Base) -> as_Activity:
    """*activity* as the inbox parser yields it: its base class, ``as_Offer``."""
    from vultron.wire.as2.parser import parse_activity

    return parse_activity(
        activity.model_dump(mode="json", by_alias=True, exclude_none=True)
    )


@pytest.mark.parametrize(
    "received", [False, True], ids=["as-built", "as-received"]
)
def test_ownership_transferee_round_trips_as_an_object(received: bool) -> None:
    """The transferee survives storage as an object, sent or received (#4843).

    The CASE_MANAGER holds no record of the transferee, so a stored Offer
    whose ``target`` collapsed to an id could not be read back whole, and the
    ledger commit refused the bare ``target`` (CLP-07-018).  A received Offer
    is stored as the parser's base ``as_Offer``, which declares nothing, so
    storage must also honour the declaration of the semantic class the
    activity matches (DL-08-001).

    Read back through a store holding the case, as the CASE_MANAGER's does:
    the case is dehydrated to its id like any object with a record of its
    own, and the Offer is only recognised once it is expanded again.
    """
    from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

    offer = _ownership_offer_naming_a_peer()
    if received:
        offer = _as_received(offer)
        assert type(offer).__name__ == "as_Offer"

    stored = object_to_record(cast(Any, offer)).data_.get("target")
    assert isinstance(stored, dict), (
        f"the transferee collapsed to {stored!r}; nothing in this store can"
        " expand it again (DL-08-003)"
    )
    assert stored.get("id") == _PEER_ACTOR_ID

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_ID)
    try:
        dl.create(_ownership_transfer_case())
        dl.create(cast(Any, offer))
        assert dl.read(_PEER_ACTOR_ID) is None
        back = dl.read(offer.id_)
    finally:
        dl.close()
    assert type(back).__name__ == "_OfferCaseOwnershipTransferActivity"
    assert getattr(getattr(back, "target", None), "id_", None) == (
        _PEER_ACTOR_ID
    )


def test_recommended_peer_round_trips_as_an_object() -> None:
    """The Offer path has the same gap as the Invite path (DL-08-003).

    ``suggest-actor-to-case`` is emitted by the recommender and addressed to the
    Case Manager, and the actor it names is by definition one the case does not
    have — so no store on the sending side holds it either.
    """
    back = record_to_object(
        object_to_record(cast(Any, _recommendation_naming_a_peer()))
    )
    restored = getattr(back, "object_", None)

    assert not isinstance(restored, str), (
        "a bare string object_ is exactly what the AKM-03-003 gate rejects"
    )
    assert getattr(restored, "id_", None) == _PEER_ACTOR_ID


# ---------------------------------------------------------------------------
# ARCH-23-005: persisted rows MUST carry wire-facing identity keys
# ---------------------------------------------------------------------------


def test_from_obj_emits_wire_identity_keys_no_trailing_underscores() -> None:
    """ARCH-23-005: no trailing-underscore identity key in the stored data_.

    ``Record.from_obj()`` MUST emit ``id``/``type`` rather than ``id_``/
    ``type_`` as the key names for the identity fields of persisted rows.
    This is the verification clause the spec cites.
    """
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="urn:uuid:case-arch23005-0000-0000-000000000001",
    )
    record = object_to_record(cast(Any, case))

    assert "id_" not in record.data_, (
        "ARCH-23-005: data_ MUST NOT carry trailing-underscore 'id_' key"
    )
    assert "type_" not in record.data_, (
        "ARCH-23-005: data_ MUST NOT carry trailing-underscore 'type_' key"
    )
    assert (
        record.data_["id"] == "urn:uuid:case-arch23005-0000-0000-000000000001"
    )
    assert record.data_["type"] == "VulnerabilityCase"


def test_from_obj_wire_identity_keys_apply_to_inline_objects() -> None:
    """ARCH-23-005 applies at every nesting level of the stored dict.

    Inline objects (kept because they are in inline_required_refs) must also
    carry ``id``/``type`` rather than ``id_``/``type_``.
    """
    case = _case_carrying_its_embargo()
    record = object_to_record(cast(Any, case))

    (entry,) = record.data_["embargo_register"]
    stored_embargo = entry
    assert isinstance(stored_embargo, dict)
    assert "id_" not in stored_embargo, (
        "ARCH-23-005: inline dict MUST NOT carry trailing-underscore 'id_'"
    )
    assert "type_" not in stored_embargo, (
        "ARCH-23-005: inline dict MUST NOT carry trailing-underscore 'type_'"
    )


def test_rekey_wire_identity_renames_only_identity_keys() -> None:
    """_rekey_wire_identity renames id_/type_/context_ and nothing else."""
    data = {
        "id_": "urn:uuid:x",
        "type_": "SomeType",
        "context_": "https://example.org/context",
        "some_other_field": "value",
        "nested": {
            "id_": "urn:uuid:y",
            "type_": "Inner",
            "unrelated": 42,
        },
        "items": [
            {"id_": "urn:uuid:z", "type_": "ListItem", "n": 1},
            "a-bare-string",
        ],
    }
    result = _rekey_wire_identity(data)

    assert result["id"] == "urn:uuid:x"
    assert result["type"] == "SomeType"
    assert result["@context"] == "https://example.org/context"
    assert result["some_other_field"] == "value"
    assert "id_" not in result
    assert "type_" not in result
    assert "context_" not in result

    nested = result["nested"]
    assert nested["id"] == "urn:uuid:y"
    assert nested["type"] == "Inner"
    assert nested["unrelated"] == 42
    assert "id_" not in nested

    # List items that are dicts are also re-keyed (ARCH-23-005).
    list_item = result["items"][0]
    assert list_item["id"] == "urn:uuid:z"
    assert list_item["type"] == "ListItem"
    assert "id_" not in list_item
    assert result["items"][1] == "a-bare-string"


def test_rekey_wire_identity_is_no_op_on_already_wire_keyed_dict() -> None:
    """_rekey_wire_identity is idempotent on dicts already using wire keys."""
    data = {"id": "urn:uuid:x", "type": "Foo", "name": "bar"}
    result = _rekey_wire_identity(data)
    assert result == data


def test_from_obj_wire_identity_keys_apply_to_list_items() -> None:
    """ARCH-23-005 applies to list-of-dict fields such as case_statuses."""
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case = make(
        as_VulnerabilityCase,
        id_="urn:uuid:case-arch23005-list-000-000000000001",
        attributed_to="urn:uuid:actor-arch23005-list",
    )
    record = object_to_record(cast(Any, case))

    statuses = record.data_.get("case_statuses", [])
    assert isinstance(statuses, list)
    assert len(statuses) > 0, (
        "VulnerabilityCase must have at least one CaseStatus"
    )
    for item in statuses:
        assert isinstance(item, dict)
        assert "id_" not in item, "ARCH-23-005: list item MUST NOT carry 'id_'"
        assert "type_" not in item, (
            "ARCH-23-005: list item MUST NOT carry 'type_'"
        )
        assert "id" in item
        assert "type" in item


def test_activity_object_ref_properties_is_the_full_activity_slot_set() -> (
    None
):
    """The derived set is exactly the five generic Activity slots.

    ``_is_generic_object_ref`` matches the expanded alias by set equality, so
    when the alias's IRI branch became ``NonEmptyString`` (CS-08-001, #3876)
    a comparison against bare ``str`` would have matched nothing — and
    ``test_dehydrate_data_dehydrates_all_object_ref_fields`` would have looped
    over an empty set and passed.  Pinning the set keeps that loop honest.
    """
    from vultron.adapters.driven.db_record.ref_fields import (
        _activity_object_ref_properties,
    )

    assert _activity_object_ref_properties() == frozenset(
        {"object_", "target", "origin", "instrument", "result"}
    )


def test_is_generic_object_ref_sees_through_the_non_empty_string_branch() -> (
    None
):
    from vultron.adapters.driven.db_record.ref_fields import (
        _is_generic_object_ref,
    )
    from vultron.wire.as2.vocab.base.objects.actors import as_ActorRef
    from vultron.wire.as2.vocab.base.objects.base import (
        as_ObjectRef,
        as_ObjectRequiredRef,
    )

    assert _is_generic_object_ref(as_ObjectRef)
    assert _is_generic_object_ref(as_ObjectRequiredRef)
    # A *narrowed* reference is still not a generic one.
    assert not _is_generic_object_ref(as_ActorRef)


@pytest.mark.spec("CM-31-003", "CM-31-014")
def test_computed_active_participants_is_not_in_the_stored_row() -> None:
    """The persistence record carries the facts, not the derived view."""
    from vultron.core.models.case import VulnerabilityCase
    from vultron.core.models.case_participant import CaseParticipant

    case_id = "https://example.org/cases/stored-row"
    participant = make(
        CaseParticipant,
        id_=f"{case_id}/participants/p1",
        attributed_to="https://example.org/actors/p1",
        context=case_id,
    )
    case = make(
        VulnerabilityCase,
        id_=case_id,
        attributed_to="https://example.org/actors/p1",
        case_participants=[participant],
    )
    assert case.active_participants == [participant.id_]

    data = Record.from_obj(case).data_

    assert "active_participants" not in data
    assert "activeParticipants" not in data


@pytest.mark.spec("SE-01-006")
def test_a_bare_object_activity_takes_no_inline_contract_from_a_guessed_class() -> (
    None
):
    """An activity whose object is a bare id keeps only its own contract.

    A bare ``object`` satisfies no pattern's object type (SE-01-006), so it
    names no semantic class whose ``inline_required_refs`` storage could
    borrow: an ``Announce`` of an object the store lacks is not taken for
    the ``Announce(VulnerabilityCase)`` that requires its case inline.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Announce,
    )

    announce = make(
        as_Announce,
        actor="https://example.org/actors/owner",
        object_="https://example.org/cases/c1/embargo_events/unheld",
    )

    assert _inline_required_refs(announce) == frozenset()


@pytest.mark.spec("AKM-03-004")
def test_a_typed_reference_to_another_type_is_stored_as_its_id() -> None:
    """Only a case reference stays inline; any other is stored as its id.

    The case reference is the generic typed reference now, and the exemption
    is the case's alone (ADR-0165), so the stored row shape of every other
    reference is unchanged.
    """
    from vultron.wire.as2.parser import parse_activity
    from vultron.wire.as2.typed_reference import as_TypedReference

    note_id = "https://example.org/notes/n1"
    activity = parse_activity(
        {
            "@context": "https://www.w3.org/ns/activitystreams",
            "type": "Create",
            "id": "https://example.org/activities/create-ref",
            "actor": _CASE_ACTOR_ID,
            "published": "2026-01-02T03:04:05+00:00",
            "object": {"id": note_id, "type": "Note"},
        }
    )
    assert isinstance(getattr(activity, "object_", None), as_TypedReference)

    record = object_to_record(cast(Any, activity))

    assert record.data_.get("object_") == note_id


@pytest.mark.spec("MV-12-002")
def test_a_stored_marker_of_only_id_and_type_is_not_read_as_a_reference() -> (
    None
):
    """A ``Redacted`` marker is a value, never a reference, on the read path too.

    ``reads_as_typed_reference`` excludes ``Redacted``, so a stored inline
    ``{id, type: "Redacted"}`` is not retyped as a typed reference; the marker
    type refuses the ``id`` and the field is left as stored.
    """
    from vultron.adapters.driven.db_record.codec import _retype_inline_ref
    from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

    activity = make(
        as_Activity,
        id_="https://example.org/activities/stored-marker",
        actor=_CASE_ACTOR_ID,
    )
    marker = {"id": "https://example.org/redactions/1", "type": "Redacted"}

    assert _retype_inline_ref(activity, "object_", marker) is None


def test_a_case_reference_round_trips_as_a_reference() -> None:
    """A Join's case reference is stored inline and read back as one.

    A reference has no record of its own: collapsed to its id it would read
    back as a bare id in a store that does not hold the case, which no
    pattern routes (ADR-0165).
    """
    from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
    from vultron.wire.as2.factories import rm_engage_case_activity
    from vultron.wire.as2.typed_reference import is_case_reference

    case_id = "urn:uuid:case-reference-roundtrip"
    join = rm_engage_case_activity(
        case_id, actor=_CASE_ACTOR_ID, to=[_PEER_ACTOR_ID], at=authored_at()
    )
    record = object_to_record(cast(Any, join))
    stored = record.data_.get("object_")
    assert isinstance(stored, dict)
    assert stored.get("id") == case_id
    # The row reads back as a base ``Join``, whose object a case's own
    # validation would refuse; it is retyped as the reference it is.
    assert is_case_reference(getattr(record.to_obj(), "object_", None))

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_ID)
    try:
        dl.create(cast(Any, join))
        back = dl.read(join.id_)
        assert dl.read(case_id) is None
    finally:
        dl.close()
    assert is_case_reference(getattr(back, "object_", None))


@pytest.mark.spec("OID-02-003")
@pytest.mark.parametrize("slot", ["tag", "context"])
def test_core_object_holding_a_wire_link_reads_back(slot: str) -> None:
    """A Link in a core object's AS2 slot survives the store (#3894).

    The parse edge builds a received Link inside a core object; the slot holds
    it as a built model.  Stored, it is a mapping that is not a ``CoreObject``,
    so the row builds it as its own class before the core class reads it.
    """
    from vultron.core.models.report import VulnerabilityReport
    from vultron.wire.as2.vocab.base.links import as_Link, as_Mention

    links = [
        as_Link(href="https://example.org/x"),
        as_Mention(href="https://example.org/actors/bob"),
    ]
    value = links if slot == "tag" else links[0]
    report = VulnerabilityReport.model_validate(
        with_times(
            VulnerabilityReport,
            {
                "name": "r",
                "content": "c",
                "attributed_to": "https://example.org/actors/alice",
                slot: value,
            },
        )
    )

    back = Record.from_obj(report).to_obj()

    held = getattr(back, slot)
    expected = links if slot == "tag" else links[0]
    assert held == expected
