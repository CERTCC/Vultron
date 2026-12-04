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

"""Unit tests for embargo teardown nodes (teardown.py)."""

import logging
from typing import Any, cast
from unittest.mock import ANY, MagicMock, patch

import py_trees
import pytest

from test.core.behaviors.embargo.nodes.conftest import (
    CASE_MANAGER_ACTOR,
    OTHER_PARTICIPANT_ACTOR,
    make_case_and_embargo,
    make_case_with_manager,
    setup_blackboard,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import in_act
from test.support.embargo_register import propose
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors import act_keys
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.embargo.nodes import EMBARGO_TEARDOWN_SEMANTIC_TYPE
from vultron.core.behaviors.embargo.nodes.teardown import (
    ApplyEmbargoTeardownNode,
    ClearActiveEmbargoNode,
    SendAnnounceEmbargoEventNode,
)
from vultron.core.behaviors.embargo.nodes.teardown_guards import (
    HasEmbargoActiveNode,
)
from vultron.core.behaviors.embargo.nodes.termination_cause_guard import (
    TerminationCauseIsAdmissibleNode,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_termination import (
    DEFAULT_TERMINATION_SUMMARY,
    EmbargoTermination,
    FixDeployedCause,
    FixReadyCause,
    TerminationCauseKind,
    ThreatSignal,
)
from vultron.core.models.protocols import PersistableModel
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import (
    EmbargoRegisterStatus,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import VultronValidationError
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant

ACTOR_ID = "https://example.org/actors/vendor"


def _e1(case: VulnerabilityCase) -> str:
    """The id of the embargo ``make_case_and_embargo`` puts in force."""
    return f"{case.id_}/embargo_events/e1"


def _setup_blackboard_with_factory(
    dl: SqliteDataLayer,
    factory: MagicMock,
    actor_id: str = ACTOR_ID,
) -> None:
    """Write datalayer, actor_id, and trigger_activity_factory to blackboard."""
    py_trees.blackboard.Blackboard.enable_activity_stream()
    bb = py_trees.blackboard.Client(name="test-factory-setup")
    for key in ("datalayer", "actor_id", "trigger_activity_factory"):
        bb.register_key(key=key, access=py_trees.common.Access.WRITE)
    bb.datalayer = dl
    bb.actor_id = actor_id
    bb.trigger_activity_factory = factory


class TestHasEmbargoActiveNode:
    """Tests for HasEmbargoActiveNode."""

    def test_returns_success_when_em_active(self) -> None:
        """Returns SUCCESS when EM state is ACTIVE."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("hea1", em_state=EM.ACTIVE)
        dl.create(case)

        setup_blackboard(dl)
        node = HasEmbargoActiveNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(node, {act_keys.CASE_ID: case.id_})
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS

    def test_returns_success_when_em_revise(self) -> None:
        """Returns SUCCESS when EM state is REVISE (also an active embargo)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("hea2", em_state=EM.REVISE)
        dl.create(case)

        setup_blackboard(dl)
        node = HasEmbargoActiveNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(node, {act_keys.CASE_ID: case.id_})
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS

    def test_returns_failure_when_em_exited(self) -> None:
        """Returns FAILURE when EM state is EXITED (teardown already done)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("hea3", em_state=EM.EXITED)
        dl.create(case)

        setup_blackboard(dl)
        node = HasEmbargoActiveNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(node, {act_keys.CASE_ID: case.id_})
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.FAILURE

    def test_returns_failure_when_case_missing(self) -> None:
        """Returns FAILURE when case is not found in the DataLayer."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        setup_blackboard(dl)

        node = HasEmbargoActiveNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: "https://example.org/cases/nonexistent"},
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.FAILURE


class TestTerminationCauseIsAdmissibleNode:
    """A THREAT_SIGNAL cause is the CASE_MANAGER's alone (EMB-13-005)."""

    @staticmethod
    def _tick(
        suffix: str, sender: str, termination: EmbargoTermination
    ) -> TerminationCauseIsAdmissibleNode:
        case, _, dl = make_case_with_manager(suffix)
        setup_blackboard(dl)
        node = TerminationCauseIsAdmissibleNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: termination,
                    act_keys.CASE_ID: case.id_,
                    act_keys.SENDER_ID: sender,
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()
        return node

    @pytest.mark.spec("EMB-13-005")
    def test_the_case_manager_may_name_a_threat_signal(self) -> None:
        node = self._tick(
            "tca-manager",
            CASE_MANAGER_ACTOR,
            EmbargoTermination.threat([ThreatSignal.X]),
        )
        assert node.status == py_trees.common.Status.SUCCESS

    @pytest.mark.spec("EMB-13-005")
    def test_a_participant_threat_signal_is_refused(self) -> None:
        node = self._tick(
            "tca-owner",
            OTHER_PARTICIPANT_ACTOR,
            EmbargoTermination.threat([ThreatSignal.X]),
        )
        assert node.status == py_trees.common.Status.FAILURE
        assert "case status update" in node.feedback_message

    @pytest.mark.spec("EMB-13-005")
    @pytest.mark.parametrize(
        "termination",
        [
            EmbargoTermination.other(),
            EmbargoTermination(
                cause=FixReadyCause(vendors=[OTHER_PARTICIPANT_ACTOR]),
            ),
        ],
        ids=["no-cause", "fix-ready"],
    )
    def test_a_participant_may_name_any_other_cause(
        self, termination: EmbargoTermination
    ) -> None:
        node = self._tick("tca-other", OTHER_PARTICIPANT_ACTOR, termination)
        assert node.status == py_trees.common.Status.SUCCESS

    @pytest.mark.spec("EMB-13-005")
    def test_a_threat_signal_with_no_case_manager_is_refused(self) -> None:
        """No CASE_MANAGER resolves, so no sender is it: refused."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("tca-nomgr")
        dl.create(case)
        setup_blackboard(dl)
        node = TerminationCauseIsAdmissibleNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.threat(
                        [ThreatSignal.X]
                    ),
                    act_keys.CASE_ID: case.id_,
                    act_keys.SENDER_ID: CASE_MANAGER_ACTOR,
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()
        assert node.status == py_trees.common.Status.FAILURE
        assert "case status update" in node.feedback_message

    @pytest.mark.spec("EMB-13-005")
    def test_a_threat_signal_on_a_missing_case_fails(self) -> None:
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        setup_blackboard(dl)
        node = TerminationCauseIsAdmissibleNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.threat(
                        [ThreatSignal.P]
                    ),
                    act_keys.CASE_ID: "https://example.org/cases/nonexistent",
                    act_keys.SENDER_ID: CASE_MANAGER_ACTOR,
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()
        assert node.status == py_trees.common.Status.FAILURE


class TestClearActiveEmbargoNode:
    """Tests for ClearActiveEmbargoNode."""

    @pytest.mark.spec("EMB-07-001")
    def test_transitions_em_active_to_exited_and_clears_pointer(self) -> None:
        """Terminates the ACTIVE entry: EM derives EXITED and no embargo is active."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen1", em_state=EM.ACTIVE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == EM.EXITED
        assert updated.active_embargo is None

    @pytest.mark.spec("EP-08-003")
    @pytest.mark.spec("EP-08-004")
    def test_teardown_forgets_every_open_revision(self) -> None:
        """The replay path cancels every open revision and prunes the index.

        ``ClearActiveEmbargoNode`` applies the ``TERMINATE`` step through
        the one apply function, so the embargo in force is terminated and
        every open revision of it cancelled in one register step — the same
        step the trigger side applies (EP-08-004, ADR-0113, ADR-0122,
        ADR-0124).  Each cancelled proposal
        leaves the open-proposal index too (EP-08-003).
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _embargo = make_case_and_embargo("caen1r", em_state=EM.ACTIVE)
        revisions = [
            f"{case.id_}/embargo_events/revision",
            f"{case.id_}/embargo_events/revision2",
        ]
        propose(case, *revisions)
        case.pending_embargo_proposal_index = {
            rid: f"{rid}/proposal" for rid in revisions
        }
        assert case.em_state == EM.REVISE
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.EXITED
        assert updated.active_embargo is None
        assert updated.proposed_embargo_ids == []
        assert updated.pending_embargo_proposal_index == {}
        assert {
            e.id_: e.status
            for e in updated.embargo_register
            if e.id_ in revisions
        } == {rid: EmbargoRegisterStatus.CANCELLED for rid in revisions}

    def test_teardown_logged_in_narrative_form(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """EM ACTIVE → EXITED is logged at INFO (SL-04-001, AC-16)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen-narr", em_state=EM.ACTIVE)
        dl.create(case)

        setup_blackboard(dl, actor_id=ACTOR_ID)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()

        with caplog.at_level(logging.INFO):
            with in_act():
                bt.tick()

        narrative = [
            r
            for r in caplog.records
            if "embargo ACTIVE → EXITED" in r.getMessage()
            and r.levelno == logging.INFO
        ]
        assert narrative, "Expected a narrative embargo-teardown line"
        assert (
            narrative[0].getMessage()
            == f"Actor '{ACTOR_ID}' embargo ACTIVE → EXITED"
            f" for case '{case.id_}'"
        )

    def test_cleared_embargo_detail_line_is_debug(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The verbose "Cleared active embargo" detail line is DEBUG."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen-detail", em_state=EM.ACTIVE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()

        with caplog.at_level(logging.DEBUG):
            with in_act():
                bt.tick()

        detail = [
            r
            for r in caplog.records
            if "Cleared active embargo" in r.getMessage()
        ]
        assert detail, "Expected the 'Cleared active embargo' detail line"
        assert all(r.levelno == logging.DEBUG for r in detail)

    @pytest.mark.spec("EMB-07-002")
    def test_transitions_em_revise_to_exited(self) -> None:
        """Transitions EM.REVISE → EXITED."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen2", em_state=EM.REVISE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == EM.EXITED

    @pytest.mark.spec("EMB-07-003")
    def test_idempotent_when_already_exited(self) -> None:
        """Returns SUCCESS without modifying state when EM already EXITED."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen3", em_state=EM.EXITED)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == EM.EXITED

    def test_state_sync_override_for_unexpected_em_state(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A teardown with no embargo in force is logged and changes nothing.

        The register refuses to terminate an embargo that is not ``ACTIVE``
        (ADR-0122), so the step is skipped, leaving the case as it was.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen4", em_state=EM.NONE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()

        with caplog.at_level(logging.INFO):
            with in_act():
                bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert not node.applied
        assert "teardown skipped" in node.feedback_message
        assert not any(
            "Cleared active embargo" in r.getMessage() for r in caplog.records
        )
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.NONE
        assert updated.embargo_register == []

    @pytest.mark.spec("CM-23-016")
    def test_ends_only_the_embargo_the_update_names(self) -> None:
        """A ``Remove`` naming an embargo not in force ends nothing, even
        though another embargo is in force (ADR-0122, #4294 AC-3)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen-named", em_state=EM.REVISE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: f"{case.id_}/embargo_events/e2",
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert not node.applied
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.REVISE
        assert updated.active_embargo_id == _e1(case)

    def test_returns_failure_when_case_missing(self) -> None:
        """Returns FAILURE when the case is not found in the DataLayer."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        setup_blackboard(dl)

        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: "https://example.org/cases/nonexistent",
                    act_keys.EMBARGO_ID: "https://example.org/cases/nonexistent/embargo_events/e1",
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.FAILURE

    def test_single_save_call(self) -> None:
        """The register step deriving EM EXITED is saved in one write."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen5", em_state=EM.ACTIVE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()

        writes: list[object] = []
        original_save, original_save_many = dl.save, dl.save_many

        def recording_save(obj: PersistableModel) -> None:
            writes.append(obj)
            return original_save(obj)

        def recording_save_many(objs: list[PersistableModel]) -> None:
            writes.append(list(objs))
            return original_save_many(objs)

        dl.save = recording_save
        dl.save_many = recording_save_many
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        assert len(writes) == 1, f"Expected exactly 1 write, got {writes}"

    @pytest.mark.spec("CM-23-016")
    def test_writes_through_the_one_apply_function(self) -> None:
        """The step is applied by ``apply_embargo_change`` (ADR-0124); a
        step it refuses is a refusal, and nothing is written."""
        from vultron.core.behaviors.embargo.nodes import teardown
        from vultron.errors import VultronEntryRefusedError

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _ = make_case_and_embargo("caen-apply", em_state=EM.ACTIVE)
        dl.create(case)

        setup_blackboard(dl)
        node = ClearActiveEmbargoNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.TERMINATION: EmbargoTermination.other(),
                    act_keys.CASE_ID: case.id_,
                    act_keys.EMBARGO_ID: _e1(case),
                },
            )
        )
        bt.setup()

        with patch.object(
            teardown,
            "apply_embargo_change",
            side_effect=VultronEntryRefusedError("refused"),
        ):
            with in_act():
                bt.tick()

        assert node.status == py_trees.common.Status.FAILURE
        assert node.refused
        unchanged = cast(VulnerabilityCase, dl.read(case.id_))
        assert unchanged.current_status.em.state == EM.ACTIVE


_NO_TERMINATION = object()


def _termination_entry(
    case_id: str,
    embargo_id: str | None,
    cause: object = None,
    *,
    termination: object = _NO_TERMINATION,
    activity_id: str | None = "",
    inline: bool = True,
) -> CaseLedgerEntry:
    """The CASE_MANAGER's termination ``Update(EmbargoEvent)`` entry naming
    *embargo_id*, its termination naming *cause* (``OTHER`` by default).

    *termination* replaces the whole termination (``None`` leaves it out);
    an *activity_id* of ``None`` leaves the snapshot's id out; *inline*
    ``False`` names the embargo by its bare id.
    """
    entry_id = f"{case_id}/activities/terminate"
    carried: dict[str, object] = {
        "id": embargo_id,
        "type": "EmbargoEvent",
        "status": "TERMINATED",
    }
    if termination is _NO_TERMINATION:
        carried["termination"] = {
            "cause": cause if cause is not None else {"kind": "OTHER"}
        }
    elif termination is not None:
        carried["termination"] = termination
    snapshot: dict[str, object] = {
        "type": "Update",
        "object": (
            (carried if inline else embargo_id)
            if embargo_id is not None
            else None
        ),
        "published": now_utc().isoformat(),
        "context": case_id,
    }
    if activity_id is not None:
        snapshot["id"] = activity_id or entry_id
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=case_id,
            log_index=0,
            object_id=entry_id,
            semantic_type=EMBARGO_TEARDOWN_SEMANTIC_TYPE,
            payload_snapshot=snapshot,
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


def _copy_node(
    dl: SqliteDataLayer, entry: CaseLedgerEntry
) -> ApplyEmbargoTeardownNode:
    node = ApplyEmbargoTeardownNode()
    node.datalayer = dl
    node.actor_id = ACTOR_ID
    # A refused step reports the divergence through this port (SYNC-16-001).
    node.trigger_activity_factory = MagicMock()
    node.activity = type("Carrier", (), {"log_entry": entry})()
    # Ticked by hand, outside a tree run: the act's instant is stated here.
    node._require_act_instant = authored_at
    return node


class TestApplyEmbargoTeardownNode:
    """The ``EmbargoTeardown`` replica slot copies a termination entry."""

    @staticmethod
    def _store(
        suffix: str, em_state: EM
    ) -> tuple[SqliteDataLayer, VulnerabilityCase]:
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, embargo = make_case_and_embargo(suffix, em_state=em_state)
        dl.create(case)
        dl.create(embargo)
        return dl, case

    @pytest.mark.spec("EMB-07-001")
    @pytest.mark.spec("CM-23-016")
    def test_transitions_em_active_to_exited(self) -> None:
        """The entry's step terminates the embargo it names: EXITED."""
        dl, case = self._store("atn1", EM.ACTIVE)

        status = _copy_node(
            dl, _termination_entry(case.id_, _e1(case))
        ).update()

        assert status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == EM.EXITED
        assert updated.active_embargo is None
        # The entry's termination is stored as the ledgered Update records
        # it, naming the entry's Update as causedBy (EMB-13-010).
        assert updated.embargo_termination == (
            EmbargoTermination.other().ledgered(
                f"{case.id_}/activities/terminate"
            )
        )

    @pytest.mark.spec("EMB-13-010")
    @pytest.mark.spec("EMB-13-016")
    def test_stores_the_termination_the_entry_carries(self) -> None:
        """The entry's cause and reason are stored as carried, and
        ``causedBy`` names the ledgered Update itself, whatever act the
        sender named: the replica works no cause out (EMB-13-017)."""
        dl, case = self._store("atn-carried", EM.ACTIVE)
        carried = {
            "cause": {"kind": "FIX_DEPLOYED"},
            "causedBy": "https://example.org/activities/owner-ends",
            "summary": "The fix is out.",
        }

        status = _copy_node(
            dl, _termination_entry(case.id_, _e1(case), termination=carried)
        ).update()

        assert status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.embargo_termination == EmbargoTermination(
            cause=FixDeployedCause(),
            caused_by=f"{case.id_}/activities/terminate",
            summary="The fix is out.",
        )

    @pytest.mark.spec("EMB-13-010")
    def test_a_termination_with_no_summary_takes_the_default_reason(
        self,
    ) -> None:
        """A reason the sender gave none of is the cause kind's default, as
        the CASE_MANAGER stores it, so every node stores the same one."""
        dl, case = self._store("atn-nosummary", EM.ACTIVE)

        _copy_node(dl, _termination_entry(case.id_, _e1(case))).update()

        recorded = cast(
            VulnerabilityCase, dl.read(case.id_)
        ).embargo_termination
        assert recorded is not None
        assert recorded.caused_by == f"{case.id_}/activities/terminate"
        assert (
            recorded.summary
            == DEFAULT_TERMINATION_SUMMARY[TerminationCauseKind.OTHER]
        )

    def test_teardown_logged_at_info(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The copied teardown is a lifecycle milestone, logged at INFO."""
        dl, case = self._store("atn-log", EM.ACTIVE)

        with caplog.at_level(logging.INFO):
            _copy_node(dl, _termination_entry(case.id_, _e1(case))).update()

        assert any(
            r.levelno == logging.INFO
            and "copied" in r.getMessage()
            and case.id_ in r.getMessage()
            for r in caplog.records
        )

    @pytest.mark.spec("EMB-07-002")
    @pytest.mark.spec("EP-08-004")
    def test_transitions_em_revise_to_exited_cancelling_the_revision(
        self,
    ) -> None:
        """REVISE → EXITED: the open revision is cancelled in the same step."""
        dl, case = self._store("atn2", EM.REVISE)

        status = _copy_node(
            dl, _termination_entry(case.id_, _e1(case))
        ).update()

        assert status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == EM.EXITED
        assert updated.proposed_embargo_ids == []
        statuses = {e.id_: e.status for e in updated.embargo_register}
        assert statuses[f"{case.id_}/embargo_events/e2"] is (
            EmbargoRegisterStatus.CANCELLED
        )

    @pytest.mark.spec("EMB-07-003")
    def test_idempotent_when_already_exited(self) -> None:
        """An entry whose embargo has already ended changes nothing."""
        dl, case = self._store("atn3", EM.EXITED)
        before = cast(VulnerabilityCase, dl.read(case.id_)).embargo_register

        status = _copy_node(
            dl, _termination_entry(case.id_, _e1(case))
        ).update()

        assert status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.embargo_register == before

    @pytest.mark.spec("CM-23-016")
    def test_ends_the_embargo_the_entry_names_never_the_local_one(
        self,
    ) -> None:
        """An entry naming an embargo not in force here ends nothing, even
        with another in force (#4294 AC-3): as on the CASE_MANAGER, where
        such an ``Update`` is ledgered with no effect (CLP-02-013)."""
        dl, case = self._store("atn-named", EM.REVISE)
        node = _copy_node(
            dl, _termination_entry(case.id_, f"{case.id_}/embargo_events/e2")
        )

        status = node.update()

        assert status == py_trees.common.Status.SUCCESS
        assert "not the one in force" in node.feedback_message
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.REVISE
        assert updated.active_embargo_id == _e1(case)

    @pytest.mark.spec("EMB-13-001")
    def test_leaves_consent_rows_and_leaves_nobody_a_signatory(self) -> None:
        """Teardown writes no consent: rows stay, but no embargo is in force."""
        dl, case = self._store("atn5", EM.ACTIVE)
        participant = make(
            as_CaseParticipant,
            id_=f"{case.id_}/participants/p1",
            attributed_to="https://example.org/users/finder",
            embargo_consents=[
                EmbargoConsent(
                    embargo_id=_e1(case),
                    state=EmbargoConsentState.AGREED,
                )
            ],
        )
        stored = cast(VulnerabilityCase, dl.read(case.id_))
        stored.case_participants.append(participant.id_)
        stored.actor_participant_index["https://example.org/users/finder"] = (
            participant.id_
        )
        dl.save(stored)
        dl.create(participant)
        assert participant.is_signatory(stored.active_embargo_id)

        status = _copy_node(
            dl, _termination_entry(case.id_, _e1(case))
        ).update()

        assert status == py_trees.common.Status.SUCCESS
        updated_case = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated_case.active_embargo_id is None
        updated_p = cast(as_CaseParticipant, dl.read(participant.id_))
        assert updated_p.embargo_consents == participant.embargo_consents
        assert not updated_p.is_signatory(updated_case.active_embargo_id)

    def test_returns_success_when_case_missing(self) -> None:
        """A case this replica does not hold is skipped (Regime 2)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        missing = "https://example.org/cases/nonexistent"

        status = _copy_node(
            dl, _termination_entry(missing, f"{missing}/embargo_events/e1")
        ).update()

        assert status == py_trees.common.Status.SUCCESS

    @pytest.mark.spec("EMB-13-012")
    @pytest.mark.parametrize(
        "entry_kwargs",
        [
            {"cause": "END_TIME_REACHED"},
            {"cause": {"kind": "LEAK"}},
            {"names_embargo": False},
            {"inline": False},
            {"activity_id": None},
            {"termination": None},
            {"termination": {"summary": "no cause"}},
        ],
        ids=[
            "bare-kind",
            "unknown-kind",
            "no-embargo",
            "embargo-not-inline",
            "no-activity-id",
            "no-termination",
            "termination-with-no-cause",
        ],
    )
    def test_refuses_a_malformed_entry(
        self, entry_kwargs: dict[str, Any]
    ) -> None:
        """A malformed or missing termination, or an entry that names no
        inline embargo or no act: FAILURE, unchanged, not persisted."""
        dl, case = self._store("atn-bad", EM.ACTIVE)
        kwargs = dict(entry_kwargs)
        names_embargo = kwargs.pop("names_embargo", True)
        entry = _termination_entry(
            case.id_, _e1(case) if names_embargo else None, **kwargs
        )

        status = _copy_node(dl, entry).update()

        assert status == py_trees.common.Status.FAILURE
        assert cast(VulnerabilityCase, dl.read(case.id_)).em_state is (
            EM.ACTIVE
        )

    @pytest.mark.spec("EMB-18-003")
    def test_refuses_an_end_time_entry_whose_embargo_it_cannot_read(
        self,
    ) -> None:
        """An ``END_TIME_REACHED`` against an unreadable embargo fails
        closed: FAILURE, nothing written, nothing raised."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, _embargo = make_case_and_embargo(
            "atn-unread", em_state=EM.ACTIVE
        )
        dl.create(case)  # the embargo record itself is not stored
        node = _copy_node(
            dl,
            _termination_entry(
                case.id_, _e1(case), {"kind": "END_TIME_REACHED"}
            ),
        )

        status = node.update()

        assert status == py_trees.common.Status.FAILURE
        assert "Refused teardown entry" in node.feedback_message
        assert cast(VulnerabilityCase, dl.read(case.id_)).em_state is (
            EM.ACTIVE
        )

    @pytest.mark.spec("CM-23-016")
    def test_a_step_the_apply_function_refuses_is_held_for_gap_handling(
        self,
    ) -> None:
        """Its received Announce is held, never patched over (ADR-0124)."""
        from vultron.core.models.received_activity_record import (
            ReceivedActivityRecord,
            ReceivedStage,
        )
        from vultron.core.services.held_ledger_announces import (
            held_ledger_announces,
        )
        from vultron.errors import VultronEntryRefusedError

        dl, case = self._store("atn-gap", EM.ACTIVE)
        entry = _termination_entry(case.id_, _e1(case))
        node = _copy_node(dl, entry)
        announce_id = "https://example.org/activities/announce-atn-gap"
        node.activity = type(
            "Carrier", (), {"log_entry": entry, "activity_id": announce_id}
        )()
        # Intake recorded the Announce that carried the entry (CLP-10-017).
        dl.save(
            ReceivedActivityRecord(
                activity_id=announce_id,
                received_body=f'{{"id": "{announce_id}", "type": "Announce"}}',
                stage=ReceivedStage.HELD,
                replay_owed=False,
                received_at=ACT_AT,
            )
        )

        with patch(
            "vultron.core.behaviors.sync.nodes.embargo_copy_effect"
            ".apply_embargo_change",
            side_effect=VultronEntryRefusedError("diverged"),
        ):
            status = node.update()

        assert status == py_trees.common.Status.FAILURE
        assert node.refused_into_gap
        assert [
            h.activity_id for h in held_ledger_announces(dl, case.id_)
        ] == [announce_id]
        assert cast(VulnerabilityCase, dl.read(case.id_)).em_state is (
            EM.ACTIVE
        )

    @pytest.mark.spec("SYNC-14-006")
    def test_a_refused_step_the_bound_cannot_hold_is_not_marked_held(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With the holding area full, the refusal is reported as not held."""
        from vultron.core.models.received_activity_record import (
            ReceivedActivityRecord,
            ReceivedStage,
        )
        from vultron.core.services import held_ledger_announces
        from vultron.errors import VultronEntryRefusedError

        monkeypatch.setattr(
            held_ledger_announces, "DEFAULT_HELD_LEDGER_ANNOUNCES_MAX", 0
        )
        dl, case = self._store("atn-gap-full", EM.ACTIVE)
        entry = _termination_entry(case.id_, _e1(case))
        node = _copy_node(dl, entry)
        announce_id = "https://example.org/activities/announce-atn-gap-full"
        node.activity = type(
            "Carrier", (), {"log_entry": entry, "activity_id": announce_id}
        )()
        dl.save(
            ReceivedActivityRecord(
                activity_id=announce_id,
                received_body=f'{{"id": "{announce_id}", "type": "Announce"}}',
                stage=ReceivedStage.HELD,
                replay_owed=False,
                received_at=ACT_AT,
            )
        )

        with patch(
            "vultron.core.behaviors.sync.nodes.embargo_copy_effect"
            ".apply_embargo_change",
            side_effect=VultronEntryRefusedError("diverged"),
        ):
            status = node.update()

        assert status == py_trees.common.Status.FAILURE
        assert not node.refused_into_gap
        assert "holding area bound dropped its Add" in (node.feedback_message)

    @pytest.mark.spec("SYNC-14-001")
    def test_a_refused_step_with_no_activity_to_hold_is_a_wiring_error(
        self,
    ) -> None:
        """An event that names no activity cannot be held: a wiring fault."""
        from vultron.errors import VultronEntryRefusedError, VultronWiringError

        dl, case = self._store("atn-gap-noid", EM.ACTIVE)
        node = _copy_node(dl, _termination_entry(case.id_, _e1(case)))

        with (
            patch(
                "vultron.core.behaviors.sync.nodes.embargo_copy_effect"
                ".apply_embargo_change",
                side_effect=VultronEntryRefusedError("diverged"),
            ),
            pytest.raises(VultronWiringError, match="names no activity"),
        ):
            node.update()


# ---------------------------------------------------------------------------
# SendAnnounceEmbargoEventNode
# ---------------------------------------------------------------------------


class TestSendAnnounceEmbargoEventNode:
    """Tests for SendAnnounceEmbargoEventNode."""

    def _make_factory(self) -> MagicMock:
        factory = MagicMock()
        factory.announce_embargo.return_value = (
            "https://example.org/activities/announce1",
            {},
        )
        return factory

    def test_emits_announce_activity_and_queues_to_outbox(self) -> None:
        """Node calls announce_embargo and queues the activity to outbox."""
        case, _, dl = make_case_with_manager("saee1", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("saee1")
        factory = self._make_factory()

        _setup_blackboard_with_factory(dl, factory)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: case.id_, act_keys.EMBARGO_ID: embargo.id_},
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        factory.announce_embargo.assert_called_once_with(
            embargo_id=embargo.id_,
            case_id=case.id_,
            actor=ACTOR_ID,
            to=[CASE_MANAGER_ACTOR],
            # Run with no received act: nothing to name (RF-08-005).
            in_reply_to=None,
            at=ANY,
        )
        outbox = dl.outbox_list()
        assert "https://example.org/activities/announce1" in outbox

    def test_returns_success_when_factory_unavailable(self) -> None:
        """Node returns SUCCESS (skips gracefully) when no factory is set."""
        case, _, dl = make_case_with_manager("saee2", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("saee2")

        setup_blackboard(dl, actor_id=ACTOR_ID)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: case.id_, act_keys.EMBARGO_ID: embargo.id_},
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS

    def test_returns_failure_when_case_not_found(self) -> None:
        """Node returns FAILURE when the case cannot be read from the DataLayer."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        factory = self._make_factory()

        _setup_blackboard_with_factory(dl, factory)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {
                    act_keys.CASE_ID: "https://example.org/cases/missing",
                    act_keys.EMBARGO_ID: "https://example.org/cases/missing/embargo_events/e1",
                },
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.FAILURE
        factory.announce_embargo.assert_not_called()

    def test_returns_success_when_no_case_manager(self) -> None:
        """Node returns SUCCESS (skips gracefully) when no CASE_MANAGER is found."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, embargo = make_case_and_embargo("saee4", em_state=EM.ACTIVE)
        dl.create(case)  # no CASE_MANAGER participant
        factory = self._make_factory()

        _setup_blackboard_with_factory(dl, factory)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: case.id_, act_keys.EMBARGO_ID: embargo.id_},
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.SUCCESS
        factory.announce_embargo.assert_not_called()

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "CM-24-014: SendAnnounceEmbargoEventNode returns SUCCESS with a "
            "warning when the roster names no CASE_MANAGER. Tracked by #3964 "
            "(Concern #3918, ADR-0113)."
        ),
    )
    @pytest.mark.spec("CM-24-014", "CM-24-008")
    def test_fails_when_no_case_manager(self) -> None:
        """A roster with no CASE_MANAGER is a fault: FAILURE, not a skip."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case, embargo = make_case_and_embargo("saee4b", em_state=EM.ACTIVE)
        dl.create(case)  # no CASE_MANAGER participant
        factory = self._make_factory()

        _setup_blackboard_with_factory(dl, factory)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: case.id_, act_keys.EMBARGO_ID: embargo.id_},
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.FAILURE
        factory.announce_embargo.assert_not_called()

    def test_returns_failure_when_factory_refuses(self) -> None:
        """Node returns FAILURE when the factory refuses the activity."""
        case, _, dl = make_case_with_manager("saee5", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("saee5")
        factory = self._make_factory()
        factory.announce_embargo.side_effect = VultronValidationError("boom")

        _setup_blackboard_with_factory(dl, factory)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: case.id_, act_keys.EMBARGO_ID: embargo.id_},
            )
        )
        bt.setup()
        with in_act():
            bt.tick()

        assert node.status == py_trees.common.Status.FAILURE

    @pytest.mark.spec("BTND-09-004")
    def test_outbox_write_failure_leaves_the_tree(self) -> None:
        """A failed outbox write is a store fault: it escapes, never SUCCESS."""
        case, _, dl = make_case_with_manager("saee6", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("saee6")
        factory = self._make_factory()

        _setup_blackboard_with_factory(dl, factory)
        node = SendAnnounceEmbargoEventNode()
        bt = py_trees.trees.BehaviourTree(
            root=with_act_keys(
                node,
                {act_keys.CASE_ID: case.id_, act_keys.EMBARGO_ID: embargo.id_},
            )
        )
        bt.setup()

        patch_target = (
            "vultron.core.behaviors.embargo.nodes.emit.add_activity_to_outbox"
        )
        with (
            patch(patch_target, side_effect=RuntimeError("outbox error")),
            in_act(),
            pytest.raises(RuntimeError, match="outbox error"),
        ):
            bt.tick()

        factory.announce_embargo.assert_called_once()
