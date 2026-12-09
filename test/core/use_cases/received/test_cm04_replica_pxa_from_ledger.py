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
"""A replica takes the adopted PXA state from the CASE_MANAGER's ledger (CM-04-004).

The Case Owner reports public disclosure, exploit publication or attack
observation to the CASE_MANAGER, which records the case-level PXA state on
the case's ``CaseStatus`` and commits it.  Every other replica takes that
state from the CASE_MANAGER's ``Add(CaseLedgerEntry)`` broadcast
(RSH-08-003): the bystander here holds its own store, joined to the others
only by delivered sealed bodies (``LedgerNetwork``), and a copy of the
owner's report delivered to it directly moves nothing.
"""

import json

import pytest

from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork

_REPORTED = [
    pytest.param(CS_pxa.Pxa, id="public-disclosure"),
    # A published exploit makes the public aware (pX -> PX), so the
    # exploit report is PXa, not the ephemeral pXa.
    pytest.param(CS_pxa.PXa, id="exploit-publication"),
    pytest.param(CS_pxa.pxA, id="attack-observation"),
]


@pytest.mark.spec("CM-04-004")
@pytest.mark.parametrize("reported", _REPORTED)
def test_a_replica_takes_the_adopted_pxa_from_the_ledger(
    reported: CS_pxa,
) -> None:
    """The bystander's ``CaseStatus`` follows the CASE_MANAGER's only once
    the ledger broadcast is delivered, and is the very status the
    CASE_MANAGER committed, not one the replica made."""
    net = LedgerNetwork(
        f"https://example.org/cases/cm04-replica-{reported.name}",
        em_state=EM.NONE,
    )

    verdict = net.receive(
        MANAGER,
        json.loads(dump_outbound_body(net.pxa_report(OWNER, reported))),
    )

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    adopted = net.case(MANAGER).current_status
    assert adopted.pxa.state is reported
    # Not yet delivered: the replica has not moved on its own.
    assert net.case(BYSTANDER).current_status.pxa.state is CS_pxa.pxa

    delivered = net.replay_ledger(BYSTANDER)

    assert "add_case_status_to_case" in delivered
    replica = net.case(BYSTANDER).current_status
    assert replica.pxa.state is reported
    assert replica.id_ == adopted.id_


@pytest.mark.spec("CM-04-004")
def test_a_replica_takes_no_pxa_from_a_participants_report() -> None:
    """A copy of the owner's report sent to the bystander directly is
    refused and leaves its ``CaseStatus`` alone; the ledger entry, not the
    report, moves it."""
    net = LedgerNetwork(
        "https://example.org/cases/cm04-replica-direct", em_state=EM.NONE
    )
    report = net.delivered_body(
        json.loads(
            dump_outbound_body(
                net.pxa_report(OWNER, CS_pxa.Pxa, to=(MANAGER, BYSTANDER))
            )
        ),
        receiver=MANAGER,
    )
    verdict = net.receive(MANAGER, report)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    statuses_before = list(net.case(BYSTANDER).case_statuses)

    direct = net.receive(BYSTANDER, report)

    assert direct.disposition is HandlerDisposition.REFUSED, direct.reason
    assert net.case(BYSTANDER).case_statuses == statuses_before
    assert net.case(BYSTANDER).current_status.pxa.state is CS_pxa.pxa

    net.replay_ledger(BYSTANDER)

    assert net.case(BYSTANDER).current_status.pxa.state is CS_pxa.Pxa
