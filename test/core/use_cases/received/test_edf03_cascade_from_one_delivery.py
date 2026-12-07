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
"""One delivery determines its whole cascade (EDF-03-004).

The primary event: the case owner reports, to the CASE_MANAGER, that the vul
is public while an embargo is in force.  The CASE_MANAGER's processing of that
one delivery adopts the case status, ends the embargo it makes moot
(ADR-0166), commits each change as a ledger entry, and queues every entry and
the embargo-ending notice for each participant.  No trigger, timer or second
call runs between the delivery and its last consequence; the test makes no
call but the delivery.

The cascade does not stop at the CASE_MANAGER: a replica that receives only
the CASE_MANAGER's ledger broadcast reaches the same EM and CS state from
those deliveries alone, again with no local step of its own.
"""

import json
from typing import cast

import pytest

from test.support.ledger import ledger_entries
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)

#: The entries the CASE_MANAGER commits for the owner's report, in chain
#: order: the owner's status, the adopted case status, the embargo's end, and
#: the case status stamped with the embargo's exit.
CASCADE_ENTRIES = [
    "add_participant_status_to_participant",
    "add_case_status_to_case",
    "terminate_embargo_on_case",
    "add_case_status_to_case",
]
#: Every participant but the CASE_MANAGER, each of which is told of the
#: cascade.
PARTICIPANTS = (OWNER, PROPOSER, BYSTANDER)


def _semantic_types(net: LedgerNetwork, holder: str) -> list[str]:
    return [
        entry.semantic_type
        for entry in ledger_entries(net.stores[holder], net.case_id)
    ]


def _queued_for(net: LedgerNetwork, member: str) -> list[tuple[str, str]]:
    """(activity type, object type or semantic type) of each item the
    CASE_MANAGER queued for *member*, in queue order."""
    queued = []
    for activity in net.queued(MANAGER, to=member):
        body = cast(
            dict[str, object],
            read_sealed_body_dict(net.stores[MANAGER], activity.id_) or {},
        )
        obj = cast(dict[str, object], body.get("object") or {})
        queued.append(
            (str(body["type"]), str(obj.get("semanticType") or obj["type"]))
        )
    return queued


@pytest.mark.spec("EDF-03-004")
def test_a_public_report_cascades_from_its_delivery_alone() -> None:
    net = LedgerNetwork(
        "https://example.org/cases/edf03-cascade", em_state=EM.ACTIVE
    )
    assert net.case(MANAGER).current_status.pxa.state is CS_pxa.pxa
    assert net.stores[MANAGER].outbox_list() == []

    verdict = net.receive(
        MANAGER,
        json.loads(dump_outbound_body(net.pxa_report(OWNER, CS_pxa.Pxa))),
    )

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    case = net.case(MANAGER)
    assert case.current_status.pxa.state is CS_pxa.Pxa
    assert case.em_state is EM.EXITED
    assert case.active_embargo_id is None
    assert _semantic_types(net, MANAGER) == CASCADE_ENTRIES
    for member in PARTICIPANTS:
        assert _queued_for(net, member) == [
            *(("Add", semantic_type) for semantic_type in CASCADE_ENTRIES),
            ("Announce", "Update"),
        ], member


@pytest.mark.spec("EDF-03-004")
def test_a_replica_completes_the_cascade_from_the_broadcast_alone() -> None:
    net = LedgerNetwork(
        "https://example.org/cases/edf03-replica", em_state=EM.ACTIVE
    )
    verdict = net.receive(
        MANAGER,
        json.loads(dump_outbound_body(net.pxa_report(OWNER, CS_pxa.Pxa))),
    )
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert net.case(BYSTANDER).em_state is EM.ACTIVE

    assert net.replay_ledger(BYSTANDER) == CASCADE_ENTRIES

    replica = net.case(BYSTANDER)
    assert replica.em_state is EM.EXITED
    assert replica.active_embargo_id is None
    assert replica.current_status.pxa.state is CS_pxa.Pxa
    assert _semantic_types(net, BYSTANDER) == CASCADE_ENTRIES
