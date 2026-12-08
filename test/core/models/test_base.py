"""Tests for CoreObject base class and domain model inheritance."""

from typing import Any, Self

import pytest
from pydantic import ValidationError, model_validator

from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import FAR_FUTURE
from test.support.objects import make
from vultron.core.models.activity import (
    VultronAccept,
    VultronActivity,
    VultronCreateCaseActivity,
    VultronOffer,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.base import CoreObject, ValidatedAssignmentMixin
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.note import VultronNote
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report import VulnerabilityReport

DOMAIN_OBJECT_CLASSES = [
    VulnerabilityReport,
    VulnerabilityCase,
    VultronNote,
    CaseParticipant,
    CaseStatus,
    EmbargoEvent,
    VultronService,
    VultronActivity,
    VultronOffer,
    VultronAccept,
    VultronCreateCaseActivity,
]

_FUTURE_DT = FAR_FUTURE  # far-future; relative so tests do not time-bomb

REQUIRED_KWARGS: dict[type, dict] = {
    VultronNote: {"content": "test content"},
    VulnerabilityCase: {"attributed_to": CASE_OWNER_ID},
    CaseParticipant: {
        "context": "urn:uuid:case-123",
    },
    CaseStatus: {
        "context": "urn:uuid:case-123",
        "attributed_to": "urn:uuid:actor-456",
    },
    EmbargoEvent: {
        "context": "urn:uuid:case-123",
        "end_time": _FUTURE_DT,
    },
    VultronActivity: {
        "type_": "Announce",
        "actor": "https://example.org/actors/test",
    },
    VultronOffer: {"actor": "https://example.org/actors/test"},
    VultronAccept: {"actor": "https://example.org/actors/test"},
    VultronCreateCaseActivity: {"actor": "https://example.org/actors/test"},
}


def make_instance[T: CoreObject](cls: type[T], **extra: Any) -> T:
    """Create a domain object instance with minimum required fields plus any extras."""
    kwargs = dict(REQUIRED_KWARGS.get(cls, {}))
    kwargs.update(extra)
    return make(cls, **kwargs)


@pytest.mark.parametrize("cls", DOMAIN_OBJECT_CLASSES)
def test_inherits_from_core_object(cls: type[CoreObject]) -> None:

    assert issubclass(cls, CoreObject)


@pytest.mark.parametrize("cls", DOMAIN_OBJECT_CLASSES)
def test_has_as_id(cls: type[CoreObject]) -> None:

    obj = make_instance(cls)
    assert obj.id_.startswith("urn:uuid:")


@pytest.mark.parametrize("cls", DOMAIN_OBJECT_CLASSES)
def test_has_as_type(cls: type[CoreObject]) -> None:

    obj = make_instance(cls)
    assert obj.type_


#: Classes that derive a display ``name`` from their own state when the caller
#: supplies none, so ``name`` is legitimately non-None on a bare instance.
#: ARCH-25-005 (ADR-0099) moved that derivation from the wire class onto the core
#: class, which is what makes these the exception — the label is a function of
#: the object's state, and the class that holds the state owns it.
DERIVES_ITS_OWN_NAME = frozenset({CaseStatus, EmbargoEvent})


@pytest.mark.parametrize("cls", DOMAIN_OBJECT_CLASSES)
def test_has_name_field(cls: type[CoreObject]) -> None:

    obj = make_instance(cls)
    if cls in DERIVES_ITS_OWN_NAME:
        assert obj.name, f"{cls.__name__} should derive a display name"
    else:
        assert obj.name is None
    named = make_instance(cls, name="test")
    assert named.name == "test", "an explicit name must always win"


def test_vultron_participant_status_context_required() -> None:
    with pytest.raises(ValidationError):
        make(ParticipantStatus)
    ps = make(ParticipantStatus, context="urn:uuid:case-123")
    assert issubclass(ParticipantStatus, CoreObject)
    assert ps.id_.startswith("urn:uuid:")
    assert ps.type_ == "ParticipantStatus"
    assert ps.context == "urn:uuid:case-123"


def test_vultron_activity_as_type_required() -> None:
    with pytest.raises(ValidationError):
        make(
            VultronActivity,
            actor="https://example.org/actors/test",
        )
    act = make(
        VultronActivity, type_="Offer", actor="https://example.org/actors/test"
    )
    assert act.type_ == "Offer"


def test_domain_object_as_id_unique() -> None:
    a = make(VulnerabilityReport)
    b = make(VulnerabilityReport)
    assert a.id_ != b.id_


def test_domain_object_expected_as_types() -> None:
    assert make(VulnerabilityReport).type_ == "VulnerabilityReport"
    assert (
        make(VulnerabilityCase, attributed_to=CASE_OWNER_ID).type_
        == "VulnerabilityCase"
    )
    assert make(VultronNote, content="test").type_ == "Note"
    assert (
        make(
            CaseParticipant, context="urn:uuid:c", attributed_to="urn:uuid:a"
        ).type_
        == "CaseParticipant"
    )
    assert (
        make(
            CaseStatus, context="urn:uuid:c", attributed_to="urn:uuid:a"
        ).type_
        == "CaseStatus"
    )
    assert (
        make(EmbargoEvent, context="urn:uuid:c", end_time=_FUTURE_DT).type_
        == "EmbargoEvent"
    )
    assert make(VultronService).type_ == "Service"
    _test_actor = "https://example.org/actors/test"
    assert make(VultronOffer, actor=_test_actor).type_ == "Offer"
    assert make(VultronAccept, actor=_test_actor).type_ == "Accept"
    assert make(VultronCreateCaseActivity, actor=_test_actor).type_ == "Create"


def test_vultron_note_content_required() -> None:
    with pytest.raises(ValidationError):  # ruff-baseline #3353
        make(VultronNote)
    note = make(VultronNote, content="test content")
    assert note.content == "test content"


def test_vultron_participant_required_fields() -> None:
    """CaseParticipant has no required fields (migrated to CoreObject).

    Both context and attributed_to are optional; when attributed_to is
    provided, name is auto-derived from it.
    """
    p_empty = make(CaseParticipant)
    assert p_empty.context is None

    p = make(
        CaseParticipant,
        context="urn:uuid:case-123",
        attributed_to="urn:uuid:actor-456",
    )
    assert p.context == "urn:uuid:case-123"
    assert p.attributed_to == "urn:uuid:actor-456"
    assert p.name == "urn:uuid:actor-456"


def test_vultron_case_status_required_fields() -> None:
    with pytest.raises(ValidationError):  # ruff-baseline #3353
        make(CaseStatus)
    # attributed_to is optional; context alone is sufficient
    cs_no_attr = make(CaseStatus, context="urn:uuid:case-123")
    assert cs_no_attr.context == "urn:uuid:case-123"
    assert cs_no_attr.attributed_to is None
    cs = make(
        CaseStatus,
        context="urn:uuid:case-123",
        attributed_to="urn:uuid:actor-456",
    )
    assert cs.context == "urn:uuid:case-123"
    assert cs.attributed_to == "urn:uuid:actor-456"


def test_vultron_embargo_event_required_fields() -> None:
    # context is required; omitting it must raise
    with pytest.raises(ValidationError):  # ruff-baseline #3353
        make(EmbargoEvent, end_time=_FUTURE_DT)
    # end_time is required too — no implicit default duration (EP-04-023,
    # #3404); context alone is not sufficient
    with pytest.raises(ValidationError):  # ruff-baseline #3353
        make(EmbargoEvent, context="urn:uuid:case-123")
    # both supplied is the only valid construction
    em = make(EmbargoEvent, context="urn:uuid:case-123", end_time=_FUTURE_DT)
    assert em.context == "urn:uuid:case-123"
    assert em.end_time == _FUTURE_DT


def test_vultron_case_init_case_statuses() -> None:
    case_with_actor = make(
        VulnerabilityCase, attributed_to="urn:uuid:actor-123"
    )
    assert len(case_with_actor.case_statuses) == 1
    assert isinstance(case_with_actor.case_statuses[0], CaseStatus)
    assert case_with_actor.case_statuses[0].context == case_with_actor.id_
    assert (
        case_with_actor.case_statuses[0].attributed_to == "urn:uuid:actor-123"
    )

    case_existing_statuses = make(
        VulnerabilityCase,
        attributed_to="urn:uuid:actor-123",
        case_statuses=[
            make(
                CaseStatus,
                context="urn:uuid:case-123",
                attributed_to="urn:uuid:actor-456",
            )
        ],
    )
    assert len(case_existing_statuses.case_statuses) == 1
    assert isinstance(case_existing_statuses.case_statuses[0], CaseStatus)
    assert case_existing_statuses.case_statuses[0].attributed_to is not None
    assert (
        case_existing_statuses.case_statuses[0].attributed_to
        == "urn:uuid:actor-456"
    )


def test_vultron_case_rewrites_status_context_to_case_id() -> None:
    """An inline status belongs to the case holding it (``set_cs_context``)."""
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        case_statuses=[
            make(
                CaseStatus,
                context="urn:uuid:other",
                attributed_to="urn:uuid:a",
            )
        ],
    )
    status = case.case_statuses[0]
    assert isinstance(status, CaseStatus)
    assert status.context == case.id_


# ---------------------------------------------------------------------------
# A refused assignment keeps the earlier value (ARCH-21-010)
# ---------------------------------------------------------------------------


@pytest.mark.spec("ARCH-21-010")
def test_a_value_a_field_rule_refuses_is_not_kept() -> None:
    """Pydantic keeps a value a field rule refuses out of the model; the
    rollback must not disturb that (ARCH-21-010)."""
    note = make(VultronNote, content="Held")
    fields_set = set(note.model_fields_set)

    with pytest.raises(ValidationError):
        note.content = ""

    assert note.content == "Held"
    assert note.model_fields_set == fields_set


@pytest.mark.spec("ARCH-21-010")
def test_a_value_a_model_rule_refuses_is_not_kept() -> None:
    """A ``mode="after"`` validator runs once the value is written, so the
    write is undone when it refuses (CM-05-026)."""
    reference = make(
        CaseReference, url={"href": "https://example.org/a"}, public=False
    )
    fields_set = set(reference.model_fields_set)

    with pytest.raises(ValidationError, match="CM-05-026"):
        reference.discloses_vul = True

    assert reference.discloses_vul is False
    assert reference.model_fields_set == fields_set
    assert reference.model_dump()["discloses_vul"] is False


@pytest.mark.spec("ARCH-21-010")
def test_an_accepted_assignment_is_kept_and_recorded_as_set() -> None:
    reference = make(
        CaseReference, url={"href": "https://example.org/a"}, public=True
    )

    reference.discloses_vul = True

    assert reference.discloses_vul is True
    assert "discloses_vul" in reference.model_fields_set


class _Gate(ValidatedAssignmentMixin):
    """Two flags a model rule refuses together, *how* naming the error."""

    a: bool = False
    b: bool
    how: str = "value"

    @model_validator(mode="after")
    def _not_both(self) -> Self:
        if self.a and self.b:
            if self.how == "runtime":
                raise RuntimeError("both flags")
            raise ValueError("both flags")
        return self


@pytest.mark.spec("ARCH-21-010")
def test_a_value_refused_by_an_unwrapped_error_is_not_kept() -> None:
    """A validator error Pydantic does not wrap refuses the value too."""
    gate = _Gate(a=True, b=False, how="runtime")

    with pytest.raises(RuntimeError):
        gate.b = True

    assert gate.b is False


@pytest.mark.spec("ARCH-21-010")
def test_a_refused_value_for_a_field_the_model_did_not_hold_is_dropped() -> (
    None
):
    """A model built without validation may hold no value for a field; a
    refused assignment leaves it holding none."""
    gate = _Gate.model_construct(a=True)
    assert "b" not in gate.__dict__

    with pytest.raises(ValidationError):
        gate.b = True

    assert "b" not in gate.__dict__
    assert "b" not in gate.model_fields_set
