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
"""``BroadcastCaseUpdateNode``: one case copy to each participant (ADR-0232)."""

from collections.abc import Collection
from types import SimpleNamespace
from typing import Any

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes import update as update_nodes
from vultron.core.behaviors.case.nodes.update import BroadcastCaseUpdateNode
from vultron.core.models.case import VulnerabilityCase
from vultron.core.ports.case_persistence import CasePersistence

CASE_ID = "https://example.org/cases/broadcast-1"
MANAGER_ID = "https://example.org/actors/manager"
JOIN_ID = "https://example.org/activities/join-1"
VENDOR_ID = "https://example.org/actors/vendor"
FINDER_ID = "https://example.org/actors/finder"


def _stub_recipients(
    monkeypatch: pytest.MonkeyPatch, recipients: list[str]
) -> list[Collection[str]]:
    """Replace the shared selection; return the ``excluding`` values it saw."""
    seen: list[Collection[str]] = []

    def _recipients(
        case: VulnerabilityCase,
        dl: CasePersistence,
        *,
        excluding: Collection[str] = (),
    ) -> list[str]:
        seen.append(excluding)
        return recipients

    monkeypatch.setattr(update_nodes, "case_content_recipients", _recipients)
    return seen


def _record_announces(
    monkeypatch: pytest.MonkeyPatch,
) -> list[dict[str, Any]]:
    """Replace the port's ``Announce`` build; return the calls it saw."""
    calls: list[dict[str, Any]] = []

    def _announce(_self: object, **kwargs: Any) -> str:
        calls.append(kwargs)
        return kwargs["id_"] or f"urn:uuid:fresh-{len(calls)}"

    monkeypatch.setattr(
        TriggerActivityAdapter, "announce_vulnerability_case", _announce
    )
    return calls


@pytest.fixture
def scenario() -> BTTestScenario:
    scenario = BTTestScenario(actor_id=MANAGER_ID)
    scenario.seed(
        make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=CASE_ID)
    )
    return scenario


def _run(
    scenario: BTTestScenario,
    excluded: set[str] | None = None,
    *,
    caused: bool = True,
) -> BTExecutionResult:
    activity = (
        SimpleNamespace(activity_id=JOIN_ID, actor_id=VENDOR_ID)
        if caused
        else None
    )
    return scenario.run(
        BroadcastCaseUpdateNode(case_id=CASE_ID),
        activity=activity,
        excluded_actor_ids=excluded or set(),
    )


@pytest.mark.spec("OX-08-005")
@pytest.mark.spec("OX-08-007")
@pytest.mark.spec("CM-06-001")
@pytest.mark.spec("RF-08-005")
def test_each_participant_gets_its_own_announce(
    scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_recipients(monkeypatch, [VENDOR_ID, FINDER_ID])
    calls = _record_announces(monkeypatch)

    scenario.assert_success(_run(scenario))

    assert [c["to"] for c in calls] == [[VENDOR_ID], [FINDER_ID]]
    # The case copy names the received act it follows from (ADR-0204).
    assert {c["in_reply_to"] for c in calls} == {JOIN_ID}
    ids = [c["id_"] for c in calls]
    assert ids == [
        BroadcastCaseUpdateNode.announce_id(MANAGER_ID, JOIN_ID, VENDOR_ID),
        BroadcastCaseUpdateNode.announce_id(MANAGER_ID, JOIN_ID, FINDER_ID),
    ]
    assert len(set(ids)) == 2, "two recipients never share an id"
    assert sorted(scenario.dl.outbox_list()) == sorted(ids)


@pytest.mark.spec("OX-08-007")
@pytest.mark.spec("OX-06-002")
def test_a_rerun_queues_each_announce_once(
    scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_recipients(monkeypatch, [VENDOR_ID, FINDER_ID])
    _record_announces(monkeypatch)

    scenario.assert_success(_run(scenario))
    scenario.assert_success(_run(scenario))

    assert len(scenario.dl.outbox_list()) == 2


@pytest.mark.spec("OX-08-007")
def test_an_uncaused_broadcast_still_derives_each_id(
    scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no act to follow, each id is derived from the act's instant.

    Never a fresh random id: the copy to each participant is named by the
    sender, the act's instant and the recipient (ID-04-004).
    """
    _stub_recipients(monkeypatch, [VENDOR_ID, FINDER_ID])
    calls = _record_announces(monkeypatch)

    scenario.assert_success(_run(scenario, caused=False))

    assert [c["in_reply_to"] for c in calls] == [None, None]
    assert [c["id_"] for c in calls] == [
        BroadcastCaseUpdateNode.announce_id(
            MANAGER_ID, c["at"].isoformat(), c["to"][0]
        )
        for c in calls
    ]
    assert len({c["id_"] for c in calls}) == 2


def test_two_case_managers_never_share_a_copy_id() -> None:
    """The sender is part of the id, so a handoff cannot collide (ID-04-004)."""
    assert BroadcastCaseUpdateNode.announce_id(
        MANAGER_ID, JOIN_ID, VENDOR_ID
    ) != BroadcastCaseUpdateNode.announce_id(FINDER_ID, JOIN_ID, VENDOR_ID)


@pytest.mark.spec("CM-10-004")
def test_no_active_participant_means_no_announce(
    scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_recipients(monkeypatch, [])
    calls = _record_announces(monkeypatch)

    scenario.assert_success(_run(scenario))

    assert calls == []
    assert scenario.dl.outbox_list() == []


def test_given_exclusions_reach_the_selection(
    scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _stub_recipients(monkeypatch, [])
    _record_announces(monkeypatch)

    scenario.assert_success(_run(scenario, excluded={VENDOR_ID}))

    assert seen == [{VENDOR_ID}]
