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

"""Rebuild a case from its CASE_MANAGER's ledger alone (CLP-07-013, CM-23-016).

Two replicas at the same ledger position hold the same case file, and a
replica infers nothing (ADR-0124).  So a store that starts empty and is handed
every entry the CASE_MANAGER committed, through the same inbox route a replica
uses, must end holding the CASE_MANAGER's participant records (consent rows
and statuses included), case statuses and embargo register (#4294 AC-5,
#4295 AC-3).

:func:`rebuild_from_ledger` builds that store and :func:`case_file_differences`
compares it with the CASE_MANAGER's; :func:`assert_rebuilds_from_ledger` does
both.  The demo tests and the per-actor-store integration tests call it on
every case their scenarios leave behind.

No replica slot creates the case itself: a replica is seeded with it
(SYNC-15-005).  So the rebuild seeds the empty store with what the ledger
already carries in full: for a ledger that starts at the case's creation, the
records its creation entries carry (CLP-07-013, #4440); for a test network
whose ledger starts on a case built outside it, the case as it stood before
the first entry was committed.  Every later write comes from an entry.
"""

import json
import uuid
from collections.abc import Iterable, Mapping
from typing import Any, cast

from test.support.act_runner import run_in_act
from test.support.ledger import (
    assert_case_at_chain_tail,
    case_snapshot_position_violations,
    ledger_entries,
)
from test.support.objects import authored_at, with_times
from test.support.received import received_event
from test.support.signatures import signature_of
from test.support.signing import signed_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.inbox_replay_adapter import InboxReplayAdapter
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.inbox_holding import InboxHolding
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models._helpers import _as_id
from vultron.core.models._helpers.inbound import without_proofs
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.base import VultronEvent
from vultron.core.models.pending_assertion import registry as pending_assertion
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.services.sender_sequence_order import (
    queue_due_sender_sequence_replays,
)
from vultron.semantic_registry import use_case_map
from vultron.wire.as2.factories import add_log_entry_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry,
)

#: The record each creation entry carries, and where in its snapshot.
_CREATION_RECORDS: Mapping[str, tuple[str, type[CoreObject]]] = {
    "create_case": ("object", VulnerabilityCase),
    "add_report_to_case": ("object", VulnerabilityReport),
    "add_case_participant_to_case": ("object", CaseParticipant),
    "add_case_status_to_case": ("object", CaseStatus),
}

#: Creation entries the replay stores rather than the seed, so a rebuild
#: drives each one through its replica slot (``ApplyCreatedEmbargoFromLedgerNode``
#: for ``create_embargo_event``, #5122).  A participant status entry names its
#: participant's status history, not the record (ADR-0204): the record comes
#: from its ``add_case_participant_to_case`` entry and the replay appends the status.
_REPLAYED_CREATION_ENTRIES: frozenset[str] = frozenset(
    {"create_embargo_event", "add_participant_status_to_participant"}
)


def run_use_case(
    dl: SqliteDataLayer,
    event: VultronEvent,
    *,
    without: frozenset[str] = frozenset(),
) -> HandlerResult:
    """Run the use case for an extracted *event* against *dl*.

    It is composed with the ports it accepts, as the inbox composes it, minus
    the ones named in *without*.  Then delivers each held ``Add`` the
    run replayed through the receiver's own inbox (SYNC-14-009), oldest
    first, as the inbox loop does after a delivery.  Each run first queues
    the held activities it made due, as the inbox's dispatch does
    (``queue_due_held_activities``, SYNC-21-008).  Returns the first
    delivery's own verdict.
    """
    use_case = use_case_map()[event.semantic_type]
    offered: dict[str, Any] = {
        "sync_port": SyncActivityAdapter(cast(Any, dl)),
        "trigger_activity": TriggerActivityAdapter(cast(Any, dl)),
        "wire_render_port": As2WireRenderAdapter(),
        "inbox_replay": InboxReplayAdapter(cast(Any, dl)),
    }
    accepted = signature_of(use_case).parameters
    ports = {
        k: v for k, v in offered.items() if k in accepted and k not in without
    }
    verdict = run_in_act(use_case(dl, event, **ports))
    replay_inbox(dl, event.receiving_actor_id, without=without)
    return verdict


def replay_inbox(
    dl: SqliteDataLayer,
    receiving_actor_id: str | None,
    *,
    without: frozenset[str] = frozenset(),
) -> None:
    """Replay what *dl*'s inbox queue holds, oldest first, as the inbox does.

    First queues the held activities now due for their replay, as the
    inbox's dispatch does (``queue_due_held_activities``, SYNC-21-008); each
    replay is run as a delivery of its own (:func:`run_use_case`).
    """
    queue_due_sender_sequence_replays(dl, InboxReplayAdapter(cast(Any, dl)))
    while (queued_id := dl.inbox_pop()) is not None:
        replayed = received_event(
            cast(
                as_Activity,
                InboxHolding(dl).rehydrate_deferred(queued_id),
            ),
            receiving_actor_id=receiving_actor_id,
        )
        run_use_case(dl, replayed, without=without)


def receive_into(
    dl: SqliteDataLayer, body: dict[str, Any], receiver: str
) -> HandlerResult:
    """Route the delivered *body* into *receiver*'s store as the inbox does.

    *body* is routed as given, so it carries whatever proof its caller gave
    it (SIG-01-001).
    """
    return run_use_case(
        dl, received_event(parse_activity(body), receiving_actor_id=receiver)
    )


def case_naming_its_records(case: VulnerabilityCase) -> VulnerabilityCase:
    """*case* with each record it carries inline named by id.

    The genesis entry is the delivered ``Create``, which carries the case's
    participants, reports and active embargo inline (ADR-0157).  Each of them
    is also carried by an entry of its own, which the rebuild copies it from,
    so the seeded case only names them.  The register holds each embargo
    whole, with its status (ADR-0202), so it is kept as carried.
    """
    return case.model_copy(
        update={
            "case_participants": [
                str(_as_id(p)) for p in case.case_participants
            ],
            "vulnerability_reports": [
                str(_as_id(r)) for r in case.vulnerability_reports
            ],
        }
    )


def _without_proofs(carried: object) -> object:
    """*carried* as the parse edge reads it: each object's proof set aside."""
    return without_proofs(carried) if isinstance(carried, dict) else carried


def creation_records(entries: Iterable[CaseLedgerEntry]) -> list[CoreObject]:
    """The records a ledger's leading creation entries carry, latest copy each.

    Read from the entries' snapshots alone, as a replica's copy is: a later
    entry carrying the same record replaces the earlier copy.  A creation
    entry in ``_REPLAYED_CREATION_ENTRIES`` seeds nothing; its record
    reaches the replica when the entry is replayed.
    """
    records: dict[str, CoreObject] = {}
    for entry in entries:
        if str(entry.semantic_type) in _REPLAYED_CREATION_ENTRIES:
            continue
        carried = _CREATION_RECORDS.get(str(entry.semantic_type))
        if carried is None:
            break
        key, cls = carried
        record = cls.model_validate(
            with_times(cls, _without_proofs(entry.payload_snapshot[key]))
        )
        if isinstance(record, VulnerabilityCase):
            record = case_naming_its_records(record)
        records[record.id_] = record
    return list(records.values())


def _fresh_store(actor_id: str) -> SqliteDataLayer:
    """An empty in-memory store no other store in the process shares."""
    name = f"rebuild-{uuid.uuid4().hex}"
    return SqliteDataLayer(
        f"sqlite:///file:{name}?mode=memory&cache=shared&uri=true",
        actor_id=actor_id,
    )


def _case(dl: SqliteDataLayer, case_id: str) -> VulnerabilityCase:
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase), f"no case '{case_id}'"
    return case


def rebuild_from_ledger(
    manager_dl: SqliteDataLayer,
    case_id: str,
    *,
    as_actor: str,
    seed: Iterable[CoreObject] | None = None,
) -> SqliteDataLayer:
    """Replay the CASE_MANAGER's whole ledger for *case_id* into an empty store.

    The store belongs to *as_actor*, a participant that is not the
    CASE_MANAGER.  It is seeded with *seed* when given (a ledger that starts on
    a case built outside it), otherwise with :func:`creation_records`.  Every
    entry is then delivered as the CASE_MANAGER's ``Add(CaseLedgerEntry)``
    and must be applied; an entry the replica defers or refuses fails the
    rebuild, naming the entry.
    """
    entries = ledger_entries(manager_dl, case_id)
    assert entries, f"the CASE_MANAGER holds no ledger for '{case_id}'"
    manager_id = resolve_case_manager_id(
        _case(manager_dl, case_id), manager_dl
    )
    assert manager_id is not None, f"'{case_id}' names no CASE_MANAGER"
    assert as_actor != manager_id, "a rebuild runs on a replica"
    replica = _fresh_store(as_actor)
    for record in creation_records(entries) if seed is None else seed:
        replica.create(record.model_copy(deep=True))
    # The pending-assertion store is per actor and process-wide; the rebuild
    # gets its own, so it neither reads nor changes the live store's.
    registries: list[dict[str, Any]] = [pending_assertion._STORES]
    held = [registry.pop(as_actor, None) for registry in registries]
    try:
        _replay(replica, entries, manager_id=manager_id, as_actor=as_actor)
    finally:
        for registry, live in zip(registries, held, strict=True):
            registry.pop(as_actor, None)
            if live is not None:
                registry[as_actor] = live
    return replica


def announcement_body(
    entry: CaseLedgerEntry, *, manager_id: str, to: str
) -> dict[str, Any]:
    """A fresh ``Add`` of *entry* from *manager_id* to *to*, as a replay
    sends it: built here, not read from an outbox, so signed here
    (SIG-01-001)."""
    wire_entry = as_CaseLedgerEntry.model_validate(
        with_times(as_CaseLedgerEntry, entry.model_dump(mode="json"))
    )
    announce = add_log_entry_activity(
        entry=wire_entry, actor=manager_id, to=[to], at=authored_at()
    )
    return signed_body(json.loads(dump_outbound_body(announce)))


def _replay(
    replica: SqliteDataLayer,
    entries: list[CaseLedgerEntry],
    *,
    manager_id: str,
    as_actor: str,
) -> None:
    """Deliver each entry as the CASE_MANAGER's announcement; each applies."""
    for entry in entries:
        body = announcement_body(entry, manager_id=manager_id, to=as_actor)
        verdict = receive_into(replica, body, as_actor)
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            f"rebuild of '{entry.context}' as '{as_actor}': entry"
            f" {entry.log_index} ({entry.semantic_type}) was"
            f" {verdict.disposition.value}: {verdict.reason}"
        )


def register_rows(case: VulnerabilityCase) -> list[dict[str, Any]]:
    """The embargo register, as compared: whole, each termination's reason
    and cause included (EMB-13-005)."""
    return [entry.model_dump(mode="json") for entry in case.embargo_register]


def _participant(record: CaseParticipant) -> dict[str, Any]:
    """A participant record, as compared: whole, consent rows and every
    status included, ids and times too (CM-23-016)."""
    return record.model_dump(mode="json")


def _case_statuses(case: VulnerabilityCase) -> list[Any]:
    """The case's statuses, as compared: whole, ids and times too."""
    return [
        status.model_dump(mode="json")
        if isinstance(status, CaseStatus)
        else str(status)
        for status in case.case_statuses
    ]


def _embargo_differences(
    manager_dl: SqliteDataLayer,
    replica_dl: SqliteDataLayer,
    manager: VulnerabilityCase,
) -> list[str]:
    """Each ``EmbargoEvent`` the register names that the replica lacks or
    holds differently: compared whole, its times included, since a replica's
    own embargo decisions read them (CLP-07-013, #5122)."""
    found: list[str] = []
    for embargo_id in (entry.id_ for entry in manager.embargo_register):
        held = manager_dl.read(embargo_id)
        copied = replica_dl.read(embargo_id)
        if not isinstance(held, EmbargoEvent):
            # A test network may register an embargo it never stored (the
            # revision fixtures of test_embargo_termination_copy.py); the
            # replica then has nothing to copy either.
            if isinstance(copied, EmbargoEvent):
                found.append(
                    f"embargo '{embargo_id}' held by the replica only"
                )
            continue
        if not isinstance(copied, EmbargoEvent):
            found.append(f"embargo '{embargo_id}' missing")
            continue
        want, got = (
            held.model_dump(mode="json"),
            copied.model_dump(mode="json"),
        )
        found.extend(
            f"embargo '{embargo_id}' {field}: {got.get(field)!r}"
            f" != {want[field]!r}"
            for field in want
            if got.get(field) != want[field]
        )
    return found


def case_file_differences(
    manager_dl: SqliteDataLayer, replica_dl: SqliteDataLayer, case_id: str
) -> list[str]:
    """Every way *replica_dl*'s case file differs from the CASE_MANAGER's.

    Compares the roster, each participant record whole (its consent rows and
    statuses included), the case statuses, the embargo register and each
    ``EmbargoEvent`` it names, whole.  Empty
    when they are equal.
    """
    manager, replica = _case(manager_dl, case_id), _case(replica_dl, case_id)
    found: list[str] = []
    if replica.actor_participant_index != manager.actor_participant_index:
        found.append(
            f"roster: {replica.actor_participant_index}"
            f" != {manager.actor_participant_index}"
        )
    for participant_id in map(str, manager.actor_participant_index.values()):
        held = manager_dl.read(participant_id)
        copied = replica_dl.read(participant_id)
        assert isinstance(held, CaseParticipant), participant_id
        if not isinstance(copied, CaseParticipant):
            found.append(f"participant '{participant_id}' missing")
            continue
        want, got = _participant(held), _participant(copied)
        found.extend(
            f"participant '{participant_id}' {field}: {got.get(field)!r}"
            f" != {want[field]!r}"
            for field in want
            if got.get(field) != want[field]
        )
    want_cs, got_cs = _case_statuses(manager), _case_statuses(replica)
    if got_cs != want_cs:
        found.append(f"case statuses: {got_cs} != {want_cs}")
    want_register, got_register = (
        register_rows(manager),
        register_rows(replica),
    )
    if got_register != want_register:
        found.append(f"embargo register: {got_register} != {want_register}")
    found.extend(_embargo_differences(manager_dl, replica_dl, manager))
    if replica.ledger_position != manager.ledger_position:
        found.append(
            f"ledger position: {replica.ledger_position}"
            f" != {manager.ledger_position}"
        )
    return found


def replica_actor(manager_dl: SqliteDataLayer, case_id: str) -> str | None:
    """The first participant, in roster order, that is not the CASE_MANAGER.

    ``None`` when the CASE_MANAGER is the case's only participant: nothing
    replicates such a case.
    """
    case = _case(manager_dl, case_id)
    manager_id = resolve_case_manager_id(case, manager_dl)
    return next(
        (
            str(actor)
            for actor in case.actor_participant_index
            if str(actor) != manager_id
        ),
        None,
    )


def assert_rebuilds_from_ledger(
    manager_dl: SqliteDataLayer,
    case_id: str,
    *,
    as_actor: str | None = None,
    seed: Iterable[CoreObject] | None = None,
) -> None:
    """Rebuild *case_id* from its ledger and assert it equals the CASE_MANAGER's.

    *as_actor* defaults to :func:`replica_actor`.
    """
    if as_actor is None:
        as_actor = replica_actor(manager_dl, case_id)
    assert as_actor is not None, f"'{case_id}' has no participant to rebuild"
    # The CASE_MANAGER's case names its chain tail, and no entry carries the
    # case at a position it may not name (SYNC-16-005).
    assert_case_at_chain_tail(manager_dl, case_id)
    manager_id = resolve_case_manager_id(
        _case(manager_dl, case_id), manager_dl
    )
    violations = case_snapshot_position_violations(
        ledger_entries(manager_dl, case_id), str(manager_id)
    )
    assert not violations, "\n".join(violations)
    replica = rebuild_from_ledger(
        manager_dl, case_id, as_actor=as_actor, seed=seed
    )
    try:
        # So does the replica's, once it stores the whole chain.
        assert_case_at_chain_tail(replica, case_id)
        differences = case_file_differences(manager_dl, replica, case_id)
    finally:
        replica.close()
    assert not differences, (
        f"'{case_id}' rebuilt from its ledger differs from the CASE_MANAGER's:\n"
        + "\n".join(differences)
    )
