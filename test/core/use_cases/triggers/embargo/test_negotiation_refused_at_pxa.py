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

"""A participant neither proposes nor accepts an embargo at P/X/A (VP-06-001).

Once the vul is public (``P``), an exploit is public (``X``) or attacks are
observed (``A``), no new embargo negotiation may start or be agreed.  Each
test sets one of the three on the acting participant's own copy of the case,
so the participant knows the condition, and runs its propose or accept
trigger.  The refusal must leave nothing behind: no embargo, no EM move and
no activity queued for anyone.
"""

from datetime import timedelta
from typing import cast

import pytest

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcProposeEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    ProposeEmbargoTriggerRequest,
)
from vultron.errors import VultronInvalidStateTransitionError
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    _add_participant,
    _build_active_embargo_case,
    _build_unbound_case_with_case_manager,
    _case_with_open_proposal,
    _open_revision,
    _persist_actor,
)

#: Each of the three conditions that end embargo eligibility.  X is stored
#: as ``PXa``: a public exploit makes the vul public (CSB-17), so ``pXa``
#: does not last.  A participant that has entered P must not seek or accept
#: an embargo (CSB-12-002), nor one that has entered X (CSB-13-003); the X
#: case has entered both.
_PXA_STATES = pytest.mark.parametrize(
    "pxa",
    [
        pytest.param(CS_pxa.Pxa, id="P", marks=pytest.mark.spec("CSB-12-002")),
        pytest.param(
            CS_pxa.PXa,
            id="X",
            marks=[
                pytest.mark.spec("CSB-12-002"),
                pytest.mark.spec("CSB-13-003"),
            ],
        ),
        pytest.param(CS_pxa.pxA, id="A"),
    ],
)

#: A second participant, so a CASE_MANAGER act that went ahead would queue
#: a message for it and the empty-outbox check can tell the two apart.
_PEER = "https://example.org/actors/vp-06-001-peer-vendor"

#: The refusal reason the P/X/A eligibility check gives.
_PXA_REFUSAL = "public awareness, exploit publication, or attack observation"

_PARTICIPANT_TRIGGERS_DO_NOT_CHECK_PXA = (
    "VP-06-001, CSB-12-002, CSB-13-003: a participant that is not the"
    " CASE_MANAGER sends its embargo"
    " Invite or Accept to the CASE_MANAGER without reading P/X/A on its own"
    " copy of the case, so it proposes or accepts an embargo it knows is no"
    " longer allowed. Tracked by #6984."
)


def _set_pxa(dl: SqliteDataLayer, case_id: str, pxa: CS_pxa) -> None:
    """Record *pxa* on the stored case, as the acting participant knows it."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    case.append_case_status(ACT_AT, pxa=pxa)
    dl.save(case)


def _propose(dl: SqliteDataLayer, actor_id: str, case_id: str) -> None:
    run_in_act(
        SvcProposeEmbargoUseCase(
            dl,
            ProposeEmbargoTriggerRequest(
                actor_id=actor_id,
                case_id=case_id,
                end_time=now_utc() + timedelta(days=7),
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )


def _accept(
    dl: SqliteDataLayer, actor_id: str, case_id: str, proposal_id: str
) -> None:
    run_in_act(
        SvcAcceptEmbargoUseCase(
            dl,
            AcceptEmbargoTriggerRequest(
                actor_id=actor_id, case_id=case_id, proposal_id=proposal_id
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )


def _em(dl: SqliteDataLayer, case_id: str) -> EM:
    return cast(VulnerabilityCase, dl.read(case_id)).em_state


@pytest.mark.spec("VP-06-001")
@_PXA_STATES
def test_the_case_manager_does_not_propose_an_embargo_at_pxa(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer], pxa: CS_pxa
) -> None:
    """VP-06-001, propose half: the CASE_MANAGER's own proposal is refused.

    The case has no embargo, so the proposal would start a new negotiation.
    """
    owner, dl = owner_actor_and_dl
    case = _build_unbound_case_with_case_manager(dl, owner.id_)
    _add_participant(dl, case.id_, _PEER)
    _set_pxa(dl, case.id_, pxa)

    with pytest.raises(VultronInvalidStateTransitionError, match=_PXA_REFUSAL):
        _propose(dl, owner.id_, case.id_)

    assert _em(dl, case.id_) == EM.NONE
    assert dl.list_objects("EmbargoEvent") == []
    assert dl.outbox_list() == []


@pytest.mark.spec("VP-06-001")
@_PXA_STATES
def test_the_case_owner_does_not_accept_an_embargo_at_pxa(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer], pxa: CS_pxa
) -> None:
    """VP-06-001, accept half: the owner-manager's accept is refused.

    The owner's accept of an open proposal would activate it; at P/X/A the
    proposal stays open and nothing is sent.
    """
    owner, dl = owner_actor_and_dl
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    _add_participant(dl, case.id_, _PEER)
    _set_pxa(dl, case.id_, pxa)

    with pytest.raises(VultronInvalidStateTransitionError, match=_PXA_REFUSAL):
        _accept(dl, owner.id_, case.id_, proposal_id)

    stored = cast(VulnerabilityCase, dl.read(case.id_))
    assert stored.em_state == EM.PROPOSED
    assert stored.active_embargo_id is None
    assert dl.outbox_list() == []


@pytest.mark.spec("VP-06-001")
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason=_PARTICIPANT_TRIGGERS_DO_NOT_CHECK_PXA,
)
@_PXA_STATES
def test_a_participant_does_not_propose_an_embargo_at_pxa(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer], pxa: CS_pxa
) -> None:
    """VP-06-001, propose half: a participant's revision proposal is refused.

    The finder is not the CASE_MANAGER, so its proposal would be an Invite
    asking the CASE_MANAGER to open the negotiation.  At P/X/A it must not
    be sent at all.
    """
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, _, _ = _build_active_embargo_case(dl, owner.id_, finder.id_)
    _set_pxa(dl, case.id_, pxa)

    with pytest.raises(VultronInvalidStateTransitionError, match=_PXA_REFUSAL):
        _propose(dl, finder.id_, case.id_)

    assert dl.outbox_list() == []


@pytest.mark.spec("VP-06-001")
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason=_PARTICIPANT_TRIGGERS_DO_NOT_CHECK_PXA,
)
@_PXA_STATES
def test_a_participant_does_not_accept_an_embargo_at_pxa(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer], pxa: CS_pxa
) -> None:
    """VP-06-001, accept half: a participant's Accept of a revision is refused.

    The finder is invited to an open revision.  At P/X/A its accept must not
    be sent to the CASE_MANAGER.
    """
    finder, dl = finder_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, _, participant_id = _build_active_embargo_case(
        dl, owner.id_, finder.id_
    )
    proposal, _ = _open_revision(dl, case.id_, owner.id_, participant_id)
    _set_pxa(dl, case.id_, pxa)

    with pytest.raises(VultronInvalidStateTransitionError, match=_PXA_REFUSAL):
        _accept(dl, finder.id_, case.id_, proposal.id_)

    assert dl.outbox_list() == []
