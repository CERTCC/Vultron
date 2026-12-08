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
"""A replica's case file is a projection of the canonical ledger alone.

One store per actor, joined only by delivered sealed bodies (TB-06-007).  The
CASE_MANAGER admits or refuses each participant's assertion; a replica takes
membership and case state from the ``Add(CaseLedgerEntry)`` entries it is
sent, and from nothing else: not from a peer's assertion delivered to it, not
from a refused assertion, and not from the order, the number of times, or
the store it replays the entries in.
"""

import json
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support import ledger_rebuild
from test.support.act_runner import run_in_act
from test.support.inbox_replay import RecordingInboxReplay
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import (
    announcement_body,
    case_file_differences,
    rebuild_from_ledger,
    receive_into,
    replay_inbox,
)
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.inbox_replay_adapter import InboxReplayAdapter
from vultron.adapters.driven.ledger_position_stamp import (
    with_sender_ledger_position,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.services.held_case_copies import held_case_copy
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.sync.add_log_entry import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
)


def _body(activity: as_Activity) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(dump_outbound_body(activity)))


def _note(net: LedgerNetwork, suffix: str) -> as_Note:
    return make(
        as_Note,
        id_=f"https://example.org/notes/projection-{suffix}",
        content=f"note {suffix}",
        attributed_to=BYSTANDER,
        context=net.case_id,
    )


def _add_note(net: LedgerNetwork, note: as_Note, *, to: str) -> dict[str, Any]:
    """The bystander's ``Add(Note)`` to the case, addressed to *to*."""
    return _body(
        add_note_to_case_activity(
            note,
            target=net.case_id,
            actor=BYSTANDER,
            to=[to],
            at=authored_at(),
        )
    )


def _notes(net: LedgerNetwork, holder: str) -> list[str]:
    return [str(_as_id(n)) for n in net.case(holder).notes]


# ---------------------------------------------------------------------------
# CLP-01-004: a peer's assertion is not projected
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-01-004")
def test_a_peers_note_delivered_to_a_replica_is_not_projected() -> None:
    """The bystander's ``Add(Note)`` reaches the owner's replica directly:
    the replica attaches nothing.  The same assertion, admitted by the
    CASE_MANAGER, reaches the replica through its ledger entry."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-peer-note", em_state=EM.NONE
    )
    note = _note(net, "peer")
    before = _notes(net, OWNER)

    verdict = net.receive(OWNER, _add_note(net, note, to=OWNER))

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert _notes(net, OWNER) == before
    assert ledger_entries(net.stores[OWNER], net.case_id) == []

    net.send(
        add_note_to_case_activity(
            note,
            target=net.case_id,
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )
    assert "add_note_to_case" in net.replay_ledger(OWNER)
    assert _notes(net, OWNER) == [*before, note.id_]


@pytest.mark.spec("CLP-01-004")
def test_a_peers_engagement_delivered_to_a_replica_is_not_projected() -> None:
    """The bystander's ``Join(VulnerabilityCase)`` delivered to the owner
    moves no RM state on the owner's replica; the ledger entry the
    CASE_MANAGER commits for it does."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-peer-engage", em_state=EM.NONE
    )
    before = net.rm(OWNER, BYSTANDER)
    assert before is not RM.ACCEPTED

    verdict = net.receive(
        OWNER,
        _body(
            rm_engage_case_activity(
                net.case(BYSTANDER),
                actor=BYSTANDER,
                to=[OWNER],
                at=authored_at(),
            )
        ),
    )

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert net.rm(OWNER, BYSTANDER) == before
    assert ledger_entries(net.stores[OWNER], net.case_id) == []


# ---------------------------------------------------------------------------
# CLP-04-002: reconstruction reads the ledger alone, with no filter
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-04-002")
def test_a_refused_assertion_leaves_nothing_a_rebuild_must_filter() -> None:
    """The CASE_MANAGER admits one note and refuses another.  The ledger
    holds no entry for the refused act, so a replica rebuilt from the ledger
    alone, applying every entry it holds, reaches the CASE_MANAGER's case
    file and holds only the admitted note."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-refused", em_state=EM.NONE
    )
    admitted = _note(net, "admitted")
    net.send(
        add_note_to_case_activity(
            admitted,
            target=net.case_id,
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )
    # An Add naming a note the CASE_MANAGER already holds is refused
    # (HP-08-006).
    held_note = _note(net, "already-held")
    net.stores[MANAGER].create(held_note)
    refused_body = _add_note(net, held_note, to=MANAGER)
    verdict = net.receive(MANAGER, refused_body)
    assert verdict.disposition is HandlerDisposition.REFUSED

    entries = ledger_entries(net.stores[MANAGER], net.case_id)
    assert refused_body["id"] not in {e.committed_act_id() for e in entries}

    seed = net.rebuild_seed
    assert seed is not None
    # rebuild_from_ledger delivers every entry and requires each to apply.
    replica = rebuild_from_ledger(
        net.stores[MANAGER], net.case_id, as_actor=OWNER, seed=seed
    )
    try:
        assert (
            case_file_differences(net.stores[MANAGER], replica, net.case_id)
            == []
        )
        rebuilt = cast(VulnerabilityCase, replica.read(net.case_id))
        assert [str(_as_id(n)) for n in rebuilt.notes] == [admitted.id_]
    finally:
        replica.close()


# ---------------------------------------------------------------------------
# CLP-04-006: membership and case state come from the ledger alone
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-04-006")
def test_membership_and_case_state_come_only_from_the_ledger() -> None:
    """The owner's P report and its engagement reach the bystander's
    replica directly, as well as the CASE_MANAGER.  Delivered outside the
    ledger, neither changes the replica's roster, case status or RM state;
    once the CASE_MANAGER's entries for them arrive, both are applied and the
    replica's case file equals the CASE_MANAGER's."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-only-ledger", em_state=EM.NONE
    )
    roster_before = dict(net.case(BYSTANDER).actor_participant_index)
    statuses_before = [
        str(_as_id(s)) for s in net.case(BYSTANDER).case_statuses
    ]
    rm_before = net.rm(BYSTANDER, OWNER)
    pxa_before = net.case(BYSTANDER).current_status.pxa.state
    assert rm_before is not RM.ACCEPTED
    assert pxa_before is not CS_pxa.Pxa

    for activity in (
        net.pxa_report(OWNER, CS_pxa.Pxa, to=[MANAGER, BYSTANDER]),
        rm_engage_case_activity(
            net.case(OWNER),
            actor=OWNER,
            to=[MANAGER, BYSTANDER],
            at=authored_at(),
        ),
    ):
        # Stamped once, so both receivers get the same bytes.
        body = net.delivered_body(_body(activity))
        at_replica = net.receive(BYSTANDER, body)
        assert at_replica.disposition is HandlerDisposition.REFUSED
        at_manager = net.receive(MANAGER, body)
        assert at_manager.disposition is HandlerDisposition.APPLIED, (
            at_manager.reason
        )

    assert net.case(BYSTANDER).actor_participant_index == roster_before
    assert [
        str(_as_id(s)) for s in net.case(BYSTANDER).case_statuses
    ] == statuses_before
    assert net.rm(BYSTANDER, OWNER) == rm_before
    assert net.case(BYSTANDER).current_status.pxa.state == pxa_before
    assert ledger_entries(net.stores[BYSTANDER], net.case_id) == []

    net.replay_ledger(BYSTANDER)

    assert (
        case_file_differences(
            net.stores[MANAGER], net.stores[BYSTANDER], net.case_id
        )
        == []
    )
    assert net.rm(BYSTANDER, OWNER) == RM.ACCEPTED
    assert net.case(BYSTANDER).current_status.pxa.state == CS_pxa.Pxa


# ---------------------------------------------------------------------------
# SYNC-08-002 and SYNC-08-003: the same prefix gives the same state
# ---------------------------------------------------------------------------


def _scenario(suffix: str) -> LedgerNetwork:
    """A case whose ledger holds several kinds of entry: a case status, an
    RM move and two notes."""
    net = LedgerNetwork(
        f"https://example.org/cases/projection-{suffix}", em_state=EM.NONE
    )
    net.send(net.pxa_report(OWNER, CS_pxa.Pxa))
    net.send(
        rm_engage_case_activity(
            net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )
    for n in ("one", "two"):
        net.send(
            add_note_to_case_activity(
                _note(net, f"{suffix}-{n}"),
                target=net.case_id,
                actor=BYSTANDER,
                to=[MANAGER],
                at=authored_at(),
            ),
        )
    return net


def _announce_body(entry: CaseLedgerEntry, *, as_actor: str) -> dict[str, Any]:
    """A fresh ``Add`` of *entry* from the CASE_MANAGER, as a replay sends it."""
    return announcement_body(entry, manager_id=MANAGER, to=as_actor)


def _projection(dl: SqliteDataLayer, case_id: str) -> dict[str, Any]:
    """Everything a replica derives for the case: the case itself, every
    participant record, and the entries it stores."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    participants = {
        str(p_id): cast(CoreObject, dl.read(str(p_id))).model_dump(mode="json")
        for p_id in case.actor_participant_index.values()
    }
    return {
        "case": case.model_dump(mode="json"),
        "participants": participants,
        "entries": [
            e.model_dump(mode="json") for e in ledger_entries(dl, case_id)
        ],
    }


type PrefixOf = Callable[[list[CaseLedgerEntry]], None]


@pytest.fixture
def prefix_of(monkeypatch: pytest.MonkeyPatch) -> PrefixOf:
    """Make :func:`rebuild_from_ledger` replay only a prefix of the ledger."""

    def _limit(entries: list[CaseLedgerEntry]) -> None:
        monkeypatch.setattr(
            ledger_rebuild, "ledger_entries", lambda *_a: entries
        )

    return _limit


@pytest.mark.spec("SYNC-08-002")
def test_every_ledger_prefix_projects_to_one_state(
    prefix_of: PrefixOf,
) -> None:
    """For each prefix of the canonical ledger, two independent replica
    stores, of two different participants, that apply it derive the same
    case, participant records and stored entries."""
    net = _scenario("deterministic")
    entries = ledger_entries(net.stores[MANAGER], net.case_id)
    seed = net.rebuild_seed
    assert seed is not None
    assert len(entries) >= 4

    for length in range(1, len(entries) + 1):
        prefix_of(entries[:length])
        first = rebuild_from_ledger(
            net.stores[MANAGER], net.case_id, as_actor=OWNER, seed=seed
        )
        second = rebuild_from_ledger(
            net.stores[MANAGER], net.case_id, as_actor=BYSTANDER, seed=seed
        )
        try:
            projected = _projection(first, net.case_id)
            # The replay stopped at the prefix, so each length is its own case.
            assert len(projected["entries"]) == length
            assert projected == _projection(second, net.case_id), (
                f"prefix of {length} entries"
            )
        finally:
            first.close()
            second.close()


@pytest.mark.spec("SYNC-08-003")
def test_reprocessing_a_prefix_with_duplicates_changes_nothing() -> None:
    """A replica that applies the whole ledger once, and one that then
    reprocesses every prefix again, each entry twice (once as a fresh
    replayed ``Add``, once as a redelivery of the very same ``Add``), end
    in the same state."""
    net = _scenario("idempotent")
    entries = ledger_entries(net.stores[MANAGER], net.case_id)
    seed = net.rebuild_seed
    assert seed is not None

    once = rebuild_from_ledger(
        net.stores[MANAGER], net.case_id, as_actor=OWNER, seed=seed
    )
    again = rebuild_from_ledger(
        net.stores[MANAGER], net.case_id, as_actor=OWNER, seed=seed
    )
    try:
        single_pass = _projection(once, net.case_id)
        assert _projection(again, net.case_id) == single_pass
        for length in range(1, len(entries) + 1):
            for entry in entries[:length]:
                body = _announce_body(entry, as_actor=OWNER)
                for _ in range(2):
                    verdict = receive_into(again, body, OWNER)
                    assert verdict.disposition is not (
                        HandlerDisposition.REFUSED
                    ), verdict.reason
            assert _projection(again, net.case_id) == single_pass, (
                f"after reprocessing a prefix of {length} entries"
            )
    finally:
        once.close()
        again.close()


# ---------------------------------------------------------------------------
# SYNC-08-004: a participant's acknowledged position never moves back
# ---------------------------------------------------------------------------


def _stamp_if_any(net: LedgerNetwork, actor: str) -> int | None:
    """The position *actor* stamps on its next case activity, if it stamps one.

    A sender that holds no ledger for the case yet stamps none
    (SYNC-18-017).
    """
    note = make(
        as_Note,
        content="position probe",
        attributed_to=actor,
        context=net.case_id,
    )
    probe = add_note_to_case_activity(
        note, target=net.case_id, actor=actor, to=[MANAGER], at=authored_at()
    )
    stamped = with_sender_ledger_position(net.stores[actor], probe)
    position = stamped.ledger_position
    return None if position is None else position.log_index


def _stated_position(net: LedgerNetwork, actor: str) -> int:
    """The position *actor* states on the next case activity it sends.

    The stamp its adapter puts on an outbound case activity is a position
    statement (SYNC-18-001, SYNC-18-007).
    """
    position = _stamp_if_any(net, actor)
    assert position is not None
    return position


def _read_positions(net: LedgerNetwork, actor: str) -> list[int]:
    """The positions *actor*'s ``Read(<case>/ledger)`` statements state."""
    positions = []
    for activity in net.queued(actor, to=MANAGER, type_="Read"):
        body = read_sealed_body_dict(net.stores[actor], activity.id_)
        assert body is not None
        positions.append(body["ledgerPosition"]["logIndex"])
    return positions


@pytest.mark.spec("SYNC-08-004")
def test_a_replicas_stated_position_never_moves_back() -> None:
    """The owner states its position as entries, repeats and a stale case
    copy arrive: each statement is at or past the one before.

    A participant states its position in two ways: the stamp on its own case
    activities (SYNC-18-001) and the ``Read(<case>/ledger)`` it sends after a
    case copy (SYNC-17-008).  The stamp is its chain's tail, and the case's
    ``ledger_position`` is what a copy would move, so the test follows the
    stamp, the case position and every ``Read`` it sends.
    """
    net = LedgerNetwork(
        "https://example.org/cases/projection-monotonic", em_state=EM.NONE
    )
    stale_copy_id = TriggerActivityAdapter(
        net.stores[MANAGER]
    ).announce_vulnerability_case(
        case_id=net.case_id,
        actor=MANAGER,
        context_id=net.case_id,
        to=[OWNER],
        in_reply_to=None,
        at=authored_at(),
    )
    stale_copy = read_sealed_body_dict(net.stores[MANAGER], stale_copy_id)
    assert stale_copy is not None
    stamps: list[int] = []
    case_positions: list[int] = []

    def observe() -> None:
        stamps.append(_stated_position(net, OWNER))
        case_positions.append(net.case(OWNER).ledger_position.log_index)

    observe()
    net.send(net.pxa_report(OWNER, CS_pxa.Pxa))
    net.send(net.pxa_report(OWNER, CS_pxa.PXa))
    for _type, verdict in net.deliver(MANAGER, to=OWNER, type_=BROADCAST):
        assert verdict.disposition is not HandlerDisposition.REFUSED
        observe()

    # Every entry again, then the copy from before them all.
    for entry in ledger_entries(net.stores[MANAGER], net.case_id):
        net.receive(OWNER, _announce_body(entry, as_actor=OWNER))
        observe()
    before_copy = case_positions[-1]
    verdict = net.receive(OWNER, stale_copy)
    assert verdict.disposition is HandlerDisposition.SKIPPED, verdict.reason
    observe()

    assert stamps[-1] > stamps[0]
    assert stamps == sorted(stamps), stamps
    assert case_positions == sorted(case_positions), case_positions
    assert case_positions[-1] == before_copy
    reads = _read_positions(net, OWNER)
    assert reads == sorted(reads), reads
    assert all(position >= before_copy for position in reads), reads


def _fresh_replica(net: LedgerNetwork, actor: str) -> SqliteDataLayer:
    """Replace *actor*'s store with an empty one that expects the case from
    the CASE_MANAGER (an invitee's trust anchor, PCR-03-004)."""
    fresh = SqliteDataLayer(fresh_memory_url("fresh-replica"), actor_id=actor)
    # Its own engine (DL-07-004): a bare in-memory URL would reach the
    # actor's existing store, which already holds the case.
    assert fresh.read(net.case_id) is None
    fresh.save(
        VultronPendingCaseInbox(
            case_id=net.case_id,
            case_actor_id=MANAGER,
            invite_anchored=True,
            queued_at=authored_at(),
        )
    )
    net.stores[actor] = fresh
    return fresh


@pytest.mark.spec("SYNC-08-004")
@pytest.mark.spec("SYNC-16-005")
@pytest.mark.spec("SYNC-17-008")
def test_a_replica_seeded_by_a_copy_never_states_less_than_the_copy() -> None:
    """A replica first seeded by a case copy holds the copy until its chain
    reaches it (SYNC-16-007), so its case never reflects an entry its chain
    does not store (SYNC-16-005).  Every position it states, in its
    ``Read(<case>/ledger)`` statements and on its own case activities, is at
    or past the one before, in the order it states them, and once it adopts
    the copy it states the copy's position (SYNC-17-008)."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-seeded", em_state=EM.NONE
    )
    net.send(net.pxa_report(OWNER, CS_pxa.Pxa))
    net.send(net.pxa_report(OWNER, CS_pxa.PXa))
    _fresh_replica(net, BYSTANDER)
    copy_id = TriggerActivityAdapter(
        net.stores[MANAGER]
    ).announce_vulnerability_case(
        case_id=net.case_id,
        actor=MANAGER,
        context_id=net.case_id,
        to=[BYSTANDER],
        in_reply_to=None,
        at=authored_at(),
    )
    copy = read_sealed_body_dict(net.stores[MANAGER], copy_id)
    assert copy is not None
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)
    manager_tail = manager_entries[-1]

    verdict = net.receive(BYSTANDER, copy)

    # The copy is ahead of the empty chain, so it is held, not adopted.
    assert verdict.disposition is HandlerDisposition.DEFERRED, verdict.reason
    assert net.stores[BYSTANDER].read_case(net.case_id) is None
    stated = list(_read_positions(net, BYSTANDER))
    assert stated == [-1]
    for entry in manager_entries:
        if (stamp := _stamp_if_any(net, BYSTANDER)) is not None:
            stated.append(stamp)
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))
    stated.extend(_read_positions(net, BYSTANDER)[1:])
    if (stamp := _stamp_if_any(net, BYSTANDER)) is not None:
        stated.append(stamp)

    assert stated == sorted(stated), stated
    # The entry that brought the chain to the copy adopted it: the chain
    # holds every entry the copy reflects, and the case is at its position.
    assert [
        e.log_index for e in ledger_entries(net.stores[BYSTANDER], net.case_id)
    ] == [e.log_index for e in manager_entries]
    case = net.case(BYSTANDER)
    assert case.ledger_position.log_index == manager_tail.log_index
    assert _read_positions(net, BYSTANDER)[-1] == manager_tail.log_index
    assert stated[-1] == manager_tail.log_index


def _copy_to(net: LedgerNetwork, actor: str) -> dict[str, Any]:
    """The CASE_MANAGER's copy of its case, as sent to *actor*."""
    copy_id = TriggerActivityAdapter(
        net.stores[MANAGER]
    ).announce_vulnerability_case(
        case_id=net.case_id,
        actor=MANAGER,
        context_id=net.case_id,
        to=[actor],
        in_reply_to=None,
        at=authored_at(),
    )
    copy = read_sealed_body_dict(net.stores[MANAGER], copy_id)
    assert copy is not None
    return copy


def _chain_indexes(net: LedgerNetwork, actor: str) -> list[int]:
    return [
        e.log_index for e in ledger_entries(net.stores[actor], net.case_id)
    ]


def _joining(suffix: str) -> LedgerNetwork:
    """A case with entries 0 to 3 and a bystander that holds none of it."""
    net = LedgerNetwork(
        f"https://example.org/cases/held-copy-{suffix}", em_state=EM.NONE
    )
    net.send(net.pxa_report(OWNER, CS_pxa.Pxa))
    net.send(net.pxa_report(OWNER, CS_pxa.PXa))
    _fresh_replica(net, BYSTANDER)
    return net


@pytest.mark.spec("SYNC-16-007")
@pytest.mark.spec("PCR-02-003")
@pytest.mark.spec("SYNC-16-023")
def test_a_first_seed_waits_for_its_chain_and_is_adopted_with_it() -> None:
    """A first copy is held, not adopted, while the chain lacks its entries;
    each entry it reflects is stored without its effects, and the one that
    brings the chain to the copy's position adopts the copy (SYNC-16-005)."""
    net = _joining("first-seed")
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)

    held = net.receive(BYSTANDER, _copy_to(net, BYSTANDER))

    assert held.disposition is HandlerDisposition.DEFERRED, held.reason
    assert net.stores[BYSTANDER].read_case(net.case_id) is None
    for entry in manager_entries[:-1]:
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))
        assert net.stores[BYSTANDER].read_case(net.case_id) is None
    net.receive(
        BYSTANDER, _announce_body(manager_entries[-1], as_actor=BYSTANDER)
    )

    assert _chain_indexes(net, BYSTANDER) == [
        e.log_index for e in manager_entries
    ]
    assert (
        net.case(BYSTANDER).ledger_position
        == net.case(MANAGER).ledger_position
    )
    assert net.stores[BYSTANDER].list_objects("HeldCaseCopy") == []


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("SYNC-16-007")
def test_a_copy_whose_entries_are_already_held_is_adopted_at_once() -> None:
    """Entries that arrive before the copy wait in the holding area; the copy
    anchors the chain, its hold drains them, and the drain that reaches its
    position adopts it in the same round of deliveries."""
    net = _joining("entries-first")
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)
    for entry in manager_entries:
        early = net.receive(
            BYSTANDER, _announce_body(entry, as_actor=BYSTANDER)
        )
        assert early.disposition is HandlerDisposition.DEFERRED, early.reason

    net.receive(BYSTANDER, _copy_to(net, BYSTANDER))

    assert _chain_indexes(net, BYSTANDER) == [
        e.log_index for e in manager_entries
    ]
    assert (
        net.case(BYSTANDER).ledger_position
        == net.case(MANAGER).ledger_position
    )


@pytest.mark.spec("SYNC-18-001")
@pytest.mark.spec("SYNC-16-027")
def test_a_replica_whose_copy_waits_states_the_empty_ledger() -> None:
    """Before it adopts the copy the replica's case has incorporated nothing,
    so its first statement is the empty chain's ``Read`` and its stamps state
    index -1 with the copy's genesis hash, whatever entries have arrived."""
    net = _joining("stated-while-held")
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)
    genesis = net.case(MANAGER).genesis_hash

    net.receive(BYSTANDER, _copy_to(net, BYSTANDER))
    net.receive(
        BYSTANDER, _announce_body(manager_entries[0], as_actor=BYSTANDER)
    )

    assert _read_positions(net, BYSTANDER) == [-1]
    note = make(
        as_Note, content="probe", attributed_to=BYSTANDER, context=net.case_id
    )
    stamped = with_sender_ledger_position(
        net.stores[BYSTANDER],
        add_note_to_case_activity(
            note,
            target=net.case_id,
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )
    assert stamped.ledger_position is not None
    assert stamped.ledger_position.log_index == -1
    assert stamped.ledger_position.entry_hash == genesis


@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("SYNC-16-007")
def test_a_newer_copy_replaces_the_held_one_and_an_older_one_is_stale() -> (
    None
):
    """One copy per case waits, the newer: a later copy replaces the held one,
    and a copy not past the held one is skipped (SYNC-16-006)."""
    net = _joining("newer-copy")
    older = _copy_to(net, BYSTANDER)
    net.send(net.pxa_report(OWNER, CS_pxa.PXA))
    newer = _copy_to(net, BYSTANDER)

    assert (
        net.receive(BYSTANDER, older).disposition
        is HandlerDisposition.DEFERRED
    )
    replaced = net.receive(BYSTANDER, newer)
    assert replaced.disposition is HandlerDisposition.DEFERRED, replaced.reason
    held = held_case_copy(net.stores[BYSTANDER], net.case_id)
    assert held is not None
    assert held.log_index == net.case(MANAGER).ledger_position.log_index

    again = net.receive(BYSTANDER, {**older, "id": f"{older['id']}/again"})
    assert again.disposition is HandlerDisposition.SKIPPED, again.reason

    for entry in ledger_entries(net.stores[MANAGER], net.case_id):
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))
    assert (
        net.case(BYSTANDER).ledger_position
        == net.case(MANAGER).ledger_position
    )


@pytest.mark.spec("SYNC-16-007")
def test_a_held_copy_survives_a_restart_mid_join() -> None:
    """The held copy and its ``Announce`` are stored, so a participant that
    restarts between entries still adopts the copy once its chain reaches it."""
    net = _joining("restart")
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)
    net.receive(BYSTANDER, _copy_to(net, BYSTANDER))
    net.receive(
        BYSTANDER, _announce_body(manager_entries[0], as_actor=BYSTANDER)
    )

    net.reopen(BYSTANDER)
    for entry in manager_entries[1:]:
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))

    assert _chain_indexes(net, BYSTANDER) == [
        e.log_index for e in manager_entries
    ]
    assert (
        net.case(BYSTANDER).ledger_position
        == net.case(MANAGER).ledger_position
    )


@pytest.mark.spec("SYNC-16-005")
@pytest.mark.spec("SYNC-16-007")
def test_an_entry_past_a_reached_copy_waits_for_its_adoption() -> None:
    """Once the chain reaches the held copy its replay is queued, not run; an
    entry past the copy that arrives first is held, never applied to the case
    the copy has not yet become, and applies once the copy is adopted."""
    net = _joining("past-the-copy")
    copy = _copy_to(net, BYSTANDER)
    net.send(net.pxa_report(OWNER, CS_pxa.PXA))
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)
    at_copy = cast(dict[str, Any], copy["object"])["ledgerPosition"][
        "logIndex"
    ]
    reflected = [e for e in manager_entries if e.log_index <= at_copy]
    later = [e for e in manager_entries if e.log_index > at_copy]
    assert later
    net.receive(BYSTANDER, copy)
    for entry in reflected[:-1]:
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))
    dl = net.stores[BYSTANDER]

    recording = RecordingInboxReplay()
    for entry in (reflected[-1], later[0]):
        body = net.delivered_body(
            _announce_body(entry, as_actor=BYSTANDER), receiver=BYSTANDER
        )
        verdict = run_in_act(
            AddLedgerEntryReceivedUseCase(
                dl,
                cast(
                    AddLogEntryReceivedEvent,
                    received_event(
                        parse_activity(body),
                        as_sent=True,
                        receiving_actor_id=BYSTANDER,
                    ),
                ),
                inbox_replay=recording,
                **use_case_ports(dl),
            )
        )

    # The chain is at the copy, whose replay is queued; the later entry waits.
    assert verdict.disposition is HandlerDisposition.DEFERRED, verdict.reason
    assert recording.replayed == [copy["id"]]
    assert dl.read_case(net.case_id) is None
    assert _chain_indexes(net, BYSTANDER) == [e.log_index for e in reflected]

    InboxReplayAdapter(dl).replay_held(copy["id"])
    replay_inbox(dl, BYSTANDER)

    # The adoption drained the waiting entry onto the copy.
    assert _chain_indexes(net, BYSTANDER) == [
        e.log_index for e in [*reflected, later[0]]
    ]
    assert net.case(BYSTANDER).ledger_position.log_index == later[0].log_index


@pytest.mark.spec("SYNC-16-007")
@pytest.mark.spec("SYNC-14-009")
def test_reaching_a_held_copy_without_an_inbox_replay_is_a_wiring_fault() -> (
    None
):
    """The adoption runs as a delivery of its own, never inline: a tree that
    reaches a held copy with no replay port raises instead of adopting."""
    net = _joining("no-replay-port")
    manager_entries = ledger_entries(net.stores[MANAGER], net.case_id)
    net.receive(BYSTANDER, _copy_to(net, BYSTANDER))
    for entry in manager_entries[:-1]:
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))

    with pytest.raises(VultronBTInternalError, match="inbox_replay"):
        net.receive(
            BYSTANDER,
            _announce_body(manager_entries[-1], as_actor=BYSTANDER),
            without=frozenset({"inbox_replay"}),
        )
    assert net.stores[BYSTANDER].read_case(net.case_id) is None
