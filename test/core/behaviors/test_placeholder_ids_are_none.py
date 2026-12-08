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

"""An id known only at tick time is ``None`` until latched, never blank.

Each base whose subclasses learn an id at tick time takes it as
``str | None``: a blank id is refused at construction, and a read before the
node latched one raises, so neither can stand in for the missing value
(BT-HELPER-01, ARCH-15-002).  The subclasses still build as production
composes them, and a base given a real id keeps it.
"""

from collections.abc import Callable

import pytest

from test.support.act_key_inputs import (
    NodeBuild,
    assert_blank_key_raises,
    restored_act_keys,
)
from vultron.core.behaviors import act_keys
from vultron.core.behaviors.act_keys import ActKey
from vultron.core.behaviors.case.nodes.content_offer import (
    HoldCaseContentOfferNode,
)
from vultron.core.behaviors.case.nodes.content_offer_guards import (
    OfferIsNotARepeatNode,
)
from vultron.core.behaviors.case.nodes.embargo_revision_relay import (
    RelayCreationTimeRevisionNode,
)
from vultron.core.behaviors.case.nodes.invite_actor_emit import (
    _StubInviteEmitBase,
)
from vultron.core.behaviors.case.nodes.invite_inert_participant import (
    _SeatInertInviteeBase,
)
from vultron.core.behaviors.case.nodes.invite_revision_relay import (
    RelayOpenProposalsToJoinerNode,
)
from vultron.core.behaviors.case.nodes.on_behalf_guards import (
    CheckOnBehalfTargetIsParticipantNode,
)
from vultron.core.behaviors.case.nodes.owner_invite_stub import (
    EmitOwnerDecidedStubInviteNode,
    SeatOwnerInvitedInviteeNode,
)
from vultron.core.behaviors.case.nodes.ownership_offer_reply_emit import (
    EmitAcceptCaseOwnershipTransferNode,
)
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.case.nodes.participant.status_entries import (
    CommitParticipantStatusEntriesNode,
)
from vultron.core.behaviors.case.nodes.product_status import (
    CheckProductStatusAdmissibleNode,
)
from vultron.core.behaviors.case.nodes.reference_list import (
    CaseReferenceEditPendingNode,
)
from vultron.core.behaviors.case.nodes.stub_reissue import (
    ReissueStubInvitesNode,
)
from vultron.core.behaviors.embargo.nodes.conditions import (
    HasActiveEmbargoNode,
)
from vultron.core.behaviors.embargo.nodes.em_state import ReadEmbargoIdNode
from vultron.core.behaviors.embargo.nodes.reinvite import (
    InviteReinstatedParticipantToEmbargoNode,
    ReinviteRefusedAccepterNode,
    ReinviteStaleAccepterNode,
)
from vultron.core.behaviors.embargo.nodes.relay import (
    RelayEmbargoInviteToEachNode,
)
from vultron.core.behaviors.embargo.nodes.relay_recipients import (
    CollectEmbargoInviteRecipientsNode,
)
from vultron.core.behaviors.helpers import FindParticipantByActorIdNode
from vultron.core.behaviors.helpers.latched_ids import (
    LatchedId,
    reject_blank_id,
    require_latched,
)
from vultron.core.behaviors.sender.nodes.actions import ResolveCaseManagerNode
from vultron.core.behaviors.sender_entitlement.addressee import (
    SenderIsProposalAddresseeNode,
)
from vultron.core.behaviors.sender_entitlement.invitee import (
    SenderIsInviteeNode,
    SenderIsRoleOfferTargetNode,
)
from vultron.core.behaviors.sender_entitlement.membership import (
    SenderClosureNotRecordedNode,
    SenderIsActiveParticipantNode,
    SenderIsParticipantNode,
)
from vultron.core.behaviors.sender_entitlement.ownership import (
    SenderIsOfferingCaseOwnerNode,
    SenderIsOwnershipTransfereeNode,
)
from vultron.core.behaviors.status.nodes.rm_anomaly import EmitRMGapNoteNode
from vultron.core.behaviors.status.nodes.rm_declaration import (
    AdjudicateRMDeclarationNode,
)
from vultron.core.behaviors.status.nodes.status_subject import (
    CheckOnBehalfRecordTargetIsParticipantNode,
    CheckOnBehalfStatusShapeNode,
)
from vultron.core.models.case_content_offer import CASE_REFERENCE_OFFER
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError

CASE_ID = "https://example.org/cases/placeholder"
EMBARGO_ID = f"{CASE_ID}/embargo_events/one"
ACTOR_ID = "https://example.org/actors/invitee"
SENDER_ID = "https://example.org/actors/sender"
PARTICIPANT_ID = f"{CASE_ID}/participants/invitee"
STATUS_ID = f"{CASE_ID}/statuses/one"
OFFER_ID = f"{CASE_ID}/offers/one"

BLANKS = pytest.mark.parametrize("blank", ["", "   "], ids=["empty", "space"])


# --- the shared helpers -------------------------------------------------------


@BLANKS
def test_reject_blank_id_refuses_a_blank(blank: str) -> None:
    with pytest.raises(VultronWiringError, match="never blank"):
        reject_blank_id("Node", blank, "case_id")


@pytest.mark.parametrize("value", [None, CASE_ID])
def test_reject_blank_id_passes_none_and_an_id(value: str | None) -> None:
    assert reject_blank_id("Node", value, "case_id") == value


def test_require_latched_raises_before_a_value_is_latched() -> None:
    with pytest.raises(VultronWiringError, match="before the node latched"):
        require_latched("Node", None, "case_id")


def test_require_latched_returns_the_latched_value() -> None:
    assert require_latched("Node", CASE_ID, "case_id") == CASE_ID


# --- (a) a blank id at construction raises ------------------------------------

_BLANK_BUILDS: dict[str, Callable[[str], object]] = {
    "relay-case": lambda b: RelayEmbargoInviteToEachNode(
        case_id=b, embargo_id=EMBARGO_ID
    ),
    "relay-embargo": lambda b: RelayEmbargoInviteToEachNode(
        case_id=CASE_ID, embargo_id=b
    ),
    "reinvite-embargo": lambda b: ReinviteStaleAccepterNode(
        case_id=CASE_ID, embargo_id=b, invitee_id=ACTOR_ID
    ),
    "reinvite-invitee": lambda b: ReinviteStaleAccepterNode(
        case_id=CASE_ID, embargo_id=EMBARGO_ID, invitee_id=b
    ),
    "stub-invite-case": lambda b: _StubInviteEmitBase(case_id=b),
    "seat-invitee-case": lambda b: _SeatInertInviteeBase(case_id=b),
    "reference-edit-ref": lambda b: CaseReferenceEditPendingNode(
        ref_id=b, case_id=CASE_ID, field="notes", attach=True
    ),
    "reference-edit-case": lambda b: CaseReferenceEditPendingNode(
        ref_id=STATUS_ID, case_id=b, field="notes", attach=True
    ),
    "participant-lookup-case": lambda b: FindParticipantByActorIdNode(
        case_id=b, target_actor_id=ACTOR_ID
    ),
    "participant-lookup-target": lambda b: FindParticipantByActorIdNode(
        case_id=CASE_ID, target_actor_id=b
    ),
    "on-behalf-target": lambda b: CheckOnBehalfTargetIsParticipantNode(
        case_id=CASE_ID,
        target_actor_id=b,
        on_behalf_roles=[CVDRole.VENDOR],
    ),
}


@BLANKS
@pytest.mark.parametrize("build", _BLANK_BUILDS.values(), ids=_BLANK_BUILDS)
def test_a_blank_id_at_construction_raises(
    build: Callable[[str], object], blank: str
) -> None:
    with pytest.raises(VultronWiringError, match="never blank"):
        build(blank)


# --- (b) a read before the value is latched raises ----------------------------
# --- (c) built as production composes them ------------------------------------

_UNLATCHED_READS: dict[str, Callable[[], object]] = {
    "relay-case": lambda: (
        RelayEmbargoInviteToEachNode(
            case_id=None, embargo_id=EMBARGO_ID
        )._case_id
    ),
    "relay-embargo": lambda: (
        RelayEmbargoInviteToEachNode(
            case_id=CASE_ID, embargo_id=None
        )._embargo_id
    ),
    "creation-revision-case": lambda: (
        RelayCreationTimeRevisionNode(
            proposal_id="https://example.org/proposals/one", report_id=None
        )._case_id
    ),
    "creation-revision-embargo": lambda: (
        RelayCreationTimeRevisionNode(
            proposal_id="https://example.org/proposals/one", report_id=None
        )._embargo_id
    ),
    "joiner-relay-embargo": lambda: (
        RelayOpenProposalsToJoinerNode(
            case_id=CASE_ID, invitee_id=ACTOR_ID
        )._embargo_id
    ),
    "refused-accepter-embargo": lambda: (
        ReinviteRefusedAccepterNode(
            case_id=CASE_ID, invitee_id=ACTOR_ID
        )._embargo_id
    ),
    "reinstated-embargo": lambda: (
        InviteReinstatedParticipantToEmbargoNode(case_id=CASE_ID)._embargo_id
    ),
    "reinstated-invitee": lambda: (
        InviteReinstatedParticipantToEmbargoNode(case_id=CASE_ID)._invitee_id
    ),
    "owner-stub-invite-case": lambda: (
        EmitOwnerDecidedStubInviteNode(
            offered_roles=["VENDOR"], credits_sender=False
        ).case_id
    ),
    "owner-seat-case": lambda: (
        SeatOwnerInvitedInviteeNode(offered_roles=["VENDOR"]).case_id
    ),
    "content-offer-repeat-ref": lambda: (
        OfferIsNotARepeatNode(CASE_REFERENCE_OFFER).ref_id
    ),
    "content-offer-repeat-case": lambda: (
        OfferIsNotARepeatNode(CASE_REFERENCE_OFFER).case_id
    ),
    "sender-participant-case": lambda: SenderIsParticipantNode().case_id,
    "sender-participant-target": lambda: (
        SenderIsParticipantNode().target_actor_id
    ),
    "sender-participant-sender": lambda: (
        SenderIsParticipantNode().sender_actor_id
    ),
    "sender-active-participant-sender": lambda: (
        SenderIsActiveParticipantNode().sender_actor_id
    ),
    "sender-closure-case": lambda: SenderClosureNotRecordedNode().case_id,
    "sender-closure-sender": lambda: (
        SenderClosureNotRecordedNode().sender_actor_id
    ),
    "on-behalf-record-target": lambda: (
        CheckOnBehalfRecordTargetIsParticipantNode(
            case_id=CASE_ID,
            participant_id=PARTICIPANT_ID,
            sender_id=SENDER_ID,
            on_behalf_roles=[CVDRole.VENDOR],
        )._target_actor_id
    ),
    "on-behalf-shape-target": lambda: (
        CheckOnBehalfStatusShapeNode(
            case_id=CASE_ID,
            participant_id=PARTICIPANT_ID,
            sender_id=SENDER_ID,
            status_id=STATUS_ID,
            on_behalf_roles=[CVDRole.VENDOR],
        )._target_actor_id
    ),
    # The nodes that held a blank placeholder until #7119.
    "proposal-addressee-sender": lambda: (
        SenderIsProposalAddresseeNode().sender_actor_id
    ),
    "invitee-sender": lambda: SenderIsInviteeNode()._sender_actor_id,
    "role-offer-target-case": lambda: SenderIsRoleOfferTargetNode()._case_id,
    "ownership-transferee-case": lambda: (
        SenderIsOwnershipTransfereeNode()._case_id
    ),
    "offering-owner-case": lambda: SenderIsOfferingCaseOwnerNode()._case_id,
    "offering-owner-proposal": lambda: (
        SenderIsOfferingCaseOwnerNode()._proposal_id
    ),
    "offering-owner-sender": lambda: (
        SenderIsOfferingCaseOwnerNode()._sender_actor_id
    ),
    "resolve-manager-case": lambda: ResolveCaseManagerNode().case_id,
    "ownership-answer-case": lambda: (
        EmitAcceptCaseOwnershipTransferNode(offer_id=OFFER_ID).case_id
    ),
    "stub-reissue-case": lambda: ReissueStubInvitesNode().case_id,
    "rm-gap-note-sender": lambda: EmitRMGapNoteNode().sender_actor_id,
    "rm-declaration-sender": lambda: (
        AdjudicateRMDeclarationNode(declared_rm=RM.ACCEPTED).sender_actor_id
    ),
    "embargo-id-case": lambda: ReadEmbargoIdNode()._case_id,
    "active-embargo-case": lambda: HasActiveEmbargoNode(result_out={}).case_id,
    "product-status-case": lambda: CheckProductStatusAdmissibleNode().case_id,
    "product-status-participant": lambda: (
        CheckProductStatusAdmissibleNode().participant_id
    ),
    "product-status-sender": lambda: (
        CheckProductStatusAdmissibleNode().sender_id
    ),
    "content-offer-case": lambda: HoldCaseContentOfferNode().case_id,
    "content-offer-offer": lambda: HoldCaseContentOfferNode().offer_id,
    # The nodes whose hand-written latched property #7119 replaced.
    "status-write-subject": lambda: (
        CreateParticipantStatusNode(
            actor_id=None,
            rm_state=RM.RECEIVED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )._actor_id
    ),
    "status-entries-subject": lambda: (
        CommitParticipantStatusEntriesNode(status_ids=[])._subject_actor_id
    ),
    "status-entries-case": lambda: (
        CommitParticipantStatusEntriesNode(status_ids=[])._case_id
    ),
    "invite-recipients-proposer": lambda: (
        CollectEmbargoInviteRecipientsNode(case_id=CASE_ID)._proposer_id
    ),
}


@pytest.mark.parametrize(
    "read", _UNLATCHED_READS.values(), ids=_UNLATCHED_READS
)
def test_a_read_before_the_id_is_latched_raises(
    read: Callable[[], object],
) -> None:
    """Each subclass builds as production composes it (construction does
    not raise), and its tick-time id is unreadable until latched."""
    with pytest.raises(VultronWiringError, match="before the node latched"):
        read()


# --- a real id given at construction is kept -----------------------------------


def test_a_relay_given_real_ids_keeps_them() -> None:
    node = RelayEmbargoInviteToEachNode(case_id=CASE_ID, embargo_id=EMBARGO_ID)

    assert (node._case_id, node._embargo_id) == (CASE_ID, EMBARGO_ID)


def test_a_reinvite_given_real_ids_keeps_them() -> None:
    node = ReinviteStaleAccepterNode(
        case_id=CASE_ID, embargo_id=EMBARGO_ID, invitee_id=ACTOR_ID
    )

    assert (node._embargo_id, node._invitee_id) == (EMBARGO_ID, ACTOR_ID)


def test_the_invite_bases_given_a_real_case_keep_it() -> None:
    assert _StubInviteEmitBase(case_id=CASE_ID).case_id == CASE_ID
    assert _SeatInertInviteeBase(case_id=CASE_ID).case_id == CASE_ID


def test_the_participant_lookup_given_real_ids_keeps_them() -> None:
    node = FindParticipantByActorIdNode(
        case_id=CASE_ID, target_actor_id=ACTOR_ID
    )

    assert (node.case_id, node.target_actor_id) == (CASE_ID, ACTOR_ID)


def test_the_on_behalf_guard_given_a_real_target_keeps_it() -> None:
    node = CheckOnBehalfTargetIsParticipantNode(
        case_id=CASE_ID,
        target_actor_id=ACTOR_ID,
        on_behalf_roles=[CVDRole.VENDOR],
    )

    assert node._target_actor_id == ACTOR_ID


# --- a latched id is read back; a blank one is refused -------------------------


def test_a_latched_embargo_is_read_back() -> None:
    node = ReinviteRefusedAccepterNode(case_id=CASE_ID, invitee_id=ACTOR_ID)

    node._embargo_id = EMBARGO_ID

    assert node._embargo_id == EMBARGO_ID


def test_latching_a_blank_id_raises() -> None:
    node = InviteReinstatedParticipantToEmbargoNode(case_id=CASE_ID)

    with pytest.raises(VultronWiringError, match="never blank"):
        node._invitee_id = ""


_LATCHES: dict[str, tuple[Callable[[], object], str]] = {
    "participant-case": (SenderIsParticipantNode, "case_id"),
    "participant-target": (SenderIsParticipantNode, "target_actor_id"),
    "participant-sender": (
        SenderIsParticipantNode,
        "sender_actor_id",
    ),
    "active-participant-sender": (
        SenderIsActiveParticipantNode,
        "sender_actor_id",
    ),
    "closure-case": (SenderClosureNotRecordedNode, "case_id"),
    "closure-sender": (
        SenderClosureNotRecordedNode,
        "sender_actor_id",
    ),
}


@BLANKS
@pytest.mark.parametrize(("build", "attr"), _LATCHES.values(), ids=_LATCHES)
def test_latching_a_blank_latched_id_raises(
    build: Callable[[], object], attr: str, blank: str
) -> None:
    node = build()

    with pytest.raises(VultronWiringError, match="never blank"):
        setattr(node, attr, blank)


@pytest.mark.parametrize(("build", "attr"), _LATCHES.values(), ids=_LATCHES)
def test_a_latched_id_is_read_back_by_attribute(
    build: Callable[[], object], attr: str
) -> None:
    node = build()

    setattr(node, attr, SENDER_ID)

    assert getattr(node, attr) == SENDER_ID


#: Each node and the act keys it latches as ids when it ticks.
_LATCHED_KEYS: list[tuple[NodeBuild, ActKey, tuple[ActKey, ...]]] = [
    (build, key, keys)
    for build, keys in (
        (SenderIsParticipantNode, (act_keys.SENDER_ID, act_keys.CASE_ID)),
        (SenderIsActiveParticipantNode, (act_keys.SENDER_ID,)),
        (
            SenderClosureNotRecordedNode,
            (act_keys.CASE_ID, act_keys.SENDER_ID),
        ),
        (SenderIsInviteeNode, (act_keys.SENDER_ID,)),
        (
            SenderIsRoleOfferTargetNode,
            (act_keys.SENDER_ID, act_keys.CASE_ID),
        ),
        (
            SenderIsOwnershipTransfereeNode,
            (act_keys.SENDER_ID, act_keys.CASE_ID),
        ),
        (
            SenderIsOfferingCaseOwnerNode,
            (act_keys.CASE_ID, act_keys.PROPOSAL_ID, act_keys.SENDER_ID),
        ),
        (ResolveCaseManagerNode, (act_keys.CASE_ID,)),
        (
            lambda: EmitAcceptCaseOwnershipTransferNode(offer_id=OFFER_ID),
            (act_keys.CASE_ID,),
        ),
        (ReissueStubInvitesNode, (act_keys.CASE_ID,)),
        (EmitRMGapNoteNode, (act_keys.SENDER_ID,)),
        (
            lambda: AdjudicateRMDeclarationNode(declared_rm=RM.ACCEPTED),
            (act_keys.SENDER_ID,),
        ),
        (ReadEmbargoIdNode, (act_keys.CASE_ID,)),
        (lambda: HasActiveEmbargoNode(result_out={}), (act_keys.CASE_ID,)),
        (
            lambda: CommitParticipantStatusEntriesNode(status_ids=[]),
            (act_keys.SENDER_ID,),
        ),
    )
    for key in keys
]


@pytest.mark.spec("BTND-09-004")
@pytest.mark.parametrize(
    ("build", "key", "keys"),
    _LATCHED_KEYS,
    ids=[f"{type(b()).__name__}-{k.name}" for b, k, _ in _LATCHED_KEYS],
)
def test_a_blank_key_seeded_for_a_latched_id_raises_at_tick(
    build: NodeBuild, key: ActKey, keys: tuple[ActKey, ...]
) -> None:
    """A whitespace port is a wiring fault, never an id the guard refuses."""
    with restored_act_keys():
        assert_blank_key_raises(build, key, keys, "   ")


# --- the descriptor itself ------------------------------------------------------


def test_a_latched_id_names_its_label_when_read_early() -> None:
    """A label given to ``LatchedId`` is the error's wording."""
    node = CollectEmbargoInviteRecipientsNode(case_id=CASE_ID)

    with pytest.raises(VultronWiringError, match="the proposer is read"):
        _ = node._proposer_id


def test_a_private_latched_id_is_labelled_without_its_underscore() -> None:
    node = RelayEmbargoInviteToEachNode(case_id=None, embargo_id=EMBARGO_ID)

    with pytest.raises(VultronWiringError, match=": case_id is read"):
        _ = node._case_id


def test_is_latched_reports_a_latch_without_raising() -> None:
    node = ReadEmbargoIdNode()
    descriptor = ReadEmbargoIdNode._case_id

    assert not descriptor.is_latched(node)
    node._case_id = CASE_ID
    assert descriptor.is_latched(node)
    node._case_id = None
    assert not descriptor.is_latched(node)


def test_two_latched_ids_sharing_a_slot_are_refused() -> None:
    """``case_id`` and ``_case_id`` would keep one value in one slot."""
    body = {"case_id": LatchedId(), "_case_id": LatchedId()}

    with pytest.raises(TypeError, match="would share the slot"):
        type("Clash", (), body)


def test_a_subclass_id_sharing_a_base_slot_is_refused() -> None:
    """A subclass's ``case_id`` would overwrite its base's ``_case_id``."""
    base = type("Base", (), {"_case_id": LatchedId()})

    with pytest.raises(TypeError, match="would share the slot"):
        type("Sub", (base,), {"case_id": LatchedId()})


def test_a_subclass_may_redeclare_the_same_id() -> None:
    """Two classes in one hierarchy declaring one name share its value."""

    class Base:
        name = "Node"
        case_id: LatchedId = LatchedId()

    class Sub(Base):
        case_id: LatchedId = LatchedId()

    node = Sub()

    node.case_id = CASE_ID

    assert node.case_id == CASE_ID
