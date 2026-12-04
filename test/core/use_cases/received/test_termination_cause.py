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
"""The termination cause an embargo's ending ``Update`` carries (#4857, #6482).

A termination's why is one of the cause kinds, discriminated on ``kind``
(EMB-13-004).  The ``Update(EmbargoEvent{status: TERMINATED})`` carries it on
the embargo's termination, checked at the parse edge (ADR-0203).  The
CASE_MANAGER records a case owner's ``FIX_READY``, ``FIX_DEPLOYED`` or
``OTHER`` claim as given and refuses a ``THREAT_SIGNAL`` before it commits;
every ``Update`` the CASE_MANAGER sends carries the termination it records
(EMB-13-005).  A replica copies the termination from the ledger entry, never
from its own case state (#4748).
"""

from datetime import timedelta
from typing import Any, cast

import py_trees
import pytest
from pydantic import ValidationError

from test.support.act_runner import run_tree
from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.received import (
    extract_stamped,
)
from test.support.signing import signed_body
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.nodes import EMBARGO_TEARDOWN_SEMANTIC_TYPE
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.models._helpers import now_utc
from vultron.core.models.activity import VultronActivity
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    EndTimeReachedCause,
    FixDeployedCause,
    FixReadyCause,
    OtherCause,
    TerminationCause,
    TerminationCauseKind,
    ThreatSignal,
    ThreatSignalCause,
    ThreatSignalTermination,
    threat_signals_of,
)
from vultron.core.models.events.embargo import (
    TerminateEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import (
    terminate_embargo_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    REPLICAS,
    LedgerNetwork,
)

VENDOR = "https://example.org/users/vendor"
CASE = "https://example.org/cases/tc-wire"

_NEW_CAUSES = [
    {"kind": "FIX_READY", "vendors": [VENDOR]},
    {"kind": "FIX_DEPLOYED"},
    {"kind": "OTHER"},
]

#: One cause of each kind an owner may claim, as core models.
_OWNER_CAUSES: list[TerminationCause] = [
    FixReadyCause(vendors=[BYSTANDER]),
    FixDeployedCause(),
    OtherCause(),
]


# ---------------------------------------------------------------------------
# AC-1: the cause kinds (EMB-13-004)
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-13-004")
@pytest.mark.parametrize("cause", _NEW_CAUSES, ids=lambda c: c["kind"])
@pytest.mark.spec("EMB-13-010")
def test_an_early_termination_records_each_new_cause_kind(
    cause: dict[str, object],
) -> None:
    recorded = EmbargoTermination.model_validate({"cause": cause})

    assert recorded.model_dump(mode="json")["cause"] == cause
    assert not recorded.is_end_time_reached


@pytest.mark.spec("EMB-13-011")
def test_end_time_reached_is_the_one_cause_kind_that_is_not_early() -> None:
    assert {kind.value for kind in TerminationCauseKind} == {
        "END_TIME_REACHED",
        "THREAT_SIGNAL",
        "FIX_READY",
        "FIX_DEPLOYED",
        "OTHER",
    }
    end_time = EmbargoTermination.model_validate(
        {"cause": {"kind": "END_TIME_REACHED"}}
    )
    assert end_time == EmbargoTermination.end_time_reached()
    assert end_time.is_end_time_reached
    assert not any(
        EmbargoTermination(cause=cause).is_end_time_reached
        for cause in _OWNER_CAUSES
    )


@pytest.mark.spec("EMB-13-004")
@pytest.mark.parametrize(
    "cause",
    [
        {"kind": "LEAK"},
        {"kind": "FIX_READY"},
        {"kind": "FIX_READY", "vendors": []},
        {"kind": "FIX_READY", "vendors": [VENDOR, VENDOR]},
        {"kind": "FIX_READY", "vendors": [""]},
        {"kind": "FIX_READY", "vendors": [VENDOR, f"{VENDOR}/"]},
        {"kind": "THREAT_SIGNAL", "signals": []},
        {"kind": "THREAT_SIGNAL", "signals": ["X", "P"]},
        {"kind": "OTHER", "account": "a leak"},
    ],
    ids=[
        "unknown-kind",
        "no-vendors",
        "empty-vendors",
        "repeated-vendor",
        "blank-vendor",
        "unnormalised-vendor",
        "no-signals",
        "unordered-signals",
        "detail-on-other",
    ],
)
def test_a_malformed_cause_is_refused(cause: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EmbargoTermination.model_validate({"cause": cause})


@pytest.mark.spec("EMB-13-011")
def test_a_termination_names_its_cause() -> None:
    """Every termination ``Update`` names its cause (ADR-0203): a
    termination without one, or a ``TERMINATED`` embargo without a
    termination, is no termination."""
    with pytest.raises(ValidationError):
        EmbargoTermination.model_validate({})
    embargo = make(as_EmbargoEvent, context=CASE, end_time=now_utc())
    with pytest.raises(ValidationError):
        embargo.with_register_state(EmbargoRegisterStatus.TERMINATED)


# ---------------------------------------------------------------------------
# AC-2: carriage and the parse edge (EMB-13-005)
# ---------------------------------------------------------------------------


def _extract(activity: as_Activity) -> TerminateEmbargoOnCaseReceivedEvent:
    event = extract_stamped(activity)
    assert isinstance(event, TerminateEmbargoOnCaseReceivedEvent)
    return event


def _update_body(cause: TerminationCause | None = None) -> dict[str, Any]:
    embargo = make(as_EmbargoEvent, context=CASE, end_time=now_utc())
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination(cause=cause or OtherCause()),
        context=CASE,
        actor=OWNER,
        at=authored_at(),
    )
    return activity.model_dump(mode="json", by_alias=True, exclude_none=True)


@pytest.mark.spec("EMB-13-005")
def test_parse_edge_promotes_a_carried_cause_onto_the_event() -> None:
    body = _update_body(FixDeployedCause())

    event = _extract(parse_activity(signed_body(body)))

    assert event.stated_termination.cause == FixDeployedCause()
    # The embargo the ledger entry records carries it too.
    assert body["object"]["termination"]["cause"] == {"kind": "FIX_DEPLOYED"}


@pytest.mark.spec("EMB-13-011")
@pytest.mark.spec("EMB-13-012")
def test_parse_edge_refuses_a_termination_naming_no_cause() -> None:
    """With ``Remove`` gone, no cause means no termination: the parse edge
    refuses it, rather than recording ``OTHER`` (ADR-0203)."""
    body = _update_body()
    del body["object"]["termination"]["cause"]

    with pytest.raises(VultronParseValidationError, match="termination"):
        parse_activity(signed_body(body))


@pytest.mark.spec("EMB-13-012")
def test_parse_edge_refuses_a_terminated_embargo_with_no_termination() -> None:
    body = _update_body()
    del body["object"]["termination"]

    with pytest.raises(VultronParseValidationError, match="termination"):
        parse_activity(signed_body(body))


@pytest.mark.spec("EMB-13-005")
@pytest.mark.parametrize(
    "cause",
    [
        {"kind": "LEAK"},
        {"kind": "FIX_READY"},
        {"kind": "FIX_READY", "vendors": "not-a-list"},
        {"kind": "THREAT_SIGNAL"},
        {"kind": "THREAT_SIGNAL", "signals": ["Q"]},
        "FIX_DEPLOYED",
    ],
    ids=[
        "unknown-kind",
        "missing-vendors",
        "malformed-vendors",
        "missing-signals",
        "malformed-signals",
        "not-an-object",
    ],
)
@pytest.mark.spec("EMB-13-012")
def test_parse_edge_refuses_a_malformed_cause(cause: object) -> None:
    body = _update_body()
    body["object"]["termination"]["cause"] = cause

    with pytest.raises(VultronParseValidationError, match="termination"):
        parse_activity(signed_body(body))


@pytest.mark.spec("EMB-13-005")
def test_parse_edge_promotes_an_end_time_cause_onto_the_event() -> None:
    """End time reached is a cause like the others (ADR-0203)."""
    body = _update_body(EndTimeReachedCause())
    assert "content" not in body

    event = _extract(parse_activity(signed_body(body)))

    assert event.stated_termination.cause == EndTimeReachedCause()


@pytest.mark.spec("EMB-13-005")
def test_the_retired_termination_cause_key_is_read_by_nobody() -> None:
    """``terminationCause`` is no Vultron property any more (ADR-0203): a
    body that still carries one is read by the termination its embargo
    carries alone."""
    body = _update_body(FixDeployedCause())
    body["terminationCause"] = {"kind": "THREAT_SIGNAL", "signals": ["X"]}

    event = _extract(parse_activity(signed_body(body)))

    assert event.stated_termination.cause == FixDeployedCause()
    assert "termination_cause" not in VultronActivity.model_fields


@pytest.mark.spec("EMB-13-005")
@pytest.mark.parametrize("cause", _OWNER_CAUSES, ids=lambda c: c.kind)
def test_the_factory_carries_the_cause_on_the_embargo(
    cause: TerminationCause,
) -> None:
    body = _update_body(cause)

    assert body["object"]["termination"]["cause"] == cause.model_dump(
        mode="json", by_alias=True
    )
    assert "terminationCause" not in body
    assert (
        _extract(parse_activity(signed_body(body))).stated_termination.cause
        == cause
    )


@pytest.mark.spec("EMB-13-005")
def test_the_factory_carries_the_end_time_as_its_cause() -> None:
    """End time reached is a cause like the others, so the Update carries it
    on the embargo's termination and no separate what in content
    (ADR-0203)."""
    body = _update_body(EndTimeReachedCause())
    assert body["object"]["termination"]["cause"] == {
        "kind": "END_TIME_REACHED"
    }
    assert "content" not in body


# ---------------------------------------------------------------------------
# AC-3 and AC-4: the case owner's Update at the CASE_MANAGER (EMB-13-005)
# ---------------------------------------------------------------------------


def _owner_remove(
    net: LedgerNetwork,
    cause: TerminationCause,
    *,
    embargo: as_EmbargoEvent | None = None,
) -> HandlerResult:
    """Route the case owner's early termination ``Update`` naming *cause*
    to the CASE_MANAGER, carrying *embargo* (the held one by default)."""
    if embargo is None:
        held = net.stores[MANAGER].read(net.initial_embargo_id)
        assert isinstance(held, as_EmbargoEvent)
        embargo = held
    activity = terminate_embargo_activity(
        embargo,
        EmbargoTermination(cause=cause),
        context=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )
    return net.receive(
        MANAGER,
        activity.model_dump(mode="json", by_alias=True, exclude_none=True),
    )


@pytest.mark.spec("EMB-13-005")
@pytest.mark.parametrize("cause", _OWNER_CAUSES, ids=lambda c: c.kind)
@pytest.mark.spec("EMB-13-013")
def test_case_manager_records_an_owner_cause_as_given(
    cause: TerminationCause,
) -> None:
    net = LedgerNetwork(f"https://example.org/cases/tc-owner-{cause.kind}")

    result = _owner_remove(net, cause)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    ended = net.case(MANAGER)
    assert ended.em_state is EM.EXITED
    recorded = ended.embargo_termination
    assert recorded is not None
    assert recorded.cause == cause
    # The one entry is the owner's own Update, admitted with no act of the
    # CASE_MANAGER's own (ADR-0199); it carries the cause on the embargo,
    # and the stored termination names it as causedBy (EMB-13-010).
    (entry,) = [
        e
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
        if e.semantic_type == EMBARGO_TEARDOWN_SEMANTIC_TYPE
    ]
    snapshot = entry.payload_snapshot or {}
    assert snapshot["actor"] == OWNER
    assert snapshot["object"]["termination"]["cause"] == cause.model_dump(
        mode="json", by_alias=True
    )
    assert recorded.caused_by == entry.log_object_id


@pytest.mark.spec("EMB-13-005")
@pytest.mark.spec("EMB-13-013")
def test_an_owner_fix_ready_cause_is_not_checked_against_the_vendors() -> None:
    """Ending early on a quorum is the owner's judgment: the CASE_MANAGER
    records the vendors it names, though none of them is fix-ready."""
    net = LedgerNetwork("https://example.org/cases/tc-owner-unready")
    cause = FixReadyCause(vendors=[BYSTANDER, VENDOR])

    result = _owner_remove(net, cause)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    recorded = net.case(MANAGER).embargo_termination
    assert recorded is not None
    assert recorded.cause == cause


@pytest.mark.spec("EMB-13-013")
def test_an_owner_update_that_changes_a_term_is_refused_before_the_commit() -> (
    None
):
    """The Owner's termination ``Update`` sets the embargo's status and
    termination, never a term (ADR-0199): one moving the end time is
    refused with a reason, nothing is committed and the embargo stays in
    force."""
    net = LedgerNetwork("https://example.org/cases/tc-owner-terms")
    held = net.stores[MANAGER].read(net.initial_embargo_id)
    assert isinstance(held, as_EmbargoEvent)
    moved = as_EmbargoEvent.model_validate(
        {
            **held.model_dump(),
            "end_time": held.end_time + timedelta(days=30),
        }
    )
    before = ledger_entries(net.stores[MANAGER], net.case_id)

    result = _owner_remove(net, FixDeployedCause(), embargo=moved)

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason is not None
    assert "end_time" in result.reason

    assert net.case(MANAGER).em_state is EM.ACTIVE
    assert ledger_entries(net.stores[MANAGER], net.case_id) == before


@pytest.mark.spec("EMB-13-005")
@pytest.mark.spec("EMB-13-014")
def test_an_owner_threat_signal_cause_is_refused_before_the_commit() -> None:
    net = LedgerNetwork("https://example.org/cases/tc-owner-threat")
    before = ledger_entries(net.stores[MANAGER], net.case_id)

    result = _owner_remove(net, ThreatSignalCause(signals=[ThreatSignal.X]))

    assert result.disposition is HandlerDisposition.REFUSED
    # The reason points the owner to the case status update route.
    assert result.reason is not None
    assert "case status update" in result.reason
    assert "P, X or A" in result.reason
    assert net.case(MANAGER).em_state is EM.ACTIVE
    # Refused before the commit (CLP-10-006): nothing is ledgered.
    assert ledger_entries(net.stores[MANAGER], net.case_id) == before


# ---------------------------------------------------------------------------
# #4748 AC-3: a replica copies the cause the ledger entry carries
# ---------------------------------------------------------------------------


def _assert_replicas_copy_the_termination(
    net: LedgerNetwork, cause: TerminationCause
) -> None:
    """Replay the ledger to each replica; its register must equal the
    CASE_MANAGER's, the ``TERMINATED`` embargo's termination included, its
    ``causedBy`` and ``summary`` too (EMB-13-010)."""
    expected = net.case(MANAGER).embargo_termination
    assert expected is not None
    assert expected.cause == cause
    assert expected.caused_by is not None
    for replica in REPLICAS:
        assert EMBARGO_TEARDOWN_SEMANTIC_TYPE in net.replay_ledger(replica)
        assert net.case(replica).em_state is EM.EXITED, replica
        assert net.case(replica).embargo_termination == expected, replica
        assert net.register(replica) == net.register(MANAGER), replica


@pytest.mark.spec("EMB-13-005")
@pytest.mark.spec("CM-23-016")
@pytest.mark.spec("EMB-13-016")
def test_a_replica_copies_an_owner_fix_ready_cause() -> None:
    """Nothing in a replica's case state names the vendors whose readiness
    made the owner's quorum, so it can only copy them from the entry."""
    net = LedgerNetwork("https://example.org/cases/tc-replica-fix-ready")
    cause = FixReadyCause(vendors=[BYSTANDER, VENDOR])

    result = _owner_remove(net, cause)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    _assert_replicas_copy_the_termination(net, cause)


@pytest.mark.spec("EMB-13-005")
@pytest.mark.spec("CM-23-016")
@pytest.mark.spec("EMB-13-017")
def test_a_replica_copies_signals_its_own_pxa_does_not_carry() -> None:
    """The CASE_MANAGER names ``P`` and ``A`` while every replica's case
    still reads ``pxa``: a replica that worked the cause out from its own
    state would record no signal, or other signals."""
    net = LedgerNetwork("https://example.org/cases/tc-replica-signals")
    for replica in REPLICAS:
        assert (
            threat_signals_of(net.case(replica).current_status.pxa.state) == []
        )

    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=ThreatSignalTermination(
                signals=[ThreatSignal.P, ThreatSignal.A]
            ),
        ),
        actor_id=MANAGER,
    )

    assert result.status == py_trees.common.Status.SUCCESS
    _assert_replicas_copy_the_termination(
        net, ThreatSignalCause(signals=[ThreatSignal.P, ThreatSignal.A])
    )


# ---------------------------------------------------------------------------
# AC-5: every termination Update the CASE_MANAGER sends carries the cause it records
# ---------------------------------------------------------------------------


def _bridge(net: LedgerNetwork, actor_id: str = MANAGER) -> BTBridge:
    dl = net.stores[actor_id]
    return BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )


def _sent_terminations(
    net: LedgerNetwork, actor_id: str = MANAGER
) -> list[dict[str, Any]]:
    """Every termination ``Update`` *actor_id* sent, queued or announced.

    A participant's ask is its queued ``Update``.  The CASE_MANAGER's own
    ``Update`` is addressed to nobody; it goes out inline in
    ``Announce(<the Update>)`` (ADR-0203).
    """
    dl = net.stores[actor_id]
    bodies = []
    for activity_id in dl.outbox_list():
        type_ = cast(VultronActivity, dl.read(activity_id)).type_
        if type_ not in ("Update", "Announce"):
            continue
        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None, f"'{activity_id}' was never sealed"
        act = body.get("object", {}) if type_ == "Announce" else body
        if act.get("type") == "Update" and (
            act.get("object", {}).get("status") == "TERMINATED"
        ):
            bodies.append(act)
    return bodies


def _cause_of(body: dict[str, Any]) -> object:
    return body["object"]["termination"]["cause"]


@pytest.mark.spec("EMB-13-005")
@pytest.mark.spec("EMB-13-015")
def test_the_threat_cascade_update_carries_the_signals_it_records() -> None:
    """The cascade builds its ``Update`` through the factory, from the
    decided termination."""
    net = LedgerNetwork("https://example.org/cases/tc-cascade")

    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=ThreatSignalTermination(
                signals=[ThreatSignal.P, ThreatSignal.A]
            ),
        ),
        actor_id=MANAGER,
    )

    assert result.status == py_trees.common.Status.SUCCESS
    recorded = net.case(MANAGER).embargo_termination
    assert recorded is not None
    assert recorded.cause == ThreatSignalCause(
        signals=[ThreatSignal.P, ThreatSignal.A]
    )
    expected = recorded.model_dump(mode="json", by_alias=True)
    sent = _sent_terminations(net)
    assert sent, "the cascade queued no termination Update"
    # The CASE_MANAGER stores the termination as its Update states it.
    assert all(body["object"]["termination"] == expected for body in sent)
    (entry,) = [
        e
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
        if e.semantic_type == EMBARGO_TEARDOWN_SEMANTIC_TYPE
    ]
    snapshot = entry.payload_snapshot or {}
    assert snapshot["object"]["termination"] == expected
    assert recorded.caused_by == entry.log_object_id
    assert recorded.summary is not None


@pytest.mark.spec("EMB-13-005")
def test_an_other_end_carries_its_cause() -> None:
    """The stored termination always names its cause (ADR-0202), so the
    CASE_MANAGER's ``Update`` for an ``OTHER`` end carries it too."""
    net = LedgerNetwork("https://example.org/cases/tc-uncaused")

    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=EmbargoTermination.other(),
        ),
        actor_id=MANAGER,
    )

    assert result.status == py_trees.common.Status.SUCCESS
    sent = _sent_terminations(net)
    assert sent
    assert all(_cause_of(body) == {"kind": "OTHER"} for body in sent)


def _owner_ask(
    net: LedgerNetwork,
    termination: EmbargoTermination | ThreatSignalTermination,
) -> list[dict[str, Any]]:
    """Run ``terminate_embargo_bt`` as the owner; return the asks it queued."""
    result = run_tree(
        _bridge(net, OWNER),
        terminate_embargo_bt(
            case_id=net.case_id, result_out={}, termination=termination
        ),
        actor_id=OWNER,
    )

    assert result.status == py_trees.common.Status.SUCCESS
    sent = _sent_terminations(net, OWNER)
    assert len(sent) == 1, f"expected one ask, got {sent}"
    return sent


@pytest.mark.spec("EMB-13-005")
def test_a_participant_ask_carries_the_cause_it_may_name() -> None:
    """The owner's ask names its ``FIX_DEPLOYED`` cause."""
    net = LedgerNetwork("https://example.org/cases/tc-ask-cause")

    (ask,) = _owner_ask(
        net,
        EmbargoTermination(cause=FixDeployedCause()),
    )

    assert _cause_of(ask) == FixDeployedCause().model_dump(
        mode="json", by_alias=True
    )
    # The ask names itself as the act that ends the embargo (EMB-13-010).
    assert ask["object"]["termination"]["causedBy"] == ask["id"]


@pytest.mark.spec("EMB-13-005")
def test_a_participant_threat_signal_ask_names_other() -> None:
    """Only the CASE_MANAGER may name ``THREAT_SIGNAL``, and every
    termination ``Update`` names a cause, so the owner's threat-signal ask
    names ``OTHER`` (EMB-13-014, ADR-0203)."""
    net = LedgerNetwork("https://example.org/cases/tc-ask-threat")

    (ask,) = _owner_ask(net, ThreatSignalTermination(signals=[ThreatSignal.X]))

    assert _cause_of(ask) == {"kind": "OTHER"}
