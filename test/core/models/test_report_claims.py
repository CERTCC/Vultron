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
"""The claims models hold what a document states and what became of each value."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from vultron.core.models.report_claims import (
    CandidatePartiesSignal,
    CaseSplitSignal,
    ClaimedAcknowledgment,
    ClaimedReference,
    ClaimedVulnerabilityId,
    ClaimsReading,
    ReportClaims,
    SchemaError,
    SchemaVerdict,
    VulnerabilityClaims,
    claim_text,
)

_DOCUMENT_ID = "https://reporter.example.org/reports/1/csaf"
_DIGEST = "a" * 64


def _claims() -> ReportClaims:
    return ReportClaims(
        name="Example advisory",
        references=[ClaimedReference(url="https://example.org/advisory")],
        vulnerabilities=[
            VulnerabilityClaims(
                cve="CVE-2026-0001",
                disclosure_date=datetime(2026, 12, 1, tzinfo=UTC),
                first_known_exploitation_dates=[
                    datetime(2026, 9, 30, tzinfo=UTC),
                    datetime(2026, 10, 1, 12, 0, 0, 120000, tzinfo=UTC),
                ],
            )
        ],
    )


def _reading(**overrides: Any) -> ClaimsReading:
    fields = {
        "document_id": _DOCUMENT_ID,
        "document_digest": _DIGEST,
        "document_format": "CSAF 2.1",
        "schema_verdict": SchemaVerdict.SCHEMA_VALID,
        "claims": _claims(),
        **overrides,
    }
    return ClaimsReading(**fields)


def test_the_value_paths_name_each_stated_value() -> None:
    assert _claims().value_paths() == [
        "name",
        "references[0]",
        "vulnerabilities[0].cve",
        "vulnerabilities[0].disclosure_date",
        "vulnerabilities[0].first_known_exploitation_dates[0]",
        "vulnerabilities[0].first_known_exploitation_dates[1]",
    ]


@pytest.mark.spec("CSAF-04-011")
def test_the_stated_values_are_keyed_on_their_paths() -> None:
    claims = _claims()

    values = claims.stated_values()

    assert list(values) == claims.value_paths()
    assert values["name"] == "Example advisory"
    assert values["references[0]"] == claims.references[0]
    assert values["vulnerabilities[0].first_known_exploitation_dates[1]"] == (
        datetime(2026, 10, 1, 12, 0, 0, 120000, tzinfo=UTC)
    )


@pytest.mark.spec("CSAF-04-011", "CSAF-02-005")
def test_a_claimed_value_is_shown_as_json_with_only_what_is_stated() -> None:
    values = _claims().stated_values()

    assert claim_text(values["name"]) == '"Example advisory"'
    assert claim_text(values["references[0]"]) == (
        '{"url":"https://example.org/advisory"}'
    )
    assert claim_text(values["vulnerabilities[0].disclosure_date"]) == (
        '"2026-12-01T00:00:00.000000+00:00"'
    )


@pytest.mark.spec("CSAF-04-002")
def test_the_verdict_is_one_of_two_values() -> None:
    with pytest.raises(ValidationError):
        _reading(schema_verdict="valid")
    with pytest.raises(ValidationError):
        _reading(schema_verdict="valid-csaf")


@pytest.mark.spec("CSAF-04-001")
def test_a_schema_invalid_verdict_needs_its_errors() -> None:
    with pytest.raises(ValidationError, match="CSAF-04-001"):
        _reading(schema_verdict=SchemaVerdict.SCHEMA_INVALID)


@pytest.mark.spec("CSAF-04-001")
def test_a_schema_valid_verdict_carries_no_error() -> None:
    error = SchemaError(path="$.document", message="Field required")
    with pytest.raises(ValidationError, match="CSAF-04-001"):
        _reading(schema_errors=[error])

    invalid = _reading(
        schema_verdict=SchemaVerdict.SCHEMA_INVALID, schema_errors=[error]
    )
    assert invalid.schema_errors == [error]


@pytest.mark.parametrize(
    "signal",
    [
        lambda: CaseSplitSignal(differs_in=[]),
        lambda: CandidatePartiesSignal(vendors=[]),
    ],
    ids=["split", "parties"],
)
def test_a_signal_names_at_least_one_reason(
    signal: Callable[..., Any],
) -> None:
    with pytest.raises(ValidationError):
        signal()


def test_a_claimed_date_serializes_in_the_fixed_form() -> None:
    dumped = _claims().vulnerabilities[0].model_dump(mode="json")

    assert dumped["first_known_exploitation_dates"] == [
        "2026-09-30T00:00:00.000000+00:00",
        "2026-10-01T12:00:00.120000+00:00",
    ]
    assert dumped["disclosure_date"] == "2026-12-01T00:00:00.000000+00:00"


def test_a_blank_claimed_value_is_refused() -> None:
    with pytest.raises(ValidationError):
        ReportClaims(name=" ")


def test_an_acknowledgment_that_names_no_one_is_refused() -> None:
    with pytest.raises(ValidationError):
        ClaimedAcknowledgment()

    assert ClaimedAcknowledgment(organization="Example CERT").names == []


@pytest.mark.spec("CM-05-008", "CM-05-019")
def test_a_claimed_cve_id_entry_must_be_a_cve_id() -> None:
    """Only the ``CVE`` system's text is checked; the item would refuse it."""
    assert ClaimedVulnerabilityId(system_name="CVE", text="CVE-2026-0001")
    assert ClaimedVulnerabilityId(system_name="VU#", text="not a CVE ID")
    with pytest.raises(ValidationError):
        ClaimedVulnerabilityId(system_name="CVE", text="not a CVE ID")
