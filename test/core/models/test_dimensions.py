#!/usr/bin/env python
"""Unit tests for vultron/core/models/dimensions.py."""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import activate
from test.support.objects import make, with_times
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    EmDimension,
    PxaDimension,
    RmDimension,
    dimension_state,
    is_dimension_model,
)
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.rm import RM, RM_Trigger
from vultron.errors import VultronInvalidStateTransitionError


class TestEmDimension:
    def test_default_state(self) -> None:
        d = EmDimension()
        assert d.state == EM.NONE

    def test_construct_from_enum(self) -> None:
        d = EmDimension(state=EM.ACTIVE)
        assert d.state == EM.ACTIVE

    def test_construct_from_string(self) -> None:
        d = EmDimension.model_validate({"state": "ACTIVE"})
        assert d.state == EM.ACTIVE

    def test_is_active_true(self) -> None:
        assert EmDimension(state=EM.ACTIVE).is_active()

    def test_is_active_revise(self) -> None:
        assert EmDimension(state=EM.REVISE).is_active()

    def test_is_active_false(self) -> None:
        assert not EmDimension(state=EM.NONE).is_active()

    def test_is_proposed(self) -> None:
        assert EmDimension(state=EM.PROPOSED).is_proposed()
        assert not EmDimension(state=EM.ACTIVE).is_proposed()

    def test_is_exited(self) -> None:
        assert EmDimension(state=EM.EXITED).is_exited()
        assert not EmDimension(state=EM.ACTIVE).is_exited()

    def test_is_none(self) -> None:
        assert EmDimension(state=EM.NONE).is_none()
        assert not EmDimension(state=EM.ACTIVE).is_none()

    def test_serialization_roundtrip(self) -> None:
        d = EmDimension(state=EM.ACTIVE)
        json_str = d.model_dump_json()
        d2 = EmDimension.model_validate_json(json_str)
        assert d2.state == EM.ACTIVE

    def test_state_mutation_raises(self) -> None:
        """``EmDimension`` is frozen: assigning to .state raises (SDO-03-010)."""
        d = EmDimension(state=EM.NONE)
        with pytest.raises(ValidationError):
            d.state = EM.ACTIVE  # type: ignore[misc]

    def test_status_em_assignment_raises(self) -> None:
        """``CaseStatus.em`` is a frozen field: reassignment raises (SDO-03-010)."""
        status = make(CaseStatus, context="urn:case:1")
        with pytest.raises(ValidationError):
            status.em = EmDimension(state=EM.ACTIVE)  # type: ignore[misc]

    def test_status_em_state_assignment_raises(self) -> None:
        """Writing to ``status.em.state`` raises because EmDimension is frozen."""
        status = make(CaseStatus, context="urn:case:1")
        with pytest.raises(ValidationError):
            status.em.state = EM.ACTIVE  # type: ignore[misc]

    @pytest.mark.parametrize(
        ("flat", "value"), [("em_state", EM.ACTIVE), ("pxa_state", CS_pxa.PXA)]
    )
    def test_flat_assignment_raises(
        self, flat: str, value: CS_pxa | EM
    ) -> None:
        """A flat spelling such as ``status.em_state = X`` raises (SDO-03-010)."""
        status = make(CaseStatus, context="urn:case:1")
        with pytest.raises(ValidationError, match="no attribute"):
            setattr(status, flat, value)
        assert status.em.state == EM.NONE
        assert status.pxa.state == CS_pxa.pxa

    def test_case_register_step_still_stamps_frozen_status(self) -> None:
        """A register step re-stamps EM onto the frozen status (AC-3, ADR-0122)."""
        case = make(
            VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="urn:uuid:case-4375",
            case_statuses=[make(CaseStatus, context="urn:uuid:case-4375")],
        )
        before = case.current_status
        activate(case, "urn:uuid:embargo-4375")
        assert case.em_state == EM.ACTIVE
        assert case.current_status.em.state == EM.ACTIVE
        # the stamp replaced the status by copy; the old one is untouched
        assert before.em.state == EM.NONE

    def test_model_copy_with_em_update_works(self) -> None:
        """``model_copy(update={"em": ...})`` is the legitimate write path (ADR-0122)."""
        status = make(CaseStatus, context="urn:case:1")
        stamped = status.model_copy(
            update={"em": EmDimension(state=EM.ACTIVE)}
        )
        assert stamped.em.state == EM.ACTIVE
        # original is unchanged
        assert status.em.state == EM.NONE


class TestPxaDimension:
    def test_default_state(self) -> None:
        d = PxaDimension()
        assert d.state == CS_pxa.pxa

    def test_construct_from_enum(self) -> None:
        d = PxaDimension(state=CS_pxa.Pxa)
        assert d.state == CS_pxa.Pxa

    def test_construct_from_string(self) -> None:
        d = PxaDimension.model_validate({"state": "pxa"})
        assert d.state == CS_pxa.pxa

    def test_is_embargo_eligible(self) -> None:
        assert PxaDimension(state=CS_pxa.pxa).is_embargo_eligible()
        assert not PxaDimension(state=CS_pxa.Pxa).is_embargo_eligible()

    def test_is_public_aware(self) -> None:
        assert PxaDimension(state=CS_pxa.Pxa).is_public_aware()
        assert not PxaDimension(state=CS_pxa.pxa).is_public_aware()


class TestRmDimension:
    def test_default_state(self) -> None:
        d = RmDimension()
        assert d.state == RM.START

    def test_construct_from_enum(self) -> None:
        d = RmDimension(state=RM.RECEIVED)
        assert d.state == RM.RECEIVED

    def test_construct_from_string(self) -> None:
        d = RmDimension.model_validate({"state": "RECEIVED"})
        assert d.state == RM.RECEIVED

    def test_transition_returns_new_object(self) -> None:
        d = RmDimension(state=RM.START)
        d2 = d.transition(RM_Trigger.RECEIVE)
        assert d2 is not d
        assert d.state == RM.START
        assert d2.state == RM.RECEIVED

    def test_transition_invalid_raises(self) -> None:
        d = RmDimension(state=RM.CLOSED)
        with pytest.raises(VultronInvalidStateTransitionError):
            d.transition(RM_Trigger.RECEIVE)

    def test_is_validated(self) -> None:
        assert RmDimension(state=RM.VALID).is_validated()
        assert not RmDimension(state=RM.RECEIVED).is_validated()

    def test_is_accepted(self) -> None:
        assert RmDimension(state=RM.ACCEPTED).is_accepted()
        assert not RmDimension(state=RM.START).is_accepted()

    def test_is_closed(self) -> None:
        assert RmDimension(state=RM.CLOSED).is_closed()
        assert not RmDimension(state=RM.ACCEPTED).is_closed()

    def test_is_terminal(self) -> None:
        assert RmDimension(state=RM.CLOSED).is_terminal()
        assert not RmDimension(state=RM.ACCEPTED).is_terminal()

    def test_serialization_roundtrip(self) -> None:
        d = RmDimension(state=RM.ACCEPTED)
        d2 = RmDimension.model_validate_json(d.model_dump_json())
        assert d2.state == RM.ACCEPTED


class TestCaseStatusCarriesNoFlatShim:
    """SDO-03-003 / SDO-03-005: the flat ``em_state`` / ``pxa_state`` are gone."""

    @pytest.mark.spec("SDO-03-003")
    @pytest.mark.parametrize("flat", ["em_state", "pxa_state"])
    def test_case_status_defines_no_flat_property(self, flat: str) -> None:
        """No getter, setter or field survives under the flat name (SDO-03-003)."""
        assert not hasattr(CaseStatus, flat)
        assert flat not in CaseStatus.model_fields
        assert not hasattr(make(CaseStatus, context="urn:case:1"), flat)

    @pytest.mark.spec("SDO-03-003")
    @pytest.mark.spec("SDO-03-005")
    @pytest.mark.spec("SDO-03-008")
    @pytest.mark.parametrize(
        ("flat", "value"), [("em_state", "ACTIVE"), ("pxa_state", "PXA")]
    )
    def test_flat_input_key_is_refused_by_extra_forbid(
        self, flat: str, value: str
    ) -> None:
        """A flat key raises through ``extra="forbid"`` (SDO-03-008)."""
        with pytest.raises(ValidationError) as excinfo:
            CaseStatus.model_validate(
                with_times(CaseStatus, {"context": "urn:case:1", flat: value})
            )
        assert [e["type"] for e in excinfo.value.errors()] == [
            "extra_forbidden"
        ]
        assert [e["loc"] for e in excinfo.value.errors()] == [(flat,)]

    @pytest.mark.parametrize(
        ("key", "value", "read"),
        [
            ("emState", "NONE", lambda s: s.em.state),
            ("em", "NONE", lambda s: s.em.state),
            ("pxaState", "PXA", lambda s: s.pxa.state),
            ("pxa", "PXA", lambda s: s.pxa.state),
        ],
    )
    def test_wire_and_field_spellings_are_accepted(
        self, key: str, value: str, read: Callable[..., Any]
    ) -> None:
        """``emState``/``em`` and ``pxaState``/``pxa`` stay accepted (AC-2)."""
        status = CaseStatus.model_validate(
            with_times(CaseStatus, {"context": "urn:case:1", key: value})
        )
        assert read(status).name == value

    @pytest.mark.spec("SDO-03-009")
    def test_no_reject_guard_validator(self) -> None:
        """The refusal is ``extra="forbid"``, not a before-validator (SDO-03-009)."""
        validators = CaseStatus.__pydantic_decorators__.model_validators
        own_before = [
            name
            for name, v in validators.items()
            if v.info.mode == "before"
            and getattr(v.func, "__qualname__", "").startswith("CaseStatus.")
        ]
        assert own_before == []


class TestDimensionStateRead:
    """``dimension_state`` / ``is_dimension_model`` (#4376)."""

    def test_reads_the_state_of_a_dimension(self) -> None:
        status = make(
            CaseStatus,
            context="urn:case:1",
            pxa=PxaDimension(state=CS_pxa.PXa),
        )
        assert dimension_state(status, "pxa") is CS_pxa.PXa
        assert dimension_state(status, "em") is EM.NONE

    @pytest.mark.parametrize(
        "carrier",
        [None, "urn:case-status:ref", object(), SimpleNamespace(pxa=None)],
        ids=["none", "bare-reference", "no-dimension", "none-dimension"],
    )
    def test_no_dimension_reads_as_none(self, carrier) -> None:
        assert dimension_state(carrier, "pxa") is None

    def test_flat_attribute_is_not_read(self) -> None:
        """A retired flat ``pxa_state`` is not a fallback (SDO-03-003)."""
        assert dimension_state(SimpleNamespace(pxa_state="PXA"), "pxa") is None

    @pytest.mark.parametrize(
        ("annotation", "expected"),
        [
            (PxaDimension, True),
            (EmDimension, True),
            (RmDimension, True),
            (CaseStatus, False),
            (CS_pxa, False),
            (str, False),
            (PxaDimension | None, False),
            # A `state` field, but it travels as an object (#4729).
            (EmbargoConsent, False),
        ],
    )
    def test_is_dimension_model(self, annotation, expected: bool) -> None:
        assert is_dimension_model(annotation) is expected
