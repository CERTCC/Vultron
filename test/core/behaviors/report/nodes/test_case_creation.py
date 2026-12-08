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

"""Unit tests for report case creation nodes."""

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from vultron.core.behaviors.helpers import UpdateActorOutbox
from vultron.core.behaviors.report.nodes.case_creation import (
    CreateCaseNode,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.report import VulnerabilityReport


@pytest.mark.spec("CM-02-008")
def test_create_case_node(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
) -> None:
    """CreateCaseNode creates a VulnerabilityCase in the DataLayer."""
    result = bt_scenario.run(
        CreateCaseNode(report_id=report.id_),
        actor_id=actor.id_,
    )
    bt_scenario.assert_success(result)
    bt_scenario.assert_case_count(1)

    case = bt_scenario.assert_case_exists()
    assert case.name == f"Case for Report {report.id_}"
    assert case.attributed_to == actor.id_


@pytest.mark.spec("CLP-08-002")
def test_create_case_node_anchors_the_genesis_hash_to_the_owner(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
) -> None:
    """A case its owner creates hashes on the owner (ADR-0117)."""
    from vultron.core.models.case_ledger import compute_genesis_hash

    bt_scenario.assert_success(
        bt_scenario.run(
            CreateCaseNode(report_id=report.id_), actor_id=actor.id_
        )
    )

    case = bt_scenario.assert_case_exists()
    assert case.published is not None
    assert case.genesis_hash == compute_genesis_hash(
        case_id=case.id_,
        created_at=case.published,
        owner_actor_id=actor.id_,
    )


def test_create_case_node_idempotency(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
) -> None:
    """CreateCaseNode handles duplicate case creation gracefully."""
    result1 = bt_scenario.run(
        CreateCaseNode(report_id=report.id_),
        actor_id=actor.id_,
    )
    bt_scenario.assert_success(result1)

    result2 = bt_scenario.run(
        CreateCaseNode(report_id=report.id_),
        actor_id=actor.id_,
    )
    bt_scenario.assert_success(result2)


_CREATE_ID = "https://example.org/activities/create-case-1"
_CASE_ID = "https://example.org/cases/case-outbox-1"


def test_update_actor_outbox(
    bt_scenario: BTTestScenario,
    actor: VultronService,
) -> None:
    """UpdateActorOutbox appends the activity to the actor's outbox."""
    result = bt_scenario.run(
        UpdateActorOutbox(),
        actor_id=actor.id_,
        activity_id=_CREATE_ID,
        case_id=_CASE_ID,
    )
    bt_scenario.assert_success(result)

    outbox_items = bt_scenario.dl.clone_for_actor(actor.id_).outbox_list()
    assert _CREATE_ID in outbox_items


def test_update_actor_outbox_missing_activity_id(
    bt_scenario: BTTestScenario,
    actor: VultronService,
) -> None:
    """UpdateActorOutbox fails if no preceding node set activity_id."""
    result = bt_scenario.run(UpdateActorOutbox(), actor_id=actor.id_)
    bt_scenario.assert_failure(result)


def test_update_actor_outbox_logs_create_activity_type(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """UpdateActorOutbox MUST log 'Create' activity type."""
    with caplog.at_level("INFO"):
        bt_scenario.run(
            UpdateActorOutbox(),
            actor_id=actor.id_,
            activity_id=_CREATE_ID,
            case_id=_CASE_ID,
        )

    assert "Create" in caplog.text


def test_update_actor_outbox_logs_case_id_in_message(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """UpdateActorOutbox MUST log the case ID in the outbox message."""
    with caplog.at_level("INFO"):
        bt_scenario.run(
            UpdateActorOutbox(),
            actor_id=actor.id_,
            activity_id=_CREATE_ID,
            case_id=_CASE_ID,
        )

    assert _CASE_ID in caplog.text
