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

"""DataLayer core-vocabulary round-trip tests (DL-05-001, DL-05-002).

Verifies that dl.read() and dl.list_objects() return core domain objects
(vultron/core/models/) rather than wire vocabulary types
(vultron/wire/as2/vocab/objects/) for persisted types that have a registered
CORE_VOCABULARY counterpart.

AC-4: a saved core object reads back as the same core type.
AC-2: reconstruction uses CORE_VOCABULARY, not the wire VOCABULARY.
AC-3: AS2 Activity types (no core counterpart) still reconstruct via wire path.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import pytest
from pydantic import Field
from sqlmodel import Session

from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make, with_times
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.hydration import (
    core_class_for_row_type,
)
from vultron.adapters.driven.datalayer_sqlite.schema import VultronObjectRecord
from vultron.adapters.driven.db_record import Record
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    RmDimension,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.note import VultronNote
from vultron.core.models.participant_status import (
    ParticipantStatus,
    participant_status_rm_state,
)
from vultron.core.models.registry import CORE_VOCABULARY
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.core.states import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.object_types import (
    as_Article,
    as_Note,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_CASE_CONTEXT = "urn:uuid:case-context-fixture"
_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _make_instance(
    core_cls: type[
        CoreObject | CaseParticipant | VulnerabilityCase | VulnerabilityReport
    ],
) -> CoreObject | CaseParticipant | VulnerabilityCase | VulnerabilityReport:
    """Build a minimal valid instance for any supported core domain type."""
    if core_cls in (CaseStatus, ParticipantStatus):
        return make(core_cls, context=_CASE_CONTEXT)
    if core_cls is EmbargoEvent:
        return make(core_cls, context=_CASE_CONTEXT, end_time=_NOW)
    if core_cls is EmbargoPolicy:
        return make(
            core_cls,
            attributed_to="urn:uuid:actor-fixture",
            preferred_duration=timedelta(days=90),
        )
    if core_cls is VulnerabilityItem:
        return make(core_cls, ids=[VulnerabilityItemId.cve("CVE-2024-0001")])
    if core_cls is VulnerabilityCase:
        return make(core_cls, attributed_to=CASE_OWNER_ID)
    return make(core_cls)


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    instance = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    yield instance
    instance.clear_all()
    instance.close()


# ---------------------------------------------------------------------------
# AC-4: saved core object reads back as the same core type
# ---------------------------------------------------------------------------


# CaseActor stores type_="Service" (an enum value), not "CaseActor", so the
# CORE_VOCABULARY lookup by stored type_ does not apply to it. Actor types with
# enum-valued type_ fields are handled by the wire fallback path; improving them
# is a separate concern.
@pytest.mark.parametrize(
    "core_cls",
    [
        VulnerabilityCase,
        VulnerabilityReport,
        CaseParticipant,
        CaseStatus,
        ParticipantStatus,
        EmbargoEvent,
        EmbargoPolicy,
        VulnerabilityItem,
    ],
)
def test_read_returns_core_type(
    dl: SqliteDataLayer, core_cls: type[CoreObject]
) -> None:
    """dl.read() returns the core domain type for any registered CORE_VOCABULARY type."""
    obj = _make_instance(core_cls)
    dl.save(obj)
    result = dl.read(obj.id_)
    assert result is not None
    assert isinstance(result, core_cls), (
        f"Expected {core_cls.__name__}, got {type(result).__name__}"
    )


@pytest.mark.parametrize(
    "core_cls",
    [
        VulnerabilityCase,
        VulnerabilityReport,
        CaseParticipant,
    ],
)
def test_list_objects_returns_core_type(
    dl: SqliteDataLayer,
    core_cls: type[CaseParticipant | VulnerabilityCase | VulnerabilityReport],
) -> None:
    """dl.list_objects() returns core domain objects for CORE_VOCABULARY types."""
    obj1 = _make_instance(core_cls)
    obj2 = _make_instance(core_cls)
    dl.save(obj1)
    dl.save(obj2)
    results = dl.list_objects(core_cls.__name__)
    assert len(results) == 2
    for item in results:
        assert isinstance(item, core_cls), (
            f"Expected {core_cls.__name__}, got {type(item).__name__}"
        )


def test_read_preserves_core_object_id(dl: SqliteDataLayer) -> None:
    """Round-tripped core object retains its original id_."""
    case = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
    original_id = case.id_
    dl.save(case)
    result = dl.read(original_id)
    assert result is not None
    assert result.id_ == original_id


def test_read_returns_core_type_for_core_entity(dl: SqliteDataLayer) -> None:
    """dl.read() MUST return the core VulnerabilityCase for a saved VulnerabilityCase.

    After ARCH-25-003 (ADR-0099), as_VulnerabilityCase is an alias for VulnerabilityCase,
    so the distinction is between core class identity and wire wrapper identity.
    """
    case = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
    dl.save(case)
    result = dl.read(case.id_)
    assert result is not None
    assert isinstance(result, VulnerabilityCase), (
        "dl.read() must return a VulnerabilityCase instance."
    )
    assert type(result) is VulnerabilityCase, (
        "dl.read() must return the exact VulnerabilityCase class, not a subclass."
    )


def test_list_objects_returns_core_type_for_core_entity(
    dl: SqliteDataLayer,
) -> None:
    """dl.list_objects() MUST return the core VulnerabilityReport for saved core entities.

    After ARCH-25-003 (ADR-0099), as_VulnerabilityReport is an alias for VulnerabilityReport.
    """
    report = make(VulnerabilityReport)
    dl.save(report)
    results = dl.list_objects("VulnerabilityReport")
    assert len(results) == 1
    assert isinstance(results[0], VulnerabilityReport), (
        "dl.list_objects() must return a VulnerabilityReport instance."
    )
    assert type(results[0]) is VulnerabilityReport, (
        "dl.list_objects() must return the exact VulnerabilityReport class."
    )


# ---------------------------------------------------------------------------
# AC-3: wire fallback for AS2 Activity types (no core counterpart)
# ---------------------------------------------------------------------------


def test_read_wire_only_type_still_works(dl: SqliteDataLayer) -> None:
    """A type with no core counterpart (``as_Article``) reconstructs via the wire path."""
    article = make(as_Article, content="Hello from wire")
    dl.save(article)
    result = dl.read(article.id_)
    assert result is not None
    assert isinstance(result, as_Article)


@pytest.mark.spec("DL-05-001", "DL-05-006")
def test_saved_core_note_reads_back_as_core_note(dl: SqliteDataLayer) -> None:
    """A saved ``VultronNote`` reads back as itself, not as the wire ``as_Note``.

    It stores as ``type: "Note"``, which the class-name-keyed
    ``CORE_VOCABULARY`` never matched (#3647).
    """
    note = make(VultronNote, content="Hello from core")
    dl.save(note)
    result = dl.read(note.id_)
    assert type(result) is VultronNote
    assert result == note


@pytest.mark.spec("DL-05-001", "DL-05-006")
def test_stored_wire_note_reads_back_as_core_note(dl: SqliteDataLayer) -> None:
    """An inbound wire ``as_Note`` persisted verbatim also reads back as core.

    The row cannot say which branch wrote it, so a ``"Note"`` row with a
    registered core counterpart reconstructs as that counterpart (DL-05-001).
    """
    wire_note = make(as_Note, content="Hello from wire")
    dl.save(wire_note)
    result = dl.read(wire_note.id_)
    assert type(result) is VultronNote
    assert result.content == "Hello from wire"


@pytest.mark.spec("DL-05-006")
def test_shared_type_value_resolves_to_no_core_class(
    isolated_core_registries: None,
) -> None:
    """A ``type`` value two core classes present is not guessed.

    Letting registration order pick one would read a row back as the wrong
    class, which is what the deleted ``CaseActor`` beside ``VultronService``
    did to ``CORE_TYPE_MAP["Service"]`` (#4612).
    """

    class _SecondService(CoreObject):
        type_: Literal["Service"] = Field(
            default="Service",
            validation_alias="type",
            serialization_alias="type",
        )

    with pytest.raises(KeyError):
        core_class_for_row_type("Service")


@pytest.mark.spec("DL-05-006")
def test_service_type_value_resolves_to_vultron_service() -> None:
    """``"Service"`` names one core class, so a stored service is not refused."""
    assert core_class_for_row_type("Service") is VultronService


@pytest.mark.spec("DL-05-006")
def test_saved_core_service_reads_back_as_itself(dl: SqliteDataLayer) -> None:
    """The ``"Service"`` exclusion does not stop a ``VultronService`` round-trip."""
    service = make(VultronService, name="svc")
    dl.save(service)
    result = dl.read(service.id_)
    assert type(result) is VultronService
    assert result == service


@pytest.mark.spec("DL-05-006")
def test_service_row_that_fails_validation_reads_absent_and_says_why(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """A ``"Service"`` row has no unique core class, so it reads through the
    wire path; when it fails validation it reads absent *and* the reason is
    logged, as on the core path (#4108, #2232).
    """
    service_id = "https://example.org/actors/svc-pre-4027"
    dl.create(
        Record(
            id_=service_id,
            type_="Service",
            data_={
                "id": service_id,
                "type": "Service",
                "name": "svc",
                # A pre-#4027 actor row: the policy stored as a URL reference.
                "embargoPolicy": "https://example.org/policies/p1",
            },
        )
    )

    with caplog.at_level("WARNING"):
        assert dl.read(service_id) is None

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert repr(service_id) in message
    assert "'Service'" in message
    assert "embargoPolicy" in message
    assert "must be reset" in message


@pytest.mark.spec("ARCH-12-003")
def test_record_row_with_an_unknown_key_reads_absent_and_says_why(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """A stored record carrying a key the model no longer declares is refused.

    ``CoreRecord`` once dropped it and read the row back with the field
    silently missing (#4186); now the row reads absent and the reason, naming
    the key, is logged (#4108).
    """
    report_id = "https://example.org/reports/r-4186"
    row_id = VultronReportCaseLink.build_id(report_id)
    dl.create(
        Record(
            id_=row_id,
            type_="ReportCaseLink",
            data_={
                "id": row_id,
                "type": "ReportCaseLink",
                "report_id": report_id,
                "renamed_away": "https://example.org/actors/x",
            },
        )
    )

    with caplog.at_level("WARNING"):
        assert dl.read(row_id) is None

    messages = [
        r.getMessage() for r in caplog.records if r.levelname == "WARNING"
    ]
    assert len(messages) == 1
    assert repr(row_id) in messages[0]
    assert "renamed_away" in messages[0]


_DELETED_TYPES: list[tuple[str, dict[str, Any]]] = [
    # Deleted by ADR-0148 (#4940).
    (
        "VultronOwnershipTransferOfferRecord",
        {"caseId": "https://example.org/cases/c-4940"},
    ),
    # The two case-creation markers, deleted when case creation became one
    # act (CLP-07-015, #5013, #4984).
    (
        "PendingCreateCaseActivity",
        {
            "proposalId": "https://example.org/proposals/p-4984",
            "caseActorId": "https://example.org/actors/case-actor",
            "ownerUri": "https://example.org/actors/vendor",
        },
    ),
    (
        "PendingCreationTimeRevisionRelay",
        {
            "caseId": "https://example.org/cases/c-4984",
            "embargoId": "https://example.org/embargoes/e-4984",
            "losingSource": "actor_default",
        },
    ),
]


@pytest.mark.spec("CLP-07-015")
@pytest.mark.parametrize(
    ("type_name", "fields"),
    _DELETED_TYPES,
    ids=[name for name, _ in _DELETED_TYPES],
)
def test_row_of_a_deleted_type_reads_absent_naming_the_type(
    dl: SqliteDataLayer,
    caplog: pytest.LogCaptureFixture,
    type_name: str,
    fields: dict[str, str],
) -> None:
    """A stored row whose type was deleted reads absent; the WARNING names it.

    A deleted type needs no retirement marker: the vocabulary miss is the
    logged cause of the ``None``, so the row is refused, never silently
    dropped.  Old file-backed stores may still hold one.
    """
    row_id = f"https://example.org/rows/{type_name}"
    dl.create(
        Record(
            id_=row_id,
            type_=type_name,
            data_={"id": row_id, "type": type_name, **fields},
        )
    )

    with caplog.at_level("WARNING"):
        assert dl.read(row_id) is None

    messages = [
        r.getMessage() for r in caplog.records if r.levelname == "WARNING"
    ]
    assert len(messages) == 1
    assert repr(row_id) in messages[0]
    assert repr(type_name) in messages[0]
    assert "not found in vocabulary" in messages[0]


@pytest.mark.spec("DL-05-006")
def test_type_value_index_follows_a_replaced_class(
    isolated_core_registries: None,
) -> None:
    """Replacing a registered class keeps the registry size but updates the index."""
    assert core_class_for_row_type("Note") is VultronNote  # warm the cache

    class _StandInNote(VultronNote):
        pass

    # ``_StandInNote`` has no own ``type_`` annotation, so it registered in
    # ``CORE_TYPE_MAP`` alone; ``isolated_core_registries`` restores that map
    # and the ``CORE_VOCABULARY`` entry replaced here.
    CORE_VOCABULARY["VultronNote"] = _StandInNote
    assert core_class_for_row_type("Note") is _StandInNote


def test_type_value_index_is_reused_while_the_registry_is_unchanged() -> None:
    """An unchanged registry returns the cached index rather than rebuilding it."""
    from vultron.core.models import type_lookup

    first = type_lookup._core_classes_by_type_value()
    assert type_lookup._core_classes_by_type_value() is first
    assert type_lookup._TYPE_VALUE_INDEX.index is first


def test_core_entity_type_string_matches_class_name(
    dl: SqliteDataLayer,
) -> None:
    """Stored type_ string matches the core class name (required for CORE_VOCABULARY lookup)."""
    case = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
    dl.save(case)
    result = dl.read(case.id_)
    assert result is not None
    assert result.type_ == VulnerabilityCase.__name__


# ---------------------------------------------------------------------------
# DL-05-002: a row that fails core validation still reads back as core (#2232)
# ---------------------------------------------------------------------------


def _insert_raw_row(
    dl: SqliteDataLayer, id_: str, type_: str, data: dict[str, Any]
) -> None:
    """Insert *data* verbatim, bypassing object_to_record normalisation.

    Mirrors the ``crud.create`` + ``StorableRecord`` write path, which stores
    ``record.data_`` as given, skipping ``Record.from_obj``'s wire→core
    normalisation (issue #2283).
    """
    with Session(dl._engine) as session:
        # No actor_id: the column went away with ADR-0073 — every row in this
        # store belongs to the store's actor by construction.
        session.add(VultronObjectRecord(id_=id_, type_=type_, data=data))
        session.commit()


def _mixed_spelling_case_row(case_id: str) -> dict[str, Any]:
    """A stored case row whose nested participant uses wire (camelCase) keys.

    Snake_case at the case level — so ``case_participants`` is populated — but
    each entry is in camelCase wire format, which is what makes core validation
    of the *participant* fail while the case itself looks well formed.

    After ARCH-25-003 (ADR-0099), as_VulnerabilityCase is an alias for VulnerabilityCase,
    so the test data is built by constructing a plain VulnerabilityCase and then
    injecting camelCase participant data directly.
    """
    # Build the participant via the wire class (which accepts and produces camelCase)
    # then dump it with aliases to get the camelCase format we want to test.
    status = make(
        as_ParticipantStatus,
        context=case_id,
        rm=RmDimension(state=RM.ACCEPTED),
    )
    wire_participant = make(
        as_CaseParticipant,
        id_="urn:uuid:participant-2232",
        attributed_to="https://example.org/actors/finder",
        context=case_id,
        case_roles=[CVDRole.REPORTER],
        participant_statuses=[status],
    )
    # Build the case without participants first, so we get snake_case at the top level.
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=case_id,
        name="mixed",
    )
    data = case.model_dump(mode="json")
    # Inject camelCase participant data to simulate a pre-ADR-0099 stored row.
    data["case_participants"] = [
        wire_participant.model_dump(
            mode="json", by_alias=True, exclude_none=True
        )
    ]
    return data


def test_mixed_spelling_row_now_validates_directly() -> None:
    """The fixture row validates as core, with its participant data intact.

    This asserted the opposite premise — that the row *fails* core validation —
    and it was the guard ensuring the read-path tests below actually exercised
    the recovery fallback rather than passing trivially.

    That premise is now false, and the fix is the reason rather than a
    regression: ADR-0099 puts the AS2 spelling on the core class, so a
    camelCase-keyed participant is read straight into ``CaseParticipant``. No
    recovery runs because nothing fails. The read-path tests below therefore no
    longer prove *which* route delivered the object — they still prove the
    outcome, which is what callers depend on, and their docstrings say so.

    Asserting the data survives, not merely that validation succeeds, is what
    keeps this from being weaker than the test it replaces: a row that validated
    into an empty participant would be the #2232 defect wearing a passing test.
    """
    case_id = "urn:uuid:case-2232-premise"
    case = VulnerabilityCase.model_validate(
        with_times(VulnerabilityCase, _mixed_spelling_case_row(case_id))
    )

    assert len(case.case_participants) == 1
    participant = case.case_participants[0]
    assert isinstance(participant, CaseParticipant), (
        "the camelCase participant was not read as a core CaseParticipant"
    )
    assert participant.case_roles == [CVDRole.REPORTER]
    assert [s.rm.state.name for s in participant.participant_statuses] == [
        "ACCEPTED"
    ], "the RM ladder was rewound (#2264)"


def test_read_returns_the_core_type_for_a_mixed_spelling_row(
    dl: SqliteDataLayer,
) -> None:
    """A mixed-spelling stored row reads back as the core type.

    What this covers has narrowed, and saying so matters. It once proved the
    recovery fallback worked; the row now validates directly (see
    ``test_mixed_spelling_row_now_validates_directly``), so this asserts the
    end-to-end outcome through ``dl.read()`` without proving which route produced
    it. Still worth holding — the 422 it guards against was a read-path failure —
    but it is no longer coverage of ``_recover_vve_row`` and should not be
    mistaken for it.

    Before #2232 the shape guard on ``CaseParticipant`` turned this row into an
    ``as_VulnerabilityCase`` from ``dl.read()``, and ``resolve_case`` then raised
    ``Expected VulnerabilityCase, got as_VulnerabilityCase`` — a 422 on every
    subsequent case operation (rcv-reject demo, Phase 3 add-note-to-case).
    After ARCH-25-003 (ADR-0099), as_VulnerabilityCase IS VulnerabilityCase, so the
    type mismatch from #2232 is structurally impossible.  The read path still
    recovers mixed-spelling rows via _normalize_wire_nested_objects.
    """
    case_id = "urn:uuid:case-2232-read"
    _insert_raw_row(
        dl, case_id, "VulnerabilityCase", _mixed_spelling_case_row(case_id)
    )

    result = dl.read(case_id)

    assert result is not None
    assert isinstance(result, VulnerabilityCase), (
        f"Expected VulnerabilityCase, got {type(result).__name__} — the recovery "
        "path failed to normalize the camelCase participant row (DL-05-002, issue #2232)."
    )


def test_read_projection_preserves_participant_rm_state(
    dl: SqliteDataLayer,
) -> None:
    """The projected core object keeps the participant's RM ladder position.

    A projection that reset ``rm`` to ``RM.START`` would satisfy the type
    assertion above while silently rewinding protocol state — that is #2264.
    """
    case_id = "urn:uuid:case-2232-ladder"
    _insert_raw_row(
        dl, case_id, "VulnerabilityCase", _mixed_spelling_case_row(case_id)
    )

    result = dl.read(case_id)

    assert isinstance(result, VulnerabilityCase)
    assert len(result.case_participants) == 1
    participant = result.case_participants[0]
    assert isinstance(participant, CaseParticipant)
    assert participant.participant_statuses
    assert (
        participant_status_rm_state(participant.participant_statuses[0])
        is RM.ACCEPTED
    )


# ---------------------------------------------------------------------------
# EP-01-001: an actor row from the pre-#4027 PUT names the reset (#4027)
# ---------------------------------------------------------------------------


@pytest.mark.spec("EP-01-001")
def test_a_legacy_url_string_policy_row_reads_absent_naming_the_reset(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """An actor stored with ``embargo_policy`` as a URL is not converted.

    The old embargo-policy PUT kept the policy as a free-standing record and
    stored its URL on the actor.  The policy is now a profile field, so the
    row is refused rather than silently rewritten; what this pins is that the
    logged reason tells an operator the store must be reset, rather than
    leaving only an opaque type error behind a "not found".
    """
    actor_id = "https://test.example/api/v2/actors/legacy-vendor"
    dl.save(make(VultronOrganization, id_=actor_id))
    with Session(dl._engine) as session:
        row = session.get(VultronObjectRecord, actor_id)
        assert row is not None
        row.data = {**row.data, "embargo_policy": f"{actor_id}/ep"}
        session.add(row)
        session.commit()

    with caplog.at_level("WARNING"):
        assert dl.read(actor_id) is None

    assert "must be reset" in caplog.text
    assert actor_id in caplog.text


# ---------------------------------------------------------------------------
# ARCH-12-006: a row stored by the deleted CaseActor class still reads (#4612)
# ---------------------------------------------------------------------------


@pytest.mark.spec("ARCH-12-006")
def test_a_legacy_case_actor_row_reads_back_as_vultron_service(
    dl: SqliteDataLayer,
) -> None:
    """The old ``CaseActor`` shape reads back as a ``VultronService``.

    ``CaseActor`` stored no ``inbox`` and kept ``outbox`` as an id-less
    tracking list.  Neither names an address, so both read back absent rather
    than derived from the id (AKM-02-006), and a store written before the
    class was deleted stays readable.  The list is non-empty and the old
    serializer's null fields are present, as in a real stored row.
    """
    actor_id = "https://test.example/api/v2/actors/case-actor"
    _insert_raw_row(
        dl,
        actor_id,
        "Service",
        {
            "id": actor_id,
            "type": "Service",
            "name": "CaseActor",
            "context": "https://test.example/cases/legacy",
            "attributed_to": actor_id,
            "preview": None,
            "media_type": None,
            "to": None,
            "published": None,
            "updated": None,
            "outbox": {"items": ["https://test.example/activities/1"]},
        },
    )

    result = dl.read(actor_id)

    assert type(result) is VultronService
    assert result.inbox is None
    assert result.outbox is None
