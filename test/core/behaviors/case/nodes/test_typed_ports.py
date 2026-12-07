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

"""Typed-Ports isolation tests for case domain nodes (AC-4, issue #1883).

Covers BTND-03-011 (NoDataAvailable on missing required port) and happy-path
execution via BTTestScenario for one representative node per case sub-module.

Note: TestCheckCaseAlreadyExistsPorts, TestCollectCaseAddresseesNodeOutputPorts,
and TestCreateAndPersistCaseActivityNodeOutputPorts were removed in issue #4353
because the nodes they tested (CheckCaseAlreadyExists, CollectCaseAddresseesNode,
CreateAndPersistCaseActivityNode) were orphaned by create_create_case_tree's
removal and have been deleted.
"""

import pytest
from py_trees.ports import NoDataAvailable

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from vultron.core.behaviors.case.nodes.embargo import (
    InitializeCreationEmbargoNode,
)
from vultron.core.behaviors.case.nodes.suggest_actor.conditions import (
    ActorAlreadyParticipantNode,
)
from vultron.core.behaviors.case.nodes.update import (
    BroadcastCaseUpdateNode,
)
from vultron.core.behaviors.case.nodes.vfd_role_guards import (
    CheckVendorRoleNode,
)
from vultron.core.models.case import VulnerabilityCase

ACTOR_ID = "https://example.org/actors/vendor"
CASE_ID = "https://example.org/cases/case-001"
PARTICIPANT_ID = "https://example.org/participants/p-001"
PARTICIPANT_A = "https://example.org/actors/participant-a"
PARTICIPANT_B = "https://example.org/actors/participant-b"


# ---------------------------------------------------------------------------
# vfd_role_guards.py — CheckVendorRoleNode
# ---------------------------------------------------------------------------


class TestCheckVendorRoleNodePorts:
    def test_missing_datalayer_raises_no_data_available(self) -> None:
        node = CheckVendorRoleNode(case_id=CASE_ID, actor_id=ACTOR_ID)
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("datalayer")

    def test_failure_when_case_not_found(
        self, bt_scenario: BTTestScenario
    ) -> None:
        result = bt_scenario.run(
            CheckVendorRoleNode(case_id=CASE_ID, actor_id=ACTOR_ID),
            actor_id=ACTOR_ID,
        )
        bt_scenario.assert_failure(result)


# ---------------------------------------------------------------------------
# suggest_actor/conditions.py — ActorAlreadyParticipantNode
# ---------------------------------------------------------------------------


class TestActorAlreadyParticipantNodePorts:
    def test_missing_datalayer_raises_no_data_available(self) -> None:
        node = ActorAlreadyParticipantNode(
            recommended_id=ACTOR_ID, case_id=CASE_ID
        )
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("datalayer")

    def test_failure_when_actor_not_participant(
        self, bt_scenario: BTTestScenario
    ) -> None:
        case = make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Test Case",
            attributed_to=ACTOR_ID,
        )
        bt_scenario.seed(case)
        result = bt_scenario.run(
            ActorAlreadyParticipantNode(
                recommended_id=ACTOR_ID, case_id=CASE_ID
            ),
            actor_id=ACTOR_ID,
        )
        bt_scenario.assert_failure(result)


# ---------------------------------------------------------------------------
# embargo.py — InitializeCreationEmbargoNode
# ---------------------------------------------------------------------------


class TestInitializeCreationEmbargoNodePorts:
    def test_missing_datalayer_raises_no_data_available(self) -> None:
        node = InitializeCreationEmbargoNode()
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("datalayer")

    def test_missing_case_id_raises_no_data_available(self) -> None:
        node = InitializeCreationEmbargoNode()
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("case_id")

    def test_missing_default_embargo_raises_no_data_available(
        self,
    ) -> None:
        node = InitializeCreationEmbargoNode()
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("default_embargo")


# ---------------------------------------------------------------------------
# update.py — BroadcastCaseUpdateNode
# ---------------------------------------------------------------------------


class TestBroadcastCaseUpdateNodePorts:
    def test_missing_datalayer_raises_no_data_available(self) -> None:
        node = BroadcastCaseUpdateNode(case_id=CASE_ID)
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("datalayer")

    def test_missing_excluded_actor_ids_raises_no_data_available(
        self,
    ) -> None:
        node = BroadcastCaseUpdateNode(case_id=CASE_ID)
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("excluded_actor_ids")

    def test_failure_when_case_absent(
        self, bt_scenario: BTTestScenario
    ) -> None:
        # Supply excluded_actor_ids so the tick reaches the case lookup this
        # test is named for.  Without it the node died on the missing port and
        # the assertion passed for the wrong reason (CONCERN-3019).
        result = bt_scenario.run(
            BroadcastCaseUpdateNode(case_id=CASE_ID),
            actor_id=ACTOR_ID,
            excluded_actor_ids=[],
        )
        # Pin the reason: the node also fails via _require_datalayer_and_actor,
        # so a bare assert_failure would not distinguish the absent case this
        # test is named for from that unrelated path (CONCERN-3019).
        bt_scenario.assert_failure(
            result, reason=f"case '{CASE_ID}' not found"
        )

    @pytest.mark.spec("AKM-02-004")
    @pytest.mark.spec("CM-06-001")
    def test_refused_announce_is_a_reported_failure(
        self, bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An ``Announce`` the adapter refuses is this node's FAILURE.

        The adapter will not build an ``Announce(VulnerabilityCase)`` that
        cannot embed every report the case names (AKM-02-004).  That refusal
        is a reported outcome of the node, not an exception escaping
        ``update()`` as an internal error of the whole tree (BT-HELPER-01).
        """
        from vultron.core.behaviors.case.nodes import update as update_nodes
        from vultron.errors import VultronRefusalError

        def _refuse(*_args: object, **_kwargs: object) -> None:
            raise VultronRefusalError("report not in this store")

        # Two recipients, the second refused: neither is announced, since
        # every Announce is built before any is queued (ADR-0232).
        built: list[str] = []

        def _build_to(_node: object, recipient: str) -> tuple[str, str]:
            if built:
                _refuse()
            built.append(recipient)
            return f"urn:uuid:announce-{len(built)}", ""

        monkeypatch.setattr(
            update_nodes,
            "case_content_recipients",
            lambda *_a, **_k: [PARTICIPANT_A, PARTICIPANT_B],
        )
        monkeypatch.setattr(
            update_nodes.BroadcastCaseUpdateNode, "_build_to", _build_to
        )
        bt_scenario.seed(
            make(
                VulnerabilityCase,
                id_=CASE_ID,
                name="Test Case",
                attributed_to=ACTOR_ID,
            )
        )

        result = bt_scenario.run(
            BroadcastCaseUpdateNode(case_id=CASE_ID),
            actor_id=ACTOR_ID,
            excluded_actor_ids=set(),
        )

        bt_scenario.assert_failure(result, reason="report not in this store")
        assert bt_scenario.dl.outbox_list() == [], "nothing was announced"
