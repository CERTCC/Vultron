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
"""A node reports its recorded embargo change only once the change stands.

``ComposesEmbargoEntryCommits._report_once_committed()`` holds the node's
message until its entries commit, the case file is saved and
``_after_embargo_entries()`` succeeds, so a run that is rolled back never
reports a change it did not keep (ADR-0146, #6552).
"""

import logging
from unittest.mock import MagicMock

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo_entry_commits import (
    ComposesEmbargoEntryCommits,
    PlannedEmbargoEntry,
)
from vultron.core.behaviors.sync.commit_entries import PlannedLedgerEntry
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.ports.sync_activity import SyncActivityPort

OWNER_ACTOR_ID = "https://example.org/actors/vendor"
PEER_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case-report"
REPORT = "Recorded the change"


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)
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
        dl.save(
            make(
                CaseParticipant,
                id_=pid,
                attributed_to=actor_id,
                context=CASE_ID,
            )
        )
    dl.save(case)
    return dl


def _entry() -> LedgerEntryToCommit:
    return LedgerEntryToCommit(
        case_id=CASE_ID,
        object_id="https://example.org/activities/report-1",
        semantic_type="add_note_to_case",
        payload_snapshot={
            "type": "Add",
            "actor": PEER_ID,
            "published": now_utc().isoformat(),
            "object": {
                "type": "Note",
                "id": "https://example.org/notes/report-1",
                "context": CASE_ID,
            },
            "context": CASE_ID,
        },
    )


class _ReportsNode(ComposesEmbargoEntryCommits):
    """Plan one entry and report it; the step after it ends with *after*."""

    def __init__(self, after: Status) -> None:
        super().__init__(name="Reports")
        self._after = after

    def update(self) -> Status:
        self._plan_embargo_entries(
            CASE_ID,
            [
                PlannedEmbargoEntry(
                    change=None, commit=PlannedLedgerEntry(build=_entry)
                )
            ],
        )
        self._report_once_committed(REPORT)
        return Status.SUCCESS

    def _after_embargo_entries(self) -> Status:
        return self._after


@pytest.mark.parametrize(
    ("after", "reported"),
    [(Status.SUCCESS, True), (Status.FAILURE, False)],
    ids=["kept", "rolled-back"],
)
def test_the_report_follows_the_writes_after_the_entries(
    datalayer: SqliteDataLayer,
    caplog: pytest.LogCaptureFixture,
    after: Status,
    reported: bool,
) -> None:
    """A failed ``_after_embargo_entries()`` rolls the act back, so the
    node reports nothing, at INFO or as its feedback."""
    node = _ReportsNode(after)

    with caplog.at_level(logging.INFO):
        result = run_tree(
            BTBridge(datalayer=datalayer),
            tree=node,
            actor_id=OWNER_ACTOR_ID,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

    assert result.status == after
    infos = [
        r
        for r in caplog.records
        if r.levelno == logging.INFO
        and r.name.endswith("_ReportsNode")
        and REPORT in r.getMessage()
    ]
    assert len(infos) == (1 if reported else 0)
    assert (node.feedback_message == REPORT) is reported
