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
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import (
    case_file_differences,
    rebuild_from_ledger,
    receive_into,
)
from test.support.objects import authored_at, make, with_times
from test.support.signing import signed_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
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
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.wire.as2.factories import (
    add_log_entry_activity,
    add_note_to_case_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry,
)

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
)


def _body(activity: as_Activity) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(dump_outbound_body(activity)))


def _send(net: LedgerNetwork, activity: as_Activity) -> None:
    """Deliver *activity* to the CASE_MANAGER, which admits it."""
    verdict = net.receive(MANAGER, _body(activity))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason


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

    net.receive(OWNER, _add_note(net, note, to=OWNER))

    assert _notes(net, OWNER) == before
    assert ledger_entries(net.stores[OWNER], net.case_id) == []

    _send(
        net,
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

    net.receive(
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
    _send(
        net,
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
    """Delivered outside the ledger, the CASE_MANAGER's case status and a
    peer's engagement change nothing on a replica; delivered as ledger
    entries, the same changes are applied.  The replica's roster and case
    state then equal the CASE_MANAGER's."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-only-ledger", em_state=EM.NONE
    )
    roster_before = dict(net.case(OWNER).actor_participant_index)
    statuses_before = [str(_as_id(s)) for s in net.case(OWNER).case_statuses]

    # The owner reports P (adopted by the CASE_MANAGER), and the bystander
    # engages, each sent to the CASE_MANAGER.
    _send(net, net.pxa_report(OWNER, CS_pxa.Pxa))
    engage = rm_engage_case_activity(
        net.case(BYSTANDER), actor=BYSTANDER, to=[MANAGER], at=authored_at()
    )
    _send(net, engage)
    # The same engagement also reaches the owner directly.
    net.receive(OWNER, _body(engage.model_copy(update={"to": [OWNER]})))

    assert net.case(OWNER).actor_participant_index == roster_before
    assert [
        str(_as_id(s)) for s in net.case(OWNER).case_statuses
    ] == statuses_before
    assert net.rm(OWNER, BYSTANDER) != RM.ACCEPTED

    net.replay_ledger(OWNER)

    assert (
        case_file_differences(
            net.stores[MANAGER], net.stores[OWNER], net.case_id
        )
        == []
    )
    assert net.rm(OWNER, BYSTANDER) == RM.ACCEPTED
    assert net.case(OWNER).current_status.pxa.state == CS_pxa.Pxa


# ---------------------------------------------------------------------------
# SYNC-08-002 and SYNC-08-003: the same prefix gives the same state
# ---------------------------------------------------------------------------


def _scenario(suffix: str) -> LedgerNetwork:
    """A case whose ledger holds several kinds of entry: a case status, an
    RM move and two notes."""
    net = LedgerNetwork(
        f"https://example.org/cases/projection-{suffix}", em_state=EM.NONE
    )
    _send(net, net.pxa_report(OWNER, CS_pxa.Pxa))
    _send(
        net,
        rm_engage_case_activity(
            net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )
    for n in ("one", "two"):
        _send(
            net,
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
    wire_entry = as_CaseLedgerEntry.model_validate(
        with_times(as_CaseLedgerEntry, entry.model_dump(mode="json"))
    )
    return signed_body(
        _body(
            add_log_entry_activity(
                entry=wire_entry,
                actor=MANAGER,
                to=[as_actor],
                at=authored_at(),
            )
        )
    )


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
            assert _projection(first, net.case_id) == _projection(
                second, net.case_id
            ), f"prefix of {length} entries"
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


def _stated_position(net: LedgerNetwork, actor: str) -> int:
    """The position *actor* states on the next case activity it sends.

    The stamp its adapter puts on an outbound case activity is a position
    statement (SYNC-18-001, SYNC-18-007).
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
    assert stamped.ledger_position is not None
    return stamped.ledger_position.log_index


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
    copy arrive: each statement is at or past the one before."""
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
    stated = [_stated_position(net, OWNER)]

    _send(net, net.pxa_report(OWNER, CS_pxa.Pxa))
    _send(net, net.pxa_report(OWNER, CS_pxa.PXa))
    for _type, verdict in net.deliver(MANAGER, to=OWNER, type_=BROADCAST):
        assert verdict.disposition is not HandlerDisposition.REFUSED
        stated.append(_stated_position(net, OWNER))

    # Every entry again, then the copy from before them all.
    for entry in ledger_entries(net.stores[MANAGER], net.case_id):
        net.receive(OWNER, _announce_body(entry, as_actor=OWNER))
        stated.append(_stated_position(net, OWNER))
    net.receive(OWNER, stale_copy)
    stated.append(_stated_position(net, OWNER))

    assert stated[-1] > stated[0]
    assert stated == sorted(stated), stated


def _fresh_replica(net: LedgerNetwork, actor: str) -> SqliteDataLayer:
    """Replace *actor*'s store with an empty one that expects the case from
    the CASE_MANAGER (an invitee's trust anchor, PCR-03-004)."""
    fresh = SqliteDataLayer("sqlite:///:memory:", actor_id=actor)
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
def test_a_replica_seeded_by_a_copy_never_states_less_than_the_copy() -> None:
    """A replica first seeded by a case copy states a position when it
    asks for the entries the copy reflects (SYNC-16-027).  Every position it
    states after that, on its own case activities and as it stores those
    entries, is at or past the one it acknowledged, and past each before."""
    net = LedgerNetwork(
        "https://example.org/cases/projection-seeded", em_state=EM.NONE
    )
    _send(net, net.pxa_report(OWNER, CS_pxa.Pxa))
    _send(net, net.pxa_report(OWNER, CS_pxa.PXa))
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

    verdict = net.receive(BYSTANDER, copy)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    (acknowledged,) = _read_positions(net, BYSTANDER)
    manager_tail = ledger_entries(net.stores[MANAGER], net.case_id)[-1]

    stated = [_stated_position(net, BYSTANDER)]
    for entry in ledger_entries(net.stores[MANAGER], net.case_id):
        net.receive(BYSTANDER, _announce_body(entry, as_actor=BYSTANDER))
        stated.append(_stated_position(net, BYSTANDER))

    assert stated[0] >= acknowledged
    assert stated == sorted(stated), (acknowledged, stated)
    assert stated[-1] == manager_tail.log_index
