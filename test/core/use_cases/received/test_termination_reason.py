"""Whether a received termination ``Update`` ended at the end time (#4293).

ADR-0203: end time reached is a cause like the others, carried on the
termination of the embargo the ``Update(EmbargoEvent{status: TERMINATED})``
carries; no separate ``END_TIME_REACHED``/``EARLY`` what travels in
``content``, and ``content`` is not read.  The receiver
records the cause on the ``TERMINATED`` register entry, and refuses an
``END_TIME_REACHED`` published before the embargo's end time — at the
CASE_MANAGER before the commit, at a replica on replay.  The other cause
kinds are covered in ``test_termination_cause.py`` (EMB-13-005).
"""

import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, cast

import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.clock_decisions import run_end_time_check
from test.support.embargo_register import activate, write_consent_rows
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.embargo.nodes import ApplyEmbargoTeardownNode
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    EndTimeReachedCause,
    OtherCause,
    ThreatSignal,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.embargo import (
    TerminateEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.em import EM
from vultron.core.use_cases.received.embargo import (
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import terminate_embargo_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from .conftest import make_embargo_case_with_actor

OWNER = "https://example.org/users/owner"


def _case_with_embargo(
    case_id: str, *, ended: bool
) -> tuple[SqliteDataLayer, VulnerabilityCase, EmbargoEvent]:
    """The CASE_MANAGER's store, its embargo in force; *ended* puts the end
    time an hour in the past."""
    dl, _, case, embargo = make_embargo_case_with_actor(
        case_id, OWNER, case_manager_actor_id=OWNER
    )
    if ended:
        embargo = make(
            as_EmbargoEvent,
            id_=embargo.id_,
            context=case_id,
            end_time=now_utc() - timedelta(hours=1),
        )
        dl.save(embargo)
    stored = cast(VulnerabilityCase, dl.read(case.id_))
    activate(stored, embargo)
    dl.save(stored)
    # Every participant holds a row for every register entry (ADR-0122).
    write_consent_rows(dl, stored)
    return dl, stored, embargo


def _receive(
    dl: SqliteDataLayer, event: TerminateEmbargoOnCaseReceivedEvent
) -> HandlerResult:
    return run_in_act(
        TerminateEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )


def _ledger(dl: SqliteDataLayer, case_id: str) -> list[CaseLedgerEntry]:
    return [
        cast(CaseLedgerEntry, obj)
        for obj in dl.list_objects("CaseLedgerEntry")
        if cast(CaseLedgerEntry, obj).context == case_id
    ]


# ---------------------------------------------------------------------------
# AC-1: the parse edge
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-13-004")
@pytest.mark.parametrize("content", ["END_TIME_REACHED", "EARLY", "early"])
@pytest.mark.spec("EMB-13-009")
def test_parse_edge_reads_no_termination_reason_from_content(
    make_payload: Callable[..., Any], content: str
) -> None:
    """``content`` carries no what: an ``Update`` naming ``OTHER`` ends the
    embargo early, whatever its ``content`` says (ADR-0203)."""
    _dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-parse", ended=False
    )
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )
    # Model a sender that still writes the retired what in ``content``.
    stale = activity.model_copy(update={"content": content})

    event = make_payload(stale)

    assert event.stated_termination.cause == OtherCause()


@pytest.mark.spec("CS-08-001")
def test_parse_edge_refuses_a_termination_with_a_blank_content() -> None:
    """A blank ``content`` is refused as blank, as on any activity.

    ``model_copy`` cannot model this sender: a blank never reaches the
    extractor, because ``parse_activity`` refuses it (VM-07-005), so the body
    is tampered as JSON and parsed.
    """
    _dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-parse-blank", ended=False
    )
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )
    body = json.loads(
        activity.model_dump_json(by_alias=True, exclude_none=True)
    )
    body["content"] = ""

    with pytest.raises(VultronParseValidationError, match="non-empty string"):
        parse_activity(body)


@pytest.mark.spec("EMB-13-004")
@pytest.mark.parametrize(
    "cause",
    [EndTimeReachedCause(), OtherCause()],
    ids=["end-time", "other"],
)
def test_parse_edge_promotes_the_end_time_cause_onto_the_event(
    make_payload: Callable[..., Any], cause: EndTimeReachedCause | OtherCause
) -> None:
    _dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-promote", ended=False
    )
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination(cause=cause),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )

    event = make_payload(activity)

    assert event.stated_termination.cause == cause
    # Human-readable; the protocol ignores it.
    assert event.stated_termination.summary
    assert activity.content is None


# ---------------------------------------------------------------------------
# AC-2: the received termination records its cause
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-13-004")
@pytest.mark.spec("EMB-13-010")
def test_case_manager_records_an_early_termination_as_early(
    make_payload: Callable[..., Any],
) -> None:
    dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-early", ended=False
    )
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )

    result = _receive(
        dl, make_payload(activity, receiving_actor_id=OWNER, at=dl)
    )

    assert result.disposition is HandlerDisposition.APPLIED
    ended = cast(VulnerabilityCase, dl.read(case.id_))
    assert ended.em_state is EM.EXITED
    # Stored as the owner's Update states it, naming it (EMB-13-010).
    assert ended.embargo_termination == EmbargoTermination.other().stated(
        activity.id_
    )


@pytest.mark.spec("EMB-13-003")
def test_case_manager_records_an_end_time_termination_after_the_end_time(
    make_payload: Callable[..., Any],
) -> None:
    dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-end", ended=True
    )
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination(cause=EndTimeReachedCause()),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )

    result = _receive(
        dl, make_payload(activity, receiving_actor_id=OWNER, at=dl)
    )

    assert result.disposition is HandlerDisposition.APPLIED
    ended = cast(VulnerabilityCase, dl.read(case.id_))
    recorded = ended.embargo_termination
    assert recorded is not None
    assert recorded.cause == EndTimeReachedCause()
    # Past the end time, the CASE_MANAGER's own end-time check ends the
    # embargo first, so its termination names the CASE_MANAGER's Update.
    # The received Update is ledgered too, as the owner's own message
    # (EMB-13-003); the termination names the other one.
    (own,) = [
        e
        for e in _ledger(dl, case.id_)
        if e.semantic_type == MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value
        and e.log_object_id != activity.id_
    ]
    assert recorded.caused_by == own.log_object_id


@pytest.mark.spec("EMB-13-003")
@pytest.mark.spec("EMB-13-008")
def test_case_manager_refuses_an_end_time_termination_before_the_end_time(
    make_payload: Callable[..., Any],
) -> None:
    dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-too-early", ended=False
    )
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination(cause=EndTimeReachedCause()),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )

    result = _receive(
        dl, make_payload(activity, receiving_actor_id=OWNER, at=dl)
    )

    assert result.disposition is HandlerDisposition.REFUSED
    kept = cast(VulnerabilityCase, dl.read(case.id_))
    assert kept.em_state is EM.ACTIVE
    # Refused before the commit (CLP-10-006): nothing is ledgered.
    assert _ledger(dl, case.id_) == []


@pytest.mark.spec("EMB-13-003")
@pytest.mark.spec("EMB-13-008")
@pytest.mark.spec("CM-31-042")
def test_case_manager_judges_an_end_time_termination_by_the_embargo_in_force(
    make_payload: Callable[..., Any],
) -> None:
    """At the CASE_MANAGER, an expired embargo that is not in force does not
    make an ``END_TIME_REACHED`` timely: only a paused replica adopts the
    revision an ``Update`` names, so only it judges by that revision (#5900).
    """
    dl, case, _embargo = _case_with_embargo(
        "https://example.org/cases/tr-not-in-force", ended=False
    )
    expired = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo_events/expired",
        context=case.id_,
        end_time=now_utc() - timedelta(hours=1),
    )
    activity = terminate_embargo_activity(
        expired,
        EmbargoTermination(cause=EndTimeReachedCause()),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )

    result = _receive(
        dl, make_payload(activity, receiving_actor_id=OWNER, at=dl)
    )

    assert result.disposition is HandlerDisposition.REFUSED
    kept = cast(VulnerabilityCase, dl.read(case.id_))
    assert kept.em_state is EM.ACTIVE
    assert _ledger(dl, case.id_) == []


# ---------------------------------------------------------------------------
# AC-2: a replica's replay learns the cause
# ---------------------------------------------------------------------------

#: The cause an end-time entry carries.
_END_TIME_CAUSE = {"kind": "END_TIME_REACHED"}


#: The id of the termination ``Update`` each replayed entry records.
def _update_id(case_id: str) -> str:
    return f"{case_id}/activities/terminate"


def _teardown_entry(case_id: str, cause: object, published: datetime) -> dict:
    """A termination ``Update`` entry; *cause* ``None`` carries none."""
    embargo: dict = {
        "id": f"{case_id}/embargo_events/e1",
        "type": "EmbargoEvent",
        "status": "TERMINATED",
    }
    if cause is not None:
        embargo["termination"] = {"cause": cause}
    return {
        "id": _update_id(case_id),
        "type": "Update",
        "object": embargo,
        "published": published.isoformat(),
        "context": case_id,
    }


def _replay(dl: SqliteDataLayer, case_id: str, snapshot: dict) -> Status:
    entry = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=case_id,
            log_index=0,
            object_id=_update_id(case_id),
            semantic_type="terminate_embargo_on_case",
            payload_snapshot=snapshot,
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )
    node = ApplyEmbargoTeardownNode()
    node.datalayer = dl
    node.actor_id = OWNER
    node.activity = type("Carrier", (), {"log_entry": entry})()
    return node.update()


@pytest.mark.spec("EMB-13-003")
def test_replica_replay_records_the_end_time_the_update_carries() -> None:
    dl, case, _ = _case_with_embargo(
        "https://example.org/cases/tr-replica", ended=True
    )

    status = _replay(
        dl,
        case.id_,
        _teardown_entry(case.id_, _END_TIME_CAUSE, now_utc()),
    )

    assert status == Status.SUCCESS
    ended = cast(VulnerabilityCase, dl.read(case.id_))
    # The replica names the ledgered Update as causedBy, as the
    # CASE_MANAGER does (EMB-13-010).
    assert ended.embargo_termination == (
        EmbargoTermination.end_time_reached().ledgered(_update_id(case.id_))
    )


@pytest.mark.spec("EMB-13-003")
@pytest.mark.spec("EMB-13-008")
def test_replica_replay_refuses_an_end_time_entry_before_the_end_time() -> (
    None
):
    dl, case, _ = _case_with_embargo(
        "https://example.org/cases/tr-replica-early", ended=False
    )

    status = _replay(
        dl,
        case.id_,
        _teardown_entry(case.id_, _END_TIME_CAUSE, now_utc()),
    )

    assert status == Status.FAILURE
    assert cast(VulnerabilityCase, dl.read(case.id_)).em_state is EM.ACTIVE


@pytest.mark.spec("EMB-13-011")
@pytest.mark.spec("EMB-13-012")
def test_replica_replay_refuses_an_entry_with_no_termination() -> None:
    """Every termination ``Update`` names its cause (ADR-0203): an entry
    whose embargo carries no termination is refused, never read as
    ``OTHER``."""
    dl, case, _ = _case_with_embargo(
        "https://example.org/cases/tr-replica-early-end", ended=False
    )

    status = _replay(dl, case.id_, _teardown_entry(case.id_, None, now_utc()))

    assert status == Status.FAILURE
    kept = cast(VulnerabilityCase, dl.read(case.id_))
    assert kept.em_state is EM.ACTIVE
    assert kept.embargo_termination is None


@pytest.mark.spec("EMB-13-005")
@pytest.mark.spec("EMB-13-016")
def test_replica_replay_copies_the_cause_the_entry_carries() -> None:
    """The replica records the entry's termination as stated; its own case
    reads ``pxa``, which names no signal."""
    dl, case, _ = _case_with_embargo(
        "https://example.org/cases/tr-replica-cause", ended=False
    )
    snapshot = _teardown_entry(
        case.id_, {"kind": "THREAT_SIGNAL", "signals": ["X"]}, now_utc()
    )

    status = _replay(dl, case.id_, snapshot)

    assert status == Status.SUCCESS
    ended = cast(VulnerabilityCase, dl.read(case.id_))
    assert ended.embargo_termination == EmbargoTermination.threat(
        [ThreatSignal.X]
    ).ledgered(_update_id(case.id_))


@pytest.mark.spec("EMB-13-005")
@pytest.mark.parametrize(
    "cause",
    [
        {"kind": "LEAK"},
        {"kind": "FIX_READY"},
        "FIX_DEPLOYED",
        "END_TIME_REACHED",
    ],
    ids=["unknown-kind", "missing-detail", "not-an-object", "bare-end-time"],
)
def test_replica_replay_refuses_an_entry_with_a_bad_cause(
    cause: object,
) -> None:
    """A malformed cause is refused: nothing is applied, so the entry is not
    persisted, and its redelivery is refused again."""
    dl, case, _ = _case_with_embargo(
        "https://example.org/cases/tr-replica-bad-cause", ended=True
    )
    snapshot = _teardown_entry(case.id_, cause, now_utc())

    assert _replay(dl, case.id_, snapshot) == Status.FAILURE
    assert _replay(dl, case.id_, snapshot) == Status.FAILURE
    kept = cast(VulnerabilityCase, dl.read(case.id_))
    assert kept.em_state is EM.ACTIVE
    assert kept.embargo_termination is None


@pytest.mark.spec("CLP-02-013")
@pytest.mark.spec("EMB-07-003")
def test_an_owner_update_after_the_end_time_termination_changes_nothing(
    make_payload: Callable[..., Any],
) -> None:
    """The lazy check ended the embargo first; the case owner's later
    ``Update`` is admitted and ledgered, and leaves the recorded
    termination as it was."""
    dl, case, embargo = _case_with_embargo(
        "https://example.org/cases/tr-late-owner", ended=True
    )
    run_end_time_check(dl, case.id_, OWNER)
    before = {e.id_ for e in _ledger(dl, case.id_)}
    lazy = cast(VulnerabilityCase, dl.read(case.id_))
    assert lazy.em_state is EM.EXITED
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=case.id_,
        actor=OWNER,
        at=authored_at(),
    )

    result = _receive(
        dl, make_payload(activity, receiving_actor_id=OWNER, at=dl)
    )

    assert result.disposition is HandlerDisposition.APPLIED
    ended = cast(VulnerabilityCase, dl.read(case.id_))
    assert ended.em_state is EM.EXITED
    assert ended.embargo_termination == lazy.embargo_termination
    assert ended.embargo_termination is not None
    assert ended.embargo_termination.cause == EndTimeReachedCause()
    # Admitted at the case layer, so ledgered (CLP-02-013), with no effect.
    (added,) = [e for e in _ledger(dl, case.id_) if e.id_ not in before]
    assert added.log_object_id == activity.id_
