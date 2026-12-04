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
"""A participant authenticates a case update before it accepts it (CM-06-004).

The case update notification here is the CASE_MANAGER's
``Add(CaseLedgerEntry)``, its fan-out of a committed entry to every active
participant (CM-06-001, ADR-0204).  The participant's inbox is a real app,
so the body is judged as received: its proof first, by the key its author
publishes (SIG-03-001, SIG-03-003), then its sender, which must be the
case's CASE_MANAGER (CM-06-002).  A body that fails either check records
nothing on the participant's replica; only the authenticated one does.

The note's author is the case owner; the participant that receives the
update is the bystander, a participant that took no part in the change.
"""

import json
import logging
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.adapters.driving.fastapi._redelivery import served_store
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.signing import resigned
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork

CASE_ID = "https://example.org/cases/case-update-authentication"
_NOTE_ID = "https://example.org/notes/case-update-authentication"
_BYSTANDER_INBOX = "/api/v2/actors/vendor-b/inbox/"


def _committed_update(net: LedgerNetwork) -> dict[str, Any]:
    """The CASE_MANAGER's sealed ``Add(CaseLedgerEntry)`` to the bystander.

    The owner adds a note; the CASE_MANAGER commits it and fans the entry
    out, sealed and signed by its outbox.
    """
    owner = net.stores[OWNER]
    owner.create(
        make(as_Note, id_=_NOTE_ID, content="update", context=CASE_ID)
    )
    _activity_id, sealed = TriggerActivityAdapter(owner).add_note_to_case(
        note_id=_NOTE_ID,
        case_id=CASE_ID,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    note_add = cast(dict[str, Any], json.loads(sealed))
    verdict = net.receive(MANAGER, note_add)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    [update] = [
        body
        for body in net.ledger_announcements(BYSTANDER)
        if (body["object"].get("payloadSnapshot") or {}).get("id")
        == note_add["id"]
    ]
    return update


def _bystander_note_entries(net: LedgerNetwork) -> list[Any]:
    """The note entries the bystander's replica has accepted."""
    return [
        entry
        for entry in ledger_entries(net.stores[BYSTANDER], CASE_ID)
        if entry.semantic_type == "add_note_to_case"
    ]


def _deliver(net: LedgerNetwork, body: dict[str, Any]) -> tuple[int, str]:
    """Post *body* to the bystander's inbox, served by a real app."""
    with served_store(net.stores[BYSTANDER], BYSTANDER, "Bystander") as (
        client,
        _emitter,
    ):
        response = client.post(_BYSTANDER_INBOX, json=body)
    return response.status_code, response.text


def _unsigned(update: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in update.items() if k != "proof"}


def _altered_after_signing(update: dict[str, Any]) -> dict[str, Any]:
    altered = json.loads(json.dumps(update))
    altered["object"]["payloadSnapshot"]["object"]["content"] = "forged"
    return altered


def _signed_by_another_key(update: dict[str, Any]) -> dict[str, Any]:
    """Still in the CASE_MANAGER's name, but signed with the owner's key."""
    return resigned(update, author=OWNER)


@pytest.mark.spec("CM-06-004")
def test_an_authenticated_case_update_is_accepted() -> None:
    """The control: the CASE_MANAGER's own signed update is recorded."""
    net = LedgerNetwork(CASE_ID)
    update = _committed_update(net)
    assert _bystander_note_entries(net) == []

    status_code, text = _deliver(net, update)

    assert status_code == 202, text
    assert [entry.log_object_id for entry in _bystander_note_entries(net)] == [
        update["object"]["payloadSnapshot"]["id"]
    ]


@pytest.mark.spec("CM-06-004")
@pytest.mark.parametrize(
    "forge",
    [_unsigned, _altered_after_signing, _signed_by_another_key],
    ids=["no-proof", "altered-after-signing", "signed-by-another-key"],
)
def test_an_update_whose_proof_fails_is_refused_and_records_nothing(
    forge: Callable[[dict[str, Any]], dict[str, Any]],
) -> None:
    """A body the CASE_MANAGER's key does not verify is not accepted.

    It names the CASE_MANAGER as its actor, so only the proof can tell it
    from the real update.
    """
    net = LedgerNetwork(CASE_ID)
    update = forge(_committed_update(net))
    assert update["actor"] == MANAGER

    status_code, refusal = _deliver(net, update)

    assert status_code == 422, refusal
    assert "ProofVerificationError" in refusal
    assert _bystander_note_entries(net) == []


@pytest.mark.spec("CM-06-004")
def test_an_authenticated_update_from_another_participant_records_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A proof that verifies authenticates its author, not its authority.

    The owner relays the CASE_MANAGER's update in its own name, signed with
    its own key, so the proof verifies; the owner is not the case's
    CASE_MANAGER, so the bystander does not take the update as
    authoritative (CM-06-002).
    """
    net = LedgerNetwork(CASE_ID)
    update = resigned(_committed_update(net), author=OWNER, actor=OWNER)

    with caplog.at_level(logging.WARNING):
        status_code, text = _deliver(net, update)

    assert status_code == 202, text
    assert _bystander_note_entries(net) == []
    refusals = [
        record.getMessage()
        for record in caplog.records
        if "is not the CASE_MANAGER" in record.getMessage()
    ]
    assert refusals, "the update was not refused for its sender"
    assert all(OWNER in message for message in refusals)
