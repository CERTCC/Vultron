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

"""A lookup fault in an owner/non-owner check is never an answer (#4097).

The checks ask :func:`~vultron.core.participants.role_predicate.has_role`,
which skips a record the store cannot supply.  Where its ``False`` admits the
act or picks a branch, a broken store would read as "not the Case Owner".
Each check therefore raises an internal error when the case's own index names
a record for the actor that the store does not hold (BTND-09-004).
"""

from collections.abc import Iterator

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID as CASE_ID_KEY, SENDER_ID
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.case.nodes.owner_invite import (
    InviterHoldsCaseOwnerNode,
    RecommenderIsNotCaseOwnerNode,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.role_condition import ActorHoldsRoleInCaseNode
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.participants.role_predicate import (
    require_indexed_record_readable,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronOwnRecordMissingError

CASE_ID = "https://example.org/cases/owner-lookup-fault"
OWNER_ID = "https://example.org/actors/owner"
MANAGER_ID = "https://example.org/actors/case-manager"
OWNER_RECORD_ID = f"{CASE_ID}/participants/owner"


def _owner_record() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_=OWNER_RECORD_ID,
        attributed_to=OWNER_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )


def _case(*, inline_owner: bool = False) -> VulnerabilityCase:
    return make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Owner lookup fault",
        attributed_to=OWNER_ID,
        case_participants=[
            _owner_record() if inline_owner else OWNER_RECORD_ID
        ],
        actor_participant_index={OWNER_ID: OWNER_RECORD_ID},
    )


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """An empty store: one actor's ``:memory:`` handles share rows."""
    with SqliteDataLayer(
        fresh_memory_url("owner-lookup-fault"), actor_id=MANAGER_ID
    ) as store:
        yield store


def _store(
    dl: SqliteDataLayer, *, owner_record_stored: bool
) -> SqliteDataLayer:
    """Seed *dl* with a case that indexes the Owner's record, held or not."""
    if owner_record_stored:
        dl.create(_owner_record())
    dl.create(_case())
    return dl


def _run(
    node: py_trees.behaviour.Behaviour, dl: SqliteDataLayer
) -> BTExecutionResult:
    py_trees.blackboard.Blackboard.storage.clear()
    return run_tree(BTBridge(datalayer=dl), tree=node, actor_id=MANAGER_ID)


def _owner_guard(
    node_type: type[RecommenderIsNotCaseOwnerNode | InviterHoldsCaseOwnerNode],
) -> py_trees.behaviour.Behaviour:
    return with_act_keys(
        node_type(name=node_type.__name__),
        {CASE_ID_KEY: CASE_ID, SENDER_ID: OWNER_ID},
    )


@pytest.mark.spec("CM-17-027")
@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize(
    "node_type", [RecommenderIsNotCaseOwnerNode, InviterHoldsCaseOwnerNode]
)
def test_an_unreadable_owner_record_is_an_internal_error(
    node_type: type[RecommenderIsNotCaseOwnerNode | InviterHoldsCaseOwnerNode],
    dl: SqliteDataLayer,
) -> None:
    """Neither guard reads the fault as "not the Owner"."""
    result = _run(
        _owner_guard(node_type), _store(dl, owner_record_stored=False)
    )

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "VultronOwnRecordMissingError" in (result.feedback_message or "")


@pytest.mark.spec("CM-17-027")
def test_the_owners_offer_is_still_refused_when_its_record_is_readable(
    dl: SqliteDataLayer,
) -> None:
    """The guard's answer on a sound store is unchanged: a refusal."""
    result = _run(
        _owner_guard(RecommenderIsNotCaseOwnerNode),
        _store(dl, owner_record_stored=True),
    )

    assert result.status is Status.FAILURE
    assert result.internal_error is False
    assert "CM-17-007" in (result.feedback_message or "")


@pytest.mark.spec("CM-17-027")
@pytest.mark.parametrize(
    "node_type", [RecommenderIsNotCaseOwnerNode, InviterHoldsCaseOwnerNode]
)
def test_a_case_the_store_does_not_hold_is_refused_not_admitted(
    node_type: type[RecommenderIsNotCaseOwnerNode | InviterHoldsCaseOwnerNode],
    dl: SqliteDataLayer,
) -> None:
    """A missing case is refused (Regime 1), never read as "not the Owner"."""
    result = _run(_owner_guard(node_type), dl)

    assert result.status is Status.FAILURE
    assert result.internal_error is False
    assert "not found" in (result.feedback_message or "")


@pytest.mark.spec("BTND-09-004")
def test_the_role_condition_raises_on_an_unreadable_record(
    dl: SqliteDataLayer,
) -> None:
    """The Leave arms pick owner or non-owner on this node (CM-23-002/003)."""
    node = with_case_id(
        ActorHoldsRoleInCaseNode(actor_id=OWNER_ID, role=CVDRole.CASE_OWNER),
        CASE_ID,
    )

    result = _run(node, _store(dl, owner_record_stored=False))

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "VultronOwnRecordMissingError" in (result.feedback_message or "")


def test_an_inline_bootstrap_copy_supplies_the_indexed_record(
    dl: SqliteDataLayer,
) -> None:
    """``iter_case_participants`` reads an inline record in its place."""
    require_indexed_record_readable(OWNER_ID, _case(inline_owner=True), dl)


def test_an_actor_the_index_does_not_name_passes(dl: SqliteDataLayer) -> None:
    """ "Not a participant" is the sender guard's question, not this one."""
    require_indexed_record_readable(
        "https://example.org/actors/stranger", _case(), dl
    )


def test_a_record_the_store_lacks_raises(dl: SqliteDataLayer) -> None:
    with pytest.raises(VultronOwnRecordMissingError) as raised:
        require_indexed_record_readable(OWNER_ID, _case(), dl)

    assert raised.value.resource_id == OWNER_RECORD_ID
