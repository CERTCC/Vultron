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
"""A report's CSAF document raises receiver-local signals that never act.

Receive-path tests for CSAF-04-006 to CSAF-04-008 and CSAF-04-013.  Receipt
logs each signal at INFO and stores none (CSAF-04-014), so a test reads the
log, or raises a signal again from the stored report.
"""

import ast
import copy
import logging
from datetime import timedelta
from typing import Any

import pytest

from test.core.use_cases.received._csaf_receipt import (
    RECEIVED_AT,
    Receipt,
    csaf,
    logged,
)
from test.wire.csaf._documents import section, vulnerability_report_document
from vultron.core.models.report_claims import CaseSplitDifference
from vultron.core.services.report_case_inputs import claims_signals

pytestmark = pytest.mark.usefixtures("case_actor_service_url")

_RECEIVER_NAME = "Example Vendor"


def _two_vulnerabilities(**second: Any) -> dict[str, Any]:
    data = vulnerability_report_document()
    first = data["vulnerabilities"][0]
    other = copy.deepcopy(first)
    other["cve"] = "CVE-2026-0002"
    other.update(second)
    data["vulnerabilities"].append(other)
    return data


def _with_second_vendor() -> dict[str, Any]:
    data = vulnerability_report_document()
    branches = section(data, "product_tree")["branches"]
    assert isinstance(branches, list)
    branches.append(
        {
            "category": "vendor",
            "name": "Other Vendor",
            "branches": [
                {
                    "category": "product_name",
                    "name": "Gadget",
                    "product": {
                        "name": "Other Vendor Gadget",
                        "product_id": "GADGET-1",
                    },
                }
            ],
        }
    )
    status = data["vulnerabilities"][0]["product_status"]
    status["known_affected"].append("GADGET-1")
    return data


_NODE = "LogReportClaimsNode"


def _listed(
    caplog: pytest.LogCaptureFixture, marker: str, lead: str
) -> list[list[str]]:
    """The list each *marker* line logs after *lead*, one per line."""
    return [
        ast.literal_eval(m.split(lead, 1)[1].split("]", 1)[0] + "]")
        for m in logged(caplog, _NODE, marker)
    ]


def _split(caplog: pytest.LogCaptureFixture) -> list[str] | None:
    """The differences receipt's one case-split signal names, or ``None``."""
    found = _listed(caplog, "(CSAF-04-006, CSAF-04-008)", "differing in ")
    assert len(found) <= 1
    return found[0] if found else None


def _vendors(caplog: pytest.LogCaptureFixture) -> list[str] | None:
    """The vendors receipt's one candidate-parties signal names, or ``None``."""
    found = _listed(caplog, "(CSAF-04-007, CSAF-04-008)", "for vendors ")
    assert len(found) <= 1
    return found[0] if found else None


def _handle(receipt: Receipt, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        receipt.handle()


def _sent_types(receipt: Receipt) -> list[tuple[str, str | None]]:
    """The type of each sent activity and of its object."""
    sent = []
    for body in receipt.sent_bodies():
        obj = body.get("object")
        sent.append(
            (body["type"], obj.get("type") if isinstance(obj, dict) else None)
        )
    return sent


def _assert_only_the_case_proposal_is_sent(receipt: Receipt) -> None:
    """Nothing splits, suggests or invites because of a signal (CSAF-04-008)."""
    assert _sent_types(receipt) == [("Create", "CaseProposal")]


@pytest.mark.spec("CSAF-04-006", "CSAF-04-008")
def test_vulnerabilities_that_differ_in_exploitation_raise_a_split_signal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _two_vulnerabilities(metrics=[], first_known_exploitation_dates=[])
    receipt = Receipt(csaf(data), receiver_name=_RECEIVER_NAME)

    _handle(receipt, caplog)

    assert _split(caplog) == [
        CaseSplitDifference.EXPLOIT_PUBLIC.value,
        CaseSplitDifference.ATTACKS_OBSERVED.value,
    ]
    _assert_only_the_case_proposal_is_sent(receipt)


@pytest.mark.spec("CSAF-04-006")
def test_vulnerabilities_that_differ_in_public_status_raise_a_split_signal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _two_vulnerabilities(disclosure_date="2026-10-01T00:00:00Z")
    receipt = Receipt(csaf(data), receiver_name=_RECEIVER_NAME)

    _handle(receipt, caplog)

    assert _split(caplog) == [
        CaseSplitDifference.PUBLIC_STATUS.value,
        CaseSplitDifference.FUTURE_DISCLOSURE_DATE.value,
    ]


@pytest.mark.spec("CSAF-04-006")
def test_agreeing_vulnerabilities_raise_no_split_signal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt(
        csaf(_two_vulnerabilities()), receiver_name=_RECEIVER_NAME
    )

    _handle(receipt, caplog)

    assert _split(caplog) is None


@pytest.mark.spec("CSAF-04-007", "CSAF-04-008")
def test_two_affected_vendors_raise_a_candidate_parties_signal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt(
        csaf(_with_second_vendor()), receiver_name=_RECEIVER_NAME
    )

    _handle(receipt, caplog)

    assert _vendors(caplog) == ["Other Vendor"]
    _assert_only_the_case_proposal_is_sent(receipt)


@pytest.mark.spec("CSAF-04-007")
def test_one_affected_vendor_other_than_the_receiver_is_a_candidate(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt(
        csaf(vulnerability_report_document()), receiver_name="A Coordinator"
    )

    _handle(receipt, caplog)

    assert _vendors(caplog) == ["Example Vendor"]


@pytest.mark.spec("CSAF-04-007")
def test_the_receiver_as_the_only_affected_vendor_raises_no_signal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt(
        csaf(vulnerability_report_document()), receiver_name=_RECEIVER_NAME
    )

    _handle(receipt, caplog)

    assert _vendors(caplog) is None


@pytest.mark.spec("CSAF-04-007")
def test_a_document_of_another_category_raises_signals_too(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _with_second_vendor()
    section(data, "document")["category"] = "csaf_base"
    receipt = Receipt(csaf(data), receiver_name=_RECEIVER_NAME)

    _handle(receipt, caplog)

    assert _vendors(caplog) == ["Other Vendor"]


@pytest.mark.spec("CSAF-04-013", "CSAF-04-015")
def test_a_later_reading_measures_disclosure_dates_at_its_own_act(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A date that passes between receipt and a later read is no longer future."""
    # After both vulnerabilities' dates (the first is 2026-12-01).
    reading_at = RECEIVED_AT + timedelta(days=40)
    between = RECEIVED_AT + timedelta(days=10)
    data = _two_vulnerabilities(
        disclosure_date=between.isoformat().replace("+00:00", "Z")
    )
    receipt = Receipt(csaf(data), receiver_name=_RECEIVER_NAME)
    _handle(receipt, caplog)
    assert CaseSplitDifference.FUTURE_DISCLOSURE_DATE.value in (
        _split(caplog) or []
    ), "at receipt the second vulnerability's date is still to come"

    split, _ = claims_signals(
        receipt.reading().claims,
        reference_time=reading_at,
        receiver_name=_RECEIVER_NAME,
    )

    # Both dates have passed, so the vulnerabilities agree again.
    assert split is None
