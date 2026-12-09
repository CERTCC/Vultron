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
"""Ledger gaps, held entries and where a replica's entries come from.

Each test runs a :class:`LedgerNetwork`: one store per actor, joined only by
delivered sealed bodies.  The Case Owner's notes give the CASE_MANAGER a
ledger of several entries, and the tests then lose, reorder or remove
entries on their way to a replica:

* the catch-up gate refuses a gapped prefix and passes a contiguous one
  that lags the CASE_MANAGER's tip, and a gapped participant's note still
  goes out (SYNC-10-004, SYNC-10-005);
* a replica's entries come only from ``Add(CaseLedgerEntry)``
  (SYNC-13-006);
* a held forward gap still sends the Reject that recovers a lost entry
  (SYNC-14-002);
* a replica that does not hold the case holds every entry, keyed by its
  ``prev_log_hash`` (SYNC-15-004).
"""

import json
from collections.abc import Callable
from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.received import archive_received
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.held_ledger_announce import HeldLedgerAnnounce
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.services.held_ledger_announces import (
    held_ledger_announces,
    held_successor,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.use_cases.triggers.full_case_invite import (
    SvcAcceptFullCaseInviteUseCase,
)
from vultron.core.use_cases.triggers.note import SvcAddNoteToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AcceptFullCaseInviteTriggerRequest,
)
from vultron.errors import (
    VultronBTInternalError,
    VultronInvalidStateTransitionError,
)
from vultron.wire.as2.factories import (
    rm_invite_to_full_case_activity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
    ledger_chain,
    note_add,
    outbound_body,
)
from ._owner_triggers import (
    OwnerTrigger,
    add_note,
    add_status,
    new_bodies,
    owner_network,
    proposer_revises,
    trigger_ports,
)

#: How many entries the CASE_MANAGER's ledger holds before each test acts.
_ENTRIES = 3


def _note_trigger(
    dl: SqliteDataLayer, actor: str, case_id: str, n: int
) -> SvcAddNoteToCaseUseCase:
    """*actor*'s add-note trigger for note number *n*, built on *dl*."""
    return add_note(
        dl,
        case_id,
        actor=actor,
        name=f"Note {n}",
        content=f"Question {n} about the flaw",
    )


def _owner_note(net: LedgerNetwork, n: int) -> list[Any]:
    """Run the Owner's note trigger and deliver it to the CASE_MANAGER.

    Returns the CASE_MANAGER's verdicts on what was delivered.
    """
    run_in_act(_note_trigger(net.stores[OWNER], OWNER, net.case_id, n))
    return net.deliver(OWNER, to=MANAGER)


def _network(case_id: str, entries: int = _ENTRIES) -> LedgerNetwork:
    """A network whose CASE_MANAGER has committed *entries* Owner notes.

    Nothing is delivered to a replica yet: each ``Add(CaseLedgerEntry)``
    waits in the CASE_MANAGER's outbox.
    """
    net = LedgerNetwork(case_id)
    for actor in (OWNER, BYSTANDER):
        net.stores[actor].save(make(as_Service, id_=actor, name=actor))
    for n in range(entries):
        run_in_act(_note_trigger(net.stores[OWNER], OWNER, case_id, n))
        net.deliver_applied(OWNER, to=MANAGER)
    assert [
        e.log_index for e in ledger_entries(net.stores[MANAGER], case_id)
    ] == list(range(entries))
    return net


def _announcements(net: LedgerNetwork, replica: str) -> list[dict[str, Any]]:
    """The CASE_MANAGER's ``Add(CaseLedgerEntry)`` bodies for *replica*,
    in ``log_index`` order."""
    return sorted(
        net.ledger_announcements(replica),
        key=lambda body: body["object"]["logIndex"],
    )


def _entry_add_ids(
    net: LedgerNetwork, replica: str, indices: list[int]
) -> list[str]:
    """The ids of the CASE_MANAGER's ``Add`` of each entry in *indices* to
    *replica*, in the order given."""
    ids = {
        b["object"]["logIndex"]: b["id"] for b in _announcements(net, replica)
    }
    return [ids[index] for index in indices]


def _deliver_only(
    net: LedgerNetwork, replica: str, indices: list[int]
) -> list[Any]:
    """Deliver to *replica* the ``Add`` of each entry in *indices*, in that
    order; return its verdicts."""
    return net.deliver(
        MANAGER, to=replica, ids=_entry_add_ids(net, replica, indices)
    )


def _indices(dl: SqliteDataLayer, case_id: str) -> list[int]:
    return [e.log_index for e in ledger_entries(dl, case_id)]


def _every_entry_id(dl: SqliteDataLayer) -> set[str]:
    """Every ledger entry *dl* stores, whatever case it names."""
    return {entry.id_ for entry in dl.list_objects("CaseLedgerEntry")}


def _hold_full_case_invite(
    net: LedgerNetwork, replica: str, floor: LedgerPosition
) -> str:
    """Archive in *replica*'s store a full-case Invite from the
    CASE_MANAGER naming *floor*, as an applied delivery would."""
    dl = net.stores[replica]
    invitee = make(as_Service, id_=replica, name=replica)
    invite = rm_invite_to_full_case_activity(
        invitee,
        make(as_VulnerabilityCase, id_=net.case_id, attributed_to=MANAGER),
        floor,
        actor=MANAGER,
        to=[replica],
        id_=f"{net.case_id}/invitations/full-{floor.log_index}",
        at=authored_at(),
    )
    archive_received(dl, invite)
    return invite.id_


def _accept_full_case_invite(
    dl: SqliteDataLayer, actor: str, invite_id: str
) -> None:
    run_in_act(
        SvcAcceptFullCaseInviteUseCase(
            dl,
            AcceptFullCaseInviteTriggerRequest(
                actor_id=actor, invite_id=invite_id
            ),
            **trigger_ports(dl),
        )
    )


# ---------------------------------------------------------------------------
# SYNC-10-004 / SYNC-10-005: the catch-up gate
# ---------------------------------------------------------------------------


def _gap_the_case_manager(net: LedgerNetwork) -> None:
    """Remove the CASE_MANAGER's middle entry: its prefix now has a gap."""
    dl = net.stores[MANAGER]
    middle = ledger_entries(dl, net.case_id)[1]
    dl.delete("CaseLedgerEntry", middle.id_)
    net.bypass_ledger()
    assert _indices(dl, net.case_id) == [0, 2]


@pytest.mark.spec("SYNC-10-004")
def test_a_gapped_case_manager_commits_no_received_assertion() -> None:
    """The CASE_MANAGER's ledger is not contiguous from genesis, so the
    Owner's next note is refused: no entry is committed and nothing is
    broadcast, though a later entry is present past the gap."""
    net = _network("https://example.org/cases/gapped-manager-refuses")
    _gap_the_case_manager(net)
    dl = net.stores[MANAGER]
    queued_before = set(dl.outbox_list())

    verdicts = _owner_note(net, _ENTRIES)

    assert [v.disposition for _t, v in verdicts] == [
        HandlerDisposition.REFUSED
    ], [v.reason for _t, v in verdicts]
    assert "CheckEntryFreshness" in str(verdicts[0][1].reason)
    assert _indices(dl, net.case_id) == [0, 2]
    assert new_bodies(dl, queued_before) == []


@pytest.mark.spec("SYNC-10-004")
def test_a_gapped_case_manager_refuses_its_own_note() -> None:
    """The CASE_MANAGER's own add-note trigger meets the same gate: with a
    gap in its prefix it commits nothing and sends nothing."""
    net = _network("https://example.org/cases/gapped-manager-own-note")
    _gap_the_case_manager(net)
    dl = net.stores[MANAGER]
    dl.save(make(as_Service, id_=MANAGER, name="Coordinator"))
    queued_before = set(dl.outbox_list())

    # The ledger is the CASE_MANAGER's own, so its refusal leaves the
    # trigger as internal, carrying the commit's refusal.
    with pytest.raises(
        VultronBTInternalError,
        match=r"VultronLedgerCommitRefusedError.*CheckEntryFreshness",
    ):
        run_in_act(_note_trigger(dl, MANAGER, net.case_id, 99))

    assert _indices(dl, net.case_id) == [0, 2]
    assert new_bodies(dl, queued_before) == []


@pytest.mark.spec("SYNC-10-004")
def test_a_replica_with_a_real_gap_refuses_the_full_case_invite_reply() -> (
    None
):
    """The bystander holds entries 0 and 2 but not 1.  Its tail is past the
    Invite's floor, so only the gap stands in the way: the reply is
    refused before anything is sent."""
    net = _network("https://example.org/cases/replica-gap-refuses-reply")
    _deliver_only(net, BYSTANDER, [0, 1, 2])
    dl = net.stores[BYSTANDER]
    entries = ledger_entries(dl, net.case_id)
    dl.delete("CaseLedgerEntry", entries[1].id_)
    assert _indices(dl, net.case_id) == [0, 2]
    invite_id = _hold_full_case_invite(
        net,
        BYSTANDER,
        LedgerPosition(log_index=0, entry_hash=entries[0].entry_hash),
    )
    queued_before = set(dl.outbox_list())

    with pytest.raises(VultronInvalidStateTransitionError, match="caught up"):
        _accept_full_case_invite(dl, BYSTANDER, invite_id)

    assert new_bodies(dl, queued_before) == []


@pytest.mark.spec("SYNC-10-004")
def test_a_gapped_participant_sends_its_note_at_once() -> None:
    """The gate holds a participant's judgment of a full-case Invite, not
    its other activities.  The Owner holds entries 0 and 2 but not 1, and
    its ``Add(Note)`` still goes out at once, stating the tail it holds."""
    net = _network("https://example.org/cases/gapped-participant-note")
    _deliver_only(net, OWNER, [0, 1, 2])
    dl = net.stores[OWNER]
    entries = ledger_entries(dl, net.case_id)
    dl.delete("CaseLedgerEntry", entries[1].id_)
    assert _indices(dl, net.case_id) == [0, 2]
    queued_before = set(dl.outbox_list())

    run_in_act(_note_trigger(dl, OWNER, net.case_id, 99))

    sent = new_bodies(dl, queued_before)
    assert [body["type"] for body in sent] == ["Add"]
    assert LedgerPosition.model_validate(
        sent[0]["ledgerPosition"]
    ) == LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash)


@pytest.mark.spec("SYNC-10-005")
def test_a_lagging_contiguous_prefix_passes_the_gate() -> None:
    """The CASE_MANAGER's tip is entry 3.  The bystander stores entries 0
    and 1, contiguous from genesis, and holds entry 3's ``Add`` as a
    forward gap, so its own store shows that the CASE_MANAGER is ahead.
    Its reply to a full-case Invite floored at entry 1 is still sent,
    naming its own tip, behind the CASE_MANAGER's."""
    net = _network("https://example.org/cases/lagging-prefix-passes", 4)
    _deliver_only(net, BYSTANDER, [0, 1, 3])
    dl = net.stores[BYSTANDER]
    stored = ledger_entries(dl, net.case_id)
    assert [e.log_index for e in stored] == [0, 1]
    assert [h.log_index for h in held_ledger_announces(dl, net.case_id)] == [3]
    manager_tip = ledger_entries(net.stores[MANAGER], net.case_id)[-1]
    assert manager_tip.log_index == 3
    own_tip = LedgerPosition(log_index=1, entry_hash=stored[1].entry_hash)
    invite_id = _hold_full_case_invite(net, BYSTANDER, own_tip)
    queued_before = set(dl.outbox_list())

    _accept_full_case_invite(dl, BYSTANDER, invite_id)

    sent = new_bodies(dl, queued_before)
    assert [body["type"] for body in sent] == ["Accept"]
    assert LedgerPosition.model_validate(sent[0]["ledgerPosition"]) == own_tip


# ---------------------------------------------------------------------------
# SYNC-13-006: a replica's entries come only from Add(CaseLedgerEntry)
# ---------------------------------------------------------------------------


def _owner_note_to_bystander(net: LedgerNetwork) -> dict[str, Any]:
    """The Owner's ``Add(Note)``, sent to the bystander directly."""
    return outbound_body(
        note_add(net.case_id, "sent-to-a-peer", actor=OWNER, to=[BYSTANDER])
    )


def _owner_pxa_to_bystander(net: LedgerNetwork) -> dict[str, Any]:
    """The Owner's P report, sent to the bystander directly."""
    return outbound_body(net.pxa_report(OWNER, CS_pxa.Pxa, to=(BYSTANDER,)))


type ReceivedBody = Callable[[LedgerNetwork], dict[str, Any]]


@pytest.mark.spec("SYNC-13-006")
@pytest.mark.parametrize(
    "body_of",
    [
        pytest.param(_owner_note_to_bystander, id="add-note"),
        pytest.param(_owner_pxa_to_bystander, id="add-participant-status"),
    ],
)
def test_a_received_case_activity_gives_a_replica_no_entry(
    body_of: ReceivedBody,
) -> None:
    """A case activity other than ``Add(CaseLedgerEntry)``, delivered to the
    bystander, writes no ledger entry there; the CASE_MANAGER's ``Add`` of
    its next entry then does."""
    net = _network("https://example.org/cases/received-gives-no-entry", 1)
    dl = net.stores[BYSTANDER]
    before = _every_entry_id(dl)

    verdict = net.receive(BYSTANDER, body_of(net))

    assert verdict.disposition is HandlerDisposition.REFUSED, verdict.reason
    assert _every_entry_id(dl) == before
    _deliver_only(net, BYSTANDER, [0])
    assert _indices(dl, net.case_id) == [0]


@pytest.mark.spec("SYNC-13-006")
def test_an_applied_case_activity_gives_a_replica_no_entry() -> None:
    """The CASE_MANAGER relays a proposer's embargo revision to the
    bystander as an Invite, which the bystander applies.  Applying it
    writes no ledger entry there; the CASE_MANAGER's ``Add``s then give the
    bystander its entries, the revision's among them."""
    net = owner_network("https://example.org/cases/applied-gives-no-entry")
    proposer_revises(net)
    dl = net.stores[BYSTANDER]
    assert _every_entry_id(dl) == set()

    assert net.deliver_applied(MANAGER, to=BYSTANDER, type_="Invite") == [
        "Invite"
    ]

    assert _every_entry_id(dl) == set()
    assert net.replay_ledger(BYSTANDER)
    assert ledger_chain(dl, net.case_id) == ledger_chain(
        net.stores[MANAGER], net.case_id
    )


@pytest.mark.spec("SYNC-13-006")
def test_a_case_copy_gives_a_replica_no_entry() -> None:
    """The CASE_MANAGER's ``Announce(VulnerabilityCase)`` copy of the case
    is not a source of entries: the Owner, which has received none of the
    three ``Add``s, holds no entry after it applies the copy."""
    net = _network("https://example.org/cases/case-copy-gives-no-entry")
    owner_dl = net.stores[OWNER]
    manager_tail = ledger_entries(net.stores[MANAGER], net.case_id)[-1]
    # The Owner states a position at the CASE_MANAGER's tail index with a
    # hash its ledger does not hold, which the CASE_MANAGER answers with a
    # case copy (SYNC-18-005).
    owner_dl.create(
        make(
            as_Note,
            id_="https://example.org/notes/asks-for-a-copy",
            content="Asks for a copy",
            context=net.case_id,
        )
    )
    _activity_id, body_text = TriggerActivityAdapter(
        owner_dl
    ).add_note_to_case(
        note_id="https://example.org/notes/asks-for-a-copy",
        case_id=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    position = LedgerPosition(
        log_index=manager_tail.log_index, entry_hash="0" * 64
    ).model_dump(by_alias=True)
    verdict = net.receive(
        MANAGER, {**json.loads(body_text), "ledgerPosition": position}
    )
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    copies = net.sealed_bodies(
        MANAGER, to=OWNER, type_="Announce", object_type="VulnerabilityCase"
    )
    assert copies, "the CASE_MANAGER sent the Owner no case copy"

    for body in copies:
        copied = net.receive(OWNER, body)
        assert copied.disposition is HandlerDisposition.APPLIED, copied.reason

    assert _every_entry_id(owner_dl) == set()
    assert net.replay_ledger(OWNER)
    assert ledger_entries(owner_dl, net.case_id) == ledger_entries(
        net.stores[MANAGER], net.case_id
    )


@pytest.mark.spec("SYNC-13-006")
@pytest.mark.parametrize(
    "trigger",
    [
        pytest.param(add_note, id="add-note"),
        pytest.param(add_status, id="add-participant-status"),
    ],
)
def test_a_replicas_own_trigger_writes_no_entry(
    trigger: OwnerTrigger,
) -> None:
    """The Owner's own case-changing trigger writes no ledger entry into
    its store: the entry for its change reaches it only in the
    CASE_MANAGER's ``Add``."""
    net = _network("https://example.org/cases/own-trigger-writes-no-entry", 0)
    dl = net.stores[OWNER]

    run_in_act(trigger(dl, net.case_id))

    assert _every_entry_id(dl) == set()
    net.deliver_applied(OWNER, to=MANAGER)
    assert net.replay_ledger(OWNER)
    assert ledger_entries(dl, net.case_id) == ledger_entries(
        net.stores[MANAGER], net.case_id
    )


# ---------------------------------------------------------------------------
# SYNC-14-002: a held forward gap still sends the recovering Reject
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-14-002")
def test_a_held_forward_gap_sends_the_reject_that_recovers_a_lost_entry() -> (
    None
):
    """Entry 1's ``Add`` to the bystander is lost.  Entry 2 arrives after
    entry 0, a forward gap: the bystander holds the ``Add`` and sends the
    CASE_MANAGER a ``Reject(CaseLedgerEntry)`` stating entry 0's hash, its
    last accepted.  The CASE_MANAGER answers with entry 1, which was never
    delivered, and the bystander's chain then runs 0, 1, 2."""
    net = _network("https://example.org/cases/forward-gap-recovers-loss")
    dl = net.stores[BYSTANDER]
    net.lose(MANAGER, to=BYSTANDER, ids=_entry_add_ids(net, BYSTANDER, [1]))
    _deliver_only(net, BYSTANDER, [0])
    accepted = ledger_entries(dl, net.case_id)[-1]
    queued_before = set(dl.outbox_list())

    _deliver_only(net, BYSTANDER, [2])

    assert _indices(dl, net.case_id) == [0]
    held = held_ledger_announces(dl, net.case_id)
    assert [h.log_index for h in held] == [2]
    sent = new_bodies(dl, queued_before)
    assert [(b["type"], b["object"]["type"]) for b in sent] == [
        ("Reject", "CaseLedgerEntry")
    ]
    reject = sent[0]
    assert reject["to"] == [MANAGER]
    assert reject["object"]["logIndex"] == 2
    assert LedgerPosition.model_validate(
        reject["ledgerPosition"]
    ) == LedgerPosition(log_index=0, entry_hash=accepted.entry_hash)

    manager_dl = net.stores[MANAGER]
    manager_before = set(manager_dl.outbox_list())
    net.deliver_applied(BYSTANDER, to=MANAGER)
    replayed = [
        (b["type"], b["object"]["logIndex"])
        for b in new_bodies(manager_dl, manager_before)
        if BYSTANDER in b.get("to", [])
    ]
    assert ("Add", 1) in replayed, replayed

    net.deliver_applied(MANAGER, to=BYSTANDER, type_="Add")
    assert _indices(dl, net.case_id) == [0, 1, 2]


# ---------------------------------------------------------------------------
# SYNC-15-004: before the case, every entry is held, keyed by prev_log_hash
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-15-004")
def test_every_entry_for_a_case_not_held_is_held_by_its_prev_log_hash() -> (
    None
):
    """The bystander has not been sent the case.  It receives the
    CASE_MANAGER's three ``Add``s out of order, 2, 0, 1: none is stored,
    and each, the genesis entry included, is held under its own
    ``prev_log_hash``, whatever its ``log_index``."""
    net = _network("https://example.org/cases/pre-genesis-holds-every-entry")
    with SqliteDataLayer(
        fresh_memory_url("pre-genesis-replica"), actor_id=BYSTANDER
    ) as caseless:
        caseless.save(make(as_Service, id_=BYSTANDER, name=BYSTANDER))
        net.stores[BYSTANDER] = caseless
        assert caseless.read(net.case_id) is None
        entries = ledger_entries(net.stores[MANAGER], net.case_id)

        _deliver_only(net, BYSTANDER, [2, 0, 1])

        assert ledger_entries(caseless, net.case_id) == []
        held = held_ledger_announces(caseless, net.case_id)
        assert sorted(h.log_index for h in held) == [0, 1, 2]
        for entry in entries:
            row = held_successor(caseless, net.case_id, entry.prev_log_hash)
            assert row is not None, entry.log_index
            assert row.id_ == HeldLedgerAnnounce.build_id(
                net.case_id, entry.prev_log_hash
            )
            assert (row.log_index, row.entry_hash) == (
                entry.log_index,
                entry.entry_hash,
            )
