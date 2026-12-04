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

"""Regression tests for #5464: a report answer waits for the case replica.

The ``validate-report`` and ``invalidate-report`` triggers address the
CASE_MANAGER of the case opened on receipt, which the receiver learns only
when the CaseActor's ``Create(VulnerabilityCase)`` replica reaches its own
store.  Against a live server that replica lands seconds after the report
(the outbox monitor delivers it on a poll), so answering at once was refused:
``validate-report`` with HTTP 422, and ``invalidate-report`` fell back to the
reporter, whose inbox refused it.

The in-process TestClient drains every outbox before a request returns, so the
replica is always present there and ``test_receive_report_demo.py`` cannot see
the race.  These tests pin the causal gate instead (ADR-0058, DEMOCI-01-007):
the trigger runs only after the replica is in the receiver's own store, and a
replica that never arrives records one gate failure and posts no trigger.
"""

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from vultron.demo import utils as demo_utils
from vultron.demo.helpers.workflow import (
    case_lookup,
    report as workflow_report,
)
from vultron.demo.utils import DataLayerClient
from vultron.errors import DemoFailureError

#: Clear the process-global failure accumulator around every test.
pytestmark = pytest.mark.usefixtures("fresh_demo_failures")

_OFFER_ID = "urn:uuid:offer-5464"

_ANSWERS: list[tuple[str, Callable[..., dict]]] = [
    ("validate_report", workflow_report.receiver_validates_report),
    ("invalidate_report", workflow_report.receiver_invalidates_report),
]


@pytest.fixture
def receiver() -> MagicMock:
    actor = MagicMock()
    actor.id_ = "http://localhost:7999/api/v2/actors/vendorco"
    return actor


def _recording_session(call_order: list[str], trigger: str) -> MagicMock:
    """An ``ActorSession`` stand-in that records when *trigger* is posted."""
    session = MagicMock(name="ActorSession")
    quiet = session.return_value.quiet.return_value

    def _post(**_kwargs: object) -> MagicMock:
        call_order.append(trigger)
        result = MagicMock()
        result.model_dump.return_value = {}
        return result

    getattr(quiet, trigger).side_effect = _post
    return session


@pytest.mark.parametrize(
    ("trigger", "answer"), _ANSWERS, ids=[t for t, _ in _ANSWERS]
)
def test_answer_posts_trigger_only_after_case_replica_arrives(
    trigger: str, answer: Callable[..., Any], receiver: MagicMock
) -> None:
    """The trigger fires only once the receiver's store holds the case."""
    client = MagicMock(name="receiver_client")
    call_order: list[str] = []
    polls = iter([None, None, MagicMock(id_="urn:uuid:case-5464")])

    def _find_case(
        polled_client: DataLayerClient, offer_id: str
    ) -> MagicMock | None:
        assert polled_client is client
        assert offer_id == _OFFER_ID
        found = next(polls)
        call_order.append("found" if found is not None else "absent")
        return found

    with (
        patch.object(
            workflow_report,
            "ActorSession",
            _recording_session(call_order, trigger),
        ),
        patch.object(
            case_lookup, "find_case_for_offer", side_effect=_find_case
        ),
        patch("vultron.demo.helpers.polling._poll.time.sleep"),
    ):
        answer(client, receiver, _OFFER_ID)

    assert call_order == ["absent", "absent", "found", trigger]
    demo_utils.assert_demo_success()


@pytest.mark.parametrize(
    ("trigger", "answer"), _ANSWERS, ids=[t for t, _ in _ANSWERS]
)
def test_answer_without_case_replica_records_gate_and_posts_nothing(
    trigger: str, answer: Callable[..., Any], receiver: MagicMock
) -> None:
    """A replica that never arrives is one gate failure, and no trigger."""
    call_order: list[str] = []

    with (
        patch.object(
            workflow_report,
            "ActorSession",
            _recording_session(call_order, trigger),
        ),
        patch.object(
            workflow_report,
            "wait_for_case_for_offer",
            side_effect=AssertionError("no case replica"),
        ),
    ):
        answer(MagicMock(name="receiver_client"), receiver, _OFFER_ID)

    assert call_order == []
    with pytest.raises(DemoFailureError) as excinfo:
        demo_utils.assert_demo_success()
    failures = getattr(excinfo.value, "failures", [])
    assert len(failures) == 1
    assert failures[0].startswith("GATE FAILED")


@pytest.mark.parametrize(
    ("demo_name", "posted"),
    [
        ("demo_validate_and_engage", ["validate_report", "with_case"]),
        ("demo_invalidate_and_close", ["invalidate_report", "with_case"]),
    ],
    ids=["validate_and_engage", "invalidate_and_close"],
)
def test_trigger_demo_without_case_replica_records_one_gate(
    demo_name: str, posted: list[str]
) -> None:
    """trigger_demo skips every case-dependent step when the copy never lands.

    Each trigger demo answers the report and then acts on the case, so one
    missing replica must record one ``GATE FAILED`` and post no trigger,
    not a cascade of secondary failures (ADR-0058, DEMOCI-01-007).
    """
    from vultron.demo.exchange import trigger_demo

    session = MagicMock(name="ActorSession")
    quiet = session.return_value.quiet.return_value
    terminate = MagicMock(name="demo_terminate_embargo")

    with (
        patch.object(
            trigger_demo,
            "reporter_submits_report",
            return_value=(MagicMock(), MagicMock()),
        ),
        patch.object(trigger_demo, "get_offer_from_datalayer"),
        patch.object(
            trigger_demo,
            "wait_for_case_for_offer",
            side_effect=AssertionError("no case replica"),
        ),
        patch.object(trigger_demo, "verify_reporter_trusts_introduction"),
        patch.object(trigger_demo, "ActorSession", session),
        patch.object(trigger_demo, "demo_terminate_embargo", terminate),
    ):
        getattr(trigger_demo, demo_name)(
            MagicMock(name="client"), MagicMock(), MagicMock()
        )

    for trigger in posted:
        getattr(quiet, trigger).assert_not_called()
    terminate.assert_not_called()
    with pytest.raises(DemoFailureError) as excinfo:
        demo_utils.assert_demo_success()
    failures = getattr(excinfo.value, "failures", [])
    assert len(failures) == 1
    assert failures[0].startswith("GATE FAILED")
