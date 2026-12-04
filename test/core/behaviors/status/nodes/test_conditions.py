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

"""Unit tests for status condition nodes (submodule path).

Verifies SenderIsParticipantNode (formerly SenderIsActiveParticipantNode)
imported from the consolidated sender_entitlement module.
Per DEMOMA-07-003 step 1.
"""

from typing import Any

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_KEY,
    SENDER_ID as SENDER_KEY,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.sender_entitlement import (
    SenderIsActiveParticipantNode,
    SenderIsParticipantNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)

ACTOR_ID = "https://example.org/actors/vendor"
OUTSIDER_ID = "https://example.org/actors/outsider"
CASE_MANAGER_ID = "https://example.org/actors/case-actor"
CASE_ID = "https://example.org/cases/case-01"
PARTICIPANT_ID = "https://example.org/cases/case-01/participants/vendor"
CM_PARTICIPANT_ID = "https://example.org/cases/case-01/participants/case-actor"
STATUS_ID = "https://example.org/cases/case-01/statuses/s1"


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=CASE_MANAGER_ID,
    )


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=dl)


@pytest.fixture
def participant() -> CaseParticipant:
    return make(
        as_CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )


@pytest.fixture
def case_manager_participant() -> CaseParticipant:
    return make(
        as_CaseParticipant,
        id_=CM_PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )


@pytest.fixture
def status_obj() -> ParticipantStatus:
    return make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID)


@pytest.fixture
def populated_dl(
    dl: SqliteDataLayer,
    participant: CaseParticipant,
    case_manager_participant: CaseParticipant,
    status_obj: ParticipantStatus,
) -> SqliteDataLayer:
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=CASE_MANAGER_ID,
    )
    case.add_participant(participant)
    case.add_participant(case_manager_participant)
    dl.create(case)
    dl.create(participant)
    dl.create(case_manager_participant)
    dl.create(status_obj)
    return dl


@pytest.fixture
def populated_bridge(populated_dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=populated_dl)


class TestSenderIsParticipantNode:
    def test_known_sender_succeeds(self, populated_bridge: BTBridge) -> None:
        node = with_act_keys(
            SenderIsParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: ACTOR_ID},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("BTND-01-006")
    def test_an_unseeded_node_reads_the_case_an_earlier_node_published(
        self, populated_bridge: BTBridge
    ) -> None:
        """No seed, so the node reads the ``/case_id`` an earlier node of
        the run published, as a tree that finds its case at run time
        publishes it (BTND-01-006)."""
        tree = py_trees.composites.Sequence(
            name="PublishThenCheck",
            memory=False,
            children=[
                py_trees.behaviours.SetBlackboardVariable(
                    name="PublishCase",
                    variable_name="/case_id",
                    variable_value=CASE_ID,
                    overwrite=True,
                ),
                with_act_keys(
                    SenderIsParticipantNode(), {SENDER_KEY: ACTOR_ID}
                ),
            ],
        )
        result = run_tree(
            populated_bridge, tree=tree, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS

    def test_unknown_sender_fails(self, populated_bridge: BTBridge) -> None:
        node = with_act_keys(
            SenderIsParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: OUTSIDER_ID},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    def test_no_case_id_fails(self, populated_bridge: BTBridge) -> None:
        node = with_act_keys(SenderIsParticipantNode(), {SENDER_KEY: ACTOR_ID})
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    def test_missing_case_fails(self, bridge: BTBridge) -> None:
        node = with_act_keys(
            SenderIsParticipantNode(),
            {
                CASE_KEY: "https://example.org/cases/nonexistent",
                SENDER_KEY: ACTOR_ID,
            },
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE


def _save_vendor(dl: SqliteDataLayer, **fields: Any) -> BTBridge:
    """Re-save the vendor's participant record with *fields* changed."""
    dl.save(
        make(
            CaseParticipant,
            id_=PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
            **fields,
        )
    )
    return BTBridge(datalayer=dl)


_INACTIVE = {
    "inert": {"joined": False},
    "removed": {"removal_activity": "https://example.org/activities/rm-1"},
}


class TestParticipantKindsDiffer:
    """``PARTICIPANT`` is any record on the case; ``ACTIVE_PARTICIPANT`` is
    an active one (CM-10-004, HP-01-009)."""

    @pytest.mark.spec("HP-01-009")
    @pytest.mark.parametrize("state", sorted(_INACTIVE))
    def test_participant_kind_admits_an_inactive_record(
        self, populated_dl: SqliteDataLayer, state: str
    ) -> None:
        bridge = _save_vendor(populated_dl, **_INACTIVE[state])
        node = with_act_keys(
            SenderIsParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: ACTOR_ID},
        )
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("CM-10-004")
    @pytest.mark.parametrize("state", sorted(_INACTIVE))
    def test_active_participant_kind_refuses_an_inactive_record(
        self, populated_dl: SqliteDataLayer, state: str
    ) -> None:
        bridge = _save_vendor(populated_dl, **_INACTIVE[state])
        node = with_act_keys(
            SenderIsActiveParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: ACTOR_ID},
        )
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.FAILURE
        assert "not an active participant" in node.feedback_message

    @pytest.mark.spec("CM-10-004")
    def test_active_participant_kind_admits_an_active_record(
        self, populated_bridge: BTBridge
    ) -> None:
        node = with_act_keys(
            SenderIsActiveParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: ACTOR_ID},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("HP-01-006")
    @pytest.mark.parametrize(
        ("sender", "case_id"),
        [(OUTSIDER_ID, CASE_ID), (ACTOR_ID, None)],
        ids=["unlisted", "no-case"],
    )
    def test_active_participant_kind_refuses_without_standing(
        self, populated_bridge: BTBridge, sender: str, case_id: str | None
    ) -> None:
        node = with_act_keys(
            SenderIsActiveParticipantNode(),
            {CASE_KEY: case_id, SENDER_KEY: sender},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    @pytest.mark.spec("HP-01-006")
    def test_both_kinds_report_a_missing_case_the_same_way(
        self, populated_bridge: BTBridge, caplog: pytest.LogCaptureFixture
    ) -> None:
        """With no case to check against, each kind refuses with a WARNING
        naming the sender, not a Regime 1 ERROR."""
        for node_cls in (
            SenderIsParticipantNode,
            SenderIsActiveParticipantNode,
        ):
            caplog.clear()
            node = with_act_keys(node_cls(), {SENDER_KEY: ACTOR_ID})
            with caplog.at_level("WARNING"):
                result = run_tree(
                    populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
                )
            assert result.status == Status.FAILURE
            assert "No case in this store to check sender" in (
                node.feedback_message
            )
            assert ACTOR_ID in node.feedback_message
            assert not [r for r in caplog.records if r.levelname == "ERROR"]


@pytest.fixture
def closed_sender_dl(populated_dl: SqliteDataLayer) -> SqliteDataLayer:
    """The vendor's closure recorded: its RM is ``CLOSED`` (CM-23-001)."""
    closed = make(
        CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        participant_statuses=[
            make(
                ParticipantStatus,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
                rm=RmDimension(state=RM.CLOSED),
            )
        ],
    )
    populated_dl.save(closed)
    return populated_dl


@pytest.fixture
def inert_sender_dl(populated_dl: SqliteDataLayer) -> SqliteDataLayer:
    """The vendor is invited but has not joined, so it is inert (CM-10-004)."""
    inert = make(
        CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        joined=False,
    )
    populated_dl.save(inert)
    return populated_dl


@pytest.fixture
def removed_sender_dl(populated_dl: SqliteDataLayer) -> SqliteDataLayer:
    """The vendor carries the removal fact (CM-31-001)."""
    removed = make(
        CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        removal_activity="https://example.org/activities/remove-vendor",
    )
    populated_dl.save(removed)
    return populated_dl


class TestClosedSenderRefused:
    """CM-23-018: the guard refuses every sender that may not act on the case."""

    @pytest.mark.spec("CM-23-018", "CM-23-020")
    @pytest.mark.parametrize(
        "store", ["closed_sender_dl", "inert_sender_dl", "removed_sender_dl"]
    )
    def test_sender_that_may_not_act_fails(
        self, store: str, request: pytest.FixtureRequest
    ) -> None:
        node = with_act_keys(
            SenderIsActiveParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: ACTOR_ID},
        )
        result = run_tree(
            BTBridge(datalayer=request.getfixturevalue(store)),
            tree=node,
            actor_id=CASE_MANAGER_ID,
        )
        assert result.status == Status.FAILURE
        assert "CM-23-018" in node.feedback_message
