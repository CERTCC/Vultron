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
"""The CASE_MANAGER's own consent answers the proposal (RF-08-005).

The act's own row names the proposal it consents to; each row the consent
changes after it is caused by that row, so names it.
"""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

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

_MANAGER = "https://example.org/actors/manager"
_EMBARGO = "urn:embargo"
_PROPOSAL = "urn:proposal-invite"


@pytest.mark.spec("RF-08-005")
def test_the_own_row_names_the_proposal_and_later_rows_name_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    named: list[tuple[object, str | None]] = []

    def _entry(
        *,
        change: object,
        in_reply_to: str | None,
        on_commit: Callable[[dict[str, Any]], None],
        **_: object,
    ) -> PlannedEmbargoEntry:
        def _commit() -> dict[str, Any]:
            named.append((change, in_reply_to))
            snapshot = {"id": f"urn:row:{change}"}
            on_commit(snapshot)
            return snapshot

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
    node = CommitOwnConsentDecisionNode(decision_from=decision_from)
    # What ``initialise()`` reads from the act's keys, set directly: the
    # test calls ``update()`` without a tick.
    node._case_id = "urn:case"
    node._embargo_id = _EMBARGO
    case = SimpleNamespace(
        pending_embargo_proposal_index={_EMBARGO: _PROPOSAL}
    )
    node.datalayer = object()  # type: ignore[assignment]
    monkeypatch.setattr(node, "_require_case", lambda _id: (case, None))
    node.actor_id = _MANAGER
    monkeypatch.setattr(node, "_require_trigger_activity_port", object)
    monkeypatch.setattr(
        node, "_require_act_instant", lambda: datetime(2026, 1, 1, tzinfo=UTC)
    )

    assert node.update() == Status.SUCCESS
    assert named == [("own", _PROPOSAL), ("other", "urn:row:own")]
