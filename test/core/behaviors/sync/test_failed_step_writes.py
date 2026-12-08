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
"""A failed step keeps its writes only when the node says so.

``ComposesLedgerCommit`` keeps what a step that returns ``FAILURE`` wrote
(CBT-01-001), unless the node sets ``_KEEPS_FAILED_STEP_WRITES`` to
``False``: the CASE_MANAGER commit base builds and stores its act before a
check that can still refuse it, so its failed step rolls back with the rest
of the act (ADR-0146, #6552).  The loop itself is tested in
``test_commit_entries.py``.
"""

from collections.abc import Callable
from typing import ClassVar, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.sync.commit_entries import PlannedLedgerEntry
from vultron.core.behaviors.sync.commit_tree import ComposesLedgerCommit
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.trigger_activity import TriggerActivityPort

OWNER_ACTOR_ID = "https://example.org/actors/vendor"
PEER_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case-work-list"


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)


@pytest.fixture
def bridge(datalayer: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=datalayer)


@pytest.fixture(autouse=True)
def case_obj(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ACTOR_ID,
        actor_participant_index={
            OWNER_ACTOR_ID: f"{CASE_ID}/participants/vendor",
            PEER_ID: f"{CASE_ID}/participants/reporter",
        },
    )
    for actor_id, pid in case.actor_participant_index.items():
        datalayer.save(
            make(
                CaseParticipant,
                id_=pid,
                attributed_to=actor_id,
                context=CASE_ID,
            )
        )
    datalayer.save(case)
    return case


def _run(
    bridge: BTBridge,
    node: py_trees.behaviour.Behaviour,
    trigger_activity_factory: TriggerActivityPort | None = None,
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=node,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
        trigger_activity_factory=trigger_activity_factory,
    )


class _FailAfterBuildNode(ComposesLedgerCommit):
    """Queue an activity, then fail the step without publishing an entry."""

    _KEEPS_FAILED_STEP_WRITES: ClassVar[bool] = False

    def __init__(self) -> None:
        super().__init__(name="FailAfterBuild")

    def update(self) -> Status:
        cast(SqliteDataLayer, self.datalayer).outbox_append(
            "https://example.org/activities/queued"
        )
        self.feedback_message = "refused after the build"
        return Status.FAILURE


class _KeepsFailedStepNode(_FailAfterBuildNode):
    _KEEPS_FAILED_STEP_WRITES: ClassVar[bool] = True


@pytest.mark.parametrize(
    ("node_type", "kept"),
    [(_FailAfterBuildNode, []), (_KeepsFailedStepNode, ["queued"])],
    ids=["rolls-back", "keeps"],
)
def test_a_failed_step_keeps_its_writes_only_when_the_node_says_so(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    node_type: Callable[[], ComposesLedgerCommit],
    kept: list[str],
) -> None:
    """``_KEEPS_FAILED_STEP_WRITES = False`` rolls a failed step back."""
    node = node_type()

    result = _run(bridge, node)

    assert result.status == Status.FAILURE
    assert [i.rsplit("/", 1)[-1] for i in datalayer.outbox_list()] == kept


class _RefusedAfterTheBuildNode(_CommitCaseManagerActivityBase):
    """Build and queue the act, then refuse it before the commit.

    As the termination node does when the trial of its built ``Update``
    refuses the step (``termination_commit.py``).
    """

    def __init__(self) -> None:
        super().__init__("refused_after_build", name="RefusedAfterTheBuild")

    def _build(self, to: list[str] | None) -> tuple[str, str]:
        activity_id = "https://example.org/activities/built"
        cast(SqliteDataLayer, self.datalayer).outbox_append(activity_id)
        return activity_id, "{}"

    def _record(
        self, activity_id: str, act_entry: PlannedLedgerEntry
    ) -> Status:
        self.feedback_message = "the step does not apply"
        return Status.FAILURE


def test_the_case_manager_commit_keeps_nothing_it_built_before_a_refusal(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The CASE_MANAGER commit base stores its act before a check that can
    still refuse it, so a refused step keeps none of the build, with no
    enclosing act transaction to roll it back (ADR-0146)."""
    node = with_case_id(_RefusedAfterTheBuildNode(), CASE_ID)

    result = _run(
        bridge,
        node,
        trigger_activity_factory=MagicMock(spec=TriggerActivityPort),
    )

    assert result.status == Status.FAILURE
    assert "the step does not apply" in result.feedback_message
    assert datalayer.outbox_list() == []
