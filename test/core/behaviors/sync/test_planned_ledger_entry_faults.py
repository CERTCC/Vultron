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
"""The fault branches of the commit loop's per-item step (#6552).

Kept apart from ``test_commit_entries.py``, which part B of #6552 copies
byte-identical: a work-list item of the wrong type, and an ``on_commit``
that raises, are each the act's internal error with nothing kept.
"""

from unittest.mock import MagicMock

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.test_commit_entries import (
    OWNER_ACTOR_ID,
    _entry,
    _PlannedAuthorsNode,
    _stored,
    bridge,
    case_obj,
    datalayer,
)
from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.sync.commit_entries import PlannedLedgerEntry
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.case import VulnerabilityCase
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.errors import VultronValidationError

__all__ = ["bridge", "case_obj", "datalayer"]  # the shared fixtures


def _run(bridge: BTBridge, node: _PlannedAuthorsNode) -> tuple[bool, str]:
    result = run_tree(
        bridge,
        tree=node,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )
    assert result.status == Status.FAILURE
    return result.internal_error, result.feedback_message or ""


@pytest.mark.spec("BTND-09-004")
def test_a_work_list_item_of_another_type_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    node = _PlannedAuthorsNode(
        [_entry(20), {"object_id": "not an entry"}]  # type: ignore[list-item]
    )

    internal, message = _run(bridge, node)

    assert internal is True
    assert "not a LedgerEntryToCommit or PlannedLedgerEntry" in message
    assert _stored(datalayer) == []


@pytest.mark.spec("BT-25-001", "BTND-09-004")
def test_an_on_commit_that_raises_is_the_act_s_internal_error(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """Its entry committed, but the act's transaction takes it back."""

    def _broken(_committed: LedgerEntryToCommit) -> None:
        raise RuntimeError("on_commit fault")

    node = _PlannedAuthorsNode(
        [PlannedLedgerEntry(build=lambda: _entry(21), on_commit=_broken)]
    )

    internal, message = _run(bridge, node)

    assert internal is True
    assert "on_commit fault" in message
    assert _stored(datalayer) == []


@pytest.mark.parametrize(
    "fails",
    [True, False],
    ids=[
        "refused-build-fails-at-its-entry",
        "refused-build-escapes-by-default",
    ],
)
@pytest.mark.spec("BTND-09-004", "CLP-07-013")
def test_a_refused_build_fails_only_when_its_plan_says_so(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    fails: bool,
) -> None:
    """``refused_build_fails`` makes a refused build stop the loop there.

    The node's refusal hook gets the build's reason and the item's index,
    with no entry to name.  Without it the refusal escapes the tree, past
    the hook.  Either way the tick keeps nothing.
    """

    def _refused() -> LedgerEntryToCommit:
        raise VultronValidationError("the build was refused")

    node = _PlannedAuthorsNode(
        [
            _entry(22),
            PlannedLedgerEntry(build=_refused, refused_build_fails=fails),
        ]
    )

    was_internal, message = _run(bridge, node)

    assert was_internal is False
    assert "the build was refused" in message
    assert message.startswith("authors declined: ") is fails
    assert node.refused == ((1, None) if fails else (None, None))
    assert _stored(datalayer) == []
