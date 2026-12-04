"""Tests for the nodes that keep what a received case snapshot carries."""

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.case_owner import (
    CASE_OWNER_ID,
    CONSTRUCTED_CASE_OWNERSHIP,
)
from test.support.embargo_register import register
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.carried_snapshot import (
    HoldCarriedEmbargoNode,
    StoreEmbeddedParticipantsNode,
)
from vultron.core.behaviors.report.prioritize_tree import (
    create_engage_case_tree,
)
from vultron.core.use_cases.received.case.engage_defer import (
    EngageCaseReceivedUseCase,
)
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_RECEIVER = "https://example.org/actors/receiver"
_SENDER = "https://example.org/actors/sender"
_CASE_ID = "https://example.org/cases/snapshot"


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)


def _participant() -> as_CaseParticipant:
    return make(
        as_CaseParticipant,
        id_=f"{_CASE_ID}/participants/sender",
        attributed_to=_SENDER,
        context=_CASE_ID,
    )


def _run(
    dl: SqliteDataLayer, node: py_trees.behaviour.Behaviour
) -> BTExecutionResult:
    return run_tree(BTBridge(datalayer=dl), tree=node, actor_id=_RECEIVER)


def test_inline_participants_are_stored_as_their_own_records(
    dl: SqliteDataLayer,
) -> None:
    participant = _participant()
    case = as_VulnerabilityCase.model_construct(
        **CONSTRUCTED_CASE_OWNERSHIP,
        id_=_CASE_ID,
        name="snapshot",
        case_participants=[participant],
    )

    result = _run(dl, StoreEmbeddedParticipantsNode(case, _CASE_ID))

    assert result.status == Status.SUCCESS
    assert dl.read(participant.id_) is not None


def test_a_case_naming_an_unheld_embargo_is_refused(
    dl: SqliteDataLayer,
) -> None:
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE_ID,
        name="snapshot",
        embargo_register=register(active=f"{_CASE_ID}/embargo_events/unheld"),
    )
    node = HoldCarriedEmbargoNode(case, _CASE_ID)

    result = _run(dl, node)

    assert result.status == Status.FAILURE
    assert "EMB-18-003" in node.feedback_message


def test_a_case_naming_no_embargo_passes(dl: SqliteDataLayer) -> None:
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE_ID,
        name="snapshot",
    )

    result = _run(dl, HoldCarriedEmbargoNode(case, _CASE_ID))

    assert result.status == Status.SUCCESS


def _node_types(tree: py_trees.behaviour.Behaviour) -> list[type]:
    return [type(n) for n in tree.iterate()]


def test_engage_tree_reads_no_snapshot() -> None:
    """A Join names its case and carries no snapshot (ADR-0165).

    So the Engage tree has no node that checks, holds or stores anything
    from a carried case; what a received RA stores is pinned in
    ``test/core/use_cases/received/test_case_named_by_reference.py``.
    """
    tree = create_engage_case_tree(
        _CASE_ID,
        _SENDER,
        sender_rule=EngageCaseReceivedUseCase.sender_entitlement,
    )

    for cls in (HoldCarriedEmbargoNode, StoreEmbeddedParticipantsNode):
        assert cls not in _node_types(tree)
