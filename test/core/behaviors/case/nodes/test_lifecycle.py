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

"""Unit tests for CommitCaseLedgerEntryNode."""

import json
from typing import Any
from unittest.mock import patch

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import make
from test.support.signing import author_of, signed_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes import CommitCaseLedgerEntryNode
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.models.actor import VultronService
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.base import MessageSemantics, VultronEvent
from vultron.primitives import same_actor_id

_FACTORY_PATH = (
    "vultron.core.behaviors.case.nodes.lifecycle.create_commit_log_entry_tree"
)
_INNER_BRIDGE_PATH = "vultron.core.behaviors.case.nodes.lifecycle.BTBridge"

ACTOR_ID = "https://example.org/actors/vendor"
CASE_ID = "https://example.org/cases/case-001"
ACTIVITY_ID = "https://example.org/activities/act-001"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    dl = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=ACTOR_ID,
    )
    actor = make(VultronService, id_=ACTOR_ID, name="Vendor Co")
    dl.create(actor)
    return dl


@pytest.fixture
def bridge(datalayer: SqliteDataLayer) -> BTBridge:
    # No wire render port: a received entry records the received body, so
    # the node renders nothing (ADR-0107).
    return BTBridge(datalayer=datalayer)


# ---------------------------------------------------------------------------
# Helper: a received event carrying its received body
# ---------------------------------------------------------------------------


#: The body a sender delivers is signed by its author (SIG-01-001).
_CREATE_BODY: dict[str, Any] = signed_body(
    {"id": ACTIVITY_ID, "type": "Create"}, author=ACTOR_ID
)


def _signer(body: dict[str, Any], actor_id: str) -> str:
    """The actor that signs *body*: the one it names by id, as *actor_id*.

    A body naming *actor_id* in another spelling (a trailing slash,
    OID-01-006) is the same sender, so it is signed with *actor_id*'s key;
    a body naming another actor is signed with that actor's; one naming no
    actor by id is signed by *actor_id*.
    """
    try:
        named = author_of(body)
    except ValueError:
        return actor_id
    return actor_id if same_actor_id(named, actor_id) else named


def _received(
    body: dict[str, Any] | None = None,
    semantic_type: MessageSemantics = MessageSemantics.CREATE_CASE,
    actor_id: str = ACTOR_ID,
) -> VultronEvent:
    """A received event whose evidence is *body*, as the parser sealed it.

    *body* is signed by the actor it names, as its sender's outbox signs it
    (SIG-01-001), or by *actor_id* when it names none by id.  So a body that
    names another actor than the event carries that actor's proof, as a
    real impostor's would.
    """
    evidence = (
        _CREATE_BODY
        if body is None
        else signed_body(body, author=_signer(body, actor_id))
    )
    return VultronEvent(
        semantic_type=semantic_type,
        activity_id=ACTIVITY_ID,
        actor_id=actor_id,
        received_evidence=json.dumps(evidence),
    )


# ---------------------------------------------------------------------------
# Structure tests
# ---------------------------------------------------------------------------


def test_node_takes_no_case_id_constructor_argument() -> None:
    """The case comes only through the ``/case_id`` port (BTND-01-006)."""
    with pytest.raises(TypeError):
        CommitCaseLedgerEntryNode(case_id=CASE_ID)  # type: ignore[call-arg]
    node = CommitCaseLedgerEntryNode()
    assert node.name == "CommitCaseLedgerEntryNode"


# ---------------------------------------------------------------------------
# Execution tests
# ---------------------------------------------------------------------------


def test_no_case_id_returns_failure_without_building_inner_tree(
    bridge: BTBridge,
) -> None:
    """Node returns FAILURE when no case_id is available (ARCH-15-001)."""
    node = CommitCaseLedgerEntryNode()
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge,
    ):
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID, activity=None)
    assert result.status == Status.FAILURE
    mock_factory.assert_not_called()
    mock_bridge.assert_not_called()


def test_seeded_case_id_builds_inner_commit_tree(bridge: BTBridge) -> None:
    """Node composes CommitLogEntryBT when the tree seeds its case port."""
    activity = _received()
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        run_tree(bridge, tree=node, actor_id=ACTOR_ID, activity=activity)
    mock_factory.assert_called_once_with(
        case_id=CASE_ID,
        object_id=ACTIVITY_ID,
        semantic_type=MessageSemantics.CREATE_CASE.value,
        payload_snapshot=_CREATE_BODY,
    )
    execute_kwargs = (
        mock_bridge_cls.return_value.execute_with_setup.call_args.kwargs
    )
    assert execute_kwargs["actor_id"] == ACTOR_ID


def test_blackboard_case_id_builds_inner_commit_tree(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """Node reads case_id from blackboard written by a prior node."""
    node = CommitCaseLedgerEntryNode()  # no constructor param
    activity = _received()

    # Manually write case_id to the blackboard via a helper sequence node
    class _WriteCaseId(py_trees.behaviour.Behaviour):
        def __init__(self) -> None:
            super().__init__(name="_WriteCaseId")

        def setup(self, **kwargs: object) -> None:
            self.blackboard = self.attach_blackboard_client(
                name="_WriteCaseId"
            )
            self.blackboard.register_key(
                key="case_id", access=py_trees.common.Access.WRITE
            )

        def update(self) -> Status:
            self.blackboard.case_id = CASE_ID
            return Status.SUCCESS

    seq = py_trees.composites.Sequence(
        name="TestSeq", memory=False, children=[_WriteCaseId(), node]
    )

    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        run_tree(bridge, tree=seq, actor_id=ACTOR_ID, activity=activity)

    mock_factory.assert_called_once_with(
        case_id=CASE_ID,
        object_id=ACTIVITY_ID,
        semantic_type=MessageSemantics.CREATE_CASE.value,
        payload_snapshot=_CREATE_BODY,
    )


def test_activity_on_blackboard_semantics_become_the_entry_semantic_type(
    bridge: BTBridge,
) -> None:
    """The entry's semantic_type is derived from activity.semantic_type.value."""
    activity = _received()
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        run_tree(bridge, tree=node, actor_id=ACTOR_ID, activity=activity)
    mock_factory.assert_called_once_with(
        case_id=CASE_ID,
        object_id=ACTIVITY_ID,
        semantic_type=MessageSemantics.CREATE_CASE.value,
        payload_snapshot=_CREATE_BODY,
    )


@pytest.mark.spec("CLP-07-011")
def test_received_body_is_forwarded_as_payload_snapshot_unchanged(
    bridge: BTBridge,
) -> None:
    """The snapshot is the received body as it arrived (ADR-0107).

    It names no case, as the Offer that opened a case does not, and the node
    writes none in: the entry names its case on the envelope.
    """
    body = {
        "id": ACTIVITY_ID,
        "type": "Create",
        "actor": ACTOR_ID,
        # Bare references stay bare: a replica dereferences them, the
        # receiver does not fill them in from its store.
        "object": "https://example.org/notes/held",
        "unknownExtension": {"kept": True},
    }
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=_received(body)
        )
    mock_factory.assert_called_once_with(
        case_id=CASE_ID,
        object_id=ACTIVITY_ID,
        semantic_type=MessageSemantics.CREATE_CASE.value,
        payload_snapshot=signed_body(body, author=ACTOR_ID),
    )


@pytest.mark.spec("VM-08-002")
@pytest.mark.spec("IE-10-001")
def test_an_unrecorded_event_without_evidence_is_refused_not_recorded(
    bridge: BTBridge,
) -> None:
    """An event with no received body has nothing to record.

    It is a resend of an activity archived but never recorded (IE-10-001).
    It is not rebuilt from the event's objects: the node refuses it, a
    FAILURE the handler reports as REFUSED, rather than an internal error.
    """
    event = VultronEvent(
        semantic_type=MessageSemantics.CREATE_CASE,
        activity_id=ACTIVITY_ID,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with patch(_FACTORY_PATH) as mock_factory:
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID, activity=event)

    assert result.status == Status.FAILURE
    assert result.internal_error is False
    assert "carries no received body" in (result.feedback_message or "")
    mock_factory.assert_not_called()


@pytest.mark.spec("VM-08-002")
@pytest.mark.spec("IE-10-001")
def test_a_recorded_resend_without_evidence_reuses_its_first_entry(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """An activity routed with no received evidence that is recorded.

    As a still-deferred activity's held copy is routed.  Its first
    delivery's entry is its record, so the node commits nothing and succeeds
    rather than reporting a wiring fault.
    """
    datalayer.create(
        make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_object_id=ACTIVITY_ID,
            semantic_type=MessageSemantics.CREATE_CASE.value,
            payload_snapshot=_CREATE_BODY,
            entry_hash="hash-1",
            prev_log_hash="hash-0",
            log_index=0,
            received_at=ACT_AT,
            published=ACT_AT,
        )
    )
    resend = VultronEvent(
        semantic_type=MessageSemantics.CREATE_CASE,
        activity_id=ACTIVITY_ID,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with patch(_FACTORY_PATH) as mock_factory:
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=resend
        )

    assert result.status == Status.SUCCESS
    mock_factory.assert_not_called()


@pytest.mark.spec("ID-04-004")
@pytest.mark.spec("IE-10-001")
def test_a_recorded_activity_with_its_body_commits_no_second_entry(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The archived copy of a resend carries the first delivery's body.

    A tree whose own repeat guard sits after the commit (RM engage guards
    only its CASE_MANAGER effects) reaches the commit with a body to record;
    the ledger's entry for the activity is its record, so the node commits
    nothing (IE-10-001, VM-08-002).
    """
    datalayer.create(
        make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_object_id=ACTIVITY_ID,
            semantic_type=MessageSemantics.CREATE_CASE.value,
            payload_snapshot=_CREATE_BODY,
            entry_hash="hash-1",
            prev_log_hash="hash-0",
            log_index=0,
            received_at=ACT_AT,
            published=ACT_AT,
        )
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with patch(_FACTORY_PATH) as mock_factory:
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=_received()
        )

    assert result.status == Status.SUCCESS
    mock_factory.assert_not_called()


@pytest.mark.spec("CLP-07-013")
@pytest.mark.spec("IE-10-001")
def test_a_resend_whose_id_is_recorded_as_another_activity_is_refused(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """An id the ledger records for one activity is not another's record.

    A copy routed with no body (as a still-deferred activity's is) that
    reuses the id with a different activity type routes to another handler.
    Taking the first entry as its record would let that handler's effects run
    with no entry; the node refuses it instead, committing nothing.
    """
    datalayer.create(
        make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_object_id=ACTIVITY_ID,
            semantic_type=MessageSemantics.CREATE_CASE.value,
            payload_snapshot=_CREATE_BODY,
            entry_hash="hash-1",
            prev_log_hash="hash-0",
            log_index=0,
            received_at=ACT_AT,
            published=ACT_AT,
        )
    )
    resend = VultronEvent(
        semantic_type=MessageSemantics.CLOSE_CASE,
        activity_id=ACTIVITY_ID,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with patch(_FACTORY_PATH) as mock_factory:
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=resend
        )

    assert result.status == Status.FAILURE
    assert result.internal_error is False
    assert "as another activity" in (result.feedback_message or "")
    mock_factory.assert_not_called()


@pytest.mark.spec("ARCH-15-001")
def test_blackboard_activity_that_is_not_an_event_is_a_wiring_fault(
    bridge: BTBridge,
) -> None:
    """Only a received event carries a received body to record."""

    class _NotAnEvent:
        activity_id = ACTIVITY_ID
        semantic_type = MessageSemantics.CREATE_CASE

    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with patch(_FACTORY_PATH) as mock_factory:
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=_NotAnEvent()
        )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "is not a received event" in (result.feedback_message or "")
    mock_factory.assert_not_called()


def test_no_activity_returns_failure(bridge: BTBridge) -> None:
    """When no activity on blackboard, node returns FAILURE with a warning log."""
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID, activity=None)
    assert result.status == Status.FAILURE
    mock_factory.assert_not_called()


def test_inner_commit_bt_failure_propagates(bridge: BTBridge) -> None:
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_factory.return_value = object()
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(
                status=Status.FAILURE, feedback_message="commit failed"
            )
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
    assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# Pending assertions — design note
# ---------------------------------------------------------------------------
# CommitCaseLedgerEntryNode runs exclusively on the CaseActor side. Per
# SYNC-11-004, the CaseActor MUST NOT use the pending-assertion store for
# its own commits; DataLayer idempotency (_find_equivalent_recorded_entry)
# already guards against duplicate CaseActor commits.
#
# Participant-side pending assertions are recorded in trigger use cases
# (e.g., SvcAddNoteToCaseUseCase) after the activity is successfully
# enqueued, and cleared in AddLedgerEntryReceivedUseCase when the
# matching Add(CaseLedgerEntry) arrives — see SYNC-11-002/003.


# ---------------------------------------------------------------------------
# CLP-07-003: actor-identity check in the receive pipeline
# ---------------------------------------------------------------------------


DIFFERENT_ACTOR = "https://example.org/actors/impostor"
CASE_ID_CLP = "https://example.org/cases/case-007"


@pytest.mark.spec("CLP-07-017")
def test_actor_identity_mismatch_returns_failure(bridge: BTBridge) -> None:
    """CLP-07-003: CommitCaseLedgerEntryNode raises VultronCanonicalEntryError
    when payloadSnapshot.actor does not match activity.actor_id; the bridge
    converts it to FAILURE and records the error in the feedback message."""
    payload = {
        "type": "Add",
        "actor": DIFFERENT_ACTOR,
        "object": {
            "type": "Note",
            "id": "https://example.org/notes/n1",
            "context": CASE_ID_CLP,
        },
        "context": CASE_ID_CLP,
        "published": "2026-01-01T12:00:00+00:00",
    }
    activity = _received(
        payload,
        semantic_type=MessageSemantics.ADD_NOTE_TO_CASE,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID_CLP)
    with patch(_FACTORY_PATH) as mock_factory, patch(_INNER_BRIDGE_PATH):
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=activity
        )
    assert result.status == Status.FAILURE
    assert "CLP-07-003" in (result.feedback_message or "")
    mock_factory.assert_not_called()


@pytest.mark.spec("CLP-07-003")
def test_case_manager_as_participant_commits_without_error(
    bridge: BTBridge,
) -> None:
    """CLP-07-003: a CASE_MANAGER who is also a participant may assert
    participant activities — snapshot.actor == activity.actor_id, so no error.
    """
    CASE_MANAGER_ID = "https://example.org/actors/case-manager"
    payload = {
        "type": "Add",
        "actor": CASE_MANAGER_ID,
        "object": {
            "type": "Note",
            "id": "https://example.org/notes/n2",
            "context": CASE_ID_CLP,
        },
        "context": CASE_ID_CLP,
        "published": "2026-01-01T12:00:00+00:00",
    }
    activity = _received(
        payload,
        semantic_type=MessageSemantics.ADD_NOTE_TO_CASE,
        actor_id=CASE_MANAGER_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID_CLP)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        result = run_tree(
            bridge, tree=node, actor_id=CASE_MANAGER_ID, activity=activity
        )
    assert result.status == Status.SUCCESS
    mock_factory.assert_called_once()


def _note_payload(actor: str, note_id: str) -> dict:
    return {
        "type": "Add",
        "actor": actor,
        "object": {
            "type": "Note",
            "id": note_id,
            "context": CASE_ID_CLP,
        },
        "context": CASE_ID_CLP,
        "published": "2026-01-01T12:00:00+00:00",
    }


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CLP-07-017")
def test_slash_spelled_snapshot_actor_commits(bridge: BTBridge) -> None:
    """CLP-07-017: the snapshot keeps the sender's trailing slash while the
    event's ``actor_id`` is normalised; the two name one actor, so the entry
    commits (``same_actor_id``)."""
    activity = _received(
        _note_payload(ACTOR_ID + "/", "https://example.org/notes/n3"),
        semantic_type=MessageSemantics.ADD_NOTE_TO_CASE,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID_CLP)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=activity
        )
    assert result.status == Status.SUCCESS
    mock_factory.assert_called_once()


@pytest.mark.spec("CLP-07-017")
def test_slash_spelled_different_actor_still_refused(bridge: BTBridge) -> None:
    """CLP-07-017: the trailing-slash tolerance does not admit a different
    actor — a slash-spelled impostor in the snapshot is still refused."""
    activity = _received(
        _note_payload(DIFFERENT_ACTOR + "/", "https://example.org/notes/n4"),
        semantic_type=MessageSemantics.ADD_NOTE_TO_CASE,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID_CLP)
    with patch(_FACTORY_PATH) as mock_factory, patch(_INNER_BRIDGE_PATH):
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=activity
        )
    assert result.status == Status.FAILURE
    assert "CLP-07-003" in (result.feedback_message or "")
    mock_factory.assert_not_called()


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CLP-07-017")
def test_inline_slash_spelled_snapshot_actor_passes_the_identity_check(
    bridge: BTBridge,
) -> None:
    """An inline actor object is read by its id, normalised, not by its
    ``str()``: an inline sender profile spelled with a trailing slash passes
    the CLP-07-003 identity check and reaches the commit."""
    payload = _note_payload(ACTOR_ID, "https://example.org/notes/n5")
    payload["actor"] = {"id": ACTOR_ID + "/", "type": "Person"}
    activity = _received(
        payload,
        semantic_type=MessageSemantics.ADD_NOTE_TO_CASE,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID_CLP)
    with (
        patch(_FACTORY_PATH) as mock_factory,
        patch(_INNER_BRIDGE_PATH) as mock_bridge_cls,
    ):
        mock_bridge_cls.return_value.execute_with_setup.return_value = (
            BTExecutionResult(status=Status.SUCCESS)
        )
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=activity
        )
    assert result.status == Status.SUCCESS
    mock_factory.assert_called_once()


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CLP-07-017")
def test_snapshot_actor_naming_no_id_is_refused(bridge: BTBridge) -> None:
    """A snapshot actor that names no id cannot be shown to be the sender,
    so the entry is refused rather than compared as text."""
    payload = _note_payload(ACTOR_ID, "https://example.org/notes/n6")
    payload["actor"] = {"type": "Person", "name": ACTOR_ID}
    activity = _received(
        payload,
        semantic_type=MessageSemantics.ADD_NOTE_TO_CASE,
        actor_id=ACTOR_ID,
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID_CLP)
    with patch(_FACTORY_PATH) as mock_factory, patch(_INNER_BRIDGE_PATH):
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=activity
        )
    assert result.status == Status.FAILURE
    assert "CLP-07-003" in (result.feedback_message or "")
    mock_factory.assert_not_called()


@pytest.mark.spec("SE-02-001")
def test_an_activity_without_message_semantics_is_an_internal_error() -> None:
    """An entry is labelled only by its registry semantics (ADR-0140, #4724).

    There is no fallback label: an activity carrying no ``MessageSemantics``
    is a wiring fault, never a ``"case_event"`` entry.
    """
    from types import SimpleNamespace

    from vultron.core.behaviors.case.nodes.lifecycle import _semantic_type_of
    from vultron.errors import VultronBTInternalError

    with pytest.raises(VultronBTInternalError, match="no MessageSemantics"):
        _semantic_type_of(
            SimpleNamespace(activity_id="urn:x", activity_type="Update")
        )


@pytest.mark.spec("SE-02-001")
def test_an_activity_with_message_semantics_is_labelled_by_its_value() -> None:
    """The label is the ``MessageSemantics`` value the pattern matched."""
    from types import SimpleNamespace

    from vultron.core.behaviors.case.nodes.lifecycle import _semantic_type_of

    assert (
        _semantic_type_of(
            SimpleNamespace(semantic_type=MessageSemantics.ADD_NOTE_TO_CASE)
        )
        == MessageSemantics.ADD_NOTE_TO_CASE.value
    )


@pytest.mark.spec("SE-02-001")
@pytest.mark.spec("ARCH-15-001")
def test_the_node_refuses_an_unlabelled_event_as_an_internal_error(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """Run through the node, an unlabelled event writes no entry (#4724).

    The raise surfaces as the bridge's internal error, not a refusal, and
    the commit tree is never built, so the case ledger stays empty.
    """
    from vultron.core.sync_helpers import is_ledgered_activity

    # model_construct skips validation: no parser can build this event, so
    # only a wiring fault can put it on the blackboard.
    activity = VultronEvent.model_construct(
        semantic_type=None,
        activity_id=ACTIVITY_ID,
        actor_id=ACTOR_ID,
        received_evidence=json.dumps(_CREATE_BODY),
    )
    node = with_case_id(CommitCaseLedgerEntryNode(), CASE_ID)
    with patch(_FACTORY_PATH) as mock_factory:
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, activity=activity
        )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "no MessageSemantics" in (result.feedback_message or "")
    mock_factory.assert_not_called()
    assert not is_ledgered_activity(datalayer, CASE_ID, ACTIVITY_ID)
