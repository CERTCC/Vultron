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
#  Carnegie Mellon\u00ae, CERT\u00ae and CERT Coordination Center\u00ae are registered in the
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
from vultron.demo.exchange import receive_report_demo as demo


@pytest.fixture(scope="module")
def demo_env(client: TestClient) -> Iterator[None]:
    """Routes the demo's clients at the in-process TestClient."""
    with route_exchange_demo_at_testclient(client, demo):
        yield


# By name, looked up at run time: another module's fixture reloads ``demo``
# on teardown, and a function object captured at collection then matches no
# entry of the reloaded ``_ALL_DEMOS``, so ``main`` would silently run nothing.
@pytest.mark.parametrize(
    "demo_name",
    [
        "demo_validate_report",
        "demo_invalidate_report",
        "demo_invalidate_and_close_report",
    ],
    ids=[
        "validate_report",
        "invalidate_report",
        "invalidate_and_close_report",
    ],
)
def test_demo(
    demo_env: None, demo_name: str, caplog: pytest.LogCaptureFixture
) -> None:
    """
    Tests that each demo workflow completes successfully with no errors.

    Each answer to the report goes through the vendor's trigger to the
    CASE_MANAGER, and the run asserts no inbox refuses an activity (#5438).

    Regression test for bug: setup_clean_environment does not clear ACTOR_IO_STORE,
    causing demos 2 and 3 to fail with KeyError when re-initializing actor IOs.

    The reporter submits through its own ``submit-report`` trigger, so it takes
    the vendor's case introduction on the trusted route (CBT-01-005, #4675).
    """
    import logging

    # WARNING, not ERROR: a refused case introduction (CBT-01-011) is logged
    # at WARNING, and the run must log none (#4675).
    with (
        caplog.at_level(logging.WARNING),
        expect_trusted_introductions(caplog),
        expect_no_inbox_refusals(caplog),
        expect_no_sender_refusals(caplog),
    ):
        demo.main(skip_health_check=True, demos=[getattr(demo, demo_name)])

    assert "ERROR SUMMARY" not in caplog.text, (
        "Expected demo to succeed, but got errors:\n" + caplog.text
    )
