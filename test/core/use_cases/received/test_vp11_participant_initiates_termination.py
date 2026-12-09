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
"""A participant that learns the vul or its exploit is public ends the embargo (VP-11-003).

A participant initiates the termination by reporting the public state to
the CASE_MANAGER (CSB-12-005, CSB-13-005); the CASE_MANAGER, adopting the
report, ends the embargo (VP-11-011).  Each test runs the participant's own
trigger in its own store of a ``LedgerNetwork`` with an embargo in force,
delivers what that trigger queued to the CASE_MANAGER, and reads the
embargo's end there and, from the ledger broadcast, on the participant's
replica.

The participant is the Case Owner, whose report needs no authorization, or
a participant that is not, whose report links its evidence (RSH-07-010)
and is authorized by the status-authorization bundle the FastAPI inbox
composes the received use case with (``STATUS_AUTHORIZATION_PERMISSIVE``,
``inbox_port_factories``).  Attack observation is VP-11-007's, not this
requirement's.
"""

from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import replay_inbox
from test.support.objects import make
from test.support.public_state_evidence import supported_bases
from test.support.received import received_event, settle_as_the_inbox
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.call_out.bundles.status_authorization import (
    STATUS_AUTHORIZATION_PERMISSIVE,
)
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.core.use_cases.triggers.case import SvcAddParticipantStatusUseCase
from vultron.core.use_cases.triggers.requests import (
    AddParticipantStatusTriggerRequest,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork


def _report_public_state(
    net: LedgerNetwork, participant: str, pxa: CS_pxa
) -> list[str]:
    """Run *participant*'s add-status trigger for *pxa* in its own store,
    stating the evidence for it; return the outbox items it queued."""
    dl = net.stores[participant]
    dl.save(make(as_Service, id_=participant, name="Participant"))
    queued_before = set(dl.outbox_list())
    run_in_act(
        SvcAddParticipantStatusUseCase(
            dl,
            AddParticipantStatusTriggerRequest(
                actor_id=participant,
                case_id=net.case_id,
                pxa_state=pxa,
                public_state_basis=supported_bases(pxa),
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            **use_case_ports(dl),
            clock=SystemClock(),
        )
    )
    return [i for i in dl.outbox_list() if i not in queued_before]


def _manager_receives(net: LedgerNetwork, sender: str, item_id: str) -> None:
    """Deliver *sender*'s queued *item_id* to the CASE_MANAGER, whose use
    case is composed as the FastAPI inbox composes it, and require that it
    is applied."""
    dl = net.stores[MANAGER]
    sealed = read_sealed_body_dict(net.stores[sender], item_id)
    assert sealed is not None, f"'{item_id}' was never sealed"
    body = net.delivered_body(sealed, receiver=MANAGER)
    event = cast(
        AddParticipantStatusToParticipantReceivedEvent,
        received_event(
            parse_activity(body), as_sent=True, receiving_actor_id=MANAGER
        ),
    )
    verdict = run_in_act(
        AddParticipantStatusToParticipantReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            call_out=STATUS_AUTHORIZATION_PERMISSIVE,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )
    replay_inbox(dl, MANAGER)
    settle_as_the_inbox(dl, event, verdict)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason


@pytest.mark.spec("VP-11-003")
@pytest.mark.parametrize(
    "participant",
    [
        pytest.param(OWNER, id="case-owner"),
        pytest.param(BYSTANDER, id="other-participant"),
    ],
)
@pytest.mark.parametrize(
    "learned",
    [
        pytest.param(CS_pxa.Pxa, id="public-information"),
        pytest.param(CS_pxa.pXa, id="public-exploit-code"),
    ],
)
def test_a_participants_report_of_public_information_ends_the_embargo(
    participant: str, learned: CS_pxa
) -> None:
    net = LedgerNetwork(
        f"https://example.org/cases/vp11-003-{learned.name}-{participant[-8:]}",
        em_state=EM.ACTIVE,
    )

    sent = _report_public_state(net, participant, learned)

    # The participant asks the CASE_MANAGER; its own copy waits for the
    # CASE_MANAGER's end of the embargo.
    assert sent, "the participant's trigger reported nothing"
    assert net.case(participant).em_state is EM.ACTIVE
    for item_id in sent:
        _manager_receives(net, participant, item_id)

    case = net.case(MANAGER)
    assert case.em_state is EM.EXITED
    assert case.active_embargo_id is None
    assert "terminate_embargo_on_case" in [
        e.semantic_type
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
    ]

    assert "terminate_embargo_on_case" in net.replay_ledger(participant)
    assert net.case(participant).em_state is EM.EXITED
