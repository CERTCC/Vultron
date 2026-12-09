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
"""Only the CASE_MANAGER writes the case history its replicas copy.

One store per actor, joined only by delivered sealed bodies (TB-06-007).
The replicas run their own case-changing triggers, receive their peers'
assertions directly and answer one another; none of it makes a replica
emit a ledger entry (CLP-01-003), and none of it changes the membership or
case state a replica holds, which follows the CASE_MANAGER's ledger and
nothing else (CLP-04-006).
"""

import json
from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import (
    case_file_differences,
    rebuild_from_ledger,
)
from test.support.objects import authored_at, make, with_times
from test.support.received import peer_position
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import (
    SvcRemoveParticipantUseCase,
)
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    reject_log_entry_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    REPLICAS,
    LedgerNetwork,
)
from ._owner_triggers import (
    OwnerTrigger,
    add_note,
    add_status,
    owner_network,
    remove_participant,
)


def _body(activity: as_Activity) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(dump_outbound_body(activity)))


def _remove_the_proposer(
    dl: SqliteDataLayer, case_id: str
) -> SvcRemoveParticipantUseCase:
    return remove_participant(dl, case_id, participant=PROPOSER)


def _owner_runs(net: LedgerNetwork, *triggers: OwnerTrigger) -> None:
    """Run each of the Owner's *triggers* on its own store."""
    for trigger in triggers:
        run_in_act(trigger(net.stores[OWNER], net.case_id))


def _ledger_adds(dl: SqliteDataLayer) -> list[str]:
    """The ids of the ``Add(CaseLedgerEntry)`` items *dl* queued."""
    found = []
    for activity_id in dl.outbox_list():
        body = read_sealed_body_dict(dl, activity_id) or {}
        carried = body.get("object")
        if (
            body.get("type") == "Add"
            and isinstance(carried, dict)
            and carried.get("type") == "CaseLedgerEntry"
        ):
            found.append(activity_id)
    return found


def _chain(dl: SqliteDataLayer, case_id: str) -> list[tuple[int, str]]:
    return [(e.log_index, e.entry_hash) for e in ledger_entries(dl, case_id)]


def _bystander_note(net: LedgerNetwork) -> as_Note:
    return make(
        as_Note,
        id_="https://example.org/notes/sole-writer-peer",
        content="A peer's note",
        attributed_to=BYSTANDER,
        context=net.case_id,
    )


def _replay_request(net: LedgerNetwork, *, to: str) -> dict[str, Any]:
    """The bystander's ``Reject(CaseLedgerEntry)`` of the first entry,
    stating no position: the request a CASE_MANAGER answers by replaying
    its ledger (SYNC-03-002), sent here to *to*."""
    (first, *_rest) = ledger_entries(net.stores[MANAGER], net.case_id)
    wire_entry = WireCaseLedgerEntry.model_validate(
        with_times(WireCaseLedgerEntry, first.model_dump(mode="json"))
    )
    return _body(
        reject_log_entry_activity(
            wire_entry,
            ledger_position=peer_position(""),
            actor=BYSTANDER,
            to=[to],
            in_reply_to="https://example.org/activities/sole-writer-prompt",
            at=authored_at(),
        )
    )


# ---------------------------------------------------------------------------
# CLP-01-003: no replica emits a canonical entry
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-01-003")
def test_no_replica_emits_an_entry_whatever_it_does() -> None:
    """The replicas change the case through their own triggers, receive a
    peer's assertion directly and are asked to replay the ledger.  Only the
    CASE_MANAGER's outbox ever holds an ``Add(CaseLedgerEntry)``, and every
    entry a replica stores is one the CASE_MANAGER committed, at the same
    index with the same hash."""
    net = owner_network("https://example.org/cases/sole-writer-emits", EM.NONE)
    for trigger in (add_note, add_status, _remove_the_proposer):
        _owner_runs(net, trigger)
        for _type, verdict in net.deliver(OWNER, to=MANAGER):
            assert verdict.disposition is HandlerDisposition.APPLIED, (
                verdict.reason
            )
    # A peer's assertion delivered to a replica is not committed there.
    note = _bystander_note(net)
    peer_note = _body(
        add_note_to_case_activity(
            note,
            target=net.case_id,
            actor=BYSTANDER,
            to=[OWNER],
            at=authored_at(),
        )
    )
    assert net.receive(OWNER, peer_note).disposition is (
        HandlerDisposition.REFUSED
    )
    for replica in REPLICAS:
        net.replay_ledger(replica)
    # A replay request sent to a replica gets no entry back from it.
    net.receive(OWNER, _replay_request(net, to=OWNER))

    manager_adds = _ledger_adds(net.stores[MANAGER])
    manager_chain = _chain(net.stores[MANAGER], net.case_id)
    assert len(manager_chain) >= 3
    assert manager_adds, "the CASE_MANAGER broadcast no entry"
    for replica in REPLICAS:
        dl = net.stores[replica]
        assert _ledger_adds(dl) == [], replica
        assert _chain(dl, net.case_id) == manager_chain, replica
        stored = {e.id_ for e in dl.list_objects("CaseLedgerEntry")}
        committed = {
            e.id_ for e in net.stores[MANAGER].list_objects("CaseLedgerEntry")
        }
        assert stored == committed, replica


# ---------------------------------------------------------------------------
# CLP-04-006: membership and case state follow the ledger alone
# ---------------------------------------------------------------------------


def _membership_and_state(net: LedgerNetwork, holder: str) -> dict[str, Any]:
    """The roster, which members are removed, each member's RM state, the
    case statuses and the case's CS state, as *holder*'s store holds them."""
    case = net.case(holder)
    return {
        "roster": dict(case.actor_participant_index),
        "removed": {
            actor
            for actor in case.actor_participant_index
            if net.record(holder, actor).removed
        },
        "rm": {
            actor: net.rm(holder, actor)
            for actor in case.actor_participant_index
        },
        "case_statuses": [str(_as_id(s)) for s in case.case_statuses],
        "pxa": case.current_status.pxa.state,
    }


@pytest.mark.spec("CLP-04-006")
def test_a_replicas_own_triggers_change_no_membership_or_state() -> None:
    """The Owner's replica runs its triggers that change the roster and its
    own RM state.  Its roster and states stay as they were until the
    CASE_MANAGER's entries for those changes are applied; then they equal
    the CASE_MANAGER's."""
    net = owner_network(
        "https://example.org/cases/sole-writer-own-triggers", EM.NONE
    )
    before = _membership_and_state(net, OWNER)
    assert before["removed"] == set()
    assert before["rm"][OWNER] is RM.START

    _owner_runs(net, add_status, _remove_the_proposer)
    assert _membership_and_state(net, OWNER) == before

    for _type, verdict in net.deliver(OWNER, to=MANAGER):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    assert _membership_and_state(net, OWNER) == before

    net.replay_ledger(OWNER)

    after = _membership_and_state(net, OWNER)
    assert after["removed"] == {PROPOSER}
    assert after["rm"][OWNER] is RM.RECEIVED
    assert after == _membership_and_state(net, MANAGER)
    assert (
        case_file_differences(
            net.stores[MANAGER], net.stores[OWNER], net.case_id
        )
        == []
    )


@pytest.mark.spec("CLP-04-006")
def test_a_replica_equals_its_rebuild_from_the_ledger_alone() -> None:
    """The bystander's replica is sent its peers' assertions directly and
    holds a participant record that no entry carries.  After the
    CASE_MANAGER's ledger is applied, its membership and case state equal
    those of a replica built in an empty store from the ledger alone, and
    its roster does not name the stray record."""
    net = owner_network(
        "https://example.org/cases/sole-writer-rebuild", EM.NONE
    )
    stray_actor = "https://example.org/users/stray"
    stray_record = make(
        CaseParticipant,
        id_=f"{net.case_id}/participants/stray",
        attributed_to=stray_actor,
        context=net.case_id,
    )
    net.stores[BYSTANDER].save(stray_record)
    for activity in (
        net.pxa_report(OWNER, CS_pxa.Pxa, to=[MANAGER, BYSTANDER]),
        rm_engage_case_activity(
            net.case(OWNER),
            actor=OWNER,
            to=[MANAGER, BYSTANDER],
            at=authored_at(),
        ),
    ):
        body = net.delivered_body(_body(activity))
        assert net.receive(BYSTANDER, body).disposition is (
            HandlerDisposition.REFUSED
        )
        assert net.receive(MANAGER, body).disposition is (
            HandlerDisposition.APPLIED
        )
    net.replay_ledger(BYSTANDER)

    seed = net.rebuild_seed
    assert seed is not None
    rebuilt = rebuild_from_ledger(
        net.stores[MANAGER], net.case_id, as_actor=BYSTANDER, seed=seed
    )
    try:
        assert (
            case_file_differences(rebuilt, net.stores[BYSTANDER], net.case_id)
            == []
        )
        live = net.case(BYSTANDER)
        assert stray_actor not in live.actor_participant_index
        assert stray_record.id_ not in {
            str(p) for p in live.actor_participant_index.values()
        }
        assert net.rm(BYSTANDER, OWNER) == RM.ACCEPTED
        assert live.current_status.pxa.state == CS_pxa.Pxa
    finally:
        rebuilt.close()
