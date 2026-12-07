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

"""The refusal notice end to end: emitted by the factory, read by the sender.

A precondition guard at the CASE_MANAGER that refuses an assertion owes the
asserting participant one ``Refuse`` of it (CLP-02-005, CLP-05-001,
ADR-0141, ADR-0196).  :func:`create_receive_activity_tree` adds the refusal notice to
every tree that commits to a case and has precondition guards; the tree here
is built by it over the received embargo answer the ledger network already
builds, and the tests check when the notice is sent and when it is not
(CLP-10-022).  The participant's side runs the real use case on the delivered
notice (CLP-06-006).  The last tests drive production trees end to end.
"""

import json
from typing import Any, cast

import py_trees
import pytest
from py_trees.common import Status
from pydantic import ValidationError

from test.support.act_runner import run_in_act, run_tree
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import run_use_case
from test.support.objects import authored_at, make
from test.support.received import (
    delivered_body,
    extract_stamped,
    received_activity,
    received_event,
    settle_as_the_inbox,
)
from test.support.refusal_notice import assert_refusal_notice
from test.support.signing import resigned, signed_body
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.intake import (
    IntakeReceivedActivityNode,
)
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.nodes.refusal_notice import (
    EmitRefusalNoticeNode,
    refusal_notice,
)
from vultron.core.behaviors.case.nodes.refusal_stage import (
    PreconditionGuardStage,
)
from vultron.core.behaviors.case.nodes.seen_before import (
    ActivityNotSeenBeforeNode,
    SeenBefore,
)
from vultron.core.behaviors.case.receive_activity_tree import (
    ReceivedActivityTree,
    create_receive_activity_tree,
)
from vultron.core.behaviors.case.received_run import find_node
from vultron.core.behaviors.case_id_scope import unscoped, with_case_id
from vultron.core.behaviors.embargo.nodes.answer_repeat import (
    case_manager_admits_embargo_answer_guard,
)
from vultron.core.behaviors.emit_capable import EmitCapable
from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.behaviors.sender_check_context import SenderCheckContext
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.models._helpers import _as_id, now_utc
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.events import AnyReceivedEvent
from vultron.core.models.events.base import MessageSemantics, VultronEvent
from vultron.core.models.events.fault import RefusalNoticeReceivedEvent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.pending_assertion import (
    get_pending_assertion_store,
    record_pending_assertion,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.received.fault import RefusalNoticeReceivedUseCase
from vultron.errors import (
    VultronRefusalError,
    VultronUnembeddableActivityError,
    VultronValidationError,
)
from vultron.wire.as2.factories import (
    add_status_to_participant_activity,
    em_accept_embargo_activity,
    rm_close_case_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Add,
    as_Invite,
)

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork
from .test_embargo_relay_replay import _propose

STRANGER = "https://example.org/users/stranger"
REFUSAL = "the asserted precondition does not hold"
ACCEPT_EVENT = "accept_invite_to_embargo_on_case"


class _Refuses(DataLayerConditionWithPorts):
    """A precondition guard that refuses every delivery with :data:`REFUSAL`."""

    def update(self) -> Status:
        self.feedback_message = REFUSAL
        return Status.FAILURE


def _network(tag: str) -> tuple[LedgerNetwork, str, str]:
    """A network where BYSTANDER holds a relayed Invite to a revision.

    Returns ``(net, embargo_id, invite_id)``.
    """
    net = LedgerNetwork(f"https://example.org/cases/refusal-notice-{tag}")
    embargo_id = _propose(net, tag, 90)
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    invite_id = net.queued(MANAGER, to=BYSTANDER, type_="Invite")[-1].id_
    return net, embargo_id, invite_id


def _accept_event(
    net: LedgerNetwork,
    invite_id: str,
    *,
    sender: str = BYSTANDER,
    tag: str = "1",
    receiver: str = MANAGER,
) -> AnyReceivedEvent:
    """*sender*'s Accept of *invite_id* under a fresh id, as *receiver* routes it."""
    # BYSTANDER holds the Invite as the body intake archived (DL-06-006).
    proposal = received_activity(net.stores[BYSTANDER], invite_id)
    assert isinstance(proposal, as_Invite)
    activity = em_accept_embargo_activity(
        proposal,
        context=net.case_id,
        actor=sender,
        to=sorted({MANAGER, receiver}),
        id_=f"{sender}/answers/{tag}",
        at=authored_at(),
    )
    body = signed_body(json.loads(dump_outbound_body(activity)))
    return extract_stamped(parse_activity(body)).model_copy(
        update={"receiving_actor_id": receiver}
    )


def _tree(
    case_id: str,
    sender: str,
    guard: py_trees.behaviour.Behaviour | None = None,
) -> ReceivedActivityTree:
    return create_receive_activity_tree(
        name="RefusalNoticeTestBT",
        case_id=case_id,
        sender_rule=SenderRule.on_every_path(
            SenderEntitlementKind.PARTICIPANT
        ),
        sender_context=SenderCheckContext(sender_id=sender, case_id=case_id),
        precondition_guards=[
            guard if guard is not None else _Refuses(name="Refuses")
        ],
    )


def _run(
    net: LedgerNetwork,
    receiver: str,
    tree: py_trees.behaviour.Behaviour,
    event: VultronEvent | None,
) -> BTExecutionResult:
    dl = net.stores[receiver]
    return run_tree(
        BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        ),
        tree=tree,
        actor_id=receiver,
        activity=event,
    )


def _notices(net: LedgerNetwork, sender: str, to: str) -> list[Any]:
    return list(net.queued(sender, to=to, type_="Refuse"))


def _all_refusals(net: LedgerNetwork, sender: str) -> list[str]:
    """Every ``Refuse`` *sender*'s outbox holds, whoever it is addressed to."""
    dl = net.stores[sender]
    return [
        activity_id
        for activity_id in dl.outbox_list()
        if getattr(dl.read(activity_id), "type_", None) == "Refuse"
    ]


def _guard_stage(tree: ReceivedActivityTree) -> PreconditionGuardStage | None:
    """The precondition-guard stage, not the sender guard's door stage."""
    doors = {id(door) for door in tree.door_guards}
    return next(
        (
            n
            for n in tree.iterate()
            if isinstance(n, PreconditionGuardStage) and id(n) not in doors
        ),
        None,
    )


def _guard_notice(tree: ReceivedActivityTree) -> EmitRefusalNoticeNode | None:
    """The precondition guards' refusal notice, not the sender guard's."""
    stage = _guard_stage(tree)
    if stage is None:
        return None
    return find_node(stage, EmitRefusalNoticeNode)


@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("CLP-02-005")
@pytest.mark.spec("CLP-10-022")
@pytest.mark.spec("CLP-05-004")
@pytest.mark.spec("CLP-05-005")
def test_a_precondition_refusal_queues_one_refusal_notice() -> None:
    net, _, invite_id = _network("queued")
    event = _accept_event(net, invite_id)
    tree = _tree(net.case_id, BYSTANDER)

    result = _run(net, MANAGER, tree, event)

    assert result.status == Status.FAILURE
    assert BTBridge.get_failure_reason(tree) == REFUSAL
    notices = _notices(net, MANAGER, BYSTANDER)
    assert len(notices) == 1
    assert notices[0].id_ == derived_activity_id(
        "refusal-notice", MANAGER, event.activity_id
    )
    body = assert_refusal_notice(
        net.stores[MANAGER],
        manager=MANAGER,
        refused_id=event.activity_id,
        asserter=BYSTANDER,
        reason=REFUSAL,
        case_id=net.case_id,
    )
    assert body["summary"] == REFUSAL
    assert body["object"]["type"] == "Accept"


@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("DL-06-004")
def test_the_refusal_notice_embeds_the_refused_activity_as_received() -> None:
    """The notice embeds the body intake archived, verbatim: a ``cc``, an
    ``endTime`` and a key no vocabulary names all survive (ADR-0149)."""
    net, _, invite_id = _network("verbatim")
    proposal = received_activity(net.stores[BYSTANDER], invite_id)
    assert isinstance(proposal, as_Invite)
    answer = em_accept_embargo_activity(
        proposal,
        context=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        id_=f"{BYSTANDER}/answers/verbatim",
        at=authored_at(),
    )
    # The extra keys change the signed body, so its author signs it again.
    body = resigned(
        delivered_body(answer),
        cc=["https://example.org/users/watcher"],
        endTime="2031-01-01T00:00:00+00:00",
        alter=lambda b: b.update({"x-vendorExtension": {"kept": True}}),
    )
    event = received_event(parse_activity(body), receiving_actor_id=MANAGER)

    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)

    notice = assert_refusal_notice(
        net.stores[MANAGER],
        manager=MANAGER,
        refused_id=event.activity_id,
        asserter=BYSTANDER,
        reason=REFUSAL,
        case_id=net.case_id,
    )
    assert notice["object"] == body


@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("CLP-04-007")
def test_a_refusal_notice_commits_nothing() -> None:
    net, _, invite_id = _network("uncommitted")
    before = len(net.stores[MANAGER].list_objects("CaseLedgerEntry"))

    _run(
        net,
        MANAGER,
        _tree(net.case_id, BYSTANDER),
        _accept_event(net, invite_id),
    )

    assert len(net.stores[MANAGER].list_objects("CaseLedgerEntry")) == before


def _owner_only_tree(
    case_id: str,
    sender: str,
    paths: frozenset[ReceivedPath] | None = None,
) -> ReceivedActivityTree:
    """A tree whose sender guard admits only the Case Owner.

    With *paths* the tree declares them, so the notice's gate reads the
    path stage's answer (CLP-10-085, HP-01-036).
    """
    return create_receive_activity_tree(
        name="OwnerOnlyTestBT",
        case_id=case_id,
        sender_rule=SenderRule.on_every_path(SenderEntitlementKind.CASE_OWNER),
        sender_context=SenderCheckContext(sender_id=sender, case_id=case_id),
        precondition_guards=[],
        paths=paths,
    )


_IN_CASE = frozenset(
    {ReceivedPath.CASE_MANAGER, ReceivedPath.PARTICIPANT_REPLICA}
)


@pytest.mark.spec("CLP-10-085")
@pytest.mark.spec("HP-01-036")
@pytest.mark.parametrize(
    ("receiver", "notices"),
    [(MANAGER, 1), (OWNER, 0)],
    ids=["manager-path", "replica-path"],
)
def test_a_declared_tree_answers_only_on_the_manager_path(
    receiver: str, notices: int
) -> None:
    """A tree that declares its paths answers a refused participant on the
    manager path, read from the path stage, and stays silent on the
    replica path (BT-17-008)."""
    net, _, invite_id = _network(f"declared-{notices}")
    event = _accept_event(net, invite_id, receiver=receiver)
    tree = _owner_only_tree(net.case_id, BYSTANDER, _IN_CASE)

    result = _run(net, receiver, tree, event)

    assert result.status == Status.FAILURE
    assert not result.internal_error, result.feedback_message
    # The sender guard refused on both paths, so the gate is what differs.
    assert "not the Case Owner" in BTBridge.get_failure_reason(tree)
    assert len(_all_refusals(net, receiver)) == notices


@pytest.mark.spec("CLP-05-010")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("HP-01-006")
def test_a_sender_guard_refusal_of_a_participant_queues_one_notice() -> None:
    """A participant without the standing is told why, and nothing is
    committed (CLP-05-006, ADR-0141): the notice reveals nothing to a sender
    already in the case."""
    net, _, invite_id = _network("participant-guard")
    event = _accept_event(net, invite_id)
    tree = _owner_only_tree(net.case_id, BYSTANDER)
    before = len(net.stores[MANAGER].list_objects("CaseLedgerEntry"))

    result = _run(net, MANAGER, tree, event)

    assert result.status == Status.FAILURE
    reason = BTBridge.get_failure_reason(tree)
    assert "not the Case Owner" in reason
    body = assert_refusal_notice(
        net.stores[MANAGER],
        manager=MANAGER,
        refused_id=event.activity_id,
        asserter=BYSTANDER,
        reason=reason,
        case_id=net.case_id,
    )
    assert body["object"]["id"] == event.activity_id
    assert len(net.stores[MANAGER].list_objects("CaseLedgerEntry")) == before
    # Nothing past the door ran: the message was not taken in.
    intake = find_node(tree, IntakeReceivedActivityNode)
    assert intake is not None
    assert intake.status == Status.INVALID


@pytest.mark.spec("CLP-10-022")
@pytest.mark.spec("CLP-05-010")
def test_a_notice_that_cannot_be_decided_leaves_the_refusal_standing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refusal while reading whom to answer fails the notice only: the
    delivery is still refused for the guard's reason, not reported as an
    internal error."""
    from vultron.core.behaviors.case.nodes.standing_refusal_notice import (
        EmitStandingRefusalNoticeNode,
    )
    from vultron.errors import VultronNotFoundError

    def _broken(self: EmitStandingRefusalNoticeNode, sender_id: str) -> bool:
        raise VultronNotFoundError("CaseParticipant", sender_id)

    monkeypatch.setattr(EmitStandingRefusalNoticeNode, "_owed_notice", _broken)
    net, _, invite_id = _network("undecided-guard")
    event = _accept_event(net, invite_id)
    tree = _owner_only_tree(net.case_id, BYSTANDER)

    result = _run(net, MANAGER, tree, event)

    assert result.status == Status.FAILURE
    assert not result.internal_error, result.feedback_message
    assert "not the Case Owner" in BTBridge.get_failure_reason(tree)
    assert _all_refusals(net, MANAGER) == []


@pytest.mark.spec("CLP-05-006")
@pytest.mark.spec("HP-01-006")
def test_a_sender_guard_refusal_of_a_non_participant_queues_nothing() -> None:
    """A sender the case does not list is not answered: a notice would tell
    it the case exists (CLP-05-006)."""
    net, _, invite_id = _network("stranger-guard")
    event = _accept_event(net, invite_id, sender=STRANGER)
    tree = _owner_only_tree(net.case_id, STRANGER)
    before = len(net.stores[MANAGER].list_objects("CaseLedgerEntry"))

    result = _run(net, MANAGER, tree, event)

    assert result.status == Status.FAILURE
    assert _notices(net, MANAGER, STRANGER) == []
    assert _all_refusals(net, MANAGER) == []
    assert len(net.stores[MANAGER].list_objects("CaseLedgerEntry")) == before


@pytest.mark.spec("CLP-05-006")
@pytest.mark.spec("HP-01-006")
def test_a_replica_answers_no_sender_guard_refusal() -> None:
    """Only the CASE_MANAGER answers a refusal (BT-17-008): a replica that
    refuses a participant's activity at its sender guard sends nothing."""
    net, _, invite_id = _network("replica-guard")
    event = _accept_event(net, invite_id, receiver=OWNER)

    result = _run(net, OWNER, _owner_only_tree(net.case_id, BYSTANDER), event)

    assert result.status == Status.FAILURE
    assert _all_refusals(net, OWNER) == []


@pytest.mark.spec("CLP-02-005")
@pytest.mark.spec("CLP-05-006")
@pytest.mark.spec("CLP-10-042")
def test_a_sender_guard_refusal_queues_no_notice() -> None:
    net, _, invite_id = _network("sender-guard")
    event = _accept_event(net, invite_id, sender=STRANGER)
    tree = _tree(net.case_id, STRANGER)

    result = _run(net, MANAGER, tree, event)

    assert result.status == Status.FAILURE
    assert _notices(net, MANAGER, STRANGER) == []
    stage = _guard_stage(tree)
    assert stage is not None
    assert stage.status == Status.INVALID


@pytest.mark.spec("CLP-05-006")
@pytest.mark.spec("CLP-10-042")
def test_a_skipped_repeat_answer_under_a_new_id_queues_no_notice() -> None:
    """A repeat answer is ``SKIPPED``, not refused, so no notice (AC-4)."""
    net, embargo_id, invite_id = _network("repeat")
    first = net.receive_event(MANAGER, _accept_event(net, invite_id, tag="1"))
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    guard = case_manager_admits_embargo_answer_guard(
        net.case_id, embargo_id, BYSTANDER, EmbargoConsentState.AGREED
    )
    tree = _tree(net.case_id, BYSTANDER, guard)

    result = _run(net, MANAGER, tree, _accept_event(net, invite_id, tag="2"))

    assert result.status == Status.FAILURE
    stage = _guard_stage(tree)
    assert stage is not None
    assert stage.skipped_as_repeat
    assert _notices(net, MANAGER, BYSTANDER) == []


@pytest.mark.spec("CLP-10-044")
@pytest.mark.spec("OX-06-002")
def test_a_rerun_whose_stub_was_never_written_queues_no_second_notice() -> (
    None
):
    """The receipt stub's write is best-effort: when it is lost, the record
    stays in holding and a resend runs the tree again.  The seen-before door
    tells the re-run, so the refusal effects are skipped and the first
    notice is the one answer (ID-04-004)."""
    net, _, invite_id = _network("rerun")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    first = _notices(net, MANAGER, BYSTANDER)
    assert len(first) == 1
    tree = _tree(net.case_id, BYSTANDER)

    result = _run(net, MANAGER, tree, event)

    assert result.status == Status.FAILURE
    stage = _guard_stage(tree)
    assert stage is not None
    assert stage.skipped_as_redelivery
    assert _notices(net, MANAGER, BYSTANDER) == first


@pytest.mark.spec("CLP-05-010")
@pytest.mark.spec("ID-04-004")
@pytest.mark.spec("OX-06-002")
def test_a_rerun_of_a_sender_guard_refusal_queues_one_notice() -> None:
    """The sender guard refuses ahead of intake, so a lost receipt stub
    leaves no record of the message for a re-run to read; the re-run
    answers again under the notice's derived id, so while the first notice
    is still queued no second one is added (ID-04-004).  Once the first was
    delivered, a re-run sends the same notice again: the participant reads
    a repeat of one it already holds."""
    net, _, invite_id = _network("sender-guard-rerun")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _owner_only_tree(net.case_id, BYSTANDER), event)
    first = _notices(net, MANAGER, BYSTANDER)
    assert len(first) == 1

    _run(net, MANAGER, _owner_only_tree(net.case_id, BYSTANDER), event)

    assert [n.id_ for n in _notices(net, MANAGER, BYSTANDER)] == [
        n.id_ for n in first
    ]


@pytest.mark.spec("CLP-10-044")
@pytest.mark.spec("RSH-06-004")
def test_a_rerun_of_a_refused_rm_regression_records_no_second_note() -> None:
    """A lost receipt stub commits and announces no second RSH-06-004 note.

    The re-run reads the record intake marked ``HANDLED`` and skips the
    refusal effects (CLP-10-044); the note's id is derived as well, so a
    re-run that reached them would record nothing twice either
    (``test_case_manager_note_rerun.py``, CLP-10-048)."""
    from vultron.core.states.em import EM
    from vultron.core.states.rm import RM

    from .test_case_manager_note_replay import _notes, _set_rm

    net = LedgerNetwork(
        "https://example.org/cases/refusal-notice-rm-regression-rerun",
        em_state=EM.NONE,
    )
    _set_rm(net, BYSTANDER, RM.ACCEPTED)
    manager_dl = net.stores[MANAGER]
    participant = manager_dl.read(
        net.case(MANAGER).actor_participant_index[BYSTANDER]
    )
    assert isinstance(participant, CaseParticipant)
    body = net.delivered_body(
        json.loads(
            dump_outbound_body(
                add_status_to_participant_activity(
                    make(
                        ParticipantStatus,
                        context=net.case_id,
                        attributed_to=BYSTANDER,
                        rm=RmDimension(state=RM.VALID),
                    ),
                    participant=participant,
                    actor=BYSTANDER,
                    to=[MANAGER],
                    at=authored_at(),
                )
            )
        ),
        receiver=MANAGER,
    )

    def _deliver_unsettled() -> HandlerResult:
        # Run as the inbox runs it, but with the receipt stub's write lost.
        return run_use_case(
            manager_dl,
            received_event(
                parse_activity(body),
                as_sent=True,
                receiving_actor_id=MANAGER,
            ),
        )

    first = _deliver_unsettled()
    assert first.disposition is HandlerDisposition.REFUSED
    notes = [n.id_ for n in _notes(net, MANAGER)]
    assert len(notes) == 1
    entries = len(ledger_entries(manager_dl, net.case_id))
    queued = list(manager_dl.outbox_list())

    again = _deliver_unsettled()

    assert again.disposition is HandlerDisposition.REFUSED
    assert [n.id_ for n in _notes(net, MANAGER)] == notes
    assert len(ledger_entries(manager_dl, net.case_id)) == entries
    assert list(manager_dl.outbox_list()) == queued


@pytest.mark.spec("CLP-05-006")
@pytest.mark.spec("CLP-10-044")
def test_a_redelivery_queues_no_second_notice() -> None:
    """The first refusal leaves a receipt stub, and the seen-before door
    refuses the redelivery from it before any refusal effect (ADR-0154)."""
    net, _, invite_id = _network("redelivery")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    first = _notices(net, MANAGER, BYSTANDER)
    assert len(first) == 1
    settle_as_the_inbox(
        net.stores[MANAGER], event, HandlerResult.refused("refused first")
    )
    tree = _tree(net.case_id, BYSTANDER)

    _run(net, MANAGER, tree, event)

    door = find_node(tree, ActivityNotSeenBeforeNode)
    assert door is not None
    assert door.seen is SeenBefore.REFUSED
    stage = _guard_stage(tree)
    assert stage is not None
    assert stage.status == Status.INVALID
    emit = _guard_notice(tree)
    assert emit is not None
    assert emit.status == Status.INVALID
    assert _notices(net, MANAGER, BYSTANDER) == first


@pytest.mark.spec("CLP-10-043")
def test_a_replica_queues_no_notice() -> None:
    net, _, invite_id = _network("replica")
    event = _accept_event(net, invite_id, sender=OWNER, receiver=BYSTANDER)
    tree = _tree(net.case_id, OWNER)

    result = _run(net, BYSTANDER, tree, event)

    assert result.status == Status.FAILURE
    stage = _guard_stage(tree)
    assert stage is not None
    assert stage.refusal_reason == REFUSAL
    emit = _guard_notice(tree)
    assert emit is not None
    assert emit.status == Status.INVALID
    assert _notices(net, BYSTANDER, OWNER) == []


class _RanAfterNotice(EmitCapable, py_trees.behaviour.Behaviour):
    """A refusal effect that records that it ran."""

    def __init__(self) -> None:
        super().__init__(name="RanAfterNotice")
        self.ran = False

    def update(self) -> Status:
        self.ran = True
        return Status.SUCCESS


@pytest.mark.spec("CLP-10-045")
@pytest.mark.parametrize(
    "error",
    [
        VultronValidationError("cannot render the refused activity"),
        # The refused body will not embed: the sender's fault, so the
        # notice fails and the refusal stands (#6922).
        VultronUnembeddableActivityError("the refused body has no id"),
    ],
    ids=["validation", "unembeddable-body"],
)
def test_a_notice_that_cannot_be_built_does_not_stop_the_next_effect(
    monkeypatch: pytest.MonkeyPatch, error: VultronRefusalError
) -> None:
    """Each refusal effect is best-effort on its own (the RSH-06-004 note)."""

    def _broken(self: EmitRefusalNoticeNode) -> tuple[str, str]:
        raise error

    monkeypatch.setattr(EmitRefusalNoticeNode, "_call_factory", _broken)
    net, _, invite_id = _network("best-effort")
    after = _RanAfterNotice()
    tree = create_receive_activity_tree(
        name="RefusalNoticeTestBT",
        case_id=net.case_id,
        sender_rule=SenderRule.on_every_path(
            SenderEntitlementKind.PARTICIPANT
        ),
        sender_context=SenderCheckContext(
            sender_id=BYSTANDER, case_id=net.case_id
        ),
        precondition_guards=[_Refuses(name="Refuses")],
        refusal_effects=[after],
    )

    result = _run(net, MANAGER, tree, _accept_event(net, invite_id))

    assert result.status == Status.FAILURE
    assert BTBridge.get_failure_reason(tree) == REFUSAL
    emit = _guard_notice(tree)
    assert emit is not None
    assert emit.status == Status.FAILURE
    assert after.ran
    assert _notices(net, MANAGER, BYSTANDER) == []


@pytest.mark.spec("BTND-09-004")
def test_a_notice_that_crashes_is_an_internal_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Best-effort covers a notice the factory refuses, not our own fault."""

    def _broken(self: EmitRefusalNoticeNode) -> tuple[str, str]:
        raise ValueError("cannot render the refused activity")

    monkeypatch.setattr(EmitRefusalNoticeNode, "_call_factory", _broken)
    net, _, invite_id = _network("crashes")
    tree = create_receive_activity_tree(
        name="RefusalNoticeTestBT",
        case_id=net.case_id,
        sender_rule=SenderRule.on_every_path(
            SenderEntitlementKind.PARTICIPANT
        ),
        sender_context=SenderCheckContext(
            sender_id=BYSTANDER, case_id=net.case_id
        ),
        precondition_guards=[_Refuses(name="Refuses")],
        refusal_effects=[_RanAfterNotice()],
    )

    result = _run(net, MANAGER, tree, _accept_event(net, invite_id))

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "cannot render the refused activity" in result.feedback_message
    assert _notices(net, MANAGER, BYSTANDER) == []


def test_a_notice_outside_a_refusal_stage_is_a_wiring_fault() -> None:
    net, _, invite_id = _network("loose")
    node = refusal_notice(net.case_id)

    result = _run(net, MANAGER, node, _accept_event(net, invite_id))

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "not a refusal effect" in result.feedback_message
    assert _notices(net, MANAGER, BYSTANDER) == []


@pytest.mark.spec("CLP-05-001")
def test_a_notice_takes_the_reason_its_diversion_names() -> None:
    """A diversion's notice carries its condition's reason, outside a stage."""
    net, _, invite_id = _network("reason-from")
    source = py_trees.behaviours.Success(name="Condition")
    source.feedback_message = "the embargo is moot (MSM-07-012)"
    node = with_case_id(EmitRefusalNoticeNode(reason_from=source), net.case_id)
    # Intake holds the received body the notice embeds (CLP-10-017).
    tree = py_trees.composites.Sequence(
        name="Diverted",
        memory=False,
        children=[IntakeReceivedActivityNode(), node],
    )

    result = _run(net, MANAGER, tree, _accept_event(net, invite_id))

    assert result.status == Status.SUCCESS, node.feedback_message
    (notice,) = _notices(net, MANAGER, BYSTANDER)
    assert notice.summary == "the embargo is moot (MSM-07-012)"
    # The node read its case from the port its scope seeded (BTND-01-006).
    assert _as_id(notice.context) == net.case_id


def test_a_notice_whose_reason_source_gave_none_is_a_wiring_fault() -> None:
    net, _, invite_id = _network("reason-from-empty")
    source = py_trees.behaviours.Success(name="Condition")
    node = with_case_id(EmitRefusalNoticeNode(reason_from=source), net.case_id)

    result = _run(net, MANAGER, node, _accept_event(net, invite_id))

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "gave no reason" in result.feedback_message
    assert _notices(net, MANAGER, BYSTANDER) == []


def test_a_notice_with_no_received_activity_is_a_wiring_fault() -> None:
    net, _, _ = _network("no-received-activity")
    tree = refusal_notice(net.case_id)
    assert isinstance(unscoped(tree), EmitRefusalNoticeNode)

    result = _run(net, MANAGER, tree, None)

    assert result.status == Status.FAILURE
    assert "no received activity" in result.feedback_message
    assert _notices(net, MANAGER, BYSTANDER) == []


# ---------------------------------------------------------------------------
# The participant's side (CLP-06-006)
# ---------------------------------------------------------------------------


def _refused_and_delivered(tag: str, *, pending: bool) -> tuple[Any, Any]:
    """BYSTANDER's Accept is refused; the notice is delivered back to it.

    Returns ``(net_and_event, verdict)``.
    """
    net, _, invite_id = _network(tag)
    event = _accept_event(net, invite_id)
    if pending:
        record_pending_assertion(
            BYSTANDER,
            net.case_id,
            ACCEPT_EVENT,
            event.activity_id,
            at=now_utc(),
        )
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    verdicts = net.deliver(MANAGER, to=BYSTANDER, type_="Refuse")
    assert len(verdicts) == 1
    return (net, event), verdicts[0][1]


@pytest.mark.spec("CLP-06-006")
@pytest.mark.spec("CLP-05-007")
def test_the_participant_closes_its_pending_assertion(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING"):
        (net, event), verdict = _refused_and_delivered("closed", pending=True)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert not get_pending_assertion_store(BYSTANDER).is_suppressed(
        net.case_id,
        ACCEPT_EVENT,
        event.activity_id,
        at=now_utc(),
    )
    warnings = [
        r.getMessage() for r in caplog.records if r.levelname == "WARNING"
    ]
    assert any(
        event.activity_id in m and BYSTANDER in m and REFUSAL in m
        for m in warnings
    ), warnings


@pytest.mark.spec("CLP-05-008")
def test_the_participant_writes_no_case_state_and_sends_nothing() -> None:
    net, _, invite_id = _network("no-writes")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    dl = net.stores[BYSTANDER]
    case_before = net.case(BYSTANDER).model_dump(exclude={"updated"})
    outbox_before = list(dl.outbox_list())
    entries_before = len(dl.list_objects("CaseLedgerEntry"))

    verdicts = net.deliver(MANAGER, to=BYSTANDER, type_="Refuse")

    assert verdicts[0][1].disposition is HandlerDisposition.SKIPPED
    assert net.case(BYSTANDER).model_dump(exclude={"updated"}) == case_before
    assert list(dl.outbox_list()) == outbox_before
    assert len(dl.list_objects("CaseLedgerEntry")) == entries_before


@pytest.mark.spec("HP-01-006")
def test_a_notice_from_anyone_but_the_case_manager_is_refused() -> None:
    net, _, invite_id = _network("forged")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    notice_id = _notices(net, MANAGER, BYSTANDER)[0].id_
    body = cast(
        dict[str, Any], read_sealed_body_dict(net.stores[MANAGER], notice_id)
    )
    forged = {**body, "actor": OWNER, "id": f"{OWNER}/forged-notice"}
    record_pending_assertion(
        BYSTANDER, net.case_id, ACCEPT_EVENT, event.activity_id, at=now_utc()
    )

    verdict = net.receive(BYSTANDER, forged)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert get_pending_assertion_store(BYSTANDER).is_suppressed(
        net.case_id,
        ACCEPT_EVENT,
        event.activity_id,
        at=now_utc(),
    )


def test_the_notice_routes_to_the_refusal_notice_semantics() -> None:
    net, _, invite_id = _network("routing")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    notice_id = _notices(net, MANAGER, BYSTANDER)[0].id_
    body = read_sealed_body_dict(net.stores[MANAGER], notice_id)

    routed = extract_stamped(parse_activity(cast(dict[str, Any], body)))
    assert isinstance(routed, RefusalNoticeReceivedEvent)

    assert routed.semantic_type is MessageSemantics.REFUSAL_NOTICE
    assert routed.refused_activity_id == event.activity_id
    assert routed.case_id == net.case_id
    assert routed.reason == REFUSAL


@pytest.mark.spec("HP-01-039")
def test_a_notice_naming_no_case_is_refused() -> None:
    """The receiver holds no replica of the case the notice names.

    A path-stage refusal, not a sender-guard one: the type declares the
    participant-replica path alone, so the no-case path is refused at the
    door with the reason the composer gives it (HP-01-038, HP-01-039).
    """
    net, _, invite_id = _network("caseless")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    notice_id = _notices(net, MANAGER, BYSTANDER)[0].id_
    body = cast(
        dict[str, Any], read_sealed_body_dict(net.stores[MANAGER], notice_id)
    )

    def _drop_the_case(copy: dict[str, Any]) -> None:
        del copy["context"]
        del copy["object"]["context"]

    # Altered after its outbox sealed it, so its author signs it again.
    caseless = resigned(body, alter=_drop_the_case)
    routed = extract_stamped(parse_activity(caseless)).model_copy(
        update={"receiving_actor_id": BYSTANDER}
    )
    assert isinstance(routed, RefusalNoticeReceivedEvent)
    assert routed.case_id is None

    verdict = run_in_act(
        RefusalNoticeReceivedUseCase(
            net.stores[BYSTANDER],
            routed,
            **use_case_ports(net.stores[BYSTANDER]),
        )
    )

    assert verdict.disposition is HandlerDisposition.REFUSED


@pytest.mark.spec("HP-01-039")
def test_a_notice_reaching_the_case_manager_is_refused() -> None:
    """Only a participant reads a notice, so the manager path is refused.

    A path-stage refusal, not a sender-guard one: the rule states no
    CASE_MANAGER side and the type declares the replica path alone, so the
    stage turns the case's own CASE_MANAGER away with a reason true of it
    (HP-01-038, HP-01-039).
    """
    net, _, invite_id = _network("to-manager")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    notice_id = _notices(net, MANAGER, BYSTANDER)[0].id_
    body = cast(
        dict[str, Any], read_sealed_body_dict(net.stores[MANAGER], notice_id)
    )
    to_manager = {
        **body,
        "actor": OWNER,
        "to": [MANAGER],
        "id": f"{OWNER}/notice-to-manager",
    }

    verdict = net.receive(MANAGER, to_manager)

    assert verdict.disposition is HandlerDisposition.REFUSED


@pytest.mark.spec("CM-23-011")
@pytest.mark.spec("CLP-02-005")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("CLP-06-006")
@pytest.mark.spec("CLP-05-007")
def test_a_refused_leave_closes_the_owners_pending_leave() -> None:
    """CM-23-011's answer to the owner's Leave closes its pending Leave.

    The Case Owner's ``Leave(VulnerabilityCase)`` reaches the CASE_MANAGER
    while the embargo is active, so the close-case tree refuses it and
    answers with the standard refusal notice: a ``Refuse`` of the Leave as
    the owner sent it (ADR-0196).  The owner reads it as a refusal notice and
    clears the pending Leave.
    """
    net = LedgerNetwork("https://example.org/cases/refusal-notice-leave")
    leave_id = f"{OWNER}/leaves/1"
    record_pending_assertion(
        OWNER, net.case_id, "close_case", leave_id, at=now_utc()
    )
    leave = rm_close_case_activity(
        case=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        id_=leave_id,
        at=authored_at(),
    )

    refused = net.receive(MANAGER, json.loads(dump_outbound_body(leave)))

    assert refused.disposition is HandlerDisposition.REFUSED
    assert "CM-23-011" in (refused.reason or "")
    (notice,) = _notices(net, MANAGER, OWNER)
    body = read_sealed_body_dict(net.stores[MANAGER], notice.id_)
    assert body is not None
    assert body["type"] == ["Refuse", "Reject"]
    assert body["inReplyTo"] == leave_id
    assert body["object"]["id"] == leave_id
    assert body["object"]["type"] == "Leave"
    assert body["to"] == [OWNER]
    assert "embargo is active" in str(body["summary"])
    assert get_pending_assertion_store(OWNER).is_suppressed(
        net.case_id, "close_case", leave_id, at=now_utc()
    ), "the owner's Leave is pending until the notice arrives"

    ((type_, verdict),) = net.deliver(MANAGER, to=OWNER, type_="Refuse")

    assert type_ == "Refuse"
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert not get_pending_assertion_store(OWNER).is_suppressed(
        net.case_id,
        "close_case",
        leave_id,
        at=now_utc(),
    )


@pytest.mark.spec("CLP-05-001")
def test_an_event_naming_no_refused_activity_is_refused_at_construction() -> (
    None
):
    net, _, invite_id = _network("unnamed")
    event = _accept_event(net, invite_id)
    _run(net, MANAGER, _tree(net.case_id, BYSTANDER), event)
    notice_id = _notices(net, MANAGER, BYSTANDER)[0].id_
    body = read_sealed_body_dict(net.stores[MANAGER], notice_id)
    routed = extract_stamped(parse_activity(cast(dict[str, Any], body)))

    with pytest.raises(ValidationError, match="names no refused activity"):
        RefusalNoticeReceivedEvent(
            **{**dict(routed), "in_reply_to": None, "object_": None},
        )


# ---------------------------------------------------------------------------
# Production trees: the factory's notice, end to end (#4756)
# ---------------------------------------------------------------------------


def _notice_for(net: LedgerNetwork, refused_id: str) -> dict[str, Any]:
    """The one notice the CASE_MANAGER queued for BYSTANDER, as its body."""
    (notice,) = _notices(net, MANAGER, BYSTANDER)
    body = read_sealed_body_dict(net.stores[MANAGER], notice.id_)
    assert body is not None
    assert body["inReplyTo"] == refused_id
    assert body["object"]["id"] == refused_id
    assert body["to"] == [BYSTANDER]
    return body


@pytest.mark.spec("CLP-02-005")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("RSH-06-004")
@pytest.mark.spec("RSH-09-002")
def test_a_refused_rm_regression_gets_the_notice_and_the_note() -> None:
    """The RSH-06-004 note is sent alongside the notice, not instead of it."""
    from vultron.core.states.em import EM
    from vultron.core.states.rm import RM

    from .test_case_manager_note_replay import _declare_rm, _notes, _set_rm

    net = LedgerNetwork(
        "https://example.org/cases/refusal-notice-rm-regression",
        em_state=EM.NONE,
    )
    _set_rm(net, BYSTANDER, RM.ACCEPTED)

    verdict = _declare_rm(net, BYSTANDER, RM.VALID)

    assert verdict.disposition is HandlerDisposition.REFUSED
    refused_id = _notices(net, MANAGER, BYSTANDER)[0].in_reply_to
    notice = _notice_for(net, cast(str, refused_id))
    assert notice["object"]["type"] == "Add"
    # The notice names the refused dimension and why (RSH-09-011).
    assert "rm: ACCEPTED → VALID moves RM backwards" in str(notice["summary"])
    assert any("backward" in (n.content or "") for n in _notes(net, MANAGER))
    # The notice is the one answer: no ProcessingFault as well (the user's
    # decision on #4756).
    assert net.queued(MANAGER, to=BYSTANDER, type_="Create") == []
    # The participant reads the notice and refuses none of what it is sent.
    refused = [
        v.reason
        for _, v in net.deliver(MANAGER, to=BYSTANDER)
        if v.disposition is HandlerDisposition.REFUSED
    ]
    assert refused == []


@pytest.mark.spec("CLP-02-005")
@pytest.mark.spec("CLP-05-001")
def test_a_refused_add_note_gets_the_notice_with_the_guards_reason() -> None:
    """A tree with no refusal effects of its own still answers (CS-22-001)."""
    from vultron.core.states.em import EM
    from vultron.wire.as2.factories import add_note_to_case_activity
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    net = LedgerNetwork(
        "https://example.org/cases/refusal-notice-note", em_state=EM.NONE
    )
    note_id = f"{BYSTANDER}/notes/one"

    def _add(content: str, tag: str) -> tuple[as_Add, HandlerResult]:
        activity = add_note_to_case_activity(
            make(
                as_Note,
                id_=note_id,
                content=content,
                attributed_to=BYSTANDER,
                context=net.case_id,
            ),
            target=net.case_id,
            actor=BYSTANDER,
            to=[MANAGER],
            id_=f"{BYSTANDER}/adds/{tag}",
            at=authored_at(),
        )
        return activity, net.receive(
            MANAGER, json.loads(dump_outbound_body(activity))
        )

    _, first = _add("first", "1")
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    second_add, second = _add("a different note", "2")

    assert second.disposition is HandlerDisposition.REFUSED
    notice = _notice_for(net, second_add.id_)
    assert "HP-08-006" in str(notice["summary"])


@pytest.mark.spec("CLP-02-005")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("RSH-04-005")
def test_a_participants_case_status_gets_no_notice_and_no_fault() -> None:
    """A participant's Add(CaseStatus) is refused by the sender guard, since
    only the CASE_MANAGER sends one (RSH-04-005), so it has no answer: no
    notice and no fault."""
    from vultron.core.models.case_status import CaseStatus
    from vultron.core.models.dimensions import EmDimension
    from vultron.core.states.em import EM
    from vultron.wire.as2.factories import add_status_to_case_activity

    net = LedgerNetwork(
        "https://example.org/cases/refusal-notice-case-status",
        em_state=EM.NONE,
    )
    status = make(
        CaseStatus,
        context=net.case_id,
        attributed_to=BYSTANDER,
        em=EmDimension(state=EM.ACTIVE),
    )
    activity = add_status_to_case_activity(
        status,
        case=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        at=authored_at(),
    )

    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(activity)))

    assert verdict.disposition is HandlerDisposition.REFUSED, verdict.reason
    # Add(CaseStatus) is the CASE_MANAGER's to send and a participant's to
    # receive (RSH-04-005), so its type declares the replica path alone and
    # the path stage turns the CASE_MANAGER away before any guard could owe
    # a notice (HP-01-039, CLP-05-001).
    assert "does not address" in (verdict.reason or "")
    assert net.queued(MANAGER, to=BYSTANDER) == []
