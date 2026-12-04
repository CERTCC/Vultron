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

"""
Tests for EmbargoPolicy Pydantic model (EP-01-001 to EP-01-004,
DUR-01-001, DUR-04-001, DUR-04-002, DUR-05-001, DUR-05-002).
"""

import json
import unittest
from datetime import timedelta
from typing import cast

import pytest
from pydantic import ValidationError

import vultron.wire.as2.vocab.objects.embargo_policy as ep_module
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make, with_times
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.db_record import object_to_record
from vultron.core.models.enums import VultronObjectType as VO_type

ACTOR_ID = "https://example.org/actors/vendor"

# Canonical ISO 8601 durations used across tests
_P90D = timedelta(days=90)
_P45D = timedelta(days=45)
_P180D = timedelta(days=180)
_P60D = timedelta(days=60)


class TestEmbargoPolicyCreation(unittest.TestCase):
    """Test EmbargoPolicy model creation — EP-01-001 through EP-01-003."""

    def setUp(self) -> None:
        self.policy = make(
            ep_module.as_EmbargoPolicy,
            attributed_to=ACTOR_ID,
            preferred_duration="P90D",
            minimum_duration="P45D",
            maximum_duration="P180D",
            content="Prefer 90 days; shorter for critical.",
        )

    def test_creation_with_all_fields(self) -> None:
        p = self.policy
        assert p.attributed_to == ACTOR_ID
        assert p.preferred_duration == _P90D
        assert p.minimum_duration == _P45D
        assert p.maximum_duration == _P180D
        assert p.content == "Prefer 90 days; shorter for critical."
        assert p.type_ == VO_type.EMBARGO_POLICY

    def test_creation_accepts_timedelta_directly(self) -> None:
        p = make(
            ep_module.as_EmbargoPolicy,
            attributed_to=ACTOR_ID,
            preferred_duration=_P60D,
        )
        assert p.preferred_duration == _P60D

    def test_creation_with_required_fields_only(self) -> None:
        p = make(
            ep_module.as_EmbargoPolicy,
            attributed_to=ACTOR_ID,
            preferred_duration="P60D",
        )
        assert p.preferred_duration == _P60D
        assert p.minimum_duration is None
        assert p.maximum_duration is None
        assert p.content is None

    def test_attributed_to_required(self) -> None:
        with pytest.raises(ValidationError):
            make(ep_module.as_EmbargoPolicy, preferred_duration="P90D")

    def test_preferred_duration_required(self) -> None:
        with pytest.raises(ValidationError):
            make(ep_module.as_EmbargoPolicy, attributed_to=ACTOR_ID)

    def test_as_type_is_embargo_policy(self) -> None:
        assert self.policy.type_ == VO_type.EMBARGO_POLICY

    def test_has_auto_generated_id(self) -> None:
        assert self.policy.id_ is not None
        assert self.policy.id_ != ""


class TestEmbargoPolicyValidation(unittest.TestCase):
    """Test EmbargoPolicy field validators — DUR-04-001, DUR-04-002."""

    def _make(
        self,
        *,
        attributed_to: str = ACTOR_ID,
        preferred_duration: str | timedelta = "P90D",
        minimum_duration: str | timedelta | None = None,
        maximum_duration: str | timedelta | None = None,
        content: str | None = None,
    ) -> ep_module.as_EmbargoPolicy:
        # cast(Any, ...) allows passing str inputs that Pydantic's field_validator
        # converts to timedelta at runtime (pyright sees the declared timedelta type).
        return cast(
            ep_module.as_EmbargoPolicy,
            make(
                ep_module.as_EmbargoPolicy,
                attributed_to=attributed_to,
                preferred_duration=preferred_duration,
                minimum_duration=minimum_duration,
                maximum_duration=maximum_duration,
                content=content,
            ),
        )

    def test_attributed_to_empty_string_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            self._make(attributed_to="")
        assert "must be a non-empty string" in str(exc_info.value)

    def test_attributed_to_whitespace_only_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            self._make(attributed_to="   ")
        assert "must be a non-empty string" in str(exc_info.value)

    @pytest.mark.spec("EP-01-005")
    def test_attributed_to_not_a_uri_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            self._make(attributed_to="vendor")
        assert "must be a URI" in str(exc_info.value)

    def test_malformed_duration_rejected(self) -> None:
        """DUR-04-002: Malformed ISO 8601 duration strings must be rejected."""
        with pytest.raises(ValidationError):
            self._make(preferred_duration="not-a-duration")

    def test_empty_duration_rejected(self) -> None:
        """DUR-04-003: Empty duration strings must be rejected."""
        with pytest.raises(ValidationError):
            self._make(preferred_duration="P")

    def test_year_unit_rejected(self) -> None:
        """DUR-04-001: Durations containing Y must be rejected."""
        with pytest.raises(ValidationError):
            self._make(preferred_duration="P1Y")

    def test_month_unit_rejected(self) -> None:
        """DUR-04-001: Durations containing date-part M must be rejected."""
        with pytest.raises(ValidationError):
            self._make(preferred_duration="P3M")

    def test_week_unit_rejected(self) -> None:
        """DUR-04-001: Durations containing W must be rejected."""
        with pytest.raises(ValidationError):
            self._make(preferred_duration="P2W")

    def test_valid_hour_duration_accepted(self) -> None:
        """Hours are an allowed unit per DUR-02-001."""
        p = self._make(preferred_duration="PT24H")
        assert timedelta(hours=24) == p.preferred_duration

    def test_valid_mixed_duration_accepted(self) -> None:
        """Mixed day+hour durations are allowed per DUR-02-001."""
        p = self._make(preferred_duration="P1DT12H")
        assert timedelta(days=1, hours=12) == p.preferred_duration

    def test_minimum_duration_none_accepted(self) -> None:
        p = self._make(minimum_duration=None)
        assert p.minimum_duration is None

    def test_maximum_duration_none_accepted(self) -> None:
        p = self._make(maximum_duration=None)
        assert p.maximum_duration is None

    def test_minimum_duration_invalid_rejected(self) -> None:
        with pytest.raises(ValidationError):
            self._make(minimum_duration="P1Y")

    def test_maximum_duration_invalid_rejected(self) -> None:
        with pytest.raises(ValidationError):
            self._make(maximum_duration="not-valid")

    def test_content_none_accepted(self) -> None:
        p = self._make(content=None)
        assert p.content is None

    def test_content_empty_string_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            self._make(content="")
        assert "must be a non-empty string" in str(exc_info.value)

    def test_content_whitespace_only_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            self._make(content="   ")
        assert "must be a non-empty string" in str(exc_info.value)


class TestEmbargoPolicySerialization(unittest.TestCase):
    """Test EmbargoPolicy serialization — EP-01-004, DUR-05-001, DUR-05-002."""

    def setUp(self) -> None:
        self.policy = make(
            ep_module.as_EmbargoPolicy,
            attributed_to=ACTOR_ID,
            preferred_duration="P90D",
            minimum_duration="P45D",
            maximum_duration="P180D",
            content="Prefer 90 days.",
        )

    def test_internal_representation_is_timedelta(self) -> None:
        """DUR-05-001: Duration fields use timedelta internally."""
        assert isinstance(self.policy.preferred_duration, timedelta)
        assert isinstance(self.policy.minimum_duration, timedelta)
        assert isinstance(self.policy.maximum_duration, timedelta)

    def test_json_serialization_uses_iso8601_strings(self) -> None:
        """DUR-05-002: JSON wire layer serializes durations as ISO 8601 strings."""
        data = json.loads(
            self.policy.model_dump_json(exclude_none=True, by_alias=True)
        )
        # JSON uses camelCase (alias_generator=to_camel)
        assert isinstance(data["preferredDuration"], str)
        assert isinstance(data["minimumDuration"], str)
        assert isinstance(data["maximumDuration"], str)
        # Verify values are correct ISO 8601 strings
        assert data["preferredDuration"] == "P90D"
        assert data["minimumDuration"] == "P45D"
        assert data["maximumDuration"] == "P180D"

    def test_json_does_not_serialize_as_number(self) -> None:
        """DUR-05-002: Duration MUST NOT be serialized as a plain number."""
        data = json.loads(
            self.policy.model_dump_json(exclude_none=True, by_alias=True)
        )
        # JSON uses camelCase (alias_generator=to_camel)
        assert not isinstance(data["preferredDuration"], (int, float))

    def test_round_trip_via_object_to_record(self) -> None:
        record = object_to_record(self.policy)
        data = record.data_
        assert data["attributed_to"] == ACTOR_ID
        assert "inbox" not in data
        assert "preferred_duration" in data
        assert data["preferred_duration"] == "P90D"
        assert "minimum_duration" in data
        assert data["minimum_duration"] == "P45D"
        assert "maximum_duration" in data
        assert data["maximum_duration"] == "P180D"
        assert data["content"] == "Prefer 90 days."

    def test_datalayer_round_trip(self) -> None:
        """DUR-05-001, DUR-05-002: Round-trip through DataLayer preserves durations."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        dl.create(self.policy)
        stored = dl.read(self.policy.id_)
        assert stored is not None
        stored = cast(ep_module.as_EmbargoPolicy, stored)
        assert self.policy.id_ == stored.id_
        assert stored.attributed_to == ACTOR_ID
        assert stored.content == "Prefer 90 days."
        assert stored.preferred_duration == _P90D
        assert stored.minimum_duration == _P45D
        assert stored.maximum_duration == _P180D

    def test_roundtrip_timedelta_to_iso8601_and_back(self) -> None:
        """DUR-05-001, DUR-05-002: timedelta → 'P90D' → timedelta round-trips correctly."""
        p = make(
            ep_module.as_EmbargoPolicy,
            attributed_to=ACTOR_ID,
            preferred_duration=timedelta(days=90),
        )
        json_str = p.model_dump_json(exclude_none=True, by_alias=True)
        data = json.loads(json_str)
        # JSON uses camelCase (alias_generator=to_camel)
        assert data["preferredDuration"] == "P90D"
        # Reconstruct from JSON
        p2 = ep_module.as_EmbargoPolicy.model_validate_json(json_str)
        assert timedelta(days=90) == p2.preferred_duration

    def test_json_serialization(self) -> None:
        j = self.policy.model_dump_json(exclude_none=True, by_alias=True)
        assert "EmbargoPolicy" in j
        data = json.loads(j)
        assert data["attributedTo"] == ACTOR_ID
        assert data["content"] == "Prefer 90 days."
        assert not {"actorId", "inbox", "notes"} & data.keys()

    def test_type_distinctness(self) -> None:
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        case = make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        assert self.policy.type_ != case.type_


if __name__ == "__main__":
    unittest.main()


class TestEmbargoPolicyCoreConversion(unittest.TestCase):
    """Wire EmbargoPolicy IS core EmbargoPolicy (identity) — ARCH-25-003 (ADR-0099)."""

    def setUp(self) -> None:
        from vultron.core.models.embargo_policy import (
            EmbargoPolicy as CoreEmbargoPolicy,
        )

        self.core_cls = CoreEmbargoPolicy
        self.wire_cls = ep_module.as_EmbargoPolicy
        self.core_policy = make(
            CoreEmbargoPolicy,
            attributed_to=ACTOR_ID,
            preferred_duration=_P90D,
            minimum_duration=_P45D,
            maximum_duration=_P180D,
            content="Prefer 90 days.",
        )

    def test_from_core_produces_wire_instance(self) -> None:
        """ARCH-25-003 (ADR-0099): wire IS core — no from_core() needed."""
        assert self.wire_cls is self.core_cls
        assert isinstance(self.core_policy, self.wire_cls)

    def test_from_core_preserves_fields(self) -> None:
        """Direct core instantiation via wire alias preserves all fields."""
        policy = make(
            self.wire_cls,
            attributed_to=ACTOR_ID,
            preferred_duration=_P90D,
            minimum_duration=_P45D,
            maximum_duration=_P180D,
            content="Prefer 90 days.",
        )
        assert policy.attributed_to == ACTOR_ID
        assert policy.preferred_duration == _P90D
        assert policy.minimum_duration == _P45D
        assert policy.maximum_duration == _P180D
        assert policy.content == "Prefer 90 days."

    def test_to_core_produces_core_instance(self) -> None:
        """Wire instance IS already a core instance."""
        assert isinstance(self.core_policy, self.core_cls)

    def test_to_core_preserves_fields(self) -> None:
        """Core instance fields are accessible directly (no to_core() conversion)."""
        assert self.core_policy.attributed_to == ACTOR_ID
        assert self.core_policy.preferred_duration == _P90D
        assert self.core_policy.minimum_duration == _P45D
        assert self.core_policy.maximum_duration == _P180D

    def test_roundtrip_core_to_wire_to_core(self) -> None:
        """Model dump/validate round-trip preserves fields."""
        data = self.core_policy.model_dump(
            by_alias=True, exclude_none=True, mode="json"
        )
        restored = self.core_cls.model_validate(
            with_times(self.core_cls, data)
        )
        assert (
            restored.preferred_duration == self.core_policy.preferred_duration
        )
        assert restored.attributed_to == self.core_policy.attributed_to
        assert restored.content == self.core_policy.content
