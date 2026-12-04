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

import logging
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
from vultron.demo.exchange import (
    initialize_case_demo as init_demo,
    suggest_actor_demo as demo,
)


@pytest.fixture(scope="module")
def demo_env(client: TestClient) -> Iterator[None]:
    """Routes the demo's clients at the in-process TestClient."""
    with route_exchange_demo_at_testclient(client, demo, init_demo):
        yield


@pytest.mark.parametrize(
    "demo_fn",
    [demo.demo_suggest_actor_accept, demo.demo_suggest_actor_reject],
    ids=["suggest_accept", "suggest_reject"],
)
def test_demo(
    demo_env: None,
    demo_fn: Callable[..., Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    Tests that the suggest_actor demo workflows complete successfully.

    For the accept path, verifies, every act through its actor's trigger:
    - Case initialized with reporter participant
    - Reporter recommends coordinator to the CASE_MANAGER
    - Case Owner accepts the forwarded recommendation
    - The CASE_MANAGER invites the coordinator
    - No inbox refuses an activity (#5438)

    For the reject path, verifies, every act through its actor's trigger:
    - Case initialized with reporter participant
    - Reporter recommends coordinator to the CASE_MANAGER
    - Case Owner rejects the forwarded recommendation
    - The CASE_MANAGER ledgers the Reject (CM-16-007)
    - Participant list unchanged after rejection
    - No inbox refuses an activity (#5459)
    """
    # WARNING, not ERROR: a refused case introduction (CBT-01-011) is
    # logged at WARNING, and the run must log none (#4675).
    with (
        caplog.at_level(logging.WARNING),
        expect_trusted_introductions(caplog),
        expect_no_sender_refusals(caplog),
        expect_no_inbox_refusals(caplog),
    ):
        demo.main(skip_health_check=True, demos=[demo_fn])

    assert "ERROR SUMMARY" not in caplog.text, (
        "Expected demo to succeed, but got errors:\n" + caplog.text
    )
