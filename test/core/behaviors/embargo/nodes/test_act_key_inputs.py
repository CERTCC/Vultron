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

"""The end-time, termination-cascade, proposal, answer, consent and
owner-decision nodes read their per-act values from act keys (BTND-01-008,
#6505, #6578).

Each node takes only configuration in its constructor.  A node ticked with no
seed for a key it requires is a composition fault: the shared read
(:func:`~vultron.core.behaviors.act_key_ports.act_value`) raises a wiring
error naming the key, rather than the node deciding anything without it.
"""

import py_trees
import pytest

from test.support.act_key_inputs import (
    NodeBuild,
    assert_unseeded_key_raises,
    restored_act_keys,
    unseeded_key_case_ids,
    unseeded_key_cases,
)
from test.support.act_runner import in_act
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.act_keys import (
    CASE_ACTOR_ID,
    CASE_ID,
    CAUSE_ID,
    EMBARGO,
    EMBARGO_ID,
    INVITE_ID,
    INVITEE_ID,
    SENDER_ID,
    TERMINATION,
    ActKey,
)
from vultron.core.behaviors.case.nodes.leave.settle import (
    ExpirePendingInvitesOnCloseNode,
)
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.embargo.end_time_tree import (
    EmbargoAlreadyEndedNode,
    EmbargoEndTimePassedNode,
)
from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_INVITE_SEMANTIC_TYPE,
)
from vultron.core.behaviors.embargo.nodes.accept_availability import (
    CaseHoldsAvailableTermsNode,
    EmbargoAvailabilityIsNode,
)
from vultron.core.behaviors.embargo.nodes.activation_commit import (
    ActivationAppliesNode,
    CommitAndApplyEmbargoActivationNode,
)
from vultron.core.behaviors.embargo.nodes.answer_record import (
    EmbargoAnswerAppliesNode,
)
from vultron.core.behaviors.embargo.nodes.answer_repeat import (
    EmbargoAnswerNotRecordedNode,
)
from vultron.core.behaviors.embargo.nodes.cascade import (
    PersistEmbargoEventNode,
)
from vultron.core.behaviors.embargo.nodes.chosen_cause import (
    ChooseTerminationCauseNode,
    ChosenTermination,
)
from vultron.core.behaviors.embargo.nodes.ending_notice import (
    AnnounceEmbargoChangeNode,
    CaptureActiveEmbargoNode,
)
from vultron.core.behaviors.embargo.nodes.ending_notice_replica import (
    AdoptEndedEmbargoRevisionNode,
    ApplyAnnouncedEmbargoRevisionNode,
    AwaitsEmbargoEndingNoticeNode,
)
from vultron.core.behaviors.embargo.nodes.expiry import (
    EvaluateInviteExpiryNode,
)
from vultron.core.behaviors.embargo.nodes.expiry_commit import (
    CommitAndApplyInviteExpiryNode,
)
from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
    ExpireOverdueInvitesNode,
)
from vultron.core.behaviors.embargo.nodes.invite_answer import (
    CanAnswerEmbargoInviteNode,
    OwnerMayAutoAcceptEmbargoNode,
    SendEmbargoInviteAnswerNode,
)
from vultron.core.behaviors.embargo.nodes.lifecycle import (
    AcceptEmbargoLifecycleNode,
    ProposeEmbargoLifecycleNode,
    RejectEmbargoLifecycleNode,
)
from vultron.core.behaviors.embargo.nodes.manager_commit import (
    CommitEmbargoProposalNode,
    CommitOwnConsentDecisionNode,
    IndexOwnEmbargoProposalNode,
)
from vultron.core.behaviors.embargo.nodes.manager_consent import (
    ManagerHoldsUndecidedEmbargoStakeNode,
    RecordManagerEmbargoConsentNode,
)
from vultron.core.behaviors.embargo.nodes.owner_decision import (
    IsOpenEmbargoProposalNode,
    OwnerDecisionNamesProposalNode,
    OwnerMayActivateEmbargoNode,
    RejectEmbargoProposalLifecycleNode,
    SendOwnerEmbargoDecisionNode,
)
from vultron.core.behaviors.embargo.nodes.pending_refusal import (
    ClosePendingEmbargoAskNode,
)
from vultron.core.behaviors.embargo.nodes.proposal import (
    IndexReceivedEmbargoProposalNode,
    RecordParticipantAcceptanceNode,
    RecordParticipantRejectionNode,
)
from vultron.core.behaviors.embargo.nodes.proposal_repeat import (
    EmbargoTermsNotHeldNode,
)
from vultron.core.behaviors.embargo.nodes.proposer_port import (
    PublishEmbargoProposerNode,
)
from vultron.core.behaviors.embargo.nodes.pxa_refusal import (
    SendEmbargoProposalRefusalNode,
)
from vultron.core.behaviors.embargo.nodes.teardown import (
    ClearActiveEmbargoNode,
)
from vultron.core.behaviors.embargo.nodes.teardown_guards import (
    HasEmbargoActiveNode,
    TerminationIsTimelyNode,
)
from vultron.core.behaviors.embargo.nodes.terminate import (
    SendTerminateEmbargoActivityNode,
    TeardownAskPendingNode,
)
from vultron.core.behaviors.embargo.nodes.termination_cause_guard import (
    TerminationCauseIsAdmissibleNode,
)
from vultron.core.behaviors.embargo.nodes.termination_commit import (
    CommitAndApplyEmbargoTerminationNode,
)
from vultron.core.models.embargo_termination import (
    TerminationCauseKind,
)
from vultron.core.services.embargo_availability import EmbargoAvailability
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import VultronWiringError

#: Each moved node, built from configuration alone, and the act keys it
#: cannot run without.  Its optional keys (``/terminated_at``, ``/embargo``,
#: and ``/embargo_id`` on the timely guard) are not listed.
_NODES: list[tuple[NodeBuild, tuple[ActKey, ...]]] = [
    (lambda: EmbargoAlreadyEndedNode(result_out={}), (CASE_ID,)),
    (EmbargoEndTimePassedNode, (CASE_ID,)),
    (PersistEmbargoEventNode, (EMBARGO,)),
    (
        lambda: ChooseTerminationCauseNode(
            kind=TerminationCauseKind.OTHER, chosen=ChosenTermination()
        ),
        (CASE_ID,),
    ),
    (CaptureActiveEmbargoNode, (CASE_ID,)),
    (
        lambda: AnnounceEmbargoChangeNode(capture=CaptureActiveEmbargoNode()),
        (CASE_ID,),
    ),
    (AwaitsEmbargoEndingNoticeNode, (CASE_ID,)),
    (ApplyAnnouncedEmbargoRevisionNode, (CASE_ID, EMBARGO_ID)),
    (AdoptEndedEmbargoRevisionNode, (CASE_ID, EMBARGO_ID)),
    (
        lambda: EvaluateInviteExpiryNode(result_out={}),
        (CASE_ID, INVITEE_ID, EMBARGO_ID),
    ),
    (
        CommitAndApplyInviteExpiryNode,
        (CASE_ID, INVITEE_ID, EMBARGO_ID, CAUSE_ID),
    ),
    (ExpireOverdueInvitesNode, (CASE_ID,)),
    (ExpirePendingInvitesOnCloseNode, (CASE_ID,)),
    (
        ClearActiveEmbargoNode,
        (CASE_ID, EMBARGO_ID, TERMINATION),
    ),
    (HasEmbargoActiveNode, (CASE_ID,)),
    (
        TerminationIsTimelyNode,
        (CASE_ID, TERMINATION),
    ),
    (
        # It reads /termination only after the stand-in case is read, so an
        # unseeded /termination is never reached here: the ChosenTermination
        # tests in test_terminate.py pin that read.
        SendTerminateEmbargoActivityNode,
        (CASE_ID, EMBARGO_ID, CASE_ACTOR_ID),
    ),
    (TeardownAskPendingNode, (CASE_ID, EMBARGO_ID)),
    (
        TerminationCauseIsAdmissibleNode,
        (CASE_ID, SENDER_ID, TERMINATION),
    ),
    (
        # As above, /termination is read after the case
        # (test_terminate_active_embargo_tree.py pins that read).
        lambda: CommitAndApplyEmbargoTerminationNode(result_out={}),
        (CASE_ID,),
    ),
    # #6578: the proposal, answer, consent and owner-decision nodes.
    (
        lambda: EmbargoAvailabilityIsNode(EmbargoAvailability.AVAILABLE),
        (CASE_ID, EMBARGO_ID),
    ),
    (CaseHoldsAvailableTermsNode, (CASE_ID,)),
    (ActivationAppliesNode, (CASE_ID, EMBARGO_ID)),
    (
        lambda: CommitAndApplyEmbargoActivationNode(result_out={}),
        (EMBARGO_ID,),
    ),
    (
        lambda: EmbargoAnswerAppliesNode(accept=True),
        (CASE_ID, EMBARGO_ID, SENDER_ID),
    ),
    (
        lambda: EmbargoAnswerNotRecordedNode(
            answer=EmbargoConsentState.AGREED
        ),
        (CASE_ID, EMBARGO_ID, SENDER_ID),
    ),
    (CanAnswerEmbargoInviteNode, (CASE_ID, INVITEE_ID, EMBARGO_ID)),
    (OwnerMayAutoAcceptEmbargoNode, (CASE_ID, EMBARGO_ID)),
    (
        lambda: SendEmbargoInviteAnswerNode(accept=True),
        (CASE_ID, INVITE_ID),
    ),
    (
        lambda: SendEmbargoInviteAnswerNode(accept=False, to_sender=True),
        (CASE_ID, INVITE_ID, SENDER_ID),
    ),
    (SendEmbargoProposalRefusalNode, (CASE_ID, INVITE_ID, SENDER_ID)),
    (
        lambda: ProposeEmbargoLifecycleNode(result_out={}),
        (CASE_ID, EMBARGO_ID),
    ),
    (
        lambda: ProposeEmbargoLifecycleNode(result_out={}).applying_after(),
        (CASE_ID, EMBARGO_ID, CAUSE_ID),
    ),
    (
        lambda: AcceptEmbargoLifecycleNode(result_out={}),
        (CASE_ID, EMBARGO_ID),
    ),
    (
        lambda: RejectEmbargoLifecycleNode(result_out={}),
        (CASE_ID, EMBARGO_ID),
    ),
    (
        lambda: CommitEmbargoProposalNode(
            semantic_type=EMBARGO_INVITE_SEMANTIC_TYPE,
            builder=lambda to: ("id", "{}"),
            result_out={},
        ),
        (EMBARGO,),
    ),
    (
        lambda: CommitOwnConsentDecisionNode(decision_from={}),
        (CASE_ID, EMBARGO_ID),
    ),
    (
        lambda: IndexOwnEmbargoProposalNode(result_out={}),
        (CASE_ID, EMBARGO_ID),
    ),
    (ManagerHoldsUndecidedEmbargoStakeNode, (CASE_ID, EMBARGO_ID)),
    (
        lambda: RecordManagerEmbargoConsentNode(accept=True),
        (CASE_ID, EMBARGO_ID, CAUSE_ID),
    ),
    (IsOpenEmbargoProposalNode, (CASE_ID, EMBARGO_ID)),
    (OwnerDecisionNamesProposalNode, (CASE_ID, EMBARGO_ID)),
    (OwnerMayActivateEmbargoNode, (CASE_ID, EMBARGO_ID)),
    (
        lambda: RejectEmbargoProposalLifecycleNode(result_out={}),
        (CASE_ID, EMBARGO_ID),
    ),
    (
        lambda: SendOwnerEmbargoDecisionNode(accept=True),
        (CASE_ID, INVITE_ID, EMBARGO_ID),
    ),
    (ClosePendingEmbargoAskNode, (CASE_ID, INVITE_ID, SENDER_ID)),
    (IndexReceivedEmbargoProposalNode, (CASE_ID, EMBARGO_ID, INVITE_ID)),
    (RecordParticipantAcceptanceNode, (CASE_ID, EMBARGO_ID, SENDER_ID)),
    (RecordParticipantRejectionNode, (CASE_ID, EMBARGO_ID, SENDER_ID)),
    (EmbargoTermsNotHeldNode, (CASE_ID, EMBARGO_ID)),
    (PublishEmbargoProposerNode, (CASE_ID, SENDER_ID)),
    (
        lambda: PublishEmbargoProposerNode(executing_actor_proposes=True),
        (CASE_ID,),
    ),
]

#: Every (node, required act key) pair: each key is left unseeded once, with
#: every other required key seeded.
_CASES = unseeded_key_cases(_NODES)


def test_every_listed_key_is_a_port_of_its_node() -> None:
    for build, keys in _NODES:
        remaps = type(build())._domain_port_remappings()  # type: ignore[attr-defined]
        assert {k.path for k in keys} <= set(remaps.values()), build


@pytest.mark.spec("BTND-01-008")
@pytest.mark.parametrize(
    ("build", "key", "keys"), _CASES, ids=unseeded_key_case_ids(_CASES)
)
def test_a_node_ticked_without_its_key_seeded_raises_naming_the_key(
    build: NodeBuild, key: ActKey, keys: tuple[ActKey, ...]
) -> None:
    with restored_act_keys():
        assert_unseeded_key_raises(build, key, keys)


@pytest.mark.spec("BTND-01-008")
def test_every_case_manager_commit_reads_its_case_from_the_key() -> None:
    """The CASE_MANAGER-commit base takes no case: it declares ``/case_id``
    for every subclass, so none can be built without a port to read."""
    assert CASE_ID.name in _CommitCaseManagerActivityBase.INPUT_PORTS
    assert (
        _CommitCaseManagerActivityBase._domain_port_remappings()[CASE_ID.name]
        == CASE_ID.path
    )


@pytest.mark.spec("BTND-01-008")
@pytest.mark.spec("MSM-07-040")
def test_the_decision_guard_ticked_without_a_received_event_raises() -> None:
    """The guard reads the decision's ``inReplyTo`` off ``/activity``.

    A run that put no received event there is a composition fault, so the
    guard raises a wiring error rather than refusing the sender.
    """
    with restored_act_keys():
        storage = py_trees.blackboard.Blackboard.storage
        storage[CASE_ID.path] = "urn:uuid:case"
        storage[EMBARGO_ID.path] = "urn:uuid:embargo"
        storage.pop("/activity", None)
        client = py_trees.blackboard.Client(name="decision-guard")
        for name in ("datalayer", "actor_id"):
            client.register_key(key=name, access=py_trees.common.Access.WRITE)
        client.datalayer = SqliteDataLayer(
            "sqlite:///:memory:", actor_id="urn:uuid:manager"
        )
        client.actor_id = "urn:uuid:manager"
        tree = py_trees.trees.BehaviourTree(
            root=OwnerDecisionNamesProposalNode()
        )
        tree.setup()

        with in_act(), pytest.raises(VultronWiringError, match="/activity"):
            tree.tick()
