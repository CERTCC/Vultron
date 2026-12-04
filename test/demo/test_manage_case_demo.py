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

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from test.demo._helpers import (
    expect_no_inbox_refusals,
    expect_no_sender_refusals,
    expect_trusted_introductions,
    route_exchange_demo_at_testclient,
)
from vultron.demo.exchange import manage_case_demo as demo


@pytest.fixture(scope="module")
def demo_env(client: TestClient) -> Iterator[None]:
    """Routes the demo's clients at the in-process TestClient."""
    with route_exchange_demo_at_testclient(client, demo):
        yield


@pytest.mark.parametrize(
    "demo_fn",
    [
        demo.demo_engage_path,
        demo.demo_defer_reengage_path,
        demo.demo_invalidate_path,
    ],
    ids=[
        "engage_path",
        "defer_reengage_path",
        "invalidate_path",
    ],
)
def test_demo(
    demo_env: None,
    demo_fn: Callable[..., Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    Tests that each manage_case demo workflow completes successfully with no
    errors.

    Covers:
    - demo_engage_path: submit → validate → create_case → engage → close
    - demo_defer_reengage_path: submit → validate → create_case →
      defer → re-engage → close
    - demo_invalidate_path: submit → invalidate → close the case (Leave)
    """
    import logging

    # WARNING, not ERROR: a refused case introduction (CBT-01-011) is
    # logged at WARNING, and the run must log none (#4675).
    with (
        caplog.at_level(logging.WARNING),
        expect_trusted_introductions(caplog),
        expect_no_inbox_refusals(caplog),
        expect_no_sender_refusals(caplog),
    ):
        demo.main(skip_health_check=True, demos=[demo_fn])

    assert "ERROR SUMMARY" not in caplog.text, (
        "Expected demo to succeed, but got errors:\n" + caplog.text
    )
