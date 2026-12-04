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
"""The genesis pre-seed is optional, but a store fault queuing it is not.

``AnnounceCaseOnGenesisRejectNode`` sends a genesis rejecter the case before
the ledger replay.  A refused Announce is skipped, since the replay still runs
and the peer's next genesis Reject asks again.  A store fault queuing it is
the CASE_MANAGER's own: it leaves the tree as an internal error, so the
handler raises instead of answering the Reject as refused (BTND-09-004,
ADR-0223).
"""

import logging
from typing import cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes._embargo_gate_support import (
    MANAGER_ID,
    SIGNATORY_ID,
    manager_datalayer,
    seed_case,
    seed_ledger,
)
from test.support.act_runner import run_tree
from test.support.objects import authored_at, with_times
from test.support.received import received_event
from test.support.store_faults import OUTBOX_DOWN, break_outbox
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.sync.nodes import (
    AnnounceCaseOnGenesisRejectNode,
    FindCaseActorNode,
)
from vultron.core.models.events.sync import RejectLogEntryReceivedEvent
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.wire.as2.factories import reject_log_entry_activity
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)

_ANNOUNCE_ID = "https://example.org/activities/genesis-announce"


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    """The CASE_MANAGER's store."""
    return manager_datalayer()


def _pre_seed(
    datalayer: SqliteDataLayer, trigger_activity: MagicMock
) -> BTExecutionResult:
    """Run the pre-seed for a signatory's genesis Reject.

    The Reject states no position: its sender holds no entry, so its last
    accepted hash is empty (SYNC-15-015).
    """
    seed_case(datalayer, embargo_active=False)
    (entry,) = seed_ledger(datalayer, 1)
    activity = reject_log_entry_activity(
        entry=WireCaseLedgerEntry.model_validate(
            with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
        ),
        actor=SIGNATORY_ID,
        to=[MANAGER_ID],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    event = cast(
        RejectLogEntryReceivedEvent,
        received_event(activity, at=datalayer, ledger_position=None),
    )
    sync_port = MagicMock(spec=SyncActivityPort)
    tree = py_trees.composites.Sequence(
        name="PreSeed",
        memory=False,
        children=[
            FindCaseActorNode(name="FindCaseActor"),
            AnnounceCaseOnGenesisRejectNode(
                name="AnnounceCaseOnGenesisReject"
            ),
        ],
    )
    return run_tree(
        BTBridge(
            datalayer=datalayer,
            sync_port=sync_port,
            trigger_activity=trigger_activity,
        ),
        tree=tree,
        actor_id=MANAGER_ID,
        activity=event,
        sync_port=sync_port,
    )


def test_the_pre_seed_is_queued(datalayer: SqliteDataLayer) -> None:
    trigger_activity = MagicMock(spec=TriggerActivityPort)
    trigger_activity.announce_vulnerability_case.return_value = _ANNOUNCE_ID

    result = _pre_seed(datalayer, trigger_activity)

    assert result.status == Status.SUCCESS
    assert datalayer.outbox_list() == [_ANNOUNCE_ID]


@pytest.mark.parametrize(
    ("refusal", "level"),
    [
        (VultronValidationError("cannot build the announce"), logging.ERROR),
        (
            VultronNotFoundError("VulnerabilityCase", "case-record"),
            logging.WARNING,
        ),
    ],
    ids=["broken-invariant", "other-refusal"],
)
def test_a_refused_pre_seed_is_skipped(
    datalayer: SqliteDataLayer,
    caplog: pytest.LogCaptureFixture,
    refusal: Exception,
    level: int,
) -> None:
    """The factory refusing the Announce does not stop the replay.

    An Announce this actor's own records cannot build is a broken invariant
    and is logged at ERROR; any other refusal is logged at WARNING.
    """
    trigger_activity = MagicMock(spec=TriggerActivityPort)
    trigger_activity.announce_vulnerability_case.side_effect = refusal

    with caplog.at_level(logging.WARNING):
        result = _pre_seed(datalayer, trigger_activity)

    assert result.status == Status.SUCCESS
    assert datalayer.outbox_list() == []
    (record,) = [
        r
        for r in caplog.records
        if "AnnounceVulnerabilityCase for peer" in r.getMessage()
    ]
    assert record.levelno == level


@pytest.mark.spec("BTND-09-004")
def test_an_outbox_fault_queuing_the_pre_seed_is_internal(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A store fault is not skipped as optional: it leaves the tree."""
    trigger_activity = MagicMock(spec=TriggerActivityPort)
    trigger_activity.announce_vulnerability_case.return_value = _ANNOUNCE_ID

    # Patched on the class: the node reads the store through the act's view
    # of it, not this instance.
    break_outbox(monkeypatch, type(datalayer))
    result = _pre_seed(datalayer, trigger_activity)

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert OUTBOX_DOWN in result.feedback_message
