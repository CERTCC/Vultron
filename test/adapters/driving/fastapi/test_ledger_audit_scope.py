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
"""The case audit ledger holds only what resolves to its case (CLP-03).

The CASE_MANAGER is served by a real app over the store
:class:`LedgerNetwork` seeds, and each inbound body is posted to its inbox
as a peer would post it.  An assertion that resolves to the case is
appended to that case's ledger; one that names no case the CASE_MANAGER
holds, and a body the inbox cannot parse or authenticate, leaves every
ledger in the store as it was.
"""

import json
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from test.adapters.driving.fastapi._redelivery import served_store
from test.core.use_cases.received._ledger_network import (
    MANAGER,
    OWNER,
    LedgerNetwork,
)
from test.support.objects import authored_at, make
from test.support.signing import resigned
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.received_activity_record import (
    HOLDING_STAGES,
    ReceivedActivityRecord,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

pytestmark = pytest.mark.integration

CASE_ID = "https://example.org/cases/ledger-audit-scope"
UNKNOWN_CASE_ID = "https://example.org/cases/no-such-case"
_INBOX = "/api/v2/actors/coord/inbox/"


@pytest.fixture
def served_manager() -> Iterator[tuple[TestClient, LedgerNetwork]]:
    """The CASE_MANAGER's store served by a real app, plus its network."""
    net = LedgerNetwork(CASE_ID)
    with served_store(net.stores[MANAGER], MANAGER, "Coordinator") as (
        client,
        _emitter,
    ):
        yield client, net


def _every_entry(net: LedgerNetwork) -> list[tuple[str, int, str]]:
    """Every ledger entry the CASE_MANAGER's store holds, for any case."""
    return sorted(
        (entry.context, entry.log_index, entry.entry_hash)
        for entry in cast(
            list[CaseLedgerEntry],
            net.stores[MANAGER].list_objects("CaseLedgerEntry"),
        )
    )


def _owner_note(net: LedgerNetwork, note_id: str) -> dict[str, Any]:
    """The sealed body the owner's adapter builds to add a note to the case."""
    dl = net.stores[OWNER]
    dl.create(make(as_Note, id_=note_id, content="audit", context=CASE_ID))
    _activity_id, body = TriggerActivityAdapter(dl).add_note_to_case(
        note_id=note_id,
        case_id=CASE_ID,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    return cast(dict[str, Any], json.loads(body))


def _naming_unknown_case(body: dict[str, Any]) -> dict[str, Any]:
    """*body* re-addressed to a case the CASE_MANAGER does not hold, signed."""

    def _alter(altered: dict[str, Any]) -> None:
        for key in ("context", "target"):
            if key in altered:
                altered[key] = UNKNOWN_CASE_ID
        note = altered.get("object")
        if isinstance(note, dict) and "context" in note:
            # The note carries its author's own proof (SIG-03-006), so it is
            # dropped and the altered note is signed again with the body.
            note.pop("proof", None)
            note["context"] = UNKNOWN_CASE_ID

    return resigned(body, alter=_alter)


@pytest.mark.spec("CLP-03-001")
def test_an_assertion_resolved_to_the_case_joins_that_cases_ledger(
    served_manager: tuple[TestClient, LedgerNetwork],
) -> None:
    """The control: a resolvable assertion is appended to its case's chain."""
    client, net = served_manager
    before = _every_entry(net)

    response = client.post(
        _INBOX, json=_owner_note(net, "https://example.org/notes/resolved")
    )

    assert response.status_code == 202, response.text
    added = sorted(set(_every_entry(net)) - set(before))
    assert added, "the resolvable assertion was never ledgered"
    assert {case_id for case_id, _index, _hash in added} == {CASE_ID}


@pytest.mark.spec("CLP-03-001")
def test_an_assertion_naming_no_held_case_is_never_ledgered(
    served_manager: tuple[TestClient, LedgerNetwork],
) -> None:
    """A body naming a case the CASE_MANAGER does not hold joins no ledger.

    The body is well formed and its author's proof is valid; only the case
    it names cannot be resolved, so no case's chain may take it.
    """
    client, net = served_manager
    body = _naming_unknown_case(
        _owner_note(net, "https://example.org/notes/unresolved")
    )
    before = _every_entry(net)

    response = client.post(_INBOX, json=body)

    assert response.status_code == 202, response.text
    # The inbox holds the body until the case it names is known (IO-03-009),
    # in its own receipt record, not in any case's ledger.
    record = net.stores[MANAGER].read(
        ReceivedActivityRecord.build_id(body["id"])
    )
    assert isinstance(record, ReceivedActivityRecord)
    assert record.stage in HOLDING_STAGES
    assert record.awaiting_case_id == UNKNOWN_CASE_ID
    assert _every_entry(net) == before
    assert net.stores[MANAGER].read_case(UNKNOWN_CASE_ID) is None


@pytest.mark.spec("CLP-03-002")
@pytest.mark.parametrize(
    "defect", ["not-an-activity", "unknown-type", "unsigned"]
)
def test_a_body_attached_to_no_case_is_handled_outside_every_ledger(
    served_manager: tuple[TestClient, LedgerNetwork], defect: str
) -> None:
    """Malformed and unauthenticated bodies are refused before any ledger.

    Each is refused at the inbox with an error, and the CASE_MANAGER's store
    holds exactly the ledger entries it held before the post.
    """
    client, net = served_manager
    valid = _owner_note(net, f"https://example.org/notes/defect-{defect}")
    if defect == "not-an-activity":
        body: Any = ["not", "an", "activity"]
    elif defect == "unknown-type":
        body = resigned(valid, type="NoSuchActivityType")
    else:
        body = {k: v for k, v in valid.items() if k != "proof"}
    before = _every_entry(net)

    response = client.post(_INBOX, json=body)

    assert 400 <= response.status_code < 500, response.text
    assert _every_entry(net) == before
    assert net.stores[MANAGER].read(valid["id"]) is None
