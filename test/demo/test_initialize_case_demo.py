#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from test.demo._helpers import (
    expect_no_inbox_refusals,
    expect_no_sender_refusals,
    expect_trusted_introductions,
    route_exchange_demo_at_testclient,
)
from vultron.demo.exchange import initialize_case_demo as demo


@pytest.fixture(scope="module")
def demo_env(client: TestClient) -> Iterator[None]:
    """Routes the demo's clients at the in-process TestClient."""
    with route_exchange_demo_at_testclient(client, demo):
        yield


def test_demo(demo_env: None, caplog: pytest.LogCaptureFixture) -> None:
    """
    Tests that the initialize_case demo workflow completes successfully.

    Verifies the full case initialization sequence:
    - Report submitted and validated
    - Case created with CreateCaseActivity
    - Vendor (case creator) added as VendorParticipant before reporter
    - Report linked via AddReportToCaseActivity
    - Reporter participant created via CreateParticipantActivity
    - Reporter participant added via AddParticipantToCaseActivity
    - No errors logged during execution
    """
    import logging

    with (
        caplog.at_level(logging.INFO),
        expect_trusted_introductions(caplog),
        expect_no_inbox_refusals(caplog),
        expect_no_sender_refusals(caplog),
    ):
        demo.main(skip_health_check=True)

    assert "ERROR SUMMARY" not in caplog.text, (
        "Expected demo to succeed, but got errors:\n" + caplog.text
    )
    assert "Vendor added as participant to case" in caplog.text, (
        "Expected vendor (case creator) to be added as a case participant"
    )
