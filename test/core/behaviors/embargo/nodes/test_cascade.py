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

"""Unit tests for embargo cascade/persistence nodes (cascade.py)."""

import logging

import py_trees
import pytest
from py_trees.ports import NoDataAvailable

from test.core.behaviors.embargo.nodes.conftest import (
    setup_blackboard,
)
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors import act_keys
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.embargo.nodes.cascade import (
    PersistEmbargoEventNode,
)
from vultron.core.models.embargo_event import EmbargoEvent as CoreEmbargoEvent


def _make_core_embargo(suffix: str = "1") -> CoreEmbargoEvent:
    """Create a minimal core-layer EmbargoEvent for persistence tests."""
    return make(
        CoreEmbargoEvent,
        id_=f"https://example.org/embargo_events/e{suffix}",
        context=f"https://example.org/cases/case_{suffix}",
        end_time=days_from_now(45),
    )


def _setup_blackboard_null_dl() -> None:
    """Enable activity stream without populating datalayer (port absent)."""
    py_trees.blackboard.Blackboard.enable_activity_stream()


class TestPersistEmbargoEventNode:
    """Tests for PersistEmbargoEventNode."""

    def test_persists_embargo_event_on_success(self) -> None:
        """Node persists a new EmbargoEvent and returns SUCCESS."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        embargo = _make_core_embargo("pen1")

        setup_blackboard(dl)
        node = PersistEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(node, {act_keys.EMBARGO: embargo})
        )
        bt.setup()
        bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        stored = dl.read(embargo.id_)
        assert stored is not None
        assert getattr(stored, "id_", None) == embargo.id_

    def test_idempotent_when_already_exists(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Node returns SUCCESS and logs WARNING when event already persisted."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        embargo = _make_core_embargo("pen2")
        dl.create(embargo)  # pre-persist

        setup_blackboard(dl)
        node = PersistEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(node, {act_keys.EMBARGO: embargo})
        )
        bt.setup()

        with caplog.at_level(logging.WARNING):
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert any("already exists" in r.message for r in caplog.records)

    def test_returns_failure_when_datalayer_unavailable(self) -> None:
        """NoDataAvailable raised when datalayer port has no data (BTND-03-011)."""
        _setup_blackboard_null_dl()

        node = PersistEmbargoEventNode()
        node.setup_ports()
        with pytest.raises(NoDataAvailable):
            node.get_input("datalayer")
