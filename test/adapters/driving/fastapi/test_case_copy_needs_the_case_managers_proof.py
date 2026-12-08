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
"""A replica takes a case copy only on the CASE_MANAGER's proof (PCR-03-003).

The Case Owner's replica is served by a real app and is one ledger entry
behind the CASE_MANAGER, so a genuine ``Announce(VulnerabilityCase)`` from
the CASE_MANAGER replaces it.  A copy that names the CASE_MANAGER as its
``actor``, which passes every check that reads the ``actor`` id, but whose
proof was made with another actor's key, is refused before anything is
stored, and the replica is left as it was.
"""

import json
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from test.adapters.driving.fastapi._redelivery import served_store
from test.core.use_cases.received._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
)
from test.support.objects import authored_at
from test.support.signing import resigned
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.adapters.utils import strip_id_prefix
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.services.held_case_copies import held_case_copy
from vultron.core.states.cs import CS_pxa

pytestmark = pytest.mark.integration

CASE_ID = "https://example.org/cases/case-copy-proof"
#: The served Owner's inbox route.
_OWNER_INBOX = f"/api/v2/actors/{strip_id_prefix(OWNER)}/inbox/"


@pytest.fixture
def served_owner() -> Iterator[tuple[TestClient, LedgerNetwork]]:
    """The Owner's replica, one entry behind the CASE_MANAGER, served."""
    net = LedgerNetwork(CASE_ID)
    verdict = net.receive(
        MANAGER,
        json.loads(dump_outbound_body(net.pxa_report(OWNER, CS_pxa.pXa))),
    )
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert net.case(OWNER).ledger_position != (
        net.case(MANAGER).ledger_position
    )
    with served_store(net.stores[OWNER], OWNER, "Case Owner") as (
        client,
        _emitter,
    ):
        yield client, net


def _case_copy(net: LedgerNetwork) -> dict[str, Any]:
    """The CASE_MANAGER's full-case announcement to the Owner, as sealed."""
    activity_id = TriggerActivityAdapter(
        net.stores[MANAGER]
    ).announce_vulnerability_case(
        case_id=net.case_id,
        actor=MANAGER,
        context_id=net.case_id,
        to=[OWNER],
        in_reply_to=None,
        at=authored_at(),
    )
    body = read_sealed_body_dict(net.stores[MANAGER], activity_id)
    assert body is not None
    return cast(dict[str, Any], body)


@pytest.mark.spec("PCR-03-003")
def test_the_case_managers_signed_copy_replaces_the_replica(
    served_owner: tuple[TestClient, LedgerNetwork],
) -> None:
    """The control: the CASE_MANAGER's own proof admits its copy.

    The copy is ahead of the Owner's chain, so it is admitted and held until
    the chain reaches it, not refused (SYNC-16-007).
    """
    client, net = served_owner

    response = client.post(_OWNER_INBOX, json=_case_copy(net))

    assert response.status_code == 202, response.text
    held = held_case_copy(net.stores[OWNER], net.case_id)
    assert held is not None
    assert held.position == net.case(MANAGER).ledger_position


@pytest.mark.spec("PCR-03-003")
def test_a_copy_naming_the_case_manager_under_another_key_is_refused(
    served_owner: tuple[TestClient, LedgerNetwork],
) -> None:
    """Signed with the bystander's own key: the signature verifies against
    the key it names, and only the author is wrong, so authentication alone
    tells the copy from the CASE_MANAGER's."""
    client, net = served_owner
    genuine = _case_copy(net)
    forged = resigned(genuine, author=BYSTANDER)
    assert forged["actor"] == MANAGER
    replica_before = net.case(OWNER).model_dump(mode="json")

    response = client.post(_OWNER_INBOX, json=forged)

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["error"] == "ProofVerificationError"
    assert net.case(OWNER).model_dump(mode="json") == replica_before
    assert net.stores[OWNER].read(forged["id"]) is None
