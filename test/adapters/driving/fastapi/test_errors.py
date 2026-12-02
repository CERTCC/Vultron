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

"""Tests for the FastAPI domain-error translation layer.

Focus: the EH-05-002 ``details`` array.  A caller that wants the individual
violations of a multi-violation rejection reads ``details``; a caller that wants
a human-readable summary keeps reading ``message``.  ISSUE-2112 named the old
alternative — parsing ``message`` — as silently order-dependent.

Also: the EH-03-005 proof-failure category and its 422 answer (#5763).

Closes #3050 AC-8, AC-10.
"""

from typing import Any, Never, cast

import pytest
from fastapi import HTTPException, status

from vultron.adapters.driving.fastapi.errors import (
    domain_error_translation,
    inbox_body_http_exception,
    translate_domain_errors,
)
from vultron.errors import (
    Violation,
    VultronError,
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronProofVerificationError,
    VultronValidationError,
)
from vultron.wire.as2.errors import (
    VultronJsonSyntaxError,
    VultronMultikeyError,
    VultronProofInvalidError,
    VultronRefusedJsonError,
    VultronUnsignableJsonError,
)


def _as_body(exc: HTTPException) -> dict[str, Any]:
    """Return the error body ``exc`` carries.

    ``HTTPException.detail`` is declared ``str | None`` upstream, but this
    translation layer always passes a dict, so the cast is the honest read.
    """
    assert isinstance(exc.detail, dict), exc.detail
    return cast(dict[str, Any], exc.detail)


def _multi_violation_error() -> VultronValidationError:
    return VultronValidationError(
        "Refused ParticipantStatus write",
        violations=[
            Violation("Invalid RM transition START → CLOSED", ("rm",)),
            Violation(
                "Cross-machine entailment violated",
                ("rm", "vf"),
                derived=True,
            ),
        ],
    )


class TestValidationErrorDetails:
    """EH-05-002: one ``details`` entry per violation."""

    @staticmethod
    def _detail() -> dict:
        exc = translate_domain_errors(_multi_violation_error())
        assert isinstance(exc, HTTPException)
        assert exc.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        return _as_body(exc)

    @pytest.mark.spec("EH-05-002")
    def test_details_has_one_entry_per_violation(self) -> None:
        assert len(self._detail()["details"]) == 2

    @pytest.mark.spec("EH-05-003")
    def test_each_entry_carries_its_message(self) -> None:
        messages = [e["message"] for e in self._detail()["details"]]
        assert messages == [
            "Invalid RM transition START → CLOSED",
            "Cross-machine entailment violated",
        ]

    @pytest.mark.spec("EH-05-004")
    def test_each_entry_identifies_root_or_derived(self) -> None:
        """The classification is what keeps thoroughness readable (EH-07-002)."""
        classifications = [
            e["classification"] for e in self._detail()["details"]
        ]
        assert classifications == ["root", "derived"]

    def test_each_entry_names_the_dimensions_the_rule_reads(self) -> None:
        dimensions = [e["dimensions"] for e in self._detail()["details"]]
        assert dimensions == [["rm"], ["rm", "vf"]]

    @pytest.mark.spec("EH-05-005")
    def test_message_still_renders_the_whole_set(self) -> None:
        """A text-only consumer must not be made worse off by adding details."""
        message = self._detail()["message"]
        assert "Invalid RM transition START → CLOSED" in message
        assert "Cross-machine entailment violated" in message

    def test_details_is_json_serialisable(self) -> None:
        """The body is returned through FastAPI, so it must be plain data."""
        import json

        json.dumps(self._detail())


class TestValidationErrorWithoutViolations:
    """A single-error rejection keeps the pre-existing body shape."""

    @staticmethod
    def _detail() -> dict:
        exc = translate_domain_errors(VultronValidationError("plain problem"))
        assert isinstance(exc, HTTPException)
        return _as_body(exc)

    def test_no_details_key_is_added(self) -> None:
        assert "details" not in self._detail()

    def test_message_is_unchanged(self) -> None:
        assert self._detail()["message"] == "plain problem"

    def test_activity_id_is_carried(self) -> None:
        exc = translate_domain_errors(
            VultronValidationError("problem", "urn:uuid:activity-1")
        )
        assert isinstance(exc, HTTPException)
        assert _as_body(exc)["activity_id"] == "urn:uuid:activity-1"


class TestProofVerificationError:
    """EH-03-005: a missing or failing proof is its own 422 category."""

    @staticmethod
    def _translate(exc: Exception) -> HTTPException:
        translated = translate_domain_errors(exc)
        assert isinstance(translated, HTTPException)
        return translated

    @pytest.mark.spec("EH-03-005")
    def test_maps_to_422_under_its_own_error_name(self) -> None:
        exc = self._translate(VultronProofVerificationError("bad proof"))
        assert exc.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert _as_body(exc) == {
            "status": 422,
            "error": "ProofVerificationError",
            "message": "bad proof",
            "activity_id": None,
        }

    @pytest.mark.spec("EH-03-005")
    def test_signing_module_error_maps_the_same_way(self) -> None:
        """The error ``signing.verify`` raises is an instance of the category."""
        exc = self._translate(
            VultronProofInvalidError("proof does not verify")
        )
        assert exc.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert _as_body(exc) == {
            "status": 422,
            "error": "ProofVerificationError",
            "message": "proof does not verify",
            "activity_id": None,
        }

    @pytest.mark.parametrize(
        "error",
        [
            VultronMultikeyError("not a base58btc Ed25519 key"),
            VultronUnsignableJsonError("duplicate key"),
            VultronJsonSyntaxError("not JSON"),
            VultronRefusedJsonError("duplicate key"),
        ],
        ids=["multikey", "unsignable-json", "json-syntax", "refused-json"],
    )
    def test_other_signing_errors_are_outside_the_category(
        self, error: VultronError
    ) -> None:
        """Only a bad proof is in the category, and the translator maps no
        other signing error.  The inbox's stage answers them itself: a bad
        published key as an unreadable key (422 ``ProofVerificationError``)
        and a body it cannot read by :func:`inbox_body_http_exception`."""
        assert not isinstance(error, VultronProofVerificationError)
        with pytest.raises(type(error)):
            translate_domain_errors(error)


class TestInboxBodyHttpException:
    """RFC 9110's split: a syntax fault is 400, refused JSON is 422."""

    @pytest.mark.spec("IE-07-001")
    @pytest.mark.spec("HTTP-03-004")
    def test_json_syntax_is_a_malformed_request(self) -> None:
        exc = inbox_body_http_exception(VultronJsonSyntaxError("not JSON"))
        assert exc.status_code == status.HTTP_400_BAD_REQUEST
        assert _as_body(exc) == {
            "status": 400,
            "error": "JsonSyntaxError",
            "message": "not JSON",
            "activity_id": None,
        }

    @pytest.mark.spec("IE-04-002")
    @pytest.mark.parametrize(
        "error",
        [
            VultronRefusedJsonError("duplicate key"),
            VultronUnsignableJsonError("names no actor"),
        ],
        ids=["refused", "other-unsignable"],
    )
    def test_refused_json_is_content_that_fails_validation(
        self, error: VultronUnsignableJsonError
    ) -> None:
        exc = inbox_body_http_exception(error)
        assert exc.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert _as_body(exc)["error"] == "ValidationError"

    @pytest.mark.spec("EH-03-005")
    @pytest.mark.parametrize(
        "error_class",
        [VultronProofVerificationError, VultronProofInvalidError],
        ids=["core-category", "signing-subclass"],
    )
    def test_is_a_vultron_error_and_not_a_validation_error(
        self, error_class: type[VultronError]
    ) -> None:
        """Pydantic must not absorb it, and no ``except ValueError`` catches it.

        The signing subclass is checked too: it is the class ``signing.verify``
        raises, and its second base could bring ``ValueError`` back in.
        """
        assert issubclass(error_class, VultronProofVerificationError)
        assert issubclass(error_class, VultronError)
        assert not issubclass(error_class, ValueError)
        assert not issubclass(error_class, VultronValidationError)

    @pytest.mark.spec("EH-05-001")
    def test_context_manager_raises_the_422(self) -> Never:
        with pytest.raises(HTTPException) as caught:
            with domain_error_translation():
                raise VultronProofInvalidError("document carries no proof")
        assert caught.value.status_code == 422
        body = _as_body(caught.value)
        assert body["error"] == "ProofVerificationError"
        assert body["message"] == "document carries no proof"


class TestOtherDomainErrorsUnaffected:
    """``details`` is scoped to the 422 branch."""

    def test_not_found_maps_to_404(self) -> None:
        exc = translate_domain_errors(VultronNotFoundError("Case", "urn:x"))
        assert isinstance(exc, HTTPException)
        assert exc.status_code == status.HTTP_404_NOT_FOUND
        assert "details" not in _as_body(exc)

    def test_invalid_state_transition_maps_to_409(self) -> None:
        exc = translate_domain_errors(
            VultronInvalidStateTransitionError("conflict")
        )
        assert isinstance(exc, HTTPException)
        assert exc.status_code == status.HTTP_409_CONFLICT
        assert "details" not in _as_body(exc)

    def test_untranslatable_error_is_re_raised(self) -> None:
        """An unmapped VultronError must not be silently turned into a 422."""
        with pytest.raises(VultronError):
            translate_domain_errors(VultronError("unmapped"))
