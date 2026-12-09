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

"""Tests for the CaseActor-routed suggest-actor BT factories (ADR-0026/CM-16).

Covers:
- create_recommend_actor_to_case_received_tree
- create_accept_actor_recommendation_received_tree
- create_reject_actor_recommendation_received_tree
- EvaluateDefaultRolesNode (AC-1 through AC-4, CM-16-003)

Per specs/behavior-tree-integration.yaml BT-15-001, BTND-02-001 (memory=False),
ADR-0026/CM-16.
"""

import json
import logging
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.core.use_cases.received._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.clock_decisions import clock_decision_node_ids
from test.support.ledger import ledger_entries
from test.support.objects import authored_at
from test.support.refusal_effects import refusal_effect_node_ids
from test.support.sender_sequence_stage import sender_sequence_node_ids
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.actor import (
    EvaluateDefaultRolesNode,
)
from vultron.core.behaviors.case.nodes.addressee import (
    ActivityAddressedToReceiverNode,
)
from vultron.core.behaviors.case.nodes.invite_actor_emit import (
    INVITE_ID_KIND,
    _StubInviteEmitBase,
)
from vultron.core.behaviors.case.nodes.invite_inert_participant import (
    _SeatInertInviteeBase,
    validated_invitee_roles,
)
from vultron.core.behaviors.case.nodes.lifecycle import (
    CommitCaseLedgerEntryNode,
)
from vultron.core.behaviors.case.nodes.owner_invite import (
    EmitOwnerDecidedStubInviteNode,
    InviteeAwaitsReplyNode,
    RecommenderIsNotCaseOwnerNode,
)
from vultron.core.behaviors.case.nodes.suggest_actor import (
    AcceptedInviteeIsNotRemovedNode,
    EmitAcceptRecordedRecommendationNode,
    EmitRecordedInviteNode,
    RecordedOfferAnswer,
    RequireRecordedOfferAnswerNode,
    SeatRecordedInviteeNode,
    SuggestedActorIsInvitableNode,
    SuggestedRolesAreGrantableNode,
)
from vultron.core.behaviors.case.nodes.suggest_actor.emit import (
    offer_case_participant_id,
)
from vultron.core.behaviors.case.receive_activity_tree import received_stages
from vultron.core.behaviors.case.suggest_actor_tree import (
    ActorAlreadyParticipantNode,
    EmitAcceptActorRecommendationNode,
    EmitNoteDuplicateRecommendationToOwnerNode,
    EmitOfferCaseParticipantToOwnerNode,
    EmitRejectActorRecommendationNode,
    InviteInFlightNode,
    PendingOfferCaseParticipantNode,
    create_accept_actor_recommendation_received_tree,
    create_receive_offer_case_participant_tree,
    create_recommend_actor_to_case_received_tree,
    create_reject_actor_recommendation_received_tree,
)
from vultron.core.behaviors.case_id_scope import unscoped
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.sender_entitlement import (
    SenderIsCaseManagerNode,
    SenderIsCaseOwnerNode,
    SenderIsParticipantNode,
    SenderRule,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.protocol_pair import (
    ProtocolPair,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.use_cases.received.actor.offer_case_participant import (
    AcceptOfferCaseParticipantReceivedUseCase,
    OfferCaseParticipantReceivedUseCase,
    RejectOfferCaseParticipantReceivedUseCase,
)
from vultron.core.use_cases.received.actor.suggest import (
    OfferActorToCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError
from vultron.wire.as2.factories import recommend_actor_activity

_REC_ID = "https://example.org/recommendations/rec-1"
_RECOMMENDER = "https://example.org/actors/recommender"
_RECOMMENDED = "https://example.org/actors/recommended"
_CASE_ID = "https://example.org/cases/case-1"
_RECOMMENDATION = "https://example.org/activities/recommendation-1"
_SENDER = "https://example.org/actors/sender"
_OFFER_RULE = OfferCaseParticipantReceivedUseCase.sender_entitlement
_RECOMMEND_RULE = OfferActorToCaseReceivedUseCase.sender_entitlement
_ACCEPT_RULE = AcceptOfferCaseParticipantReceivedUseCase.sender_entitlement
_REJECT_RULE = RejectOfferCaseParticipantReceivedUseCase.sender_entitlement
_MANAGER = "https://example.org/actors/case-manager"
_DUPLICATE_RECOMMENDED = "https://example.org/users/vendor-c"


def _invite_id_as_manager(
    node: EmitRecordedInviteNode,
) -> str | None:
    """The id *node* gives its Invite when the CASE_MANAGER runs it."""
    node.actor_id = _MANAGER
    return node._invite_id()


def _derived_invite_id(recommendation_id: str) -> str:
    return derived_activity_id(
        INVITE_ID_KIND, _MANAGER, _CASE_ID, recommendation_id
    )


class TestEvaluateDefaultRolesNode:
    """Unit tests for EvaluateDefaultRolesNode (AC-1, AC-2, AC-3, CM-16-003)."""

    def setup_method(self) -> None:
        py_trees.blackboard.Blackboard.enable_activity_stream()
        # Inject explicit roles so the default path does not interfere with
        # tests that only check the node's structural properties. Tests that
        # cover the no-roles failure path create their own node without roles.
        self.node = EvaluateDefaultRolesNode(
            suggested_actor_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=_REC_ID,
            injected_roles=["vendor"],
        )
        self.node.setup()
        self.node.initialise()

    def teardown_method(self) -> None:
        py_trees.blackboard.Blackboard.disable_activity_stream()
        py_trees.blackboard.Blackboard.storage.clear()

    def test_node_exists(self) -> None:
        """AC-1: EvaluateDefaultRolesNode exists in the BT node library."""
        assert self.node is not None

    def test_node_name_defaults_to_class_name(self) -> None:
        assert self.node.name == "EvaluateDefaultRolesNode"

    def test_node_stores_suggested_actor_id(self) -> None:
        assert self.node.suggested_actor_id == _RECOMMENDED

    def test_node_stores_case_id(self) -> None:
        assert self.node.case_id == _CASE_ID

    def test_node_stores_recommendation_id(self) -> None:
        """AC-1: EvaluateDefaultRolesNode accepts recommendation_id."""
        assert self.node.recommendation_id == _REC_ID

    def test_returns_success_when_roles_injected(self) -> None:
        """Returns SUCCESS when injected roles are provided."""
        result = self.node.update()
        assert result == Status.SUCCESS

    def test_writes_vendor_role_to_namespaced_blackboard_key(self) -> None:
        """AC-2: writes suggested_roles_{segment} = [CVDRole.VENDOR] to blackboard."""
        self.node.update()
        expected_key = (
            f"/suggested_roles_{_REC_ID.rsplit('/', maxsplit=1)[-1]}"
        )
        raw = py_trees.blackboard.Blackboard.storage.get(expected_key)
        assert raw == [CVDRole.VENDOR], (
            f"Expected [CVDRole.VENDOR] at '{expected_key}', got {raw!r}"
        )

    def test_does_not_write_global_suggested_roles_key(self) -> None:
        """AC-4: raw /suggested_roles key must not be written."""
        self.node.update()
        raw = py_trees.blackboard.Blackboard.storage.get("/suggested_roles")
        assert raw is None, (
            f"Expected no /suggested_roles key, but found {raw!r}"
        )

    def test_custom_name_accepted(self) -> None:
        node = EvaluateDefaultRolesNode(
            suggested_actor_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=_REC_ID,
            name="MyCustomName",
        )
        assert node.name == "MyCustomName"

    def test_two_instances_write_different_keys(self) -> None:
        """AC-3: two tree instances with different recommendation_ids write to different keys."""
        rec_id_2 = "https://example.org/recommendations/rec-2"
        node2 = EvaluateDefaultRolesNode(
            suggested_actor_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=rec_id_2,
            injected_roles=["vendor"],
        )
        node2.setup()
        node2.initialise()

        self.node.update()
        node2.update()

        key1 = f"/suggested_roles_{_REC_ID.rsplit('/', maxsplit=1)[-1]}"
        key2 = f"/suggested_roles_{rec_id_2.rsplit('/', maxsplit=1)[-1]}"

        assert key1 != key2, (
            "Keys must differ for different recommendation_ids"
        )
        assert py_trees.blackboard.Blackboard.storage.get(key1) == [
            CVDRole.VENDOR
        ]
        assert py_trees.blackboard.Blackboard.storage.get(key2) == [
            CVDRole.VENDOR
        ]

    def test_injected_finder_role_is_dropped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An injected 'finder' is not a role (ADR-0078); only live roles stay.

        The warning names the invalid value (ADR-0175).
        """
        caplog.set_level(logging.WARNING)
        node = EvaluateDefaultRolesNode(
            suggested_actor_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=_REC_ID,
            injected_roles=["finder", "vendor"],
        )
        node.setup()
        node.initialise()
        node.update()
        key = f"/suggested_roles_{_REC_ID.rsplit('/', maxsplit=1)[-1]}"
        assert py_trees.blackboard.Blackboard.storage.get(key) == [
            CVDRole.VENDOR
        ]
        assert any(
            record.getMessage().endswith("'finder' is not a valid CVDRole")
            for record in caplog.records
        )

    def test_returns_failure_when_compute_roles_returns_empty(self) -> None:
        """AC-4: returns FAILURE when _compute_roles() returns empty list (CM-16-003).

        Guards future Evaluator overrides that substitute a custom evaluator
        returning [] — the empty list must be rejected at write time per
        ADR-0032 / BT-HELPER-01, not silently overridden by the consumer.
        """

        class _EmptyRolesNode(EvaluateDefaultRolesNode):
            def _compute_roles(self) -> list[Any]:
                return []

        node = _EmptyRolesNode(
            suggested_actor_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=_REC_ID,
        )
        node.setup()
        node.initialise()
        result = node.update()
        assert result == Status.FAILURE
        assert node.feedback_message, "feedback_message must be set on FAILURE"
        # blackboard key must not be written
        expected_key = (
            f"/suggested_roles_{_REC_ID.rsplit('/', maxsplit=1)[-1]}"
        )
        raw = py_trees.blackboard.Blackboard.storage.get(expected_key)
        assert raw is None, (
            f"Blackboard key '{expected_key}' must not be written when "
            f"_compute_roles() returns empty list, got {raw!r}"
        )

    @pytest.mark.spec("CM-16-003")
    def test_defaults_to_vendor_when_no_roles_given(self) -> None:
        """CM-16-003: when no injected roles, _compute_roles() returns VENDOR.

        The default _compute_roles() applies the protocol default (VENDOR) so
        the suggest-actor path works without explicit roles from the recommender.
        CM-11-019 (no-roles Invite refused) is the Case Owner's Invite's
        rule, judged by its own guards, not here.
        """
        node = EvaluateDefaultRolesNode(
            suggested_actor_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=_REC_ID,
        )
        node.setup()
        node.initialise()
        result = node.update()
        assert result == Status.SUCCESS
        # Blackboard key must be written with the VENDOR default
        expected_key = (
            f"/suggested_roles_{_REC_ID.rsplit('/', maxsplit=1)[-1]}"
        )
        raw = py_trees.blackboard.Blackboard.storage.get(expected_key)
        assert raw == [CVDRole.VENDOR], (
            f"Expected VENDOR default at '{expected_key}', got {raw!r}"
        )


class TestRecommendActorToCaseReceivedTree:
    """Structural tests for create_recommend_actor_to_case_received_tree."""

    def setup_method(self) -> None:
        self.tree = create_recommend_actor_to_case_received_tree(
            sender_rule=_RECOMMEND_RULE,
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
            case_id=_CASE_ID,
        )

    def test_root_is_sequence(self) -> None:
        assert isinstance(self.tree, py_trees.composites.Sequence)

    def test_root_name(self) -> None:
        assert self.tree.name == "RecommendActorToCaseBT"

    def test_memory_false(self) -> None:
        assert self.tree.memory is False, (
            "RecommendActorToCaseBT root Sequence must use memory=False "
            "(BTND-02-001 stateless-ticking invariant)"
        )

    def _flatten_tree_types(self) -> list[type[Behaviour]]:
        """Collect all node types via depth-first walk."""
        types = [type(node) for node in self.tree.iterate()]
        return types

    def test_has_evaluate_default_roles_node(self) -> None:
        """AC-4 (tree wiring): EvaluateDefaultRolesNode appears in the tree."""
        all_types = self._flatten_tree_types()
        assert EvaluateDefaultRolesNode in all_types, (
            "RecommendActorToCaseBT must contain EvaluateDefaultRolesNode"
        )

    def test_evaluate_roles_node_before_emit_node(self) -> None:
        """EvaluateDefaultRolesNode must precede EmitOfferCaseParticipantToOwnerNode."""
        nodes = list(self.tree.iterate())
        types = [type(n) for n in nodes]
        eval_idx = next(
            (i for i, t in enumerate(types) if t is EvaluateDefaultRolesNode),
            None,
        )
        emit_idx = next(
            (
                i
                for i, t in enumerate(types)
                if t is EmitOfferCaseParticipantToOwnerNode
            ),
            None,
        )
        assert eval_idx is not None, "EvaluateDefaultRolesNode not found"
        assert emit_idx is not None, (
            "EmitOfferCaseParticipantToOwnerNode not found"
        )
        assert eval_idx < emit_idx, (
            "EvaluateDefaultRolesNode must appear before "
            "EmitOfferCaseParticipantToOwnerNode in tree ordering"
        )

    def test_evaluate_node_carries_recommended_id(self) -> None:
        nodes = [
            n
            for n in self.tree.iterate()
            if isinstance(n, EvaluateDefaultRolesNode)
        ]
        assert nodes, "Expected EvaluateDefaultRolesNode in tree"
        node = nodes[0]
        assert node.suggested_actor_id == _RECOMMENDED
        assert node.case_id == _CASE_ID

    def test_has_emit_offer_case_participant_node(self) -> None:
        """Effect nodes must include EmitOfferCaseParticipantToOwnerNode."""
        all_types = self._flatten_tree_types()
        assert EmitOfferCaseParticipantToOwnerNode in all_types, (
            "RecommendActorToCaseBT must contain EmitOfferCaseParticipantToOwnerNode"
        )

    def test_emit_node_carries_recommendation_id(self) -> None:
        """The emit node must carry the original recommendation ID as origin."""
        emit_nodes = [
            n
            for n in self.tree.iterate()
            if isinstance(n, EmitOfferCaseParticipantToOwnerNode)
        ]
        assert emit_nodes, (
            "Expected EmitOfferCaseParticipantToOwnerNode in tree"
        )
        node = emit_nodes[0]
        assert node.recommendation_id == _REC_ID
        assert node.recommender_id == _RECOMMENDER
        assert node.recommended_id == _RECOMMENDED
        assert node.case_id == _CASE_ID


class TestEmitOfferCaseParticipantToOwnerNodeEmptyRoles:
    """Unit tests for the empty-roles guard in EmitOfferCaseParticipantToOwnerNode."""

    def _node(self) -> tuple[EmitOfferCaseParticipantToOwnerNode, MagicMock]:
        dl = MagicMock()
        factory = MagicMock()
        node = EmitOfferCaseParticipantToOwnerNode(
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
            case_id=_CASE_ID,
        )
        # Wire datalayer and actor_id via the standard helper.
        writer = py_trees.blackboard.Client(name="test-emit-setup-writer")
        writer.register_key(
            key="datalayer", access=py_trees.common.Access.WRITE
        )
        writer.register_key(
            key="actor_id", access=py_trees.common.Access.WRITE
        )
        writer.register_key(
            key="trigger_activity_factory",
            access=py_trees.common.Access.WRITE,
        )
        writer.datalayer = dl
        writer.actor_id = _ACTOR_ID
        writer.trigger_activity_factory = factory
        node.setup()
        # Simulate a pathological writer that bypasses EvaluateDefaultRolesNode's
        # non-empty invariant by writing [] to the namespaced blackboard key.
        # Must be written before initialise() so the ports cache sees the value.
        id_segment = _REC_ID.rsplit("/", maxsplit=1)[-1]
        py_trees.blackboard.Blackboard.storage[
            f"/suggested_roles_{id_segment}"
        ] = []
        node.initialise()
        return node, factory

    def setup_method(self) -> None:
        py_trees.blackboard.Blackboard.enable_activity_stream()

    def teardown_method(self) -> None:
        py_trees.blackboard.Blackboard.disable_activity_stream()
        py_trees.blackboard.Blackboard.storage.clear()

    def test_returns_failure_when_roles_empty(self) -> None:
        """update() must return FAILURE when suggested_roles is [] (CM-16-003)."""
        node, _ = self._node()
        result = node.update()
        assert result == Status.FAILURE
        assert node.feedback_message, "feedback_message must be set on FAILURE"

    def test_factory_not_called_when_roles_empty(self) -> None:
        """factory.offer_actor_to_case must not be called with empty roles."""
        node, factory = self._node()
        node.update()
        factory.offer_actor_to_case.assert_not_called()


class TestStubInviteEmitEmptyRoles:
    """The empty-roles guard of the stub Invite emit (CM-17-003, CM-11-048)."""

    _CASE_ID_INVITE = "https://example.org/cases/case-invite-1"
    _INVITEE_ID = "https://example.org/actors/invitee"

    def _node(self) -> tuple[EmitOwnerDecidedStubInviteNode, MagicMock]:
        dl = MagicMock()
        factory = MagicMock()
        node = EmitOwnerDecidedStubInviteNode([], credits_sender=False)
        writer = py_trees.blackboard.Client(
            name="test-invite-empty-roles-writer"
        )
        for key in (
            "datalayer",
            "actor_id",
            "trigger_activity_factory",
            "/case_id",
            "/invitee_id",
        ):
            writer.register_key(key=key, access=py_trees.common.Access.WRITE)
        writer.datalayer = dl
        writer.actor_id = _ACTOR_ID
        writer.trigger_activity_factory = factory
        writer.set("/case_id", self._CASE_ID_INVITE)
        writer.set("/invitee_id", self._INVITEE_ID)
        node.setup()
        node.initialise()
        return node, factory

    def setup_method(self) -> None:
        py_trees.blackboard.Blackboard.enable_activity_stream()

    def teardown_method(self) -> None:
        py_trees.blackboard.Blackboard.disable_activity_stream()
        py_trees.blackboard.Blackboard.storage.clear()

    def test_returns_failure_when_roles_empty(self) -> None:
        """update() must return FAILURE when suggested_roles is [] (CM-17-003)."""
        node, _ = self._node()
        result = node.update()
        assert result == Status.FAILURE
        assert "is empty" in node.feedback_message, node.feedback_message

    def test_factory_not_called_when_roles_empty(self) -> None:
        """factory.invite_actor_to_case must not be called with empty roles."""
        node, factory = self._node()
        node.update()
        factory.invite_actor_to_case.assert_not_called()


#: The id of the Case Owner's answer the trees under test are built for.
_ANSWER_ID = "https://example.org/activities/owner-answer-1"

#: What the recorded-Offer guard publishes for the answer under test.
_RECORDED = RecordedOfferAnswer(
    recommendation_id=_REC_ID,
    recommender_id=_RECOMMENDER,
    invitee_id=_RECOMMENDED,
    roles=("vendor",),
)


def _as_published[
    N: (
        EmitAcceptRecordedRecommendationNode,
        EmitRecordedInviteNode,
        EmitRejectActorRecommendationNode,
    )
](node: N) -> N:
    """*node*, reading :data:`_RECORDED` as if the guard had published it."""
    node._recorded = _RECORDED
    return node


class TestAcceptActorRecommendationReceivedTree:
    """Structural tests for create_accept_actor_recommendation_received_tree."""

    def setup_method(self) -> None:
        self.tree = create_accept_actor_recommendation_received_tree(
            answer_id=_ANSWER_ID,
            case_id=_CASE_ID,
            sender_id=_SENDER,
            sender_rule=_ACCEPT_RULE,
        )

    def test_root_is_sequence(self) -> None:
        assert isinstance(self.tree, py_trees.composites.Sequence)

    def test_root_name(self) -> None:
        assert self.tree.name == "AcceptActorRecommendationBT"

    def test_memory_false(self) -> None:
        assert self.tree.memory is False, (
            "AcceptActorRecommendationBT root Sequence must use memory=False"
        )

    @pytest.mark.spec("CM-16-019")
    def test_the_accept_recommendation_node_answers_the_recorded_offer(
        self,
    ) -> None:
        nodes = [
            c
            for c in self.tree.iterate()
            if isinstance(c, EmitAcceptRecordedRecommendationNode)
        ]
        assert nodes, "Expected EmitAcceptRecordedRecommendationNode in tree"
        node = _as_published(nodes[0])
        assert node._subject() == (_RECOMMENDER, _REC_ID, _RECOMMENDED)
        assert node.case_id == _CASE_ID

    @pytest.mark.spec("CM-16-023")
    @pytest.mark.spec("CM-16-019")
    def test_the_invite_goes_to_the_recorded_invitee(self) -> None:
        nodes = [
            c
            for c in self.tree.iterate()
            if isinstance(c, EmitRecordedInviteNode)
        ]
        assert nodes, (
            "Expected EmitRecordedInviteNode in tree (CM-16-006 step 4)"
        )
        node = _as_published(nodes[0])
        assert node._invitee() == _RECOMMENDED
        assert node._read_suggested_roles() == ["vendor"]
        assert node.case_id == _CASE_ID

    def _recorded_invite(self, sender: object) -> EmitRecordedInviteNode:
        node: EmitRecordedInviteNode = _as_published(
            next(
                c
                for c in self.tree.iterate()
                if isinstance(c, EmitRecordedInviteNode)
            )
        )
        node.actor_id = _MANAGER
        node._received = (
            None
            if sender is None
            else SimpleNamespace(actor_id=sender, activity_id=_ANSWER_ID)
        )
        return node

    @pytest.mark.spec("CM-24-020")
    def test_the_invite_credits_the_accepts_sender_and_names_the_accept(
        self,
    ) -> None:
        authorship = self._recorded_invite(_SENDER)._authorship()
        assert authorship is not None
        assert authorship.attributed_to == _SENDER
        assert authorship.in_reply_to == _ANSWER_ID

    @pytest.mark.spec("CM-24-021")
    def test_an_owner_holding_the_role_is_credited_to_no_one(self) -> None:
        authorship = self._recorded_invite(_MANAGER)._authorship()
        assert authorship is not None
        assert authorship.attributed_to is None
        assert authorship.in_reply_to is None

    def test_no_received_accept_is_a_wiring_fault(self) -> None:
        with pytest.raises(VultronWiringError, match="no received Accept"):
            self._recorded_invite(None)._requester()

    @pytest.mark.spec("OX-06-002")
    def test_the_invite_id_derives_from_the_accepted_recommendation(
        self,
    ) -> None:
        """A retry of this tree for one recommendation rebuilds one Invite."""
        node = _as_published(
            next(
                c
                for c in self.tree.iterate()
                if isinstance(c, EmitRecordedInviteNode)
            )
        )
        assert _invite_id_as_manager(node) == _derived_invite_id(_REC_ID)

    @pytest.mark.spec("CM-16-021")
    @pytest.mark.spec("CM-11-043")
    @pytest.mark.spec("CM-16-006")
    @pytest.mark.spec("CLP-10-010")
    def test_the_guards_run_before_the_commit_and_either_emit(self) -> None:
        """The recorded-Offer lookup, then the closed/joined refusal, then the rest."""
        order = list(self.tree.iterate())
        lookup = next(
            i
            for i, n in enumerate(order)
            if isinstance(n, RequireRecordedOfferAnswerNode)
        )
        guard = next(
            i
            for i, n in enumerate(order)
            if isinstance(n, SuggestedActorIsInvitableNode)
        )
        later = [
            i
            for i, n in enumerate(order)
            if isinstance(
                n,
                (
                    CommitCaseLedgerEntryNode,
                    EmitAcceptRecordedRecommendationNode,
                    EmitRecordedInviteNode,
                ),
            )
        ]
        assert later, "the tree has a commit and both emits"
        assert lookup < guard
        assert all(guard < i for i in later), (
            "the closed/joined refusal must precede the receipt commit and"
            " both emits (CM-11-015, CM-16-006)"
        )


@pytest.mark.parametrize(
    "node_class",
    [
        AcceptedInviteeIsNotRemovedNode,
        EmitAcceptRecordedRecommendationNode,
        EmitRecordedInviteNode,
        EmitRejectActorRecommendationNode,
        SeatRecordedInviteeNode,
        SuggestedActorIsInvitableNode,
    ],
)
def test_an_answer_node_without_the_published_offer_is_an_internal_error(
    node_class: Callable[..., py_trees.behaviour.Behaviour],
) -> None:
    """A tree that omits the lookup guard is a composition error, not a refusal.

    Every node that reads the published answer checks for it before its own
    work, so the bridge reports an internal error (#2255).  The store holds
    no case, so a node that ran its case read first would report an ordinary
    refusal instead and fail this test.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    try:
        result = run_tree(
            BTBridge(
                datalayer=dl, trigger_activity=TriggerActivityAdapter(dl)
            ),
            node_class(answer_id=_ANSWER_ID, case_id=_CASE_ID),
            actor_id=_MANAGER,
        )
    finally:
        dl.close()
    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "must run first" in result.feedback_message


@pytest.mark.spec("CM-11-050")
@pytest.mark.spec("CM-11-019")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ((), []),
        (None, []),
        (("vendor",), [CVDRole.VENDOR]),
        ([CVDRole.COORDINATOR], [CVDRole.COORDINATOR]),
        (("no-such-role",), []),
    ],
)
def test_validated_invitee_roles_never_defaults(
    raw: list | tuple | None, expected: list[CVDRole]
) -> None:
    """No valid role seats nothing: there is no VENDOR default (CM-11-050)."""
    assert validated_invitee_roles(raw) == expected


class TestRejectActorRecommendationReceivedTree:
    """Structural tests for create_reject_actor_recommendation_received_tree."""

    def setup_method(self) -> None:
        self.tree = create_reject_actor_recommendation_received_tree(
            answer_id=_ANSWER_ID,
            case_id=_CASE_ID,
            sender_id=_SENDER,
            sender_rule=_REJECT_RULE,
        )

    def test_root_is_sequence(self) -> None:
        assert isinstance(self.tree, py_trees.composites.Sequence)

    def test_root_name(self) -> None:
        assert self.tree.name == "RejectActorRecommendationBT"

    def test_memory_false(self) -> None:
        assert self.tree.memory is False, (
            "RejectActorRecommendationBT root Sequence must use memory=False"
        )

    @pytest.mark.spec("CM-16-019")
    def test_the_reject_recommendation_node_answers_the_recorded_offer(
        self,
    ) -> None:
        nodes = [
            c
            for c in self.tree.iterate()
            if isinstance(c, EmitRejectActorRecommendationNode)
        ]
        assert nodes, "Expected EmitRejectActorRecommendationNode in tree"
        node = _as_published(nodes[0])
        assert node._subject() == (_RECOMMENDER, _REC_ID, _RECOMMENDED)
        assert node.case_id == _CASE_ID

    @pytest.mark.spec("CLP-10-010")
    def test_the_recorded_offer_lookup_precedes_the_commit_and_the_emit(
        self,
    ) -> None:
        order = list(self.tree.iterate())
        lookup = next(
            i
            for i, n in enumerate(order)
            if isinstance(n, RequireRecordedOfferAnswerNode)
        )
        later = [
            i
            for i, n in enumerate(order)
            if isinstance(
                n,
                (CommitCaseLedgerEntryNode, EmitRejectActorRecommendationNode),
            )
        ]
        assert later, "the tree has a commit and the emit"
        assert all(lookup < i for i in later)


# ---------------------------------------------------------------------------
# Duplicate-detection precondition node tests (CM-16-008, CM-16-009)
# ---------------------------------------------------------------------------


_ACTOR_ID = "https://example.org/actors/case-actor"


def _make_node_with_datalayer[N: DataLayerActionWithPorts](
    node: N,
    dl: MagicMock | SqliteDataLayer,
    actor_id: str = _ACTOR_ID,
) -> N:
    """Wire a datalayer mock onto a DataLayerAction node via the blackboard."""
    # Populate the blackboard storage so initialise() can read datalayer/actor_id.
    writer = py_trees.blackboard.Client(name="test-setup-writer")
    writer.register_key(key="datalayer", access=py_trees.common.Access.WRITE)
    writer.register_key(key="actor_id", access=py_trees.common.Access.WRITE)
    writer.datalayer = dl
    writer.actor_id = actor_id
    node.setup()
    node.initialise()
    return node


class TestActorAlreadyParticipantNode:
    """Unit tests for ActorAlreadyParticipantNode (AC-7b, CM-16-009)."""

    def setup_method(self) -> None:
        py_trees.blackboard.Blackboard.enable_activity_stream()

    def teardown_method(self) -> None:
        py_trees.blackboard.Blackboard.disable_activity_stream()
        py_trees.blackboard.Blackboard.storage.clear()

    def _node(
        self, participant_index: dict[str, str] | dict[Any, Any] | None = None
    ) -> ActorAlreadyParticipantNode:
        dl = MagicMock()
        case_obj = MagicMock()
        object.__setattr__(
            case_obj, "actor_participant_index", participant_index or {}
        )
        dl.read_case.return_value = case_obj
        node = ActorAlreadyParticipantNode(
            recommended_id=_RECOMMENDED,
            case_id=_CASE_ID,
        )
        return _make_node_with_datalayer(node, dl)

    def test_returns_success_when_actor_in_index(self) -> None:
        node = self._node(
            participant_index={
                _RECOMMENDED: "https://example.org/participants/p1"
            }
        )
        assert node.update() == Status.SUCCESS

    def test_returns_failure_when_actor_not_in_index(self) -> None:
        node = self._node(participant_index={})
        assert node.update() == Status.FAILURE

    def test_returns_failure_when_datalayer_not_available(self) -> None:
        node = ActorAlreadyParticipantNode(
            recommended_id=_RECOMMENDED, case_id=_CASE_ID
        )
        # node.datalayer is None by default — no setup/initialise needed
        assert node.update() == Status.FAILURE

    def test_name_defaults_to_class_name(self) -> None:
        node = ActorAlreadyParticipantNode(
            recommended_id=_RECOMMENDED, case_id=_CASE_ID
        )
        assert node.name == "ActorAlreadyParticipantNode"

    def test_custom_name_accepted(self) -> None:
        node = ActorAlreadyParticipantNode(
            recommended_id=_RECOMMENDED, case_id=_CASE_ID, name="MyName"
        )
        assert node.name == "MyName"


_ZERO_HASH = "0" * 64
_INVITE_SNAPSHOT = {
    "type": "Invite",
    "object": {
        "id": "https://example.org/cases/c",
        "type": "VulnerabilityCase",
    },
    "target": {"id": _RECOMMENDED},
}
_OFFER_SNAPSHOT = {
    "type": "Offer",
    "object": {"type": "CaseParticipant", "attributedTo": _RECOMMENDED},
}


def _ledger(
    *rows: tuple[str, dict], object_ids: dict[int, str] | None = None
) -> SqliteDataLayer:
    """A store whose ledger holds *rows* of (semantic_type, snapshot), in order.

    Each entry is keyed by its own activity id, as the CASE_MANAGER commits a
    request it sends (ADR-0119), never by the actor the request concerns;
    *object_ids* names the id of an entry, by its index.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR_ID)
    prev = _ZERO_HASH
    for index, (semantic_type, snapshot) in enumerate(rows):
        entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=_CASE_ID,
                log_index=index,
                object_id=(object_ids or {}).get(
                    index, f"https://example.org/activities/a-{index}"
                ),
                semantic_type=semantic_type,
                payload_snapshot=snapshot,
                prev_log_hash=prev,
                received_at=ACT_AT,
            )
        )
        dl.save(entry)
        prev = entry.entry_hash
    return dl


def _answer(request_index: int, link: str = "object") -> dict:
    """A reply snapshot answering the request at *request_index* via *link*."""
    return {
        "type": "Accept",
        link: f"https://example.org/activities/a-{request_index}",
    }


_LOOKUPS = [
    pytest.param(
        InviteInFlightNode,
        "invite_actor_to_case",
        _INVITE_SNAPSHOT,
        "accept_invite_actor_to_case",
        id="invite-in-flight",
    ),
    pytest.param(
        PendingOfferCaseParticipantNode,
        "offer_case_participant",
        _OFFER_SNAPSHOT,
        "accept_offer_case_participant",
        id="pending-offer",
    ),
]


@pytest.mark.parametrize(
    ("node_type", "request_type", "snapshot", "reply"), _LOOKUPS
)
class TestPendingRequestLookup:
    """InviteInFlightNode (AC-7a, CM-16-009) and PendingOfferCaseParticipantNode
    (AC-6, CM-16-008) find the request by the actor its snapshot names (#4903).
    """

    def setup_method(self) -> None:
        py_trees.blackboard.Blackboard.enable_activity_stream()

    def teardown_method(self) -> None:
        py_trees.blackboard.Blackboard.disable_activity_stream()
        py_trees.blackboard.Blackboard.storage.clear()

    def _run(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        dl: SqliteDataLayer,
    ) -> Status:
        node = _lookup_node(node_type)
        _make_node_with_datalayer(node, dl)
        status = cast(Status, node.update())
        dl.close()
        return status

    @pytest.mark.spec("CM-16-008", "CM-16-009")
    def test_success_when_a_request_for_the_actor_is_unanswered(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
    ) -> None:
        assert self._run(node_type, _ledger((request_type, snapshot))) == (
            Status.SUCCESS
        )

    def test_failure_when_no_request_was_sent(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
    ) -> None:
        assert self._run(node_type, _ledger()) == Status.FAILURE

    def test_failure_when_the_request_names_another_actor(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
    ) -> None:
        other = json.loads(
            json.dumps(snapshot).replace(_RECOMMENDED, _RECOMMENDER)
        )
        assert self._run(node_type, _ledger((request_type, other))) == (
            Status.FAILURE
        )

    @pytest.mark.parametrize("link", ["object", "inReplyTo"])
    def test_failure_when_the_request_was_answered(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
        link: str,
    ) -> None:
        dl = _ledger((request_type, snapshot), (reply, _answer(0, link)))
        assert self._run(node_type, dl) == Status.FAILURE

    def test_success_when_a_later_request_is_unanswered(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
    ) -> None:
        dl = _ledger(
            (request_type, snapshot),
            (reply, _answer(0)),
            (request_type, snapshot),
        )
        assert self._run(node_type, dl) == Status.SUCCESS

    def test_success_when_only_another_actors_request_was_answered(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
    ) -> None:
        other = json.loads(
            json.dumps(snapshot).replace(_RECOMMENDED, _RECOMMENDER)
        )
        dl = _ledger(
            (request_type, snapshot),
            (request_type, other),
            (reply, _answer(1)),
        )
        assert self._run(node_type, dl) == Status.SUCCESS

    def test_failure_when_datalayer_not_available(
        self,
        node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
        request_type: str,
        snapshot: dict[str, dict[str, str] | str],
        reply: str,
    ) -> None:
        node = _lookup_node(node_type)
        assert node.update() == Status.FAILURE


def _lookup_node(
    node_type: type[InviteInFlightNode | PendingOfferCaseParticipantNode],
) -> PendingOfferCaseParticipantNode | InviteInFlightNode:
    if issubclass(node_type, PendingOfferCaseParticipantNode):
        return node_type(
            recommended_id=_RECOMMENDED,
            case_id=_CASE_ID,
            recommendation_id=_RECOMMENDATION,
        )
    return node_type(recommended_id=_RECOMMENDED, case_id=_CASE_ID)


@pytest.mark.spec("CM-16-008")
def test_the_offer_this_recommendation_forwarded_is_not_its_duplicate() -> (
    None
):
    """A re-run finds the Offer its first run forwarded, and is not answered
    as a duplicate of it (ADR-0154)."""
    own = offer_case_participant_id(_ACTOR_ID, _CASE_ID, _RECOMMENDATION)
    dl = _ledger(
        ("offer_case_participant", _OFFER_SNAPSHOT), object_ids={0: own}
    )
    assert _pending_offer_status(dl) == Status.FAILURE


@pytest.mark.spec("CM-16-008")
def test_another_pending_offer_is_a_duplicate_beside_this_ones_own() -> None:
    """Only this recommendation's own Offer is left out: another pending
    Offer for the same actor is still found (CM-16-008)."""
    own = offer_case_participant_id(_ACTOR_ID, _CASE_ID, _RECOMMENDATION)
    dl = _ledger(
        ("offer_case_participant", _OFFER_SNAPSHOT),
        ("offer_case_participant", _OFFER_SNAPSHOT),
        object_ids={0: own},
    )
    assert _pending_offer_status(dl) == Status.SUCCESS


@pytest.mark.spec("CM-16-008")
def test_a_duplicate_recommendation_is_recorded_in_the_ledger() -> None:
    """A second ``Offer(Actor)`` for an actor whose ``Offer(CaseParticipant)``
    to the Case Owner is still pending is committed to the CASE_MANAGER's
    ledger as its own entry, and is not offered to the Case Owner again
    (CM-16-008)."""
    net = LedgerNetwork(
        "https://example.org/cases/duplicate-recommendation", em_state=EM.NONE
    )
    recommendation_ids: list[str] = []
    for recommender in (PROPOSER, BYSTANDER):
        recommendation = recommend_actor_activity(
            _DUPLICATE_RECOMMENDED,
            target=net.case_id,
            actor=recommender,
            to=[MANAGER],
            at=authored_at(),
        )
        verdict = net.receive(
            MANAGER, json.loads(dump_outbound_body(recommendation))
        )
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
        recommendation_ids.append(recommendation.id_)

    # The second arrived while the first's Offer was pending: a duplicate.
    assert len(net.queued(MANAGER, to=OWNER, type_="Offer")) == 1
    recorded = [
        entry
        for entry in ledger_entries(net.stores[MANAGER], net.case_id)
        if entry.log_object_id == recommendation_ids[1]
    ]
    assert [entry.semantic_type for entry in recorded] == [
        "offer_actor_to_case"
    ], recorded


def _pending_offer_status(dl: SqliteDataLayer) -> Status:
    """Run :class:`PendingOfferCaseParticipantNode` once on *dl*."""
    node = _lookup_node(PendingOfferCaseParticipantNode)
    _make_node_with_datalayer(node, dl)
    try:
        return cast(Status, node.update())
    finally:
        dl.close()
        py_trees.blackboard.Blackboard.storage.clear()


class TestDuplicateDetectionTreeStructure:
    """Structural tests for duplicate-detection arms in
    create_recommend_actor_to_case_received_tree.

    CM-16-008, CM-16-009, ADR-0026 Duplicate Recommendation Handling table.
    """

    def setup_method(self) -> None:
        self.tree = create_recommend_actor_to_case_received_tree(
            sender_rule=_RECOMMEND_RULE,
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
            case_id=_CASE_ID,
        )
        self.all_nodes = list(self.tree.iterate())
        self.all_types = [type(n) for n in self.all_nodes]

    def test_has_actor_already_participant_node(self) -> None:
        assert ActorAlreadyParticipantNode in self.all_types

    def test_has_invite_in_flight_node(self) -> None:
        assert InviteInFlightNode in self.all_types

    def test_has_pending_offer_case_participant_node(self) -> None:
        assert PendingOfferCaseParticipantNode in self.all_types

    def test_has_emit_note_duplicate_node(self) -> None:
        assert EmitNoteDuplicateRecommendationToOwnerNode in self.all_types

    def test_has_emit_accept_actor_recommendation_node(self) -> None:
        assert EmitAcceptActorRecommendationNode in self.all_types

    def _duplicate_selector(self) -> py_trees.composites.Selector:
        """Find the DuplicateOrFreshSelector by name."""
        return next(
            n
            for n in self.all_nodes
            if isinstance(n, py_trees.composites.Selector)
            and n.name == "DuplicateOrFreshSelector"
        )

    def test_has_selector_for_duplicate_or_fresh(self) -> None:
        assert self._duplicate_selector() is not None, (
            "DuplicateOrFreshSelector must exist in the tree"
        )

    def test_selector_has_four_children(self) -> None:
        assert len(self._duplicate_selector().children) == 4

    @pytest.mark.spec("CM-20-008")
    def test_the_authority_role_guard_runs_before_the_commit_and_every_arm(
        self,
    ) -> None:
        """One guard refuses an authority role for every arm (CM-20-008).

        It sits in the precondition stage, outside the arms' selector and
        before the guarded commit, so no arm can act on such a suggestion.
        """
        guard = next(
            n
            for n in self.all_nodes
            if isinstance(n, SuggestedRolesAreGrantableNode)
        )
        assert guard not in list(self._duplicate_selector().iterate())
        order = [n.name for n in self.all_nodes]
        assert order.index(guard.name) < order.index(
            "GuardedCommitCaseLedgerEntryBT"
        )

    @pytest.mark.spec("CM-16-009", "CM-16-022")
    def test_the_in_flight_and_participant_arms_emit_no_invite(self) -> None:
        """An actor already invited or seated gets the recommender's Accept,
        never a second Invite (CM-16-009, CM-16-022)."""
        arms = [
            arm
            for arm in self._duplicate_selector().children
            if any(
                isinstance(
                    n, (ActorAlreadyParticipantNode, InviteInFlightNode)
                )
                for n in arm.iterate()
            )
        ]
        assert len(arms) == 2
        for arm in arms:
            types = [type(n) for n in arm.iterate()]
            assert EmitAcceptActorRecommendationNode in types
            assert EmitOwnerDecidedStubInviteNode not in types

    @pytest.mark.spec("CM-17-007")
    def test_the_tree_sends_no_stub_invite(self) -> None:
        """The Owner-recommender arms are retired: no arm sends an Invite.

        The Case Owner's decision is its own Invite (ADR-0199), so a
        recommendation is always a suggestion the Owner decides.
        """
        # Any stub-Invite emitter or inert-invitee seat, not only the
        # Owner-decided ones, would put an Invite back on this tree.
        assert not [
            n
            for n in self.all_nodes
            if isinstance(
                n,
                (
                    _StubInviteEmitBase,
                    _SeatInertInviteeBase,
                    InviteeAwaitsReplyNode,
                ),
            )
        ]

    @pytest.mark.spec("CM-17-007")
    def test_the_owner_guard_runs_before_the_commit_and_every_arm(
        self,
    ) -> None:
        """An Offer from the Case Owner is refused before anything is written."""
        guard = next(
            n
            for n in self.all_nodes
            if isinstance(n, RecommenderIsNotCaseOwnerNode)
        )
        assert guard not in list(self._duplicate_selector().iterate())
        order = [n.name for n in self.all_nodes]
        assert order.index(guard.name) < order.index(
            "GuardedCommitCaseLedgerEntryBT"
        )

    def test_ac7b_sequence_structure(self) -> None:
        """AC-7b arm: Sequence(ActorAlreadyParticipantNode, EmitAcceptActorRecommendationNode)."""
        ac7b = self._duplicate_selector().children[0]
        assert isinstance(ac7b, py_trees.composites.Sequence)
        child_types = [type(c) for c in ac7b.children]
        assert ActorAlreadyParticipantNode in child_types
        assert EmitAcceptActorRecommendationNode in child_types

    def test_ac7a_sequence_structure(self) -> None:
        """AC-7a arm: Sequence(InviteInFlightNode, EmitAcceptActorRecommendationNode)."""
        ac7a = self._duplicate_selector().children[1]
        assert isinstance(ac7a, py_trees.composites.Sequence)
        child_types = [type(c) for c in ac7a.children]
        assert InviteInFlightNode in child_types
        assert EmitAcceptActorRecommendationNode in child_types

    def test_ac6_sequence_structure(self) -> None:
        """AC-6 arm: Sequence(PendingOfferCaseParticipantNode,
        EmitNoteDuplicateRecommendationToOwnerNode)."""
        ac6 = self._duplicate_selector().children[2]
        assert isinstance(ac6, py_trees.composites.Sequence)
        child_types = [type(unscoped(c)) for c in ac6.children]
        assert PendingOfferCaseParticipantNode in child_types
        assert EmitNoteDuplicateRecommendationToOwnerNode in child_types

    def test_fresh_path_structure(self) -> None:
        """Fresh path arm: roles, then the Offer to the owner."""
        fresh = self._duplicate_selector().children[3]
        assert isinstance(fresh, py_trees.composites.Sequence)
        assert [type(c) for c in fresh.children] == [
            EvaluateDefaultRolesNode,
            EmitOfferCaseParticipantToOwnerNode,
        ]

    def test_selector_memory_false(self) -> None:
        assert self._duplicate_selector().memory is False


class TestProtocolPairIsPending:
    """Unit tests for ProtocolPair.is_pending() (added for AC-6/AC-7)."""

    def test_is_pending_true_when_request_found_and_no_reply(self) -> None:
        pair = ProtocolPair(
            case_id=_CASE_ID,
            request_semantic_type="offer_case_participant",
            object_id=_RECOMMENDED,
            request_found=True,
        )
        assert pair.is_pending() is True

    def test_is_pending_false_when_request_not_found(self) -> None:
        pair = ProtocolPair(
            case_id=_CASE_ID,
            request_semantic_type="offer_case_participant",
            object_id=_RECOMMENDED,
            request_found=False,
        )
        assert pair.is_pending() is False

    def test_is_pending_false_when_reply_found(self) -> None:
        pair = ProtocolPair(
            case_id=_CASE_ID,
            request_semantic_type="offer_case_participant",
            object_id=_RECOMMENDED,
            request_found=True,
            reply_object_id="https://example.org/activities/reply",
            reply_semantic_type="accept_offer_case_participant",
        )
        assert pair.is_pending() is False

    def test_is_open_still_true_for_fresh_pair(self) -> None:
        """is_open() returns True for fresh pair (no request found). is_pending() should not."""
        pair = ProtocolPair(
            case_id=_CASE_ID,
            request_semantic_type="offer_case_participant",
            object_id=_RECOMMENDED,
            request_found=False,
        )
        assert pair.is_open() is True
        assert pair.is_pending() is False

    def test_request_found_defaults_to_false(self) -> None:
        pair = ProtocolPair(
            case_id=_CASE_ID,
            request_semantic_type="offer_case_participant",
            object_id=_RECOMMENDED,
        )
        assert pair.request_found is False


class TestEmitNoteDuplicateRecommendationToOwnerNodeContent:
    """Unit tests for the note text, offer_content forwarding (CM-16-016).

    The text is the node's ``_compose()``; committing and announcing the
    note is covered against a real store in
    ``nodes/test_suggest_actor_owner_recipient.py`` (#4829).
    """

    _OWNER_ID = "https://example.org/actors/owner"

    def _content(self, offer_content: str | None = None) -> str:
        node = EmitNoteDuplicateRecommendationToOwnerNode(
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
            offer_content=offer_content,
        )
        # Set by ``initialise()`` and ``update()`` before ``_compose()`` runs.
        node._case_id = _CASE_ID
        node._owner_id = self._OWNER_ID
        note = node._compose()
        assert note.in_reply_to == _REC_ID
        return note.content

    @pytest.mark.spec("CM-16-016")
    def test_note_names_the_owner_and_the_second_recommender(self) -> None:
        content = self._content()
        assert self._OWNER_ID in content
        assert _RECOMMENDER in content

    @pytest.mark.spec("MV-05-002")
    def test_note_names_the_recommended_actor_by_its_whole_id(self) -> None:
        """The id is opaque, so the note quotes it whole, never a part of it."""
        content = self._content()
        assert f"actor '{_RECOMMENDED}'" in content

    def test_note_body_excludes_content_when_absent(self) -> None:
        """Note body must not contain 'Recommender note:' when offer_content is None."""
        assert "Recommender note:" not in self._content(offer_content=None)

    @pytest.mark.spec("CM-16-016")
    def test_note_body_includes_offer_content(self) -> None:
        """CM-16-016: Note body must include offer_content when provided."""
        offer_text = "Please add this vendor urgently."
        content = self._content(offer_content=offer_text)
        assert "Recommender note:" in content
        assert offer_text in content

    def test_offer_content_stored_on_node(self) -> None:
        """offer_content is stored as an attribute for introspection."""
        node = EmitNoteDuplicateRecommendationToOwnerNode(
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
            offer_content="Some notes.",
        )
        assert node.offer_content == "Some notes."

    def test_offer_content_none_by_default(self) -> None:
        """offer_content defaults to None (backward-compatible constructor)."""
        node = EmitNoteDuplicateRecommendationToOwnerNode(
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
        )
        assert node.offer_content is None

    def test_whitespace_only_offer_content_normalized_to_none(self) -> None:
        """Whitespace-only offer_content is normalized to None at construction."""
        node = EmitNoteDuplicateRecommendationToOwnerNode(
            recommendation_id=_REC_ID,
            recommender_id=_RECOMMENDER,
            recommended_id=_RECOMMENDED,
            offer_content="   ",
        )
        assert node.offer_content is None

    def test_note_body_excludes_content_for_whitespace_only_input(
        self,
    ) -> None:
        """Note body must not contain 'Recommender note:' for whitespace-only offer_content."""
        assert "Recommender note:" not in self._content(offer_content="   ")


# ---------------------------------------------------------------------------
# #3752: every effect sits behind the CASE_MANAGER role gate (BT-17-001)
# ---------------------------------------------------------------------------


def _descendants(node: py_trees.behaviour.Behaviour) -> set[int]:
    return {id(n) for n in node.iterate()} - {id(node)}


def _gate(
    tree: py_trees.behaviour.Behaviour, name: str
) -> py_trees.composites.Selector:
    gates = [
        n
        for n in tree.iterate()
        if isinstance(n, py_trees.composites.Selector) and n.name == name
    ]
    assert len(gates) == 1, f"expected exactly one gate named {name!r}"
    return gates[0]


def _effect_nodes(tree: py_trees.behaviour.Behaviour) -> list:
    """Leaves that write or emit: everything after the receipt commit.

    The CASE_MANAGER's clock decisions sit in their own gated stage before
    the guards and are not effects of the received activity (CLP-10-025),
    nor is the sender-sequence stage before them (SYNC-21-023), nor the
    refusal notice, which answers only a refusal (CLP-10-042).
    """
    decisions = (
        clock_decision_node_ids(tree)
        | refusal_effect_node_ids(tree)
        | sender_sequence_node_ids(tree)
    )
    return [
        n
        for n in tree.iterate()
        if (
            type(n).__name__.startswith("Emit")
            or type(n).__name__.startswith("Record")
        )
        and id(n) not in decisions
    ]


@pytest.mark.spec("BT-17-001")
@pytest.mark.parametrize(
    ("factory", "kwargs", "gate_name"),
    [
        (
            create_recommend_actor_to_case_received_tree,
            dict(
                recommendation_id=_REC_ID,
                recommender_id=_RECOMMENDER,
                recommended_id=_RECOMMENDED,
                case_id=_CASE_ID,
                sender_rule=_RECOMMEND_RULE,
            ),
            "RecommendActorToCaseIfCaseManager",
        ),
        (
            create_accept_actor_recommendation_received_tree,
            dict(
                answer_id=_ANSWER_ID,
                case_id=_CASE_ID,
                sender_id=_SENDER,
                sender_rule=_ACCEPT_RULE,
            ),
            "AcceptActorRecommendationIfCaseManager",
        ),
        (
            create_reject_actor_recommendation_received_tree,
            dict(
                answer_id=_ANSWER_ID,
                case_id=_CASE_ID,
                sender_id=_SENDER,
                sender_rule=_REJECT_RULE,
            ),
            "RejectActorRecommendationIfCaseManager",
        ),
    ],
    ids=["recommend", "accept", "reject"],
)
def test_every_effect_is_inside_the_case_manager_gate(
    factory: Callable[..., Any],
    kwargs: dict[str, SenderRule | str],
    gate_name: str,
) -> None:
    """No emit or index write is reachable without passing the role gate.

    The gate is the sanctioned composite (BTND-07-005) and sits after the
    receipt commit (CLP-10-006), so a receiver that is not the CASE_MANAGER
    skips every effect (#3752).
    """
    from vultron.core.behaviors.case.nodes.conditions import (
        CheckIsCaseManagerNode,
    )

    tree = factory(**kwargs)
    gate = _gate(tree, gate_name)
    inside = _descendants(gate)

    effects = _effect_nodes(tree)
    assert effects, "the tree must have effect nodes to gate"
    outside = [type(n).__name__ for n in effects if id(n) not in inside]
    assert outside == [], f"effect nodes outside the gate: {outside}"

    # The gate follows the receipt commit: commit first, effects second.
    children = received_stages(tree)
    commit_index = next(
        i
        for i, c in enumerate(children)
        if c.name == "GuardedCommitCaseLedgerEntryBT"
    )
    assert children.index(gate) > commit_index
    # And it is the role check that guards it.
    assert any(isinstance(n, CheckIsCaseManagerNode) for n in gate.iterate())


@pytest.mark.spec("HP-01-006")
@pytest.mark.parametrize(
    ("factory", "kwargs", "guard_type"),
    [
        (
            create_recommend_actor_to_case_received_tree,
            dict(
                recommendation_id=_REC_ID,
                recommender_id=_RECOMMENDER,
                recommended_id=_RECOMMENDED,
                case_id=_CASE_ID,
                sender_rule=_RECOMMEND_RULE,
            ),
            SenderIsParticipantNode,
        ),
        (
            create_receive_offer_case_participant_tree,
            dict(case_id=_CASE_ID, sender_id=_SENDER, sender_rule=_OFFER_RULE),
            SenderIsCaseManagerNode,
        ),
        (
            create_accept_actor_recommendation_received_tree,
            dict(
                answer_id=_ANSWER_ID,
                case_id=_CASE_ID,
                sender_id=_SENDER,
                sender_rule=_ACCEPT_RULE,
            ),
            SenderIsCaseOwnerNode,
        ),
        (
            create_reject_actor_recommendation_received_tree,
            dict(
                answer_id=_ANSWER_ID,
                case_id=_CASE_ID,
                sender_id=_SENDER,
                sender_rule=_REJECT_RULE,
            ),
            SenderIsCaseOwnerNode,
        ),
    ],
    ids=["recommend", "offer", "accept", "reject"],
)
def test_sender_guard_is_the_last_door_and_precedes_the_commit(
    factory: Callable[..., Any],
    kwargs: dict[str, SenderRule | str],
    guard_type: type[
        SenderIsCaseManagerNode
        | SenderIsCaseOwnerNode
        | SenderIsParticipantNode
    ],
) -> None:
    """The sender guard is the last door: intake follows it, then the commit.

    A refused sender therefore writes and sends nothing (ADR-0115), and
    nothing of its message is recorded (CLP-10-010).
    """
    children = received_stages(factory(**kwargs))
    names = [c.name for c in children]
    # The check may sit inside a child: a rule whose two sides differ composes
    # a SenderRuleGuard holding the side checks (HP-01-008), and a CASE_OWNER
    # guard puts the closure check ahead of the role check (CM-23-018).
    guard_index = next(
        i
        for i, c in enumerate(children)
        if any(isinstance(n, guard_type) for n in c.iterate())
    )
    commit_index = names.index("GuardedCommitCaseLedgerEntryBT")
    addressee_index = next(
        i
        for i, c in enumerate(children)
        if isinstance(c, ActivityAddressedToReceiverNode)
    )
    assert addressee_index < guard_index
    assert names.index("IntakeReceivedActivityNode") == guard_index + 1, (
        "the sender guard must be the last door, right before intake"
        " (CLP-10-010)"
    )
    assert guard_index < commit_index
