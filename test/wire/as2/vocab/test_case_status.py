#!/usr/bin/env python
"""
Tests for as_CaseStatus and as_ParticipantStatus empty-string field validation
(CS-08-001).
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

import unittest
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from test.support.objects import make, with_times
from vultron.core.models.case_status import CaseStatus as CoreCaseStatus
from vultron.core.models.participant_status import (
    ParticipantStatus as CoreParticipantStatus,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)

CASE_ID = "https://example.org/cases/case-001"
ACTOR_ID = "https://example.org/actors/alice"


class TestCaseStatusContextField(unittest.TestCase):
    """Tests for as_CaseStatus.context empty-string validation (CS-08-001)."""

    def test_context_is_required(self) -> None:
        """context is required: a status with no case is not a protocol object.

        This asserted the opposite — that ``context=None`` was valid — because the
        deleted wire class was deliberately lenient (ARCH-12-002 made the wire
        branch accept anything so a malformed peer message could still be parsed
        and reported). ARCH-25-003 (ADR-0099) leaves only the core class, which is
        fail-fast (ARCH-10-001): ``context`` names the case the status belongs to,
        and a status belonging to no case cannot be acted on.
        """
        with pytest.raises(ValidationError):
            make(as_CaseStatus, context=None)  # type: ignore[arg-type]

    def test_context_non_empty_accepted(self) -> None:
        """context with a non-empty string (case ID) is valid."""
        cs = make(as_CaseStatus, context=CASE_ID)
        assert cs.context == CASE_ID

    def test_context_empty_string_rejected(self) -> None:
        """context must not be an empty string (CS-08-001)."""
        with pytest.raises(ValidationError) as exc_info:
            make(as_CaseStatus, context="")
        assert "must be a non-empty string" in str(exc_info.value)

    def test_context_whitespace_only_rejected(self) -> None:
        """context must not be whitespace-only (CS-08-001)."""
        with pytest.raises(ValidationError) as exc_info:
            make(as_CaseStatus, context="   ")
        assert "must be a non-empty string" in str(exc_info.value)


class TestParticipantStatusTrackingIdsField(unittest.TestCase):
    """as_ParticipantStatus.tracking_ids entries are non-empty (CS-08-001)."""

    def _status(self, *entries: dict[str, str]) -> as_ParticipantStatus:
        return make(
            as_ParticipantStatus,
            attributed_to=ACTOR_ID,
            context=CASE_ID,
            tracking_ids=list(entries),
        )

    def test_no_tracking_ids_is_an_empty_set(self) -> None:
        """A status built with none holds an empty list (CM-35-001)."""
        ps = make(
            as_ParticipantStatus, attributed_to=ACTOR_ID, context=CASE_ID
        )
        assert ps.tracking_ids == []

    def test_an_entry_without_a_tracker_is_accepted(self) -> None:
        """``tracker`` is optional (CM-35-001)."""
        (entry,) = self._status({"value": "TICKET-123"}).tracking_ids
        assert (entry.value, entry.tracker) == ("TICKET-123", None)

    def test_a_blank_value_or_tracker_is_rejected(self) -> None:
        """Neither field may be empty or whitespace-only (CS-08-001)."""
        for entry in (
            {"value": ""},
            {"value": "   "},
            {"value": "TICKET-123", "tracker": ""},
            {"value": "TICKET-123", "tracker": "   "},
        ):
            with self.subTest(entry=entry):
                with pytest.raises(ValidationError) as exc_info:
                    self._status(entry)
                assert "must be a non-empty string" in str(exc_info.value)

    def test_the_retired_single_tracking_id_is_refused(self) -> None:
        """``tracking_id`` is gone, with no backward compatibility (CM-35)."""
        for key in ("tracking_id", "trackingId"):
            with self.subTest(key=key):
                with pytest.raises(ValidationError, match=key):
                    make(
                        as_ParticipantStatus,
                        attributed_to=ACTOR_ID,
                        context=CASE_ID,
                        **{key: "TICKET-123"},
                    )


class TestAs2RoundTripPreservesPublished(unittest.TestCase):
    """An AS2 round-trip must not regenerate published (regression: #2511).

    This tested ``as_CaseStatus.from_core(core)``. There is no ``from_core`` after
    ARCH-25-003 (ADR-0099) — the wire class *is* the core class — so the projection this
    guarded cannot regenerate anything.

    The risk #2511 describes survives the collapse in a different place: a
    ``published`` timestamp has a ``default_factory``, so any path that rebuilds an
    object from a payload can quietly stamp "now" over the original. Serialising to
    AS2 and reading it back is that path now, so that is what is asserted.
    """

    _FIXED_TIME = datetime(2020, 1, 1, 0, 0, 0, tzinfo=UTC)

    def test_as2_round_trip_preserves_published(self) -> None:
        core = make(
            CoreCaseStatus, context=CASE_ID, published=self._FIXED_TIME
        )
        rebuilt = as_CaseStatus.model_validate(
            with_times(
                as_CaseStatus, core.model_dump(by_alias=True, mode="json")
            )
        )
        assert rebuilt.published == self._FIXED_TIME


class TestCoerceUnknownEnumNames(unittest.TestCase):
    """Unknown enum name strings must raise ValidationError, not KeyError (#2964).

    Pydantic v2 only catches ValueError/AssertionError from field validators.
    Using Enum[name] raises KeyError on unknown inputs, which propagates as a
    500-class error instead of a clean 422 ValidationError.
    """

    def test_vf_state_unknown_raises_validation_error(self) -> None:
        """as_ParticipantStatus with bogus vf raises ValidationError."""
        with pytest.raises(ValidationError):
            make(
                as_ParticipantStatus,
                attributed_to=ACTOR_ID,
                context=CASE_ID,
                vf="BOGUS_VF",  # type: ignore[arg-type]
            )

    def test_d_state_unknown_raises_validation_error(self) -> None:
        """as_ParticipantStatus with bogus d raises ValidationError."""
        with pytest.raises(ValidationError):
            make(
                as_ParticipantStatus,
                attributed_to=ACTOR_ID,
                context=CASE_ID,
                d="BOGUS_D",  # type: ignore[arg-type]
            )

    def test_pxa_state_unknown_raises_validation_error(self) -> None:
        """as_CaseStatus with bogus pxa raises ValidationError."""
        with pytest.raises(ValidationError):
            make(as_CaseStatus, pxa="BOGUS_PXA")  # type: ignore[arg-type]

    def test_em_state_unknown_raises_validation_error(self) -> None:
        """as_CaseStatus with bogus em raises ValidationError."""
        with pytest.raises(ValidationError):
            make(as_CaseStatus, em="BOGUS_EM")  # type: ignore[arg-type]

    def test_rm_state_unknown_raises_validation_error(self) -> None:
        """as_ParticipantStatus with bogus rm raises ValidationError."""
        with pytest.raises(ValidationError):
            make(
                as_ParticipantStatus,
                attributed_to=ACTOR_ID,
                context=CASE_ID,
                rm="BOGUS_RM",  # type: ignore[arg-type]
            )

    def test_retired_consent_key_raises_validation_error(self) -> None:
        """A retired scalar-consent key is refused, not silently dropped (ADR-0122)."""
        for key in ("emConsentState", "em_consent_state", "embargoAdherence"):
            with self.subTest(key=key), pytest.raises(ValidationError):
                as_ParticipantStatus.model_validate(
                    with_times(
                        as_ParticipantStatus,
                        {
                            "attributed_to": ACTOR_ID,
                            "context": CASE_ID,
                            key: "X",
                        },
                    )
                )


class TestAs2RoundTripPreservesFields(unittest.TestCase):
    """An AS2 round-trip must preserve published and cvd_role (#2511).

    The ``from_core`` counterpart of ``TestAs2RoundTripPreservesPublished`` — see
    that docstring for why the projection these guarded no longer exists and why
    the round-trip is the successor path.
    """

    _FIXED_TIME = datetime(2020, 1, 1, 0, 0, 0, tzinfo=UTC)

    def test_as2_round_trip_preserves_published(self) -> None:
        core = make(
            CoreParticipantStatus,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
            published=self._FIXED_TIME,
        )
        rebuilt = as_ParticipantStatus.model_validate(
            with_times(
                as_ParticipantStatus,
                core.model_dump(by_alias=True, mode="json"),
            )
        )
        assert rebuilt.published == self._FIXED_TIME

    def test_as2_round_trip_preserves_cvd_role(self) -> None:
        expected_roles = [CVDRole.REPORTER, CVDRole.VENDOR]
        core = make(
            CoreParticipantStatus,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
            cvd_role=expected_roles,
        )
        rebuilt = as_ParticipantStatus.model_validate(
            with_times(
                as_ParticipantStatus,
                core.model_dump(by_alias=True, mode="json"),
            )
        )
        assert expected_roles == rebuilt.cvd_role


class TestRetiredVfdKeyRejection(unittest.TestCase):
    """A retired vfd key must raise ValidationError, not escape Pydantic (#2905).

    The per-class ``_reject_retired_vfd_keys`` guard these rows were written
    for is gone (#3921, SDO-03-008): ``extra="forbid"`` alone now refuses the
    key on direct validation, and the parse edge refuses it by name on inbound
    data (MV-11-002).  The rows still pin that the refusal is a Pydantic
    ``ValidationError`` rather than an exception escaping ``model_validate()``.
    """

    def test_vfd_state_snake_raises_validation_error(self) -> None:
        """vfd_state in inbound data raises ValidationError, not a raw exception."""
        with pytest.raises(ValidationError):
            as_ParticipantStatus.model_validate(
                with_times(
                    as_ParticipantStatus,
                    {
                        "context": CASE_ID,
                        "attributed_to": ACTOR_ID,
                        "vfd_state": "VFD",
                    },
                )
            )

    def test_vfd_state_camel_raises_validation_error(self) -> None:
        """vfdState in inbound data raises ValidationError, not a raw exception."""
        with pytest.raises(ValidationError):
            as_ParticipantStatus.model_validate(
                with_times(
                    as_ParticipantStatus,
                    {
                        "context": CASE_ID,
                        "attributed_to": ACTOR_ID,
                        "vfdState": "VFD",
                    },
                )
            )

    def test_valid_data_without_vfd_state_constructs_normally(self) -> None:
        """Sanity check: valid data without vfd_state still constructs OK."""
        ps = make(
            as_ParticipantStatus,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
        )
        assert ps.context == CASE_ID


if __name__ == "__main__":
    unittest.main()
