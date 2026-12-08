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
"""The direct-invite trigger builds one tree, whichever actor runs it.

The Owner that holds the CASE_MANAGER role sends the stub Invite itself, and
any other Owner sends the CASE_MANAGER its own Invite.  The store says which,
so the choice is a fork inside the tree, never a tree picked before the run
(BT-25-009, BT-25-001).
"""

from collections.abc import Iterator

import py_trees
import pytest

from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.behaviors.case.nodes.invite_trigger_lookups import (
    FindInviteeReportStatementsNode,
    RequireAskableInviteNode,
)
from vultron.core.use_cases.triggers.actor import SvcInviteActorToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole

OWNER_ID = "https://example.org/actors/owner"
CASE_ID = "https://example.org/cases/c-1"
INVITEE_ID = "https://example.org/actors/invitee"


def _names(node: py_trees.behaviour.Behaviour) -> Iterator[str]:
    yield node.name
    for child in node.children:
        yield from _names(child)


def _types(node: py_trees.behaviour.Behaviour) -> Iterator[type]:
    yield type(node)
    for child in node.children:
        yield from _types(child)


@pytest.fixture
def tree() -> Iterator[py_trees.behaviour.Behaviour]:
    """The trigger's tree, built over a store that holds nothing."""
    with SqliteDataLayer(
        fresh_memory_url("invite-tree"), actor_id=OWNER_ID
    ) as dl:
        use_case = SvcInviteActorToCaseUseCase(
            dl,
            InviteActorToCaseTriggerRequest(
                actor_id=OWNER_ID,
                case_id=CASE_ID,
                invitee_id=INVITEE_ID,
                roles=[CVDRole.VENDOR],
            ),
            clock=SystemClock(),
            **use_case_ports(dl),
        )
        # The transient state ``_execute_act`` sets before it prepares.
        use_case._captured = {}
        use_case._result_out = {}
        use_case._prepare()
        yield use_case._composed_tree()


@pytest.mark.spec("BT-25-009")
def test_the_tree_holds_both_role_arms(
    tree: py_trees.behaviour.Behaviour,
) -> None:
    names = set(_names(tree))
    assert "InviteActorToCaseAsCaseManager" in names
    assert "InviteActorToCaseSendToCaseManager" in names


@pytest.mark.spec("BT-25-009")
def test_the_store_checks_are_lookups_in_the_tree(
    tree: py_trees.behaviour.Behaviour,
) -> None:
    types = set(_types(tree))
    assert RequireAskableInviteNode in types
    assert FindInviteeReportStatementsNode in types
