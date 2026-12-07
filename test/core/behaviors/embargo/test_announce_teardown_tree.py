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

"""Integration tests for terminate_embargo_on_case_tree.

Verifies that the CASE_MANAGER's ``Announce(<the Update>)``
(``AnnounceEmbargoChangeNode``, ADR-0203) fires, and does not fire, in the
correct branches of the TeardownIfActive Selector.
"""

from typing import cast
from unittest.mock import ANY, MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.embargo.nodes.conftest import (
    CASE_MANAGER_ACTOR,
    OTHER_PARTICIPANT_ACTOR,
    make_case_and_embargo,
    make_case_with_manager,
)
from test.support.act_runner import run_tree
from test.support.objects import make
from test.support.received import TEST_SENDER_POSITION, with_evidence
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.announce_admitted_act import (
    EmitAnnounceAdmittedActNode,
)
from vultron.core.behaviors.embargo.announce_teardown_tree import (
    terminate_embargo_on_case_tree,
)
from vultron.core.models.activity import VultronActivity
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.embargo import (
    TerminateEmbargoOnCaseReceivedEvent,
)
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.received.embargo.terminate import (
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)

#: The declared rule the tree's sender guard is composed from (HP-01-008).
_REMOVE_RULE = TerminateEmbargoOnCaseReceivedUseCase.sender_entitlement

# Kept for objects that reference the vendor; the trees below execute as the
# CASE_MANAGER, which is who the ledger commit is gated on.
ACTOR_ID = "https://example.org/actors/vendor"


def _terminated(embargo: EmbargoEvent) -> EmbargoEvent:
    """*embargo* as a termination ``Update`` carries it (ADR-0203)."""
    return embargo.with_register_state(
        EmbargoRegisterStatus.TERMINATED,
        replaces=embargo.replaces,
        termination=EmbargoTermination.other(),
    )


def _carried(case: VulnerabilityCase, embargo_id: str) -> EmbargoEvent:
    """The registered embargo *embargo_id*, as the ``Update`` ending it
    carries it: its terms as the register holds them (ADR-0199)."""
    held = case.registered_embargo(embargo_id)
    assert held is not None
    return _terminated(held)


def _make_factory(
    announce_id: str = "https://example.org/activities/ann1",
) -> MagicMock:
    factory = MagicMock()
    factory.announce_admitted_act.return_value = (announce_id, "{}")
    return factory


def _make_termination_event(
    case: VulnerabilityCase,
    embargo: EmbargoEvent,
    activity_id: str,
    *,
    sender: str = CASE_MANAGER_ACTOR,
    receiver: str = CASE_MANAGER_ACTOR,
) -> TerminateEmbargoOnCaseReceivedEvent:
    """A termination Update(EmbargoEvent) received event carrying its activity.

    Its sender is the tree's: the sender guard reads a CASE_MANAGER sender
    from the activity (HP-01-008), so the two must agree.

    The tree's ledger commit builds ``payloadSnapshot`` from
    ``event.activity`` when present, and CLP-07 requires that snapshot to have a
    non-empty ``actor``.  An event with no ``activity`` falls back to dumping the
    *event*, whose ``actor_id`` serializes as ``actorId`` — so
    ``payloadSnapshot.actor`` is absent and the commit fails validation.

    Before the commit was role-gated it never ran in these tests, so the missing
    activity did not matter.  Once the store, the receiving actor and the
    CASE_MANAGER role holder were aligned the commit began executing, and the gap
    surfaced as a bare ``Status.FAILURE``.
    """
    return with_evidence(
        TerminateEmbargoOnCaseReceivedEvent(
            ledger_position=TEST_SENDER_POSITION,
            activity_id=activity_id,
            actor_id=sender,
            object_=_terminated(embargo),
            context=make(CoreObject, id_=case.id_),
            receiving_actor_id=receiver,
            activity=make(
                VultronActivity,
                id_=activity_id,
                type_="Update",
                actor=sender,
                # Addressed to the receiver, so the addressee door guard admits
                # it (HP-01-005).
                to=[receiver],
                object_=_terminated(embargo),
                context=case.id_,
            ),
        )
    )


class TestTerminateEmbargoOnCaseTreeAnnounce:
    """Verify the Announce(<the Update>) wiring in terminate_embargo_on_case_tree."""

    @pytest.mark.spec("EMB-07-001")
    @pytest.mark.spec("EMB-13-001")
    @pytest.mark.spec("EMB-19-001")
    @pytest.mark.spec("EMB-19-003")
    @pytest.mark.spec("EMB-19-004")
    def test_emits_announce_when_active_embargo_removed(self) -> None:
        """ActiveTeardown path queues the Announce of the received Update."""
        case, _, dl = make_case_with_manager("atrt1", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("atrt1")
        dl.create(embargo)
        factory = _make_factory()

        tree = terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo.id_,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo.id_),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        activity = _make_termination_event(
            case, embargo, "https://example.org/activities/remove1"
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ACTOR, activity=activity
        )

        assert result.status == py_trees.common.Status.SUCCESS
        # Authored by the executing actor — the CASE_MANAGER the commit is gated
        # on — and addressed to the case's *other* participants. It used to be
        # addressed to the manager, which once the tree became role-gated meant
        # the manager announcing the teardown to itself.
        # It announces the received Update, under an id derived from it
        # (ADR-0203, ID-04-004).
        received = "https://example.org/activities/remove1"
        factory.announce_admitted_act.assert_called_once_with(
            admitted_act_id=received,
            case_id=case.id_,
            actor=CASE_MANAGER_ACTOR,
            to=[ACTOR_ID],
            id_=EmitAnnounceAdmittedActNode.announce_id(received, ACTOR_ID),
            at=ANY,
        )
        outbox = dl.outbox_list()
        assert "https://example.org/activities/ann1" in outbox
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == EM.EXITED

    @pytest.mark.spec("EMB-13-001")
    def test_teardown_leaves_consent_rows_and_nobody_a_signatory(self) -> None:
        """Teardown writes no consent; clearing the active embargo unbinds all."""
        case, _, dl = make_case_with_manager("atrt1c", em_state=EM.ACTIVE)
        embargo_id = cast(str, case.active_embargo_id)
        dl.create(make_case_and_embargo("atrt1c")[1])
        tree = terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo_id,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo_id),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=_make_factory(),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        embargo = dl.read(embargo_id)
        assert isinstance(embargo, EmbargoEvent)
        result = run_tree(
            bridge,
            tree=tree,
            actor_id=CASE_MANAGER_ACTOR,
            activity=_make_termination_event(
                case, embargo, "https://example.org/activities/remove1c"
            ),
        )

        assert result.status == py_trees.common.Status.SUCCESS
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.active_embargo_id is None
        for participant_id in updated.actor_participant_index.values():
            participant = cast(CaseParticipant, dl.read(participant_id))
            assert participant.consent_for(embargo_id) is (
                EmbargoConsentState.AGREED
            )
            assert not participant.is_signatory(updated.active_embargo_id)

    def test_no_announce_when_embargo_not_active(self) -> None:
        """EmbargoWasNotActive path announces nothing."""
        # Build a case whose register holds the embargo only as an open
        # proposal (EM PROPOSED, not ACTIVE), so the IsActiveEmbargoNode guard
        # fails and the ActiveTeardown Sequence is skipped — the Selector falls
        # through to EmbargoWasNotActive.
        case, _, dl = make_case_with_manager("atrt2", em_state=EM.PROPOSED)
        _, embargo = make_case_and_embargo("atrt2")
        dl.create(embargo)
        assert case.proposed_embargo_ids == [embargo.id_]
        factory = _make_factory()

        tree = terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo.id_,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo.id_),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            # A mock port: the removal entry's ledger fan-out is not under
            # test, and the empty-outbox check below is about the embargo
            # Announce alone.
            sync_port=MagicMock(spec=SyncActivityPort),
        )
        activity = _make_termination_event(
            case, embargo, "https://example.org/activities/remove2"
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ACTOR, activity=activity
        )

        assert result.status == py_trees.common.Status.SUCCESS
        factory.announce_admitted_act.assert_not_called()
        assert dl.outbox_list() == []
        # A Remove naming a merely-proposed embargo changes no register entry
        # (ADR-0122): the proposal stays open.
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.em_state == EM.PROPOSED
        assert updated.proposed_embargo_ids == [embargo.id_]

    @pytest.mark.spec("BT-14-001")
    def test_owed_announce_without_a_factory_fails_the_tree(self) -> None:
        """An announcement owed but unbuildable is a wiring fault, not a skip."""
        case, _, dl = make_case_with_manager("atrt3", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("atrt3")
        dl.create(embargo)

        tree = terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo.id_,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo.id_),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        )
        bridge = BTBridge(
            datalayer=dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )  # no trigger_activity
        activity = _make_termination_event(
            case, embargo, "https://example.org/activities/remove3"
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ACTOR, activity=activity
        )

        assert result.status == py_trees.common.Status.FAILURE
        assert dl.outbox_list() == []


class TestEmbargoTerminationAnnouncedOnlyByTheCaseManager:
    """Only the CASE_MANAGER announces the teardown (BT-17-008, #4323).

    The same termination ``Update(EmbargoEvent)`` runs in two isolated stores, the
    CASE_MANAGER's and a participant replica's, each as its own actor
    (TB-06-007).
    """

    def _run(
        self,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        embargo: EmbargoEvent,
        executing_actor: str,
        expected_em: EM = EM.EXITED,
        expected_status: py_trees.common.Status = py_trees.common.Status.SUCCESS,
    ) -> MagicMock:
        factory = _make_factory()
        result = run_tree(
            BTBridge(
                datalayer=dl,
                trigger_activity=factory,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            ),
            tree=terminate_embargo_on_case_tree(
                sender_rule=_REMOVE_RULE,
                case_id=case.id_,
                embargo_id=embargo.id_,
                termination=EmbargoTermination.other(),
                embargo=_carried(case, embargo.id_),
                sender_actor_id=CASE_MANAGER_ACTOR,
                terminated_at=None,
            ),
            actor_id=executing_actor,
            activity=_make_termination_event(
                case,
                embargo,
                "https://example.org/activities/remove6",
                sender=CASE_MANAGER_ACTOR,
                receiver=executing_actor,
            ),
        )
        assert result.status == expected_status
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated.current_status.em.state == expected_em
        return factory

    @pytest.mark.spec("BT-17-008")
    @pytest.mark.spec("RSH-08-003")
    @pytest.mark.spec("CM-31-010")
    @pytest.mark.spec("HP-01-038")
    def test_active_replica_writes_nothing_and_sends_nothing(self) -> None:
        """A replica never takes a termination ``Update`` itself (#3814).

        The type declares the manager path alone, so the path stage refuses
        the ``Update`` at a replica and nothing is written: EM stays
        ``ACTIVE`` until the ``terminate_embargo_on_case`` ledger entry
        arrives.  Only the CASE_MANAGER tears down and announces (RSH-08-003).
        """
        manager_case, _, manager_dl = make_case_with_manager("atrt6")
        replica_case, _, replica_dl = make_case_with_manager(
            "atrt6", store_actor_id=OTHER_PARTICIPANT_ACTOR
        )
        _, embargo = make_case_and_embargo("atrt6")
        manager_dl.create(embargo)
        replica_dl.create(embargo)

        replica_factory = self._run(
            replica_dl,
            replica_case,
            embargo,
            OTHER_PARTICIPANT_ACTOR,
            expected_em=EM.ACTIVE,
            expected_status=py_trees.common.Status.FAILURE,
        )
        manager_factory = self._run(
            manager_dl, manager_case, embargo, CASE_MANAGER_ACTOR
        )

        replica_factory.announce_admitted_act.assert_not_called()
        assert replica_dl.outbox_list() == []
        manager_factory.announce_admitted_act.assert_called_once_with(
            admitted_act_id="https://example.org/activities/remove6",
            case_id=manager_case.id_,
            actor=CASE_MANAGER_ACTOR,
            to=[OTHER_PARTICIPANT_ACTOR],
            id_=ANY,
            at=ANY,
        )
        assert "https://example.org/activities/ann1" in (
            manager_dl.outbox_list()
        )


class TestEmbargoTerminationTeardownFailuresSurface:
    """Only "nothing to tear down" falls back; a failed teardown fails (#2255)."""

    @pytest.mark.spec("HP-01-003")
    def test_failed_teardown_step_fails_the_tree(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A teardown step that fails is not absorbed as "was not active"."""
        from vultron.core.behaviors.embargo.nodes import ClearActiveEmbargoNode

        def _fail(self: ClearActiveEmbargoNode) -> Status:
            self.feedback_message = "could not clear active embargo"
            return py_trees.common.Status.FAILURE

        monkeypatch.setattr(ClearActiveEmbargoNode, "update", _fail)
        case, _, dl = make_case_with_manager("atrt4", em_state=EM.ACTIVE)
        _, embargo = make_case_and_embargo("atrt4")
        dl.create(embargo)
        factory = _make_factory()

        tree = terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo.id_,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo.id_),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        activity = _make_termination_event(
            case, embargo, "https://example.org/activities/remove4"
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ACTOR, activity=activity
        )

        assert result.status == py_trees.common.Status.FAILURE
        assert (
            BTBridge.get_failure_reason(tree)
            == "could not clear active embargo"
        )
        factory.announce_admitted_act.assert_not_called()

    def test_already_exited_embargo_is_not_torn_down_again(self) -> None:
        """A Remove of an already-terminated embargo falls back to success."""
        case, _, dl = make_case_with_manager("atrt5", em_state=EM.EXITED)
        _, embargo = make_case_and_embargo("atrt5")
        dl.create(embargo)
        factory = _make_factory()

        tree = terminate_embargo_on_case_tree(
            sender_rule=_REMOVE_RULE,
            case_id=case.id_,
            embargo_id=embargo.id_,
            termination=EmbargoTermination.other(),
            embargo=_carried(case, embargo.id_),
            sender_actor_id=CASE_MANAGER_ACTOR,
            terminated_at=None,
        )
        bridge = BTBridge(
            datalayer=dl,
            trigger_activity=factory,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        activity = _make_termination_event(
            case, embargo, "https://example.org/activities/remove5"
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ACTOR, activity=activity
        )

        assert result.status == py_trees.common.Status.SUCCESS
        factory.announce_admitted_act.assert_not_called()
