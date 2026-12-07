#!/usr/bin/env python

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

"""Unit tests for embargo lifecycle and state-machine nodes (lifecycle.py)."""

from typing import Any, cast
from unittest.mock import MagicMock

import py_trees
import pytest

from test.core.behaviors.embargo.nodes.conftest import (
    OTHER_PARTICIPANT_ACTOR,
    make_case_and_embargo,
    make_case_with_manager,
)
from test.support.act_runner import run_tree
from test.support.error_sides import NON_REFUSAL_VULTRON_ERRORS
from test.support.future_dates import days_from_now
from test.support.ledger import committed_semantic_types
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO_ID
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.embargo.nodes import EMBARGO_TEARDOWN_SEMANTIC_TYPE
from vultron.core.behaviors.embargo.nodes.em_state import (
    ValidateEmbargoRevisionStateNode,
)
from vultron.core.behaviors.embargo.nodes.lifecycle import (
    ProposeEmbargoLifecycleNode,
)
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.pending_assertion import ASSERTED_ACTIVITY_KEY
from vultron.core.models.protocols import PersistableModel
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronError
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

ACTOR_ID = "https://example.org/actors/vendor"
CASE_MANAGER_ACTOR = "https://example.org/actors/case-manager"


def _make_case_with_manager(
    suffix: str,
    em_state: EM = EM.ACTIVE,
) -> tuple[VulnerabilityCase, as_CaseParticipant, SqliteDataLayer]:
    """Return a populated DataLayer with a case + CASE_MANAGER participant."""
    dl = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=ACTOR_ID,
    )
    case, _ = make_case_and_embargo(suffix, em_state=em_state)

    cm_participant = make(
        as_CaseParticipant,
        id_=f"{case.id_}/participants/cm",
        attributed_to=CASE_MANAGER_ACTOR,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.case_participants.append(cm_participant.id_)
    case.actor_participant_index[CASE_MANAGER_ACTOR] = cm_participant.id_

    dl.create(case)
    dl.create(cm_participant)
    return case, cm_participant, dl


def _embargo_id(case: VulnerabilityCase) -> str:
    return f"{case.id_}/embargo_events/e1"


def _store_active_embargo(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    """Store the embargo the case points at, which the factory renders."""
    dl.create(
        make(
            as_EmbargoEvent,
            id_=_embargo_id(case),
            context=case.id_,
            end_time=days_from_now(45),
        )
    )


def _make_factory() -> MagicMock:
    factory = MagicMock()
    factory.terminate_embargo.return_value = (
        "https://example.org/activities/act1",
        {},
    )
    return factory


# ---------------------------------------------------------------------------
# terminate_embargo_bt — shared factory (BT-19-001, BT-19-002)
# ---------------------------------------------------------------------------


def _is_termination(activity: VultronActivity) -> bool:
    """Whether *activity* is a termination ``Update(EmbargoEvent)``."""
    return (
        activity.type_ == "Update"
        and getattr(activity.object_, "status", None)
        == EmbargoRegisterStatus.TERMINATED
    )


class TestTerminateEmbargoBT:
    """Tests for the shared terminate_embargo_bt factory (BT-19-001).

    A trigger writes shared EM state only as the CASE_MANAGER (EP-09-008), so
    the tests that expect a teardown run as the role holder, in its store;
    a non-manager's run asks and writes nothing.
    """

    @staticmethod
    def _run_as_manager(
        suffix: str,
        em_state: EM = EM.ACTIVE,
        *,
        use_builder: bool = True,
        expect: py_trees.common.Status = py_trees.common.Status.SUCCESS,
    ) -> tuple[VulnerabilityCase, SqliteDataLayer, MagicMock]:
        case, _cm, dl = make_case_with_manager(suffix, em_state=em_state)
        _store_active_embargo(dl, case)
        factory = MagicMock(wraps=TriggerActivityAdapter(dl))

        def builder(to: list[str] | None) -> tuple[str, str]:
            return cast(
                tuple[str, str],
                factory.terminate_embargo(
                    embargo_id=_embargo_id(case),
                    termination=EmbargoTermination.other(),
                    case_id=case.id_,
                    actor=CASE_MANAGER_ACTOR,
                    to=to,
                    in_reply_to=None,
                    at=authored_at(),
                ),
            )

        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        tree = terminate_embargo_bt(
            case_id=case.id_,
            result_out={},
            termination=EmbargoTermination.other(),
            activity_builder=builder if use_builder else None,
        )
        result = run_tree(bridge, tree, actor_id=CASE_MANAGER_ACTOR)
        assert result.status == expect, result
        return case, dl, factory

    @pytest.mark.spec("EMB-07-001")
    @pytest.mark.spec("EP-09-008")
    def test_terminates_active_embargo(self) -> None:
        """As the CASE_MANAGER: ACTIVE → EXITED, committed as an entry."""
        case, dl, factory = self._run_as_manager("teb1", em_state=EM.ACTIVE)

        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.EXITED
        assert updated.active_embargo is None
        factory.terminate_embargo.assert_called_once()
        assert EMBARGO_TEARDOWN_SEMANTIC_TYPE in committed_semantic_types(
            dl, case.id_
        )

    @pytest.mark.spec("EMB-07-002")
    def test_terminates_revise_embargo(self) -> None:
        """As the CASE_MANAGER: REVISE → EXITED."""
        case, dl, _factory = self._run_as_manager("teb2", em_state=EM.REVISE)

        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.EXITED

    @pytest.mark.spec("EMB-19-001")
    @pytest.mark.parametrize("use_builder", [True, False])
    def test_manager_teardown_is_addressed_to_the_others_only(
        self, use_builder: bool
    ) -> None:
        """The manager's termination is announced to every other participant and
        never to the manager itself (CLP-10-032, #4112) — trigger and cascade
        alike.  The ``Update`` itself is addressed to nobody (EP-09-007)."""
        _case, dl, _factory = self._run_as_manager(
            f"teb9{int(use_builder)}", use_builder=use_builder
        )

        queued = [cast(VultronActivity, dl.read(i)) for i in dl.outbox_list()]
        assert not [a for a in queued if _is_termination(a)]
        announces = [a for a in queued if a.type_ == "Announce"]
        assert [a.to for a in announces] == [[OTHER_PARTICIPANT_ACTOR]]
        assert not any(
            CASE_MANAGER_ACTOR in [*(a.to or []), *cast(list[str], a.cc or [])]
            for a in announces
        )

    @pytest.mark.spec("SYNC-09-002")
    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.parametrize("use_builder", [True, False])
    def test_a_teardown_whose_commit_fails_leaves_nothing_in_the_outbox(
        self, monkeypatch: pytest.MonkeyPatch, use_builder: bool
    ) -> None:
        """No termination ``Update`` reaches a participant unrecorded.

        The ``Update`` is queued before it is committed (ADR-0119), in the
        same act, so a failed commit rolls it back out of the outbox —
        trigger and cascade alike (OX-03-002, ADR-0146).
        """
        from test.support.ledger import fail_commits
        from vultron.core.behaviors.sync import commit_tree

        failed = fail_commits(
            monkeypatch,
            commit_tree,
            when=lambda kw: (
                kw["semantic_type"] == EMBARGO_TEARDOWN_SEMANTIC_TYPE
            ),
        )
        case, dl, _factory = self._run_as_manager(
            f"teb11{int(use_builder)}",
            use_builder=use_builder,
            expect=py_trees.common.Status.FAILURE,
        )

        assert len(failed) == 1, "the teardown was never committed"
        assert not [
            i
            for i in dl.outbox_list()
            if _is_termination(cast(VultronActivity, dl.read(i)))
        ], "an unrecorded termination Update was left in the outbox"
        assert EMBARGO_TEARDOWN_SEMANTIC_TYPE not in committed_semantic_types(
            dl, case.id_
        )

    @pytest.mark.spec("EP-09-008")
    def test_non_manager_asks_and_writes_nothing(self) -> None:
        """A non-manager's terminate queues its ``Update`` to the CASE_MANAGER
        and leaves the embargo in force (PCR-08-001, #4112)."""
        case, _cm, manager_dl = make_case_with_manager("teb10")
        # A BT's store follows its executing actor (BT-05-005): the
        # participant runs in its own replica of the case.
        dl = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=OTHER_PARTICIPANT_ACTOR
        )
        for obj_id in (case.id_, *case.actor_participant_index.values()):
            obj = manager_dl.read(obj_id)
            assert obj is not None
            dl.create(obj)
        _store_active_embargo(dl, case)
        factory = TriggerActivityAdapter(dl)
        result_out: dict = {}

        def builder(to: list[str] | None) -> tuple[str, str]:
            return cast(
                tuple[str, str],
                factory.terminate_embargo(
                    embargo_id=_embargo_id(case),
                    termination=EmbargoTermination.other(),
                    case_id=case.id_,
                    actor=OTHER_PARTICIPANT_ACTOR,
                    to=to,
                    in_reply_to=None,
                    at=authored_at(),
                ),
            )

        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        tree = terminate_embargo_bt(
            case_id=case.id_,
            result_out=result_out,
            termination=EmbargoTermination.other(),
            activity_builder=builder,
        )
        result = run_tree(bridge, tree, actor_id=OTHER_PARTICIPANT_ACTOR)

        assert result.status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.ACTIVE
        assert updated.active_embargo is not None
        queued = [cast(VultronActivity, dl.read(i)) for i in dl.outbox_list()]
        assert [(a.type_, a.to) for a in queued] == [
            ("Update", [CASE_MANAGER_ACTOR])
        ]
        assert result_out[ASSERTED_ACTIVITY_KEY] == queued[0].id_
        assert committed_semantic_types(dl, case.id_) == []

    def test_missing_case_manager_returns_failure_before_state_change(
        self,
    ) -> None:
        """AC-5: Missing CASE_MANAGER → FAILURE; EM state and active_embargo unchanged."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, embargo = make_case_and_embargo("teb3", em_state=EM.ACTIVE)
        dl.create(case)  # no CASE_MANAGER participant

        factory = _make_factory()
        result_out: dict = {}

        def builder(to: list[str] | None) -> tuple[str, str]:
            return cast(
                tuple[str, str],
                factory.terminate_embargo(
                    embargo_id=embargo.id_,
                    termination=EmbargoTermination.other(),
                    case_id=case.id_,
                    actor=ACTOR_ID,
                    to=to,
                    in_reply_to=None,
                    at=authored_at(),
                ),
            )

        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        tree = terminate_embargo_bt(
            case_id=case.id_,
            result_out=result_out,
            termination=EmbargoTermination.other(),
            activity_builder=builder,
        )
        result = run_tree(bridge, tree, actor_id=ACTOR_ID)

        # BT fails at routing guard — no state mutation occurs (BT-19-001).
        assert result.status == py_trees.common.Status.FAILURE
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.ACTIVE  # unchanged
        assert updated.active_embargo is not None  # unchanged
        factory.terminate_embargo.assert_not_called()

    def test_no_active_embargo_returns_failure(self) -> None:
        """BT returns FAILURE when the case has no active embargo."""
        case, _, dl = _make_case_with_manager("teb4", em_state=EM.NONE)

        factory = _make_factory()
        result_out: dict = {}

        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        tree = terminate_embargo_bt(
            case_id=case.id_,
            result_out=result_out,
            termination=EmbargoTermination.other(),
            activity_builder=lambda _to: ("", ""),
        )
        result = run_tree(bridge, tree, actor_id=ACTOR_ID)

        assert result.status == py_trees.common.Status.FAILURE
        factory.terminate_embargo.assert_not_called()

    @pytest.mark.spec("EMB-13-001")
    def test_leaves_consent_rows_untouched_and_nobody_a_signatory(
        self,
    ) -> None:
        """Termination writes no consent; with no active embargo nobody signs."""
        case, dl, _factory = self._run_as_manager("teb5", em_state=EM.ACTIVE)

        updated_case = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated_case.active_embargo_id is None
        embargo_id = _embargo_id(case)
        for participant_id in case.actor_participant_index.values():
            updated_p = cast(as_CaseParticipant, dl.read(participant_id))
            assert updated_p.consent_for(embargo_id) is (
                EmbargoConsentState.AGREED
            )
            assert not updated_p.is_signatory(updated_case.active_embargo_id)

    def test_cascade_path_no_builder_returns_failure_when_no_factory(
        self,
    ) -> None:
        """Without activity_builder, FAILURE when no trigger_activity_factory set.

        This is the cascade path used by ThreatTerminationBranchNode (BT-14-001).
        """
        case, _, dl = _make_case_with_manager("teb6", em_state=EM.ACTIVE)
        result_out: dict = {}

        # No trigger_activity in BTBridge → factory is None on blackboard
        bridge = BTBridge(
            datalayer=dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        tree = terminate_embargo_bt(
            case_id=case.id_,
            result_out=result_out,
            termination=EmbargoTermination.other(),
        )
        result = run_tree(bridge, tree, actor_id=ACTOR_ID)

        assert result.status == py_trees.common.Status.FAILURE

    def test_cascade_path_terminates_when_factory_present(self) -> None:
        """Without activity_builder, SUCCESS when factory resolves from blackboard."""
        case, dl, factory = self._run_as_manager("teb7", use_builder=False)

        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.EXITED
        factory.terminate_embargo.assert_called_once()
        assert EMBARGO_TEARDOWN_SEMANTIC_TYPE in committed_semantic_types(
            dl, case.id_
        )

    def test_cascade_path_missing_case_manager_failure_before_state_change(
        self,
    ) -> None:
        """AC-5 (cascade path): Missing CASE_MANAGER → FAILURE; no state mutation."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("teb8", em_state=EM.ACTIVE)
        dl.create(case)  # no CASE_MANAGER participant

        factory = _make_factory()
        result_out: dict = {}

        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        tree = terminate_embargo_bt(
            case_id=case.id_,
            result_out=result_out,
            termination=EmbargoTermination.other(),
        )
        result = run_tree(bridge, tree, actor_id=ACTOR_ID)

        assert result.status == py_trees.common.Status.FAILURE
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.ACTIVE  # unchanged
        assert updated.active_embargo is not None  # unchanged
        factory.terminate_embargo.assert_not_called()


# ---------------------------------------------------------------------------
# ValidateEmbargoRevisionStateNode
# ---------------------------------------------------------------------------


class TestValidateEmbargoRevisionStateNode:
    """Tests for ValidateEmbargoRevisionStateNode."""

    def _setup_blackboard(self, dl: SqliteDataLayer) -> None:
        py_trees.blackboard.Blackboard.enable_activity_stream()
        py_trees.blackboard.Blackboard.storage.clear()
        blackboard = py_trees.blackboard.Client(name="test-ver")
        for key in ("datalayer", "actor_id"):
            blackboard.register_key(
                key=key, access=py_trees.common.Access.WRITE
            )
        blackboard.datalayer = dl
        blackboard.actor_id = "https://example.org/actors/alice"

    def _run_node(
        self, dl: SqliteDataLayer, case_id: str
    ) -> tuple[py_trees.common.Status, dict]:
        result_out: dict = {}
        self._setup_blackboard(dl)

        node = ValidateEmbargoRevisionStateNode(
            case_id=case_id, result_out=result_out
        )
        bt = py_trees.trees.BehaviourTree(root=node)
        bt.setup()
        bt.tick()
        return node.status, result_out

    def test_returns_success_when_em_state_is_active(self) -> None:
        """SUCCESS when case EM state is ACTIVE."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev1", em_state=EM.ACTIVE)
        dl.create(case)

        status, result_out = self._run_node(dl, case.id_)

        assert status == py_trees.common.Status.SUCCESS
        assert "error" not in result_out

    def test_returns_success_when_em_state_is_revise(self) -> None:
        """SUCCESS when case EM state is REVISE."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev2", em_state=EM.REVISE)
        dl.create(case)

        status, result_out = self._run_node(dl, case.id_)

        assert status == py_trees.common.Status.SUCCESS
        assert "error" not in result_out

    def test_returns_failure_when_em_state_is_none(self) -> None:
        """FAILURE when case EM state is NONE (no active embargo)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev3", em_state=EM.NONE)
        dl.create(case)

        status, result_out = self._run_node(dl, case.id_)

        assert status == py_trees.common.Status.FAILURE
        assert "error" in result_out

    def test_returns_failure_when_em_state_is_proposed(self) -> None:
        """FAILURE when case EM state is PROPOSED (initial proposal, not revision)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev4", em_state=EM.PROPOSED)
        dl.create(case)

        status, result_out = self._run_node(dl, case.id_)

        assert status == py_trees.common.Status.FAILURE
        assert "error" in result_out

    def test_returns_failure_when_em_state_is_exited(self) -> None:
        """FAILURE when case EM state is EXITED."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev5", em_state=EM.EXITED)
        dl.create(case)

        status, result_out = self._run_node(dl, case.id_)

        assert status == py_trees.common.Status.FAILURE
        assert "error" in result_out

    def test_error_is_invalid_state_transition(self) -> None:
        """Error in result_out is VultronInvalidStateTransitionError for bad state."""
        from vultron.errors import VultronInvalidStateTransitionError

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev6", em_state=EM.NONE)
        dl.create(case)

        _, result_out = self._run_node(dl, case.id_)

        assert isinstance(
            result_out["error"], VultronInvalidStateTransitionError
        )

    def test_returns_failure_when_case_not_found(self) -> None:
        """FAILURE when the case ID does not exist in the DataLayer."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        self._setup_blackboard(dl)

        status, result_out = self._run_node(
            dl, "https://example.org/cases/nonexistent"
        )

        assert status == py_trees.common.Status.FAILURE
        assert "error" in result_out

    def test_reads_em_state_via_read_em_state_node(self) -> None:
        """AC-1: em_before in result_out is populated by ReadEmStateNode."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        case, _ = make_case_and_embargo("rev7", em_state=EM.ACTIVE)
        dl.create(case)

        result_out: dict = {}
        self._setup_blackboard(dl)
        node = ValidateEmbargoRevisionStateNode(
            case_id=case.id_, result_out=result_out
        )
        bt = py_trees.trees.BehaviourTree(root=node)
        bt.setup()
        bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert result_out.get("em_before") == EM.ACTIVE

    def test_returns_failure_when_em_state_is_not_derivable(self) -> None:
        """FAILURE when ``case.em_state`` cannot be derived (ADR-0122).

        AC-3 guard: a register that breaks its invariants, which
        ``derive_em`` refuses with ``VultronInvalidStateTransitionError``,
        maps to FAILURE so that callers do not attempt a revision proposal.
        Any other error is a bug and leaves the tree (BTND-09-004).
        """
        from unittest.mock import MagicMock, PropertyMock

        from vultron.core.models.case import VulnerabilityCase
        from vultron.errors import VultronInvalidStateTransitionError

        mock_case = MagicMock(spec=VulnerabilityCase)
        object.__setattr__(mock_case, "case_participants", [])
        type(mock_case).em_state = PropertyMock(
            side_effect=VultronInvalidStateTransitionError(
                "no derivable EM state"
            )
        )

        mock_dl = MagicMock()
        mock_dl.read_case.return_value = mock_case

        result_out: dict = {}
        node = ValidateEmbargoRevisionStateNode(
            case_id="https://example.org/cases/any",
            result_out=result_out,
        )
        node.datalayer = mock_dl

        result = node.update()

        assert result == py_trees.common.Status.FAILURE
        assert "error" in result_out


class TestProposeEmbargoLifecycleNodeOnBehalfOfAProposer:
    """``proposer_id`` names whose terms these are when the manager adjudicates."""

    PROPOSER = "https://example.org/actors/proposer"

    def _case(self) -> tuple[SqliteDataLayer, VulnerabilityCase, str]:
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ACTOR)
        case, embargo = make_case_and_embargo("obo1", em_state=EM.ACTIVE)
        manager = make(
            as_CaseParticipant,
            id_=f"{case.id_}/participants/cm",
            attributed_to=CASE_MANAGER_ACTOR,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        proposer = make(
            as_CaseParticipant,
            id_=f"{case.id_}/participants/proposer",
            attributed_to=self.PROPOSER,
            context=case.id_,
        )
        for p in (manager, proposer):
            case.case_participants.append(p.id_)
            case.actor_participant_index[cast(str, p.attributed_to)] = p.id_
            dl.create(p)
        dl.create(case)
        dl.create(embargo)
        revision = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/revision",
            context=case.id_,
            end_time=days_from_now(90),
        )
        dl.create(revision)
        return dl, case, revision.id_

    def _run(
        self,
        dl: SqliteDataLayer,
        node: py_trees.behaviour.Behaviour,
        **context: Any,
    ) -> BTExecutionResult:
        return run_tree(
            BTBridge(datalayer=dl, sync_port=SyncActivityAdapter(dl)),
            tree=node,
            actor_id=CASE_MANAGER_ACTOR,
            **context,
        )

    def _accepted(
        self, dl: SqliteDataLayer, case_id: str, actor: str
    ) -> list[str]:
        case = cast(VulnerabilityCase, dl.read(case_id))
        participant = dl.read(case.actor_participant_index[actor])
        assert isinstance(participant, CaseParticipant)
        return [
            embargo_id
            for embargo_id in (
                row.embargo_id for row in participant.embargo_consents
            )
            if participant.consent_for(embargo_id)
            is EmbargoConsentState.AGREED
        ]

    @pytest.mark.spec("EP-09-001")
    def test_the_proposers_consent_is_recorded_not_the_managers(self) -> None:
        dl, case, revision_id = self._case()
        result_out: dict[str, object] = {}
        status = self._run(
            dl,
            with_act_keys(
                ProposeEmbargoLifecycleNode(result_out=result_out),
                {CASE_ID: case.id_, EMBARGO_ID: revision_id},
            ),
            embargo_proposer_id=self.PROPOSER,
        ).status
        assert status is py_trees.common.Status.SUCCESS
        assert result_out["em_after"] is EM.REVISE
        assert revision_id in self._accepted(dl, case.id_, self.PROPOSER)
        assert revision_id not in self._accepted(
            dl, case.id_, CASE_MANAGER_ACTOR
        )

    def test_the_executing_actor_proposes_when_it_publishes_itself(
        self,
    ) -> None:
        """The trigger side: the manager proposes its own terms."""
        dl, case, revision_id = self._case()
        status = self._run(
            dl,
            with_act_keys(
                ProposeEmbargoLifecycleNode(result_out={}),
                {CASE_ID: case.id_, EMBARGO_ID: revision_id},
            ),
            embargo_proposer_id=CASE_MANAGER_ACTOR,
        ).status
        assert status is py_trees.common.Status.SUCCESS
        assert revision_id in self._accepted(dl, case.id_, CASE_MANAGER_ACTOR)

    @pytest.mark.spec("CM-24-002")
    def test_a_run_that_published_no_proposer_is_a_wiring_fault(self) -> None:
        """No node published the proposer: an internal error, nothing
        recorded, never the executing actor guessed in its place."""
        dl, case, revision_id = self._case()
        result = self._run(
            dl,
            with_act_keys(
                ProposeEmbargoLifecycleNode(result_out={}),
                {CASE_ID: case.id_, EMBARGO_ID: revision_id},
            ),
        )
        assert result.status is py_trees.common.Status.FAILURE
        assert result.internal_error
        assert revision_id not in self._accepted(
            dl, case.id_, CASE_MANAGER_ACTOR
        )

    def test_an_embargo_the_store_lacks_is_refused(self) -> None:
        """No embargo given and none stored: FAILURE, nothing proposed."""
        dl, case, _ = self._case()
        missing = f"{case.id_}/embargo_events/missing"
        result = self._run(
            dl,
            with_act_keys(
                ProposeEmbargoLifecycleNode(result_out={}),
                {CASE_ID: case.id_, EMBARGO_ID: missing},
            ),
            embargo_proposer_id=CASE_MANAGER_ACTOR,
        )
        assert result.status is py_trees.common.Status.FAILURE
        stored = cast(VulnerabilityCase, dl.read(case.id_))
        assert missing not in [e.id_ for e in stored.embargo_register]

    def test_the_stored_embargo_is_read_once(self) -> None:
        """The register step and the transition share one store read."""
        dl, case, revision_id = self._case()
        reads: list[str] = []
        read = dl.read

        def counting_read(
            object_id: str, *args: Any, **kwargs: Any
        ) -> PersistableModel | None:
            if object_id == revision_id:
                reads.append(object_id)
            return read(object_id, *args, **kwargs)

        node = ProposeEmbargoLifecycleNode(result_out={})
        # What ``initialise()`` reads from the act's keys, set directly: the
        # test calls the step methods without a tick.
        node._case_id_value = case.id_
        node._embargo_id = revision_id
        node.datalayer = dl
        dl.read = counting_read
        node._register_step()
        node._proposed_embargo()
        assert reads == [revision_id]


class TestLifecycleNodeInternalFaults:
    """A composition fault in a lifecycle node is no lifecycle refusal."""

    @pytest.mark.spec("CLP-05-001")
    @pytest.mark.parametrize(
        "deciding", [False, True], ids=["write", "decide"]
    )
    @pytest.mark.parametrize(
        "fault", NON_REFUSAL_VULTRON_ERRORS, ids=lambda f: f.__name__
    )
    def test_an_internal_fault_is_raised_not_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        deciding: bool,
        fault: type[VultronError],
    ) -> None:
        def _raise(*_args: object, **_kwargs: object) -> None:
            raise fault("a fault of ours")

        monkeypatch.setattr(ProposeEmbargoLifecycleNode, "_transition", _raise)
        dl, case, revision_id = (
            TestProposeEmbargoLifecycleNodeOnBehalfOfAProposer()._case()
        )
        node = ProposeEmbargoLifecycleNode(result_out={})
        if deciding:
            node = node.deciding()

        result = run_tree(
            BTBridge(datalayer=dl, sync_port=SyncActivityAdapter(dl)),
            tree=with_act_keys(
                node, {CASE_ID: case.id_, EMBARGO_ID: revision_id}
            ),
            actor_id=CASE_MANAGER_ACTOR,
            embargo_proposer_id=CASE_MANAGER_ACTOR,
        )

        assert result.status is py_trees.common.Status.FAILURE
        assert result.internal_error
