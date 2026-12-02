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

"""Drift and shape tests for the generated ledger types (#4729).

``vultron/metadata/demo_scenarios/export_ledger_types.py`` writes
``ui/src/data/ledgerTypes.ts`` from the ``CaseLedgerEntry``,
``ParticipantStatus``, ``CaseStatus``, ``CaseParticipant`` and
``EmbargoConsent`` models.  These tests fail when the
committed file no longer matches a fresh export, and check that the projection
says what the models write: the wire keys, the enum values and which fields a
line must carry.

To fix a drift failure here::

    uv run export-demo-ledger-types
    git add ui/src/data/ledgerTypes.ts
"""

import typing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import annotated_types
import pytest
from pydantic import BeforeValidator, Field, computed_field

from test.support.act_clock import ACT_AT
from test.support.objects import make
from vultron.core.models.base import CoreObject
from vultron.core.models.base.language_map import absent_as_empty
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.participant_status import (
    ParticipantStatus,
    ParticipantTrackingId,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.metadata.demo_scenarios import export_ledger_types
from vultron.metadata.demo_scenarios.export_ledger_types import (
    LEDGER_TYPES,
    OUTPUT_PATH,
    REGEN_COMMAND,
    LedgerType,
    main,
    project,
    render,
    stale_hint,
)
from vultron.metadata.generated_files import read_committed

ARTIFACT = "ui/src/data/ledgerTypes.ts"
CASE = "urn:uuid:aaaa1111-0000-4000-8000-000000000001"
PUBLISHED = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(scope="module")
def fields() -> dict[str, dict[str, export_ledger_types.FieldDef]]:
    shapes, _ = project()
    return {
        name: {field.key: field for field in defs}
        for name, defs in shapes.items()
    }


def _instances() -> dict[str, CoreObject]:
    """One populated instance of each exported model."""
    case_status = make(CaseStatus, context=CASE, published=PUBLISHED)
    status = make(
        ParticipantStatus,
        context=CASE,
        attributed_to="http://actor1:7999/api/v2/actors/actor1",
        cvd_role=[CVDRole.VENDOR, CVDRole.DEPLOYER],
        tracking_ids=[{"value": "T-1", "tracker": "Tracker"}],
        case_status=case_status,
    )
    entry = make(
        CaseLedgerEntry,
        context=CASE,
        log_index=0,
        log_object_id=f"{CASE}/activity/0",
        semantic_type="create_case",
        payload_snapshot={"type": "Create"},
        prev_log_hash="a" * 64,
        entry_hash="b" * 64,
        received_at=ACT_AT,
        published=ACT_AT,
    )
    consent = EmbargoConsent(
        embargo_id=f"{CASE}/embargo/1",
        state=EmbargoConsentState.INVITED,
        rsvp_deadline=PUBLISHED,
    )
    participant = make(
        CaseParticipant,
        context=CASE,
        attributed_to="http://actor1:7999/api/v2/actors/actor1",
        case_roles=[CVDRole.VENDOR, CVDRole.CASE_OWNER],
        participant_statuses=[status],
        embargo_consents=[consent],
        removal_activity=f"{CASE}/activity/9",
    )
    return {
        "CaseLedgerEntry": entry,
        "ParticipantStatus": status,
        "CaseStatus": case_status,
        "CaseParticipant": participant,
        "EmbargoConsent": consent,
    }


# ---------------------------------------------------------------------------
# Drift
# ---------------------------------------------------------------------------


def test_artifact_path_is_the_one_the_hint_names() -> None:
    assert OUTPUT_PATH.as_posix().endswith(ARTIFACT)
    assert ARTIFACT in stale_hint(OUTPUT_PATH)


def test_committed_file_matches_a_fresh_export() -> None:
    # read_committed keeps line endings, so a CRLF copy fails here too.
    assert read_committed(OUTPUT_PATH) == render(), stale_hint(OUTPUT_PATH)


def test_stale_hint_names_the_regeneration_command() -> None:
    assert f"`{REGEN_COMMAND}`" in stale_hint(OUTPUT_PATH)


def test_check_passes_on_the_committed_file() -> None:
    main(["--check"])


def test_check_fails_on_a_stale_file_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "ui" / "src" / "data" / "ledgerTypes.ts"
    target.parent.mkdir(parents=True)
    target.write_text("// hand-edited\n", encoding="utf-8")
    monkeypatch.setattr(export_ledger_types, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(export_ledger_types, "OUTPUT_PATH", target)
    with pytest.raises(SystemExit) as excinfo:
        main(["--check"])
    assert excinfo.value.code == stale_hint(target)
    assert target.read_text(encoding="utf-8") == "// hand-edited\n"


def test_check_fails_on_a_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "ui" / "src" / "data" / "ledgerTypes.ts"
    monkeypatch.setattr(export_ledger_types, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(export_ledger_types, "OUTPUT_PATH", target)
    with pytest.raises(SystemExit):
        main(["--check"])
    assert not target.exists()


def test_write_mode_writes_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "ui" / "src" / "data" / "ledgerTypes.ts"
    monkeypatch.setattr(export_ledger_types, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(export_ledger_types, "OUTPUT_PATH", target)
    main([])
    assert read_committed(target) == render()


# ---------------------------------------------------------------------------
# The projection says what the models write
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "CaseLedgerEntry",
        "ParticipantStatus",
        "CaseStatus",
        "CaseParticipant",
        "EmbargoConsent",
    ],
)
def test_the_projected_keys_are_the_keys_the_model_writes(
    name: str, fields: dict[str, dict[str, export_ledger_types.FieldDef]]
) -> None:
    # A full AS2 dump (no exclude_none) writes every field the model has on
    # the wire, plus the JSON-LD context: the closed world of its keys.  An
    # empty language map is left out of every dump (#4471), so each holds one.
    instance = _instances()[name].model_copy(
        update={
            field: {"en": "text"}
            for field in ("content_map", "name_map", "summary_map")
        }
    )
    dumped = instance.model_dump(mode="json", by_alias=True)
    assert set(dumped) == set(fields[name])
    # And the model reads back every key it wrote.
    assert type(instance).model_validate(dumped) is not None


def test_participant_status_carries_vf_and_d_not_the_retired_keys(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    keys = set(fields["ParticipantStatus"])
    assert {"rmState", "vfState", "dState"} <= keys
    assert not keys & {"vfdState", "emConsentState", "vf_state", "d_state"}
    assert "vfdState" not in render()
    assert "emConsentState" not in render()


def test_enum_values_are_the_wire_values() -> None:
    _, enums = project()
    values = {name: list(enum.values) for name, enum in enums.items()}
    assert values == {
        "RmState": [m.name for m in RM],
        "VfState": [m.name for m in CS_vf],
        "DState": [m.name for m in CS_d],
        # cvdRole's own serializer writes the role names, not the values.
        "CvdRole": [m.name for m in CVDRole],
        "EmState": [m.name for m in EM],
        "PxaState": [m.name for m in CS_pxa],
        # caseRoles' serializer writes the role values, which label the lanes.
        "CaseRoles": [m.value for m in CVDRole],
        # A bare `state` key takes its model's name.
        "EmbargoConsentState": [m.value for m in EmbargoConsentState],
    }


def test_a_written_entry_requires_every_field_the_model_always_writes(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    required = {k for k, f in fields["CaseLedgerEntry"].items() if f.required}
    assert required == {
        "id",
        "type",
        "published",
        "context",
        "logIndex",
        "logObjectId",
        "semanticType",
        "payloadSnapshot",
        "prevLogHash",
        "entryHash",
        "receivedAt",
    }


def test_a_received_status_requires_only_what_the_model_refuses_without(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    def required(name: str) -> set[str]:
        return {k for k, f in fields[name].items() if f.required}

    # A received whole object without its author's time is refused
    # (CLP-15-011); a consent row carries none (CM-23-044).
    assert required("ParticipantStatus") == {"context", "published"}
    assert required("CaseStatus") == {"context", "published"}
    assert required("CaseParticipant") == {"published"}
    assert required("EmbargoConsent") == {"embargoId", "state"}


class _KeepsOneFieldLocal(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    kept_here: bool = Field(default=False, exclude=True)


def test_the_json_ld_context_is_projected_and_unwritten_fields_are_not(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    assert "@context" in fields["CaseLedgerEntry"]
    shapes, _ = project((LedgerType(_KeepsOneFieldLocal, "received"),))
    keys = {field.key for field in shapes["_KeepsOneFieldLocal"]}
    assert "@context" in keys
    assert not keys & {"keptHere", "kept_here"}


def test_the_rendered_file_types_shapes_against_its_own_vocabulary() -> None:
    text = render()
    assert "export const LEDGER_SHAPES = {" in text
    assert "satisfies Record<LedgerTypeName, LedgerTypeDefinition>" in text
    assert "export type VfState = (typeof VF_STATE_VALUES)[number]" in text
    assert "  vfState?: VfState | null\n" in text


# ---------------------------------------------------------------------------
# Fail fast on what the projection does not know
# ---------------------------------------------------------------------------


class _UnknownKind(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    tallies: set[int] = set()


class _Computed(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def derived(self) -> str:
        return "x"


class _Bounded(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    count: int = Field(default=0, ge=0, lt=10)
    tags: list[str] = Field(default_factory=lambda: ["x"], min_length=1)


class _Patterned(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    code: str = Field(default="A", pattern=r"^[A-Z]$")


class _TypedMapping(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    counts: dict[str, int] = {}


class _EnumValuedMapping(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    roles: dict[str, EmbargoConsentState] = {}


class _IntKeyedMapping(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    by_index: dict[int, str] = {}


class _NestedOptional(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    labels: list[str | None] = []


def test_a_typed_mapping_is_projected_with_its_value_shape() -> None:
    # Only dict[str, Any] is an untyped JSON object; dict[str, int] says more,
    # so its values keep their shape rather than being typed loosely.
    shapes, _ = project((LedgerType(_TypedMapping, "received"),))
    by_key = {field.key: field.shape for field in shapes["_TypedMapping"]}
    assert by_key["counts"] == {
        "kind": "map",
        "keys": {"kind": "string", "nonEmpty": False},
        "values": {"kind": "integer"},
    }


def test_a_mapping_value_is_projected_as_the_model_writes_it() -> None:
    """The value probe dumps an enum member through the mapping, so the
    shape carries the wire values, not the member names."""
    shapes, enums = project((LedgerType(_EnumValuedMapping, "received"),))
    by_key = {field.key: field.shape for field in shapes["_EnumValuedMapping"]}
    assert by_key["roles"]["kind"] == "map"
    assert by_key["roles"]["values"] == {"kind": "enum", "type": "Roles"}
    assert enums["Roles"].values == tuple(m.value for m in EmbargoConsentState)


def test_a_mapping_whose_keys_are_not_strings_fails_the_export() -> None:
    with pytest.raises(TypeError, match="keys are not str or NonEmptyString"):
        project((LedgerType(_IntKeyedMapping, "received"),))


@pytest.mark.spec("ARCH-25-008", "CS-08-001")
def test_the_language_maps_are_optional_non_blank_string_maps(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    """An empty map is left out of the dump (#4471), so no line needs one;
    a ``null`` map is read as empty, so a line may carry one."""
    non_empty = {"kind": "string", "nonEmpty": True}
    # The AS2 objects carry the maps; a tracking-ID entry is none.
    as2_objects = {
        lt.model.__name__
        for lt in LEDGER_TYPES
        if issubclass(lt.model, CoreObject)
    }
    for name, model in fields.items():
        if name not in as2_objects:
            continue
        for key in ("contentMap", "nameMap", "summaryMap"):
            field = model[key]
            assert field.shape == {
                "kind": "map",
                "keys": non_empty,
                "values": non_empty,
            }
            assert not field.required
            assert field.nullable


def test_the_null_reader_is_stripped_and_other_metadata_kept() -> None:
    """Only the ``null``-as-empty reader leaves the annotation; a constraint
    beside it still reaches the projection."""
    kept = annotated_types.Ge(0)
    annotation = Annotated[
        dict[str, int], BeforeValidator(absent_as_empty), kept
    ]

    stripped, reads_null = export_ledger_types._strip_absent_as_empty(
        annotation
    )

    assert reads_null
    assert typing.get_origin(stripped) is typing.Annotated
    assert typing.get_args(stripped) == (dict[str, int], kept)


def test_an_annotation_without_the_null_reader_is_left_alone() -> None:
    annotation = Annotated[dict[str, int], annotated_types.Ge(0)]

    assert export_ledger_types._strip_absent_as_empty(annotation) == (
        annotation,
        False,
    )


def test_the_payload_snapshot_is_an_untyped_object(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    shape = fields["CaseLedgerEntry"]["payloadSnapshot"].shape
    assert shape == {"kind": "object"}


def test_the_entry_names_its_case_as_a_non_empty_iri(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    """An entry's ``context`` is its case's URI, required (CLP-14-012)."""
    field = fields["CaseLedgerEntry"]["context"]
    assert field.required
    assert field.shape == {"kind": "string", "nonEmpty": True}


@pytest.mark.parametrize("key", ["to", "inReplyTo"])
def test_an_as2_reference_slot_is_an_object_or_non_empty_iri(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]], key: str
) -> None:
    """One embedded object (core or another layer's) or IRI, or a list (#3894).

    The core object and the already-built model both project to a JSON
    object, so the union carries that member once.
    """
    one = [{"kind": "object"}, {"kind": "string", "nonEmpty": True}]
    shape = fields["CaseLedgerEntry"][key].shape
    assert shape == {
        "kind": "union",
        "of": [*one, {"kind": "array", "items": {"kind": "union", "of": one}}],
    }


def test_a_nested_optional_fails_the_export_rather_than_dropping_none() -> (
    None
):
    with pytest.raises(TypeError, match="nested optional"):
        project((LedgerType(_NestedOptional, "received"),))


def test_integer_bounds_and_minimum_lengths_are_projected() -> None:
    shapes, _ = project((LedgerType(_Bounded, "received"),))
    by_key = {field.key: field.shape for field in shapes["_Bounded"]}
    assert by_key["count"] == {"kind": "integer", "minimum": 0, "maximum": 9}
    assert by_key["tags"]["minItems"] == 1


def test_the_log_index_minimum_reaches_the_ui(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    assert fields["CaseLedgerEntry"]["logIndex"].shape == {
        "kind": "integer",
        "minimum": -1,
    }


def test_a_constraint_the_projection_cannot_carry_fails_the_export() -> None:
    with pytest.raises(TypeError, match="constraint"):
        project((LedgerType(_Patterned, "received"),))


def test_an_unknown_annotation_fails_the_export() -> None:
    with pytest.raises(TypeError, match="No ledger shape"):
        project((LedgerType(_UnknownKind, "received"),))


def test_a_computed_field_fails_the_export() -> None:
    with pytest.raises(TypeError, match="computed fields"):
        project((LedgerType(_Computed, "received"),))


def test_the_exported_models_are_the_ledger_line_and_what_it_carries() -> None:
    assert [(lt.model, lt.role) for lt in LEDGER_TYPES] == [
        (CaseLedgerEntry, "written"),
        (ParticipantStatus, "received"),
        (ParticipantTrackingId, "received"),
        (CaseStatus, "received"),
        (CaseParticipant, "received"),
        (EmbargoConsent, "received"),
    ]


@pytest.mark.spec("CM-35-003")
def test_a_status_s_tracking_ids_are_a_set_keyed_on_value(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    """The UI refuses what the model refuses: two entries with one value."""
    tracking_ids = fields["ParticipantStatus"]["trackingIds"]
    assert tracking_ids.shape == {
        "kind": "array",
        "items": {"kind": "ref", "type": "ParticipantTrackingId"},
        "uniqueBy": "value",
    }
    entry = fields["ParticipantTrackingId"]
    assert entry["value"].required and not entry["value"].nullable
    assert not entry["tracker"].required and entry["tracker"].nullable


def test_a_participant_record_refers_to_its_statuses_and_consent_rows(
    fields: dict[str, dict[str, export_ledger_types.FieldDef]],
) -> None:
    participant = fields["CaseParticipant"]
    assert participant["caseRoles"].shape == {
        "kind": "array",
        "items": {"kind": "enum", "type": "CaseRoles"},
    }
    assert participant["participantStatuses"].shape["items"] == {
        "kind": "ref",
        "type": "ParticipantStatus",
    }
    # EmbargoConsent has a `state` field but travels as an object, so it is
    # a reference, not a bare-state dimension.
    assert participant["embargoConsents"].shape["items"] == {
        "kind": "ref",
        "type": "EmbargoConsent",
    }


class _StatefulRow(CoreObject):
    """A ``state`` field and an object on the wire, like ``EmbargoConsent``."""

    state: EmbargoConsentState
    label: str = "row"


class _HoldsRows(CoreObject):
    """No ``type_``, so it is not registered in the core vocabulary."""

    rows: list[_StatefulRow] = []


def test_an_exported_model_with_a_state_field_is_a_reference() -> None:
    shapes, enums = project(
        (
            LedgerType(_HoldsRows, "received"),
            LedgerType(_StatefulRow, "received"),
        )
    )
    rows = {f.key: f.shape for f in shapes["_HoldsRows"]}["rows"]
    assert rows["items"] == {"kind": "ref", "type": "_StatefulRow"}
    assert enums["_StatefulRowState"].values == tuple(
        m.value for m in EmbargoConsentState
    )
