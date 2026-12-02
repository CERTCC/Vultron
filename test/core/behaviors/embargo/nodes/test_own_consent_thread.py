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
"""The CASE_MANAGER's own consent: its row starts the thread (RF-08-005).

The act's own row names nothing; each row after it names that row, read
when it commits, since the thread starts with the first row's commit.
"""

from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from typing import Any

import py_trees
import pytest
from py_trees.common import Status

from vultron.core.behaviors.embargo.copy_commit import PlannedEmbargoEntry
from vultron.core.behaviors.embargo.decided_entries import (
    EMBARGO_DECISION_KEY,
    EmbargoDecision,
)
from vultron.core.behaviors.embargo.nodes import manager_commit
from vultron.core.behaviors.embargo.nodes.manager_commit import (
    CommitOwnConsentDecisionNode,
)
from vultron.core.behaviors.run_thread import (
    RUN_THREAD_KEY,
    RunThread,
    note_committed_act,
)

_MANAGER = "https://example.org/actors/manager"


@pytest.fixture
def run_thread() -> Iterator[RunThread]:
    storage = py_trees.blackboard.Blackboard.storage
    thread = RunThread()
    storage[RUN_THREAD_KEY] = storage[f"/{RUN_THREAD_KEY}"] = thread
    yield thread
    for key in (RUN_THREAD_KEY, f"/{RUN_THREAD_KEY}"):
        storage.pop(key, None)


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("RF-08-006")
def test_the_own_row_starts_the_thread_and_later_rows_name_it(
    monkeypatch: pytest.MonkeyPatch, run_thread: RunThread
) -> None:
    named: list[tuple[object, str | None]] = []

    def _entry(*, change: object, in_reply_to: str | None, **_: Any):
        def _commit() -> dict[str, Any]:
            act = f"urn:row:{change}"
            named.append((change, in_reply_to))
            note_committed_act(_MANAGER, act)
            return {"id": act}

        return PlannedEmbargoEntry(change=None, commit=_commit)

    def _commit_all(
        _dl: object, _case_id: str, entries: Sequence[PlannedEmbargoEntry]
    ) -> None:
        for entry in entries:
            assert entry.commit is not None
            entry.commit()

    monkeypatch.setattr(manager_commit, "consent_row_entry", _entry)
    monkeypatch.setattr(
        manager_commit, "commit_and_apply_embargo_entries", _commit_all
    )
    decision_from: dict[str, object] = {
        EMBARGO_DECISION_KEY: EmbargoDecision(
            case_id="urn:case",
            act=None,
            rows=("own", "other"),  # type: ignore[arg-type]
        )
    }
    node = CommitOwnConsentDecisionNode(
        case_id="urn:case",
        embargo_id="urn:embargo",
        decision_from=decision_from,
    )
    node.datalayer = object()  # type: ignore[assignment]
    node.actor_id = _MANAGER
    port: Callable[[], object] = object
    monkeypatch.setattr(node, "_require_trigger_activity_port", port)
    monkeypatch.setattr(
        node, "_require_act_instant", lambda: datetime(2026, 1, 1, tzinfo=UTC)
    )

    assert node.update() == Status.SUCCESS
    assert named == [("own", None), ("other", "urn:row:own")]
