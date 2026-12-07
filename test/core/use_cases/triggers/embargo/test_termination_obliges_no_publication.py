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

"""Ending an embargo is not an obligation to publish (VP-05-005).

The Case Owner ends the embargo in force.  The case leaves EM ``ACTIVE`` for
``EXITED`` and nothing else moves: no CS state of the case or of any
participant changes, no participant status is written, and nothing the
termination commits or sends is a publication.  Whether and when to publish
stays each participant's own decision.
"""

from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger import committed_semantic_types
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.events import MessageSemantics
from vultron.core.states.em import EM
from vultron.core.use_cases.triggers.embargo import SvcTerminateEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    TerminateEmbargoTriggerRequest,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import _build_active_embargo_case, _persist_actor

#: What an embargo's end may commit: the teardown, its notice, and the case
#: status stamping EM ``EXITED`` (ADR-0212), whose ``pxa`` the test checks is
#: unchanged.  A participant status, an advisory or other case content is
#: not one of them.
_TERMINATION_TYPES = {
    MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value,
    MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION.value,
    MessageSemantics.ADD_CASE_STATUS_TO_CASE.value,
}


def _cs_view(dl: SqliteDataLayer, case_id: str) -> dict[str, object]:
    """The case's public-state history and every participant's statuses.

    A case status also stamps a copy of EM (ADR-0212), so the termination
    appends one; only the ``pxa`` values the statuses hold are CS state here.
    """
    case = cast(VulnerabilityCase, dl.read(case_id))
    participants = [
        cast(CaseParticipant, dl.read(pid))
        for pid in case.actor_participant_index.values()
    ]
    return {
        "case_pxa": {
            s.pxa.state
            for s in case.case_statuses
            if isinstance(s, CaseStatus)
        },
        "participant_statuses": {
            p.attributed_to: [s.id_ for s in p.participant_statuses]
            for p in participants
        },
    }


@pytest.mark.spec("VP-05-005")
def test_ending_the_embargo_changes_no_cs_state_and_publishes_nothing(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """EM moves ``ACTIVE`` → ``EXITED``; the CS state of the case and of every
    participant is as it was, and the termination commits and queues only
    the teardown, its notice and the EM stamp of the case status."""
    owner, dl = owner_actor_and_dl
    finder = _persist_actor(dl, "Finder Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    cs_before = _cs_view(dl, case.id_)
    committed_before = committed_semantic_types(dl, case.id_)

    run_in_act(
        SvcTerminateEmbargoUseCase(
            dl,
            TerminateEmbargoTriggerRequest(
                actor_id=owner.id_, case_id=case.id_
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    assert cast(VulnerabilityCase, dl.read(case.id_)).em_state == EM.EXITED
    assert _cs_view(dl, case.id_) == cs_before
    committed = committed_semantic_types(dl, case.id_)[len(committed_before) :]
    assert MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value in committed
    assert set(committed) <= _TERMINATION_TYPES, committed
    # What the finder is sent: the termination notice and the ledger entries
    # it replays, nothing that publishes.
    queued = [cast(VultronActivity, dl.read(i)) for i in dl.outbox_list()]
    assert queued
    assert {a.type_ for a in queued} <= {"Announce", "Add"}
