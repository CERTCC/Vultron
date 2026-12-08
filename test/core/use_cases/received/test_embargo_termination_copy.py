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

"""Termination commits first and replays by copying (#4714, ADR-0124).

The CASE_MANAGER decides a termination, commits the termination ``Update(EmbargoEvent)``
entry that carries the ``TERMINATE`` step, and only then applies it through
the one apply function.  The ``Update`` entry is the whole step, the
``CANCEL`` of every open proposal included (EP-08-004, ADR-0122), so no other
embargo or consent entry follows it.  A replica copies the entry through the
same function and reaches the CASE_MANAGER's register and rows.  Each actor
has its own store (TB-06-007); a replica is handed the CASE_MANAGER's ledger
broadcast and nothing else.
"""

from datetime import timedelta
from typing import Any, Never, cast

import py_trees
import pytest

from test.support.act_runner import run_tree
from test.support.clock_decisions import run_end_time_check
from test.support.embargo_register import (
    propose,
    retime,
    write_consent_rows,
)
from test.support.ledger import committed_semantic_types, fail_commits
from test.support.objects import authored_at
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.nodes import EMBARGO_TEARDOWN_SEMANTIC_TYPE
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.models._helpers import now_utc
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent_semantic_types import (
    CONSENT_ROW_VERBS,
)
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    EndTimeReachedCause,
    OtherCause,
    TerminationCauseKind,
    TerminationRequest,
    ThreatSignal,
    ThreatSignalTermination,
)
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus

from ._ledger_network import (
    MANAGER,
    REPLICAS,
    LedgerNetwork,
)


def _net(name: str) -> LedgerNetwork:
    """An embargoed case with one open revision, the same in every store.

    The revision makes the termination's ``CANCEL`` part of the step under
    test (EP-08-004).  The index entry for the revision exercises EP-08-003.
    """
    net = LedgerNetwork(f"https://example.org/cases/{name}")
    revision = f"{net.case_id}/embargo_events/revision"
    for dl in net.stores.values():
        case = cast(VulnerabilityCase, dl.read(net.case_id))
        propose(case, revision)
        case.pending_embargo_proposal_index[revision] = (
            f"{net.case_id}/activities/revision-proposal"
        )
        dl.save(case)
        write_consent_rows(dl, case)
    assert net.case(MANAGER).em_state is EM.REVISE
    return net


def _end_time_passed(net: LedgerNetwork) -> None:
    """Move the embargo in force's end time an hour into the past, in every
    store."""
    ended = now_utc() - timedelta(hours=1)
    for dl in net.stores.values():
        retime(dl, net.case_id, net.initial_embargo_id, ended)


def _bridge(net: LedgerNetwork) -> BTBridge:
    dl = net.stores[MANAGER]
    return BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )


def _cascade(
    net: LedgerNetwork,
    termination: TerminationRequest | None = None,
) -> py_trees.common.Status:
    """The CASE_MANAGER's cascade termination: no use case builds the
    ``Update``."""
    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=termination
            or ThreatSignalTermination(signals=[ThreatSignal.X]),
        ),
        actor_id=MANAGER,
    )
    return result.status


def _trigger(net: LedgerNetwork) -> py_trees.common.Status:
    """The CASE_MANAGER's own terminate trigger: an early end, its ``Update``
    built by the trigger's builder, as ``SvcTerminateEmbargoUseCase``
    builds it."""
    factory = TriggerActivityAdapter(net.stores[MANAGER])

    def _builder(to: list[str] | None) -> tuple[str, str]:
        return factory.terminate_embargo(
            embargo_id=net.initial_embargo_id,
            case_id=net.case_id,
            actor=MANAGER,
            termination=EmbargoTermination.other(),
            to=to,
            in_reply_to=None,
            at=authored_at(),
        )

    result = run_tree(
        _bridge(net),
        terminate_embargo_bt(
            case_id=net.case_id,
            result_out={},
            termination=EmbargoTermination.other(),
            activity_builder=_builder,
        ),
        actor_id=MANAGER,
    )
    return result.status


def _lazy_end_time_check(net: LedgerNetwork) -> None:
    """Run the end-time check as the clock-decision stage runs it."""
    run_end_time_check(net.stores[MANAGER], net.case_id, MANAGER)


def _rows(net: LedgerNetwork, holder: str) -> dict[str, list[dict]]:
    """Every participant's consent rows in *holder*'s store, by actor."""
    case = net.case(holder)
    rows = {}
    for actor_id, participant_id in case.actor_participant_index.items():
        record = cast(CaseParticipant, net.stores[holder].read(participant_id))
        rows[actor_id] = [
            row.model_dump(mode="json") for row in record.embargo_consents
        ]
    return rows


def _queued_terminations(net: LedgerNetwork) -> list[str]:
    """The termination ``Update`` activities the CASE_MANAGER sent.

    Its own ``Update`` is addressed to nobody and goes out inline in its
    ``Announce`` (ADR-0203), so both the ``Update`` and an ``Announce`` of
    one count.
    """
    dl = net.stores[MANAGER]
    queued = []
    for activity_id in dl.outbox_list():
        activity = cast(VultronActivity, dl.read(activity_id))
        if activity.type_ not in ("Update", "Announce"):
            continue
        update = activity.object_ if activity.type_ == "Announce" else activity
        embargo = getattr(update, "object_", None)
        if getattr(update, "type_", None) == "Update" and getattr(
            embargo, "status", None
        ) == (EmbargoRegisterStatus.TERMINATED):
            queued.append(activity_id)
    return queued


def _embargo_entry_types(net: LedgerNetwork, since: int) -> list[str]:
    """The embargo and consent semantic types committed after the first
    *since* entries."""
    embargo_types = {EMBARGO_TEARDOWN_SEMANTIC_TYPE, *CONSENT_ROW_VERBS}
    return [
        semantic_type
        for semantic_type in committed_semantic_types(
            net.stores[MANAGER], net.case_id
        )[since:]
        if semantic_type in embargo_types
    ]


class TestCaseManagerCommitsFirst:
    """AC-1: decide → trial apply → commit the ``Update`` → apply."""

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("EP-08-003")
    @pytest.mark.spec("EP-08-004")
    @pytest.mark.spec("MSM-07-006")
    @pytest.mark.parametrize("path", ["trigger", "cascade"])
    def test_the_update_is_committed_before_the_case_changes(
        self, monkeypatch: pytest.MonkeyPatch, path: str
    ) -> None:
        """At the commit the embargo is still in force; afterwards it is
        ended, every open proposal cancelled, by that one entry."""
        net = _net(f"tc-order-{path}")
        before = len(
            committed_semantic_types(net.stores[MANAGER], net.case_id)
        )
        em_at_commit: list[EM] = []

        def _record(kwargs: dict[str, Any]) -> bool:
            if kwargs["semantic_type"] == EMBARGO_TEARDOWN_SEMANTIC_TYPE:
                em_at_commit.append(net.case(MANAGER).em_state)
            return False  # observe only; every commit runs

        fail_commits(monkeypatch, when=_record)
        run = _trigger if path == "trigger" else _cascade
        assert run(net) == py_trees.common.Status.SUCCESS

        assert em_at_commit == [EM.REVISE]
        ended = net.case(MANAGER)
        assert ended.em_state is EM.EXITED
        assert {e.id_: e.status for e in ended.embargo_register} == {
            net.initial_embargo_id: EmbargoRegisterStatus.TERMINATED,
            f"{net.case_id}/embargo_events/revision": (
                EmbargoRegisterStatus.CANCELLED
            ),
        }
        assert ended.pending_embargo_proposal_index == {}
        # One activity/object pair, one entry: no cancel or consent entry.
        assert _embargo_entry_types(net, before) == [
            EMBARGO_TEARDOWN_SEMANTIC_TYPE
        ]

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("SYNC-09-002")
    @pytest.mark.parametrize("path", ["trigger", "cascade"])
    def test_a_failed_commit_leaves_the_case_file_and_outbox_unchanged(
        self, monkeypatch: pytest.MonkeyPatch, path: str
    ) -> None:
        """The #4653 defect: a teardown whose commit fails used to end the
        embargo locally with no entry.  Now nothing changes, and a retry can
        still end it."""
        net = _net(f"tc-fail-{path}")
        register, rows = net.register(MANAGER), _rows(net, MANAGER)
        failed = fail_commits(
            monkeypatch,
            when=lambda kw: (
                kw["semantic_type"] == EMBARGO_TEARDOWN_SEMANTIC_TYPE
            ),
        )

        run = _trigger if path == "trigger" else _cascade
        assert run(net) == py_trees.common.Status.FAILURE

        assert len(failed) == 1, "the teardown was never committed"
        assert net.case(MANAGER).em_state is EM.REVISE
        assert net.register(MANAGER) == register
        assert _rows(net, MANAGER) == rows
        assert _queued_terminations(net) == [], (
            "an unrecorded Update was queued"
        )
        assert EMBARGO_TEARDOWN_SEMANTIC_TYPE not in committed_semantic_types(
            net.stores[MANAGER], net.case_id
        )

        monkeypatch.undo()
        assert _cascade(net) == py_trees.common.Status.SUCCESS
        assert net.case(MANAGER).em_state is EM.EXITED

    @pytest.mark.spec("CLP-07-013")
    def test_a_refused_decision_commits_nothing(self) -> None:
        """A threat termination with no threat signal set is refused before
        any entry is committed."""
        net = _net("tc-refused")
        before = committed_semantic_types(net.stores[MANAGER], net.case_id)
        register = net.register(MANAGER)

        status = _cascade(net, ThreatSignalTermination())

        assert status == py_trees.common.Status.FAILURE
        assert committed_semantic_types(net.stores[MANAGER], net.case_id) == (
            before
        )
        assert net.register(MANAGER) == register
        assert _queued_terminations(net) == []

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("EMB-18-006")
    def test_a_step_the_trial_refuses_commits_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The trial apply runs before the commit: a step the apply function
        refuses stops the act with nothing committed or written."""
        from vultron.core.behaviors import embargo_entry_commits
        from vultron.errors import VultronEntryRefusedError

        def _refuse(*_args: object, **_kwargs: object) -> Never:
            raise VultronEntryRefusedError("the step does not apply")

        # The node trial-applies the step before the loop commits it.
        monkeypatch.setattr(embargo_entry_commits, "trial_apply", _refuse)
        net = _net("tc-trial")
        before = committed_semantic_types(net.stores[MANAGER], net.case_id)
        register = net.register(MANAGER)

        assert _cascade(net) == py_trees.common.Status.FAILURE

        assert committed_semantic_types(net.stores[MANAGER], net.case_id) == (
            before
        )
        assert net.register(MANAGER) == register
        assert _queued_terminations(net) == []

    @pytest.mark.spec("CLP-07-015")
    def test_the_update_built_before_a_refused_trial_is_not_kept(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The node builds and stores its ``Update`` before the trial that
        refuses it; nothing of that build outlives the refused act
        (ADR-0146).  Here the enclosing act transaction rolls it back too;
        the node's own ``_KEEPS_FAILED_STEP_WRITES``, which holds with no
        enclosing transaction, is pinned in ``test_failed_step_writes.py``."""
        from vultron.core.behaviors import embargo_entry_commits
        from vultron.errors import VultronEntryRefusedError

        def _refuse(*_args: object, **_kwargs: object) -> Never:
            raise VultronEntryRefusedError("the step does not apply")

        monkeypatch.setattr(embargo_entry_commits, "trial_apply", _refuse)
        net = _net("tc-trial-build")
        dl = net.stores[MANAGER]
        held = {u.id_ for u in dl.list_objects("Update")}

        assert _cascade(net) == py_trees.common.Status.FAILURE

        assert {u.id_ for u in dl.list_objects("Update")} == held


class TestReplicaCopiesTheTermination:
    """AC-2 and AC-4: a replica's register and rows equal the CASE_MANAGER's."""

    @staticmethod
    def _replay_and_compare(net: LedgerNetwork) -> None:
        manager_register = net.register(MANAGER)
        for replica in REPLICAS:
            assert EMBARGO_TEARDOWN_SEMANTIC_TYPE in net.replay_ledger(replica)
            assert net.case(replica).em_state is EM.EXITED
            assert net.register(replica) == manager_register, replica
            assert _rows(net, replica) == _rows(net, MANAGER), replica

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CLP-07-013")
    def test_an_early_termination(self) -> None:
        net = _net("tc-early")
        assert _trigger(net) == py_trees.common.Status.SUCCESS

        recorded = net.case(MANAGER).embargo_termination
        assert recorded is not None
        assert recorded.cause == OtherCause()
        # Stored as its committed Update states it (EMB-13-010).
        assert recorded.summary
        self._replay_and_compare(net)

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("EMB-13-003")
    def test_an_end_time_termination(self) -> None:
        net = _net("tc-end-time")
        _end_time_passed(net)
        _lazy_end_time_check(net)

        recorded = net.case(MANAGER).embargo_termination
        assert recorded is not None
        assert recorded.cause == EndTimeReachedCause()
        assert recorded.summary
        self._replay_and_compare(net)

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("EMB-13-004")
    @pytest.mark.spec("EMB-13-005")
    def test_a_threat_termination(self) -> None:
        """The what and the why are both copied (EMB-13-005).

        The ``Update`` carries the cause (``THREAT_SIGNAL`` with ``X``) on
        the embargo's termination, and each replica's ``TERMINATED`` embargo
        records it as the CASE_MANAGER's does.
        """
        net = _net("tc-threat")
        assert _cascade(net) == py_trees.common.Status.SUCCESS
        recorded = net.case(MANAGER).embargo_termination
        assert recorded is not None
        assert not recorded.is_end_time_reached
        assert recorded.cause is not None
        assert recorded.cause.kind is TerminationCauseKind.THREAT_SIGNAL

        self._replay_and_compare(net)
        for replica in REPLICAS:
            assert net.case(replica).embargo_termination == recorded
