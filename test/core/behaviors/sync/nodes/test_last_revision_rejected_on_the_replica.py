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

"""A replica in EM Revise returns to Active on the last revision's EJ (EMB-04-001).

The participant's replica holds an embargo in force and one revision open
beside it, with P, X and A all unset.  The CASE_MANAGER's ledger entry for
the Case Owner's EJ of that revision moves the replica's EM state back to
Active under the embargo in force.  The entry is the acknowledgement: the
replica queues nothing of its own.
"""

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes.test_embargo_activation_effect import (
    EMBARGO_ID,
    PRIOR_EMBARGO_ID,
    _apply,
    _case,
    _embargo_snapshot,
    _seed,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus


@pytest.mark.spec("EMB-04-001")
def test_the_last_revisions_rejection_returns_the_replica_to_active(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    case = _seed(datalayer, EM.REVISE, owner_participant=True)
    assert case.proposed_embargo_ids == [EMBARGO_ID]
    assert case.current_status.pxa.state == CS_pxa.pxa

    result = _apply(bridge, _embargo_snapshot("REJECTED"), accept=False)

    assert result.status == Status.SUCCESS, result.feedback_message
    held = _case(datalayer)
    assert held.em_state == EM.ACTIVE
    assert held.active_embargo_id == PRIOR_EMBARGO_ID
    assert held.proposed_embargo_ids == []
    assert held.embargo_register_status(EMBARGO_ID) is (
        EmbargoRegisterStatus.REJECTED
    )
    assert datalayer.outbox_list() == []
