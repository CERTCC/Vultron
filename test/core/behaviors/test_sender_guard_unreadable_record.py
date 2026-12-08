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

"""A sender's unreadable record is the CASE_MANAGER's fault, not a refusal.

On the CASE_MANAGER's copy of a case, every entry of the
``actor_participant_index`` was written with its record, so an index entry
for the sender whose record nothing supplies is the manager's own broken
state.  The participant sender guards raise an internal error for it, and no
refusal notice goes to the sender (BTND-09-004, ADR-0223, #7090).  A
participant's copy may not have caught up with the manager yet, so there the
guards keep their answer (#7110).
"""

from collections.abc import Callable
from types import SimpleNamespace

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID as CASE_KEY, SENDER_ID
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.sender_entitlement import (
    SenderIsActiveLedgerParticipantNode,
    SenderIsActiveParticipantNode,
    SenderIsCaseOwnerNode,
    SenderIsParticipantNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.enums.roles import CVDRole

CASE_ID = "https://example.org/cases/unreadable-sender-record"
MANAGER_ID = "https://example.org/actors/case-manager"
VENDOR_ID = "https://example.org/actors/vendor"
OWNER_ID = "https://example.org/actors/owner"
OWNER_RECORD_ID = f"{CASE_ID}/participants/owner"


def _participant(
    suffix: str, actor_id: str, *roles: CVDRole
) -> CaseParticipant:
    return make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/{suffix}",
        attributed_to=actor_id,
        context=CASE_ID,
        case_roles=list(roles),
    )


def _copy(
    store_actor_id: str, *, inline_owner: bool = False
) -> SqliteDataLayer:
    """A copy of the case whose index names an Owner record it does not store.

    *store_actor_id* names whose copy it is.  With *inline_owner* the case
    carries the Owner's record inline, as a bootstrap copy does.
    """
    store = SqliteDataLayer(
        fresh_memory_url("unreadable-sender-record"),
        actor_id=store_actor_id,
    )
    manager = _participant("manager", MANAGER_ID, CVDRole.CASE_MANAGER)
    vendor = _participant("vendor", VENDOR_ID, CVDRole.VENDOR)
    owner = _participant("owner", OWNER_ID, CVDRole.CASE_OWNER)
    store.create(manager)
    store.create(vendor)
    store.create(
        make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Unreadable sender record",
            attributed_to=OWNER_ID,
            case_participants=[
                manager.id_,
                vendor.id_,
                owner if inline_owner else OWNER_RECORD_ID,
            ],
            actor_participant_index={
                MANAGER_ID: manager.id_,
                VENDOR_ID: vendor.id_,
                OWNER_ID: OWNER_RECORD_ID,
            },
        )
    )
    return store


def _keyed(node: py_trees.behaviour.Behaviour) -> py_trees.behaviour.Behaviour:
    return with_act_keys(node, {CASE_KEY: CASE_ID, SENDER_ID: OWNER_ID})


_GUARDS: dict[str, Callable[[], py_trees.behaviour.Behaviour]] = {
    "participant": lambda: _keyed(SenderIsParticipantNode()),
    "active_participant": lambda: _keyed(SenderIsActiveParticipantNode()),
    "case_owner": lambda: _keyed(SenderIsCaseOwnerNode()),
    "ledger_peer": lambda: SenderIsActiveLedgerParticipantNode(
        name="SenderIsActiveLedgerParticipantNode"
    ),
}


def _run(guard: str, store: SqliteDataLayer) -> BTExecutionResult:
    py_trees.blackboard.Blackboard.storage.clear()
    return run_tree(
        BTBridge(datalayer=store),
        tree=_GUARDS[guard](),
        actor_id=store.actor_id,
        # The ledger peer guard reads its case and sender from the activity.
        activity=SimpleNamespace(replay_case_id=CASE_ID, actor_id=OWNER_ID),
    )


@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize("guard", sorted(_GUARDS))
def test_the_case_managers_unreadable_record_is_an_internal_error(
    guard: str,
) -> None:
    """At the manager the guard raises: the sender is not refused."""
    result = _run(guard, _copy(MANAGER_ID))

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "VultronOwnRecordMissingError" in (result.feedback_message or "")


@pytest.mark.spec("HP-01-006")
@pytest.mark.parametrize("guard", sorted(_GUARDS))
def test_a_participants_copy_with_the_gap_keeps_its_answer(guard: str) -> None:
    """A participant's copy may still be catching up, so nothing raises.

    The guard fails as it did before #7090; a "sync in progress" signal for
    that window is #7110.
    """
    result = _run(guard, _copy(VENDOR_ID))

    assert result.status is Status.FAILURE
    assert result.internal_error is False


@pytest.mark.spec("HP-01-006")
@pytest.mark.parametrize("guard", ["participant", "case_owner"])
def test_an_inline_bootstrap_copy_raises_nothing_at_the_case_manager(
    guard: str,
) -> None:
    """Before the record is stored, the case's inline copy fills the gap.

    The participant guard reads the inline copy and admits the Owner.  The
    Case Owner guard reads only the stored record, as before #7090, so its
    answer is not checked here: only that the gap does not raise.
    """
    result = _run(guard, _copy(MANAGER_ID, inline_owner=True))

    assert result.internal_error is False
    if guard == "participant":
        assert result.status is Status.SUCCESS
