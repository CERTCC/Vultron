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

"""A participant in EM Exited does not accept a new embargo proposal at P/X/A.

EMB-13-002, accept half: the participant's embargo has ended (EM Exited) and
its copy of the case is public, exploit-public or attacked.  A new
``Invite(EmbargoEvent)`` addressed to it is answered with its own
``Reject``, sent to the CASE_MANAGER, never an ``Accept``; its EM state does
not move and it signs nothing.
"""

from typing import cast

import pytest

from test.core.use_cases.received.test_embargo_propose_accept_reject import (
    _make_pxa_case,
    _sole_queued_reject,
)
from test.support.act_runner import run_in_act
from test.support.embargo_register import activate, terminate
from test.support.future_dates import days_from_now
from test.support.objects import make
from test.support.received import received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events.embargo import (
    InviteToEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.use_cases.received.embargo import (
    InviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.demo.utils import ref_id
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_MANAGER = "https://example.org/actors/emb-13-002-manager"
_RECEIVER = "https://example.org/actors/emb-13-002-participant"
_CASE_ID = "https://example.org/cases/emb-13-002"
_ENDED_ID = f"{_CASE_ID}/embargo_events/ended"
_NEW_ID = f"{_CASE_ID}/embargo_events/new"


@pytest.mark.spec("EMB-13-002")
@pytest.mark.parametrize(
    "pxa_state_name", ["Pxa", "PXa", "pxA"], ids=["P", "X", "A"]
)
def test_a_new_proposal_after_an_exit_at_pxa_is_rejected(
    pxa_state_name: str,
) -> None:
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)
    _, _, proposal = _make_pxa_case(
        dl,
        case_id=_CASE_ID,
        coordinator_id=_MANAGER,
        embargo_id=_NEW_ID,
        pxa_state_name=pxa_state_name,
        em_state=EM.NONE,
        to=[_RECEIVER],
    )
    # The embargo the case had is over: EM Exited (EMB-13).
    case = cast(VulnerabilityCase, dl.read(_CASE_ID))
    ended = make(
        as_EmbargoEvent,
        id_=_ENDED_ID,
        context=_CASE_ID,
        end_time=days_from_now(30),
    )
    dl.create(ended)
    activate(case, ended)
    terminate(case)
    dl.save(case)
    register_before = case.embargo_register
    assert case.em_state == EM.EXITED

    result = run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            cast(
                InviteToEmbargoOnCaseReceivedEvent,
                received_event(proposal, receiving_actor_id=_RECEIVER, at=dl),
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            **use_case_ports(dl),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    reject = _sole_queued_reject(dl)
    assert ref_id(reject.actor) == _RECEIVER
    assert [ref_id(r) for r in reject.to or []] == [_MANAGER]
    after = cast(VulnerabilityCase, dl.read(_CASE_ID))
    assert after.em_state == EM.EXITED
    assert after.embargo_register == register_before
    assert after.active_embargo_id is None
