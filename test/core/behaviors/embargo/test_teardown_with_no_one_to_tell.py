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

"""A teardown with nobody besides the CASE_MANAGER to tell announces nothing.

EMB-19-002: when the case's only participant is the CASE_MANAGER, the
embargo teardown announcement is skipped, not emitted with an empty
recipient list.  The teardown itself still happens: EM exits and the
termination is committed to the ledger.
"""

from typing import cast

import py_trees
import pytest

from test.core.behaviors.embargo.nodes.conftest import (
    CASE_MANAGER_ACTOR,
    make_case_and_embargo,
    make_case_with_manager,
)
from test.core.behaviors.embargo.test_announce_teardown_tree import (
    _REMOVE_RULE,
    _carried,
    _make_factory,
    _make_termination_event,
)
from test.support.act_runner import run_tree
from test.support.ledger import committed_semantic_types
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.announce_teardown_tree import (
    terminate_embargo_on_case_tree,
)
from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_TEARDOWN_SEMANTIC_TYPE,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.states.em import EM


@pytest.mark.spec("EMB-19-002")
def test_a_teardown_with_only_the_case_manager_announces_nothing() -> None:
    case, _, dl = make_case_with_manager(
        "emb19002", em_state=EM.ACTIVE, other_participants=()
    )
    assert list(case.actor_participant_index) == [CASE_MANAGER_ACTOR]
    _, embargo = make_case_and_embargo("emb19002")
    dl.create(embargo)
    factory = _make_factory()

    result = run_tree(
        BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo.id_,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo.id_),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        ),
        actor_id=CASE_MANAGER_ACTOR,
        activity=_make_termination_event(
            case, embargo, "https://example.org/activities/emb19002"
        ),
    )

    assert result.status == py_trees.common.Status.SUCCESS
    # The teardown happened and is ledgered ...
    updated = cast(VulnerabilityCase, dl.read(case.id_))
    assert updated.current_status.em.state == EM.EXITED
    assert updated.active_embargo_id is None
    assert EMBARGO_TEARDOWN_SEMANTIC_TYPE in committed_semantic_types(
        dl, case.id_
    )
    # ... and no announcement was built or queued, for nobody or anybody.
    factory.announce_admitted_act.assert_not_called()
    assert dl.outbox_list() == []
