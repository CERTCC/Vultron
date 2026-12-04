"""Tests for the SvcBTTriggerBase family's hook contracts."""

from unittest.mock import MagicMock

import py_trees.behaviour
import pytest

from test.support.act_clock import ACT_AT, CountingClock
from test.support.act_runner import run_in_act
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models._helpers import now_utc
from vultron.core.models.use_case_result import ActivityResult, OfferResult
from vultron.core.ports.clock import ClockPort
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.use_cases.triggers._base import (
    SvcActivityTriggerBase,
    SvcBTTriggerBase,
    SvcEmbargoTriggerBase,
)
from vultron.errors import VultronWiringError

_ACTOR_ID = "https://example.org/actor"
_CASE_ID = "https://example.org/cases/c1"

# ---------------------------------------------------------------------------
# Minimal concrete subclasses for testing base-class hooks
# ---------------------------------------------------------------------------


class _MinimalTrigger(SvcActivityTriggerBase):
    """Simplest concrete subclass: records hook calls and raises nothing."""

    def __init__(
        self,
        dl: SqliteDataLayer,
        request: object,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        clock: ClockPort,
    ) -> None:
        super().__init__(dl, request, trigger_activity, clock=clock)
        self.prepare_called = False
        self.build_tree_called = False
        self.handle_result_called = False

    def _prepare(self) -> None:
        self.prepare_called = True
        self._actor_id = "https://example.org/actor"

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        self.build_tree_called = True
        from py_trees.behaviours import Success

        return Success(name="test-tree")

    def _handle_result(self) -> None:
        self.handle_result_called = True


class _EmbargoTrigger(SvcEmbargoTriggerBase):
    """Minimal concrete embargo subclass for testing."""

    _assertion_semantic_type = "test_embargo_event"

    def __init__(
        self,
        dl: SqliteDataLayer,
        request: object,
        trigger_activity: TriggerActivityPort | None = None,
        subject: str | None = None,
        *,
        clock: ClockPort,
    ) -> None:
        super().__init__(dl, request, trigger_activity, clock=clock)
        self.log_called = False
        self.tree_built = False
        self._subject: str | None = subject
        self._case_id = _CASE_ID

    def _prepare(self) -> None:
        self._actor_id = _ACTOR_ID

    def _assertion_subject(self) -> str | None:
        return self._subject

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        from py_trees.behaviours import Success

        self.tree_built = True
        return Success(name="embargo-test-tree")

    def _log_lifecycle_result(self) -> None:
        self.log_called = True


# ---------------------------------------------------------------------------
# SvcBTTriggerBase: missing TriggerActivityPort raises RuntimeError
# ---------------------------------------------------------------------------


def test_missing_trigger_activity_raises() -> None:
    """execute() raises RuntimeError when trigger_activity is None."""
    uc = _MinimalTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=None,
        clock=SystemClock(),
    )
    with pytest.raises(RuntimeError, match="requires a TriggerActivityPort"):
        run_in_act(uc)


def test_missing_trigger_activity_calls_prepare_first() -> None:
    """_prepare() is called before the TriggerActivityPort guard."""
    uc = _MinimalTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=None,
        clock=SystemClock(),
    )
    with pytest.raises(RuntimeError):
        run_in_act(uc)
    assert uc.prepare_called, "_prepare() must run before the port guard"


@pytest.mark.spec("DL-06-001")
def test_a_received_read_without_a_trigger_port_is_a_wiring_fault() -> None:
    """The trigger port is the loader a trigger reads what it received
    through (ADR-0149); without one the read fails loudly, never empty."""
    uc = _MinimalTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=None,
        clock=SystemClock(),
    )
    with pytest.raises(VultronWiringError, match="ADR-0149"):
        uc._received_activities  # noqa: B018 - the property raises


def test_the_trigger_port_is_the_received_activity_loader() -> None:
    port = MagicMock()
    uc = _MinimalTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=port,
        clock=SystemClock(),
    )
    assert uc._received_activities is port


# ---------------------------------------------------------------------------
# SvcBTTriggerBase: hook ordering with a mock trigger port
# ---------------------------------------------------------------------------


def test_hooks_called_in_order() -> None:
    """Template method calls hooks in the correct sequence."""
    uc = _MinimalTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    result = run_in_act(uc)

    assert uc.prepare_called
    assert uc.build_tree_called
    assert uc.handle_result_called
    assert result == ActivityResult(
        activity=None,
        emitting_actor_id="https://example.org/actor",
    )
    assert result.model_dump() == {
        "activity": None,
        "emitting_actor_id": "https://example.org/actor",
    }


def test_execute_returns_captured_activity() -> None:
    """execute() returns the activity captured by _build_tree's closure."""

    class _CapturingTrigger(_MinimalTrigger):
        def _build_tree(self) -> py_trees.behaviour.Behaviour:
            self.build_tree_called = True
            self._captured["activity"] = {"type": "TestActivity"}
            from py_trees.behaviours import Success

            return Success(name="capturing-tree")

    uc = _CapturingTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    result = run_in_act(uc)
    assert result == ActivityResult(
        activity={"type": "TestActivity"},
        emitting_actor_id="https://example.org/actor",
    )


@pytest.mark.spec("CS-13-002")
def test_a_trigger_reads_its_instant_inside_the_lock_and_its_tree_sees_it() -> (
    None
):
    """The instant is read at execute(), after the lock, not at construction;
    the checks before the tree run inside the lock against it, and the tree
    run carries it as ``/at`` (ADR-0176)."""
    from datetime import UTC, datetime

    from py_trees.common import Status

    from vultron.core.behaviors.bridge.act_instant import read_act_instant
    from vultron.core.behaviors.bridge.lock import _BT_GLOBAL_LOCK

    at = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
    seen: dict[str, object] = {}

    class _ReadsInstant(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            seen["tree"] = read_act_instant()
            return Status.SUCCESS

    class _Observed(_MinimalTrigger):
        def _prepare(self) -> None:
            super()._prepare()
            seen["prepare_locked"] = _BT_GLOBAL_LOCK._is_owned()  # type: ignore[attr-defined]
            seen["prepare_at"] = self._at

        def _suppressed_duplicate(self) -> None:
            seen["check_locked"] = _BT_GLOBAL_LOCK._is_owned()  # type: ignore[attr-defined]
            seen["check_at"] = self._at

        def _build_tree(self) -> py_trees.behaviour.Behaviour:
            return _ReadsInstant(name="reads-instant")

    clock = CountingClock(at)
    uc = _Observed(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=clock,
    )
    assert clock.reads == 0  # construction reads no clock

    run_in_act(uc)

    assert clock.reads == 1
    assert clock.locked_at_read == [True]
    assert seen == {
        "prepare_locked": True,
        "prepare_at": at,
        "check_locked": True,
        "check_at": at,
        "tree": at,
    }


def test_invalid_result_is_an_internal_error_not_a_validation_error() -> None:
    """A result the subtype refuses is a use-case bug, never a client 422.

    The routers translate pydantic ``ValidationError`` to 422, so the template
    re-raises a construction failure as ``RuntimeError``.
    """

    class _BrokenTrigger(_MinimalTrigger):
        def _build_result(self) -> ActivityResult:
            return ActivityResult.model_validate(
                {"activity": None, "emitting_actor_id": ""}
            )

    uc = _BrokenTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    with pytest.raises(RuntimeError, match="built an invalid result"):
        run_in_act(uc)


def test_execute_returns_the_subtype_a_generic_subclass_binds() -> None:
    """A verb whose body differs binds the generic base to its own subtype."""

    class _OfferTrigger(SvcBTTriggerBase[OfferResult]):
        def _prepare(self) -> None:
            self._actor_id = "https://example.org/actor"

        def _build_tree(self) -> py_trees.behaviour.Behaviour:
            self._captured["offer"] = {"type": "Offer"}
            from py_trees.behaviours import Success

            return Success(name="offer-tree")

        def _handle_result(self) -> None:
            pass

        def _build_result(self) -> OfferResult:
            return OfferResult(offer=self._captured.get("offer"))

    uc = _OfferTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    result = run_in_act(uc)
    assert result == OfferResult(offer={"type": "Offer"})
    assert set(result.model_dump()) == {"offer"}


# ---------------------------------------------------------------------------
# SvcEmbargoTriggerBase: _handle_result validates lifecycle_result
# ---------------------------------------------------------------------------


def test_embargo_handle_result_raises_when_lifecycle_result_missing() -> None:
    """_handle_result raises RuntimeError when lifecycle_result is absent."""
    uc = _EmbargoTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    uc._result_out = {}
    with pytest.raises(RuntimeError, match="did not capture lifecycle result"):
        uc._handle_result()


def test_embargo_handle_result_raises_for_wrong_type() -> None:
    """_handle_result raises RuntimeError for a non-EmbargoLifecycleResult."""
    uc = _EmbargoTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    uc._result_out = {"lifecycle_result": "not-the-right-type"}
    with pytest.raises(RuntimeError, match="did not capture lifecycle result"):
        uc._handle_result()


def test_embargo_handle_result_stores_lifecycle_result_and_delegates() -> None:
    """_handle_result stores lifecycle_result and calls _log_lifecycle_result."""
    from vultron.core.services.embargo_lifecycle import EmbargoLifecycleResult
    from vultron.core.states.em import EM

    lr = EmbargoLifecycleResult(
        em_before=EM.NONE,
        em_after=EM.PROPOSED,
        case_changed=True,
        case_embargo_changed=False,
    )
    uc = _EmbargoTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    uc._result_out = {"lifecycle_result": lr}
    uc._handle_result()
    assert uc._lifecycle_result is lr
    assert uc.log_called


@pytest.mark.spec("EP-09-008", "SYNC-11-002")
def test_embargo_handle_result_records_the_ask_and_skips_the_lifecycle() -> (
    None
):
    """An ask of the CASE_MANAGER is recorded pending; no lifecycle result.

    The non-manager arm writes no EM state, so ``lifecycle_result`` is absent
    and is not demanded.
    """
    from vultron.core.models.pending_assertion import (
        ASSERTED_ACTIVITY_KEY,
        get_pending_assertion_store,
    )

    uc = _EmbargoTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        subject="proposal-1",
        clock=SystemClock(),
    )
    uc._actor_id = _ACTOR_ID
    # The act's instant, which execute() sets; the ask is stamped with it.
    uc._at = ACT_AT
    uc._result_out = {ASSERTED_ACTIVITY_KEY: "https://example.org/act/1"}
    uc._handle_result()

    assert not uc.log_called
    pending = get_pending_assertion_store(_ACTOR_ID).pending_for_subject(
        _CASE_ID,
        "test_embargo_event",
        "proposal-1",
        at=ACT_AT,
    )
    assert pending is not None
    assert pending.object_id == "https://example.org/act/1"
    assert pending.emitted_at == ACT_AT


@pytest.mark.spec("SYNC-11-002")
def test_embargo_duplicate_ask_is_suppressed_before_the_tree_runs() -> None:
    """A repeat of a pending ask is reported with no activity, not re-sent."""
    from vultron.core.models.pending_assertion import (
        record_pending_assertion,
    )

    record_pending_assertion(
        _ACTOR_ID,
        _CASE_ID,
        "test_embargo_event",
        "https://example.org/act/1",
        subject_id="proposal-1",
        at=now_utc(),
    )
    uc = _EmbargoTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        subject="proposal-1",
        clock=SystemClock(),
    )
    result = run_in_act(uc)

    assert result == ActivityResult(activity=None, emitting_actor_id=_ACTOR_ID)
    assert not uc.tree_built


def test_embargo_ask_about_another_subject_is_not_suppressed() -> None:
    """Only the same subject is a duplicate; other asks still run."""
    from vultron.core.models.pending_assertion import (
        record_pending_assertion,
    )

    record_pending_assertion(
        _ACTOR_ID,
        _CASE_ID,
        "test_embargo_event",
        "https://example.org/act/1",
        subject_id="proposal-1",
        at=now_utc(),
    )
    uc = _EmbargoTrigger(
        dl=MagicMock(),
        request=object(),
        trigger_activity=MagicMock(),
        subject="proposal-2",
        clock=SystemClock(),
    )
    uc._actor_id = _ACTOR_ID
    uc._at = now_utc()  # execute() reads the act's instant; called alone here
    assert uc._suppressed_duplicate() is None


# ---------------------------------------------------------------------------
# SvcBTTriggerBase: the WireRenderPort reaches the tree (ARCH-20-004)
# ---------------------------------------------------------------------------


@pytest.mark.spec("ARCH-20-004")
def test_wire_render_port_is_published_to_the_tree() -> None:
    """The base hands its port to ``BTBridge``, which publishes it.

    Trigger trees commit ledger entries whose snapshots only the port can
    render (ARCH-20-001), so a subclass must not have to wire it itself.
    """
    seen: dict[str, object] = {}
    port = object()

    class _ReadsPort(py_trees.behaviour.Behaviour):
        def update(self) -> py_trees.common.Status:
            seen["port"] = py_trees.blackboard.Blackboard.storage.get(
                "/wire_render_port"
            )
            return py_trees.common.Status.SUCCESS

    class _PortTrigger(SvcActivityTriggerBase):
        def _prepare(self) -> None:
            self._actor_id = "https://example.org/actor"

        def _build_tree(self) -> py_trees.behaviour.Behaviour:
            return _ReadsPort(name="reads-port")

        def _handle_result(self) -> None:
            pass

    run_in_act(
        _PortTrigger(
            dl=MagicMock(),
            request=object(),
            trigger_activity=MagicMock(),
            wire_render_port=port,  # type: ignore[arg-type]
            clock=SystemClock(),
        )
    )

    assert seen["port"] is port


# ---------------------------------------------------------------------------
# SvcBTTriggerBase: a case-scoped trigger's tree takes the case-wide clock
# decisions after its input lookups, ahead of its own tree (EMB-13-003,
# BT-15-003, ADR-0135)
# ---------------------------------------------------------------------------


def _store_with_case() -> SqliteDataLayer:
    from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
    from vultron.core.models.case import VulnerabilityCase

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR_ID)
    dl.create(make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_ACTOR_ID))
    return dl


def _built_tree(uc: SvcBTTriggerBase) -> py_trees.behaviour.Behaviour:
    from py_trees.behaviours import Success

    # execute() reads the act's instant; these tests build the tree alone.
    uc._at = now_utc()
    return uc._with_case_clock_decisions(Success(name="own-tree"))


@pytest.mark.spec("EMB-13-003")
@pytest.mark.spec("BT-15-001")
def test_the_gated_clock_decisions_run_ahead_of_the_triggers_own_tree() -> (
    None
):
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        CLOCK_DECISION_GATE_NAME,
        ClockDecisionStage,
    )
    from vultron.core.behaviors.case.nodes.role_gates import CaseManagerGate
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )

    uc = _MinimalTrigger(
        dl=_store_with_case(),
        request=CaseTriggerRequest(case_id=_CASE_ID),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    tree = _built_tree(uc)

    gate, own = tree.children
    assert isinstance(gate, CaseManagerGate)
    assert gate.name == CLOCK_DECISION_GATE_NAME
    assert own.name == "own-tree"
    (stage,) = [n for n in gate.iterate() if isinstance(n, ClockDecisionStage)]
    assert [d.name for d in stage.decisions] == ["EmbargoEndTimeDecision"]


@pytest.mark.spec("BT-15-003")
@pytest.mark.spec("BT-25-009")
def test_the_input_lookups_run_before_the_gated_clock_decisions() -> None:
    """The clock stage needs the case the lookups find, so the composed tree
    runs the lookups, then the gated stage, then the trigger's own tree."""
    from vultron.core.behaviors.act_key_scope import ActKeyScope
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        CLOCK_DECISION_GATE_NAME,
    )
    from vultron.core.behaviors.trigger_lookups import (
        RequireExecutingActorNode,
        RequireTriggerCaseNode,
    )
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )

    class _LooksUpItsCase(_MinimalTrigger):
        def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
            return self._case_trigger_lookups()

    uc = _LooksUpItsCase(
        dl=_store_with_case(),
        request=CaseTriggerRequest(case_id=_CASE_ID),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )
    # execute() sets these before it builds the tree; built alone here.
    uc._at = now_utc()
    uc._result_out = {}

    actor, case, rest = uc._composed_tree().children

    assert isinstance(actor, RequireExecutingActorNode)
    assert isinstance(case, ActKeyScope)
    assert isinstance(case.decorated, RequireTriggerCaseNode)
    gate, own = rest.children
    assert gate.name == CLOCK_DECISION_GATE_NAME
    assert own.name == "test-tree"


def _stage_decisions(tree: py_trees.behaviour.Behaviour) -> list[str]:
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        ClockDecisionStage,
    )

    (stage,) = [n for n in tree.iterate() if isinstance(n, ClockDecisionStage)]
    return [d.name for d in stage.decisions]


@pytest.mark.spec("CM-28-029")
@pytest.mark.spec("BT-15-003")
def test_an_embargo_trigger_adds_the_overdue_invite_sweep() -> None:
    """An embargo act reads the consent rows, so its stage sweeps them after
    the case-wide decisions (CM-28-015)."""
    from vultron.core.behaviors.embargo.embargo_clock_decisions import (
        OVERDUE_INVITES_SWEEP_NAME,
    )
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )

    uc = _EmbargoTrigger(
        dl=_store_with_case(),
        request=CaseTriggerRequest(case_id=_CASE_ID),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    assert _stage_decisions(_built_tree(uc)) == [
        "EmbargoEndTimeDecision",
        OVERDUE_INVITES_SWEEP_NAME,
    ]


@pytest.mark.spec("CM-28-029")
@pytest.mark.spec("BT-15-003")
def test_terminate_embargo_takes_the_sweep_alone() -> None:
    """Terminate-embargo answers for the end-time path itself, so it takes
    no case-wide decision, but it still sweeps overdue invitations."""
    from vultron.core.behaviors.embargo.embargo_clock_decisions import (
        OVERDUE_INVITES_SWEEP_NAME,
    )
    from vultron.core.use_cases.triggers.embargo import (
        SvcTerminateEmbargoUseCase,
    )

    uc = SvcTerminateEmbargoUseCase(
        dl=_store_with_case(), request=object(), clock=SystemClock()
    )
    uc._at = now_utc()  # execute() reads the act's instant; called alone here
    decisions = uc._clock_decisions(_CASE_ID)

    assert [d.name for d in decisions] == [OVERDUE_INVITES_SWEEP_NAME]


@pytest.mark.spec("BT-15-003")
def test_a_trigger_taking_no_clock_decision_runs_its_own_tree_alone() -> None:
    """A case-scoped trigger that opts out of the case-wide decisions and
    adds none of its own gets no empty stage."""
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )

    class _OptedOut(_MinimalTrigger):
        _takes_case_clock_decisions = False

    uc = _OptedOut(
        dl=_store_with_case(),
        request=CaseTriggerRequest(case_id=_CASE_ID),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    assert _built_tree(uc).name == "own-tree"


def test_a_trigger_naming_no_case_runs_its_own_tree_alone() -> None:
    uc = _MinimalTrigger(
        dl=_store_with_case(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    assert _built_tree(uc).name == "own-tree"


@pytest.mark.spec("BT-25-009")
def test_the_clock_stage_is_keyed_on_the_request_with_no_store_read() -> None:
    """The stage names the request's full case id and reads no store.

    The driving adapter promoted the case reference (ADR-0032); the case
    lookup ahead of the stage refuses a case this store does not hold, so
    building the stage needs no read of its own.
    """
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        CLOCK_DECISION_GATE_NAME,
    )
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )

    store = MagicMock()
    uc = _MinimalTrigger(
        dl=store,
        request=CaseTriggerRequest(case_id="https://example.org/cases/other"),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    tree = _built_tree(uc)

    assert tree.children[0].name == CLOCK_DECISION_GATE_NAME
    assert store.mock_calls == []


#: Case-scoped trigger verbs that take no case-wide clock decision, and why.
_NO_CASE_CLOCK_DECISION = {
    # Its own tree takes the end-time path and answers for it.
    "terminate-embargo",
    # Runs no tree and changes no case state (BT-15-003).
    "offer-case-participant-role",
}


@pytest.mark.spec("EMB-13-003")
@pytest.mark.spec("BT-15-003")
def test_every_case_scoped_trigger_takes_the_clock_decisions_or_is_listed() -> (
    None
):
    """A case-scoped trigger opts out of the end-time check only by name:
    terminate-embargo, whose own tree takes the end-time path, and the one
    trigger that runs no tree."""
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )
    from vultron.trigger_registry import entries

    case_scoped = [
        e for e in entries() if issubclass(e.request_model, CaseTriggerRequest)
    ]
    opted_out = {
        e.verb
        for e in case_scoped
        if not (e.bt_backed and e.use_case_class._takes_case_clock_decisions)
    }

    assert case_scoped
    assert opted_out == _NO_CASE_CLOCK_DECISION


# ---------------------------------------------------------------------------
# Lookups at the front of the tree (BT-25-009)
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
def test_a_trigger_with_no_lookups_builds_no_lookup_stage() -> None:
    uc = _MinimalTrigger(
        dl=_store_with_case(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    assert uc._input_lookups() == []


@pytest.mark.spec("BT-25-009")
def test_case_lookups_find_the_actor_then_the_case() -> None:
    """In that order, so an unknown actor is refused for the actor."""
    from vultron.core.behaviors.act_key_scope import ActKeyScope
    from vultron.core.behaviors.trigger_lookups import (
        RequireExecutingActorNode,
        RequireTriggerCaseNode,
    )
    from vultron.core.use_cases.triggers.request_bodies import (
        CaseTriggerRequest,
    )

    uc = _MinimalTrigger(
        dl=_store_with_case(),
        request=CaseTriggerRequest(case_id=_CASE_ID),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    uc._result_out = {}  # execute() sets it before the tree is built
    actor, case = uc._case_trigger_lookups()

    assert isinstance(actor, RequireExecutingActorNode)
    # The case key is seeded for the case lookup's own tick (BT-25-011).
    assert isinstance(case, ActKeyScope)
    assert isinstance(case.decorated, RequireTriggerCaseNode)


def test_a_case_lookup_for_a_request_naming_no_case_is_a_wiring_fault() -> (
    None
):
    from vultron.core.behaviors.trigger_lookups import RequireTriggerCaseNode

    uc = _MinimalTrigger(
        dl=_store_with_case(),
        request=object(),
        trigger_activity=MagicMock(),
        clock=SystemClock(),
    )

    with pytest.raises(VultronWiringError, match="case-scoped request"):
        uc._seeded_with_case(RequireTriggerCaseNode({}))
