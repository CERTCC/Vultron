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
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.note import VultronNote
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.core.sync_helpers import ledger_tail_position
from vultron.core.use_cases.triggers._base import SvcBTTriggerBase
from vultron.core.use_cases.triggers.case import (
    SvcAddParticipantStatusUseCase,
    SvcAddReportToCaseUseCase,
    SvcRemoveParticipantUseCase,
    SvcSetStubSummaryUseCase,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcProposeEmbargoRevisionUseCase,
    SvcTerminateEmbargoUseCase,
)
from vultron.core.use_cases.triggers.note import SvcAddNoteToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AddNoteToCaseTriggerRequest,
    AddParticipantStatusTriggerRequest,
    AddReportToCaseTriggerRequest,
    ProposeEmbargoRevisionTriggerRequest,
    RemoveParticipantTriggerRequest,
    SetStubSummaryTriggerRequest,
    TerminateEmbargoTriggerRequest,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork

_ADDRESS_FIELDS = ("to", "cc", "bto", "bcc")

#: The trigger an Owner runs against its own store, built from that store.
type OwnerTrigger = Callable[[SqliteDataLayer, str], SvcBTTriggerBase[Any]]

_NOTE_WRITES_OWN_COPY = (
    "PCR-03-002: the Case Owner's add-note trigger attaches the note to its"
    " own copy of the case before the CASE_MANAGER records it. Tracked by"
    " #7055."
)
_STUB_SUMMARY_WRITES_OWN_COPY = (
    "PCR-03-002: the Case Owner's demo set-stub-summary trigger saves the"
    " summary on its own copy of the case and sends nothing. Tracked by"
    " #7055."
)


def _network(case_id: str) -> LedgerNetwork:
    """A network whose Owner store holds the Owner's own actor record.

    A trigger reads its executing actor from its own store; the network
    seeds only the replicated case file there.
    """
    net = LedgerNetwork(case_id)
    net.stores[OWNER].save(make(as_Service, id_=OWNER, name="Case Owner"))
    return net


def _ports(dl: SqliteDataLayer) -> dict[str, Any]:
    return {
        "trigger_activity": TriggerActivityAdapter(dl),
        "sync_port": SyncActivityAdapter(dl),
        "wire_render_port": As2WireRenderAdapter(),
        "clock": SystemClock(),
    }


def _add_note(dl: SqliteDataLayer, case_id: str) -> SvcAddNoteToCaseUseCase:
    return SvcAddNoteToCaseUseCase(
        dl,
        AddNoteToCaseTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            note_name="Workaround",
            note_content="Is a workaround available?",
        ),
        trigger_activity=TriggerActivityAdapter(dl),
        clock=SystemClock(),
    )


def _add_status(
    dl: SqliteDataLayer, case_id: str
) -> SvcAddParticipantStatusUseCase:
    return SvcAddParticipantStatusUseCase(
        dl,
        AddParticipantStatusTriggerRequest(
            actor_id=OWNER, case_id=case_id, rm_state=RM.RECEIVED
        ),
        trigger_activity=TriggerActivityAdapter(dl),
        clock=SystemClock(),
    )


def _add_report(
    dl: SqliteDataLayer, case_id: str
) -> SvcAddReportToCaseUseCase:
    report = make(
        as_VulnerabilityReport,
        name="Second report",
        content="Another path to the same flaw",
        attributed_to=OWNER,
    )
    dl.save(report)
    return SvcAddReportToCaseUseCase(
        dl,
        AddReportToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, report_id=report.id_
        ),
        **_ports(dl),
    )


def _remove_participant(
    dl: SqliteDataLayer, case_id: str
) -> SvcRemoveParticipantUseCase:
    return SvcRemoveParticipantUseCase(
        dl,
        RemoveParticipantTriggerRequest(
            actor_id=OWNER, case_id=case_id, participant_actor_id=BYSTANDER
        ),
        **_ports(dl),
    )


def _revise_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcProposeEmbargoRevisionUseCase:
    return SvcProposeEmbargoRevisionUseCase(
        dl,
        ProposeEmbargoRevisionTriggerRequest(
            actor_id=OWNER, case_id=case_id, end_time=days_from_now(30)
        ),
        **_ports(dl),
    )


def _terminate_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcTerminateEmbargoUseCase:
    return SvcTerminateEmbargoUseCase(
        dl,
        TerminateEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **_ports(dl),
    )


def _set_stub_summary(
    dl: SqliteDataLayer, case_id: str
) -> SvcSetStubSummaryUseCase:
    return SvcSetStubSummaryUseCase(
        dl,
        SetStubSummaryTriggerRequest(
            actor_id=OWNER, case_id=case_id, stub_summary="A flaw in a widget"
        ),
        **_ports(dl),
    )


def _case_file(dl: SqliteDataLayer, case_id: str) -> dict[str, Any]:
    """The case and every record it names in *dl*, as stored."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    named = [
        case_id,
        *(str(p) for p in case.actor_participant_index.values()),
        *(entry.id_ for entry in case.embargo_register),
        *(str(_as_id(n)) for n in case.notes),
        *(str(_as_id(r)) for r in case.vulnerability_reports),
    ]
    records = {record_id: dl.read(record_id) for record_id in named}
    return {
        record_id: record.model_dump(mode="json")
        for record_id, record in records.items()
        if record is not None
    }


def _addresses(body: dict[str, Any]) -> set[str]:
    """Every actor id any addressing field of *body* names."""
    named: set[str] = set()
    for field in _ADDRESS_FIELDS:
        value = body.get(field)
        for item in value if isinstance(value, list) else [value]:
            if item is not None:
                named.add(
                    str(item.get("id") if isinstance(item, dict) else item)
                )
    return named


def _new_bodies(dl: SqliteDataLayer, before: set[str]) -> list[dict[str, Any]]:
    """The sealed bodies of the outbox items *dl* queued since *before*."""
    bodies = []
    for activity_id in dl.outbox_list():
        if activity_id in before:
            continue
        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None, f"'{activity_id}' was never sealed"
        bodies.append(body)
    return bodies


@pytest.mark.spec("PCR-03-002")
@pytest.mark.parametrize(
    "trigger",
    [
        pytest.param(
            _add_note,
            id="note",
            marks=pytest.mark.xfail(strict=True, reason=_NOTE_WRITES_OWN_COPY),
        ),
        pytest.param(_add_status, id="participant-status"),
        pytest.param(_add_report, id="add-report"),
        pytest.param(_remove_participant, id="remove-participant"),
        pytest.param(_revise_embargo, id="revise-embargo"),
        pytest.param(_terminate_embargo, id="terminate-embargo"),
        pytest.param(
            _set_stub_summary,
            id="stub-summary",
            marks=pytest.mark.xfail(
                strict=True,
                reason=_STUB_SUMMARY_WRITES_OWN_COPY,
            ),
        ),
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
    net = _network("https://example.org/cases/owner-asks-the-manager")
    dl = net.stores[OWNER]
    before = _case_file(dl, net.case_id)
    queued_before = set(dl.outbox_list())

    run_in_act(trigger(dl, net.case_id))

    assert _case_file(dl, net.case_id) == before
    sent = _new_bodies(dl, queued_before)
    assert sent, "the trigger sent the CASE_MANAGER nothing to record"
    assert all(_addresses(body) == {MANAGER} for body in sent), [
        _addresses(body) for body in sent
    ]


def _owner_note_reaches_the_case_manager(net: LedgerNetwork) -> str:
    """Run the Owner's note trigger and deliver what it sent; return the
    note's id."""
    dl = net.stores[OWNER]
    queued_before = set(dl.outbox_list())
    result = run_in_act(_add_note(dl, net.case_id))
    sent = _new_bodies(dl, queued_before)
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
    net = _network("https://example.org/cases/peer-learns-from-the-ledger")
    owner_dl = net.stores[OWNER]
    queued_before = set(owner_dl.outbox_list())

    note_id = _owner_note_reaches_the_case_manager(net)

    owner_sent = _new_bodies(owner_dl, queued_before)
    assert [_addresses(body) for body in owner_sent] == [{MANAGER}]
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
    net = _network("https://example.org/cases/manager-sends-context")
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
    sent = _new_bodies(manager_dl, queued_before)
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
    net = _network("https://example.org/cases/carry-what-was-never-sent")
    bystander_dl = net.stores[BYSTANDER]
    manager_dl = net.stores[MANAGER]
    queued_before = set(manager_dl.outbox_list())

    note_id = _owner_note_reaches_the_case_manager(net)

    to_bystander = [
        body
        for body in _new_bodies(manager_dl, queued_before)
        if BYSTANDER in _addresses(body)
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
