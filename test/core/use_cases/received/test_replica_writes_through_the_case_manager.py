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
"""A case change reaches every replica through the CASE_MANAGER only.

Each test runs a Case Owner that is not the CASE_MANAGER in a
:class:`LedgerNetwork`: one store per actor, joined only by delivered
sealed bodies.  The Owner's own triggers leave its copy of the case alone
and ask the CASE_MANAGER (PCR-03-002); its message names the CASE_MANAGER
alone, and another participant learns of it from the CASE_MANAGER's
``Add(CaseLedgerEntry)`` broadcast (PCR-08-002); what the CASE_MANAGER
sends carries the case as its ``context`` (PCR-04-002) and carries inline
what its recipient was never sent (AKM-02-001).
"""

import json
from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.addressing import addressees
from test.support.objects import authored_at, make
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.note import VultronNote
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.sync_helpers import ledger_tail_position
from vultron.errors import VultronValidationError

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork
from ._owner_triggers import (
    OwnerTrigger,
    add_note,
    add_report,
    add_status,
    case_file,
    new_bodies,
    owner_network,
    remove_participant,
    revise_embargo,
    set_stub_summary,
    terminate_embargo,
)


@pytest.mark.spec("PCR-03-002")
@pytest.mark.parametrize(
    "trigger",
    [
        pytest.param(add_note, id="note"),
        pytest.param(add_status, id="participant-status"),
        pytest.param(add_report, id="add-report"),
        pytest.param(remove_participant, id="remove-participant"),
        pytest.param(revise_embargo, id="revise-embargo"),
        pytest.param(terminate_embargo, id="terminate-embargo"),
    ],
)
def test_the_owner_asks_the_case_manager_and_leaves_its_own_copy_alone(
    trigger: OwnerTrigger,
) -> None:
    """The Owner's case file is unchanged, and its change went to the
    CASE_MANAGER, which is the only actor that records it.

    The Owner is a participant like any other here (PCR-03-005): its copy
    changes only when the CASE_MANAGER's ledger entry for the change is
    copied, so a trigger that writes it first leaves the Owner holding a
    case no other replica holds.
    """
    net = owner_network("https://example.org/cases/owner-asks-the-manager")
    dl = net.stores[OWNER]
    before = case_file(dl, net.case_id)
    queued_before = set(dl.outbox_list())

    run_in_act(trigger(dl, net.case_id))

    assert case_file(dl, net.case_id) == before
    sent = new_bodies(dl, queued_before)
    assert sent, "the trigger sent the CASE_MANAGER nothing to record"
    assert all(set(addressees(body)) == {MANAGER} for body in sent), [
        set(addressees(body)) for body in sent
    ]


@pytest.mark.spec("PCR-03-002")
def test_the_owners_stub_summary_trigger_is_refused_and_writes_nothing() -> (
    None
):
    """The demo set-stub-summary verb has no message to ask the CASE_MANAGER
    with, so it runs only for the CASE_MANAGER: the Owner is refused, and
    its case file and outbox are unchanged (PCR-03-005).

    The Owner names the summary its own Invite shows in that Invite's
    request instead (CM-17-020).
    """
    net = owner_network("https://example.org/cases/owner-stub-summary-refused")
    dl = net.stores[OWNER]
    before = case_file(dl, net.case_id)
    queued_before = set(dl.outbox_list())

    with pytest.raises(VultronValidationError, match="CASE_MANAGER"):
        run_in_act(set_stub_summary(dl, net.case_id))

    assert case_file(dl, net.case_id) == before
    assert set(dl.outbox_list()) == queued_before


def _owner_note_reaches_the_case_manager(net: LedgerNetwork) -> str:
    """Run the Owner's note trigger and deliver what it sent; return the
    note's id."""
    dl = net.stores[OWNER]
    queued_before = set(dl.outbox_list())
    result = run_in_act(add_note(dl, net.case_id))
    sent = new_bodies(dl, queued_before)
    assert sent, "the Owner's note trigger sent nothing"
    for _type, verdict in net.deliver(OWNER, to=MANAGER):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    assert result.note is not None
    return str(result.note["id"])


@pytest.mark.spec("PCR-08-002")
def test_a_peer_learns_of_the_owners_note_only_from_the_ledger_broadcast() -> (
    None
):
    """The Owner addresses the CASE_MANAGER alone, in every addressing field,
    and the bystander's replica gains the note from the CASE_MANAGER's
    ``Add(CaseLedgerEntry)`` and nothing else.

    The note is not on the bystander's replica until that broadcast is
    delivered, so no other channel carried it there.
    """
    net = owner_network(
        "https://example.org/cases/peer-learns-from-the-ledger"
    )
    owner_dl = net.stores[OWNER]
    queued_before = set(owner_dl.outbox_list())

    note_id = _owner_note_reaches_the_case_manager(net)

    owner_sent = new_bodies(owner_dl, queued_before)
    assert [set(addressees(body)) for body in owner_sent] == [{MANAGER}]
    assert note_id not in [str(_as_id(n)) for n in net.case(BYSTANDER).notes]
    assert net.stores[BYSTANDER].read(note_id) is None

    delivered = net.replay_ledger(BYSTANDER)

    assert delivered == ["add_note_to_case"]
    assert note_id in [str(_as_id(n)) for n in net.case(BYSTANDER).notes]
    assert isinstance(net.stores[BYSTANDER].read(note_id), VultronNote)


def _split_position(net: LedgerNetwork) -> dict[str, Any]:
    """A ledger position at the CASE_MANAGER's tail index with a hash its
    ledger does not hold, which the CASE_MANAGER answers with a case copy
    (SYNC-18-005)."""
    tail = ledger_tail_position(net.case_id, net.stores[MANAGER])
    return LedgerPosition(
        log_index=tail.log_index, entry_hash="0" * 64
    ).model_dump(by_alias=True)


@pytest.mark.spec("PCR-04-002")
def test_everything_the_case_manager_sends_names_the_case_as_context() -> None:
    """Each ``Add(CaseLedgerEntry)`` and ``Announce(VulnerabilityCase)`` the
    CASE_MANAGER queues for the case carries ``context`` equal to the case id.

    The Owner's note arrives with a ledger position the CASE_MANAGER's ledger
    does not hold, so the CASE_MANAGER both broadcasts the note's entry to
    every participant and sends the Owner a full copy of the case.
    """
    net = owner_network("https://example.org/cases/manager-sends-context")
    owner_dl = net.stores[OWNER]
    owner_dl.create(
        make(
            VultronNote,
            id_="https://example.org/notes/context-check",
            content="Context check",
            context=net.case_id,
        )
    )
    _activity_id, body_text = TriggerActivityAdapter(
        owner_dl
    ).add_note_to_case(
        note_id="https://example.org/notes/context-check",
        case_id=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    body = {**json.loads(body_text), "ledgerPosition": _split_position(net)}
    manager_dl = net.stores[MANAGER]
    queued_before = set(manager_dl.outbox_list())

    verdict = net.receive(MANAGER, body)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    sent = new_bodies(manager_dl, queued_before)
    kinds = {
        (body["type"], (body.get("object") or {}).get("type")) for body in sent
    }
    assert ("Add", "CaseLedgerEntry") in kinds
    assert ("Announce", "VulnerabilityCase") in kinds
    assert [body.get("context") for body in sent] == [net.case_id] * len(
        sent
    ), [(body["type"], body.get("context")) for body in sent]


@pytest.mark.spec("AKM-02-001")
def test_the_case_manager_carries_inline_what_a_peer_was_never_sent() -> None:
    """The bystander was never sent the Owner's note, so each activity the
    CASE_MANAGER sends it carries its ``object`` inline unless the bystander
    already holds it, and the bystander applies each holding only what it
    was sent: its replica then holds the note, fetched from nowhere.

    ``inReplyTo`` names the Owner's ``Add(Note)``, which the bystander never
    received; it records provenance the bystander does not act on, so it is
    not knowledge the CASE_MANAGER assumes (AKM-02-007).
    """
    net = owner_network("https://example.org/cases/carry-what-was-never-sent")
    bystander_dl = net.stores[BYSTANDER]
    manager_dl = net.stores[MANAGER]
    queued_before = set(manager_dl.outbox_list())

    note_id = _owner_note_reaches_the_case_manager(net)

    to_bystander = [
        body
        for body in new_bodies(manager_dl, queued_before)
        if BYSTANDER in set(addressees(body))
    ]
    assert to_bystander, "the CASE_MANAGER sent the bystander nothing"
    for body in to_bystander:
        carried = body.get("object")
        assert isinstance(carried, dict) or (
            bystander_dl.read(str(carried)) is not None
        ), f"{body['type']} names '{carried}', which the bystander never held"
    assert bystander_dl.read(note_id) is None

    for _type, verdict in net.deliver(MANAGER, to=BYSTANDER):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )

    note = bystander_dl.read(note_id)
    assert isinstance(note, VultronNote)
    assert note.content == "Is a workaround available?"
