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

"""Case-proposal admission decision: CP-05-002 and CP-05-004.

The case actor service adjudicates an inbound ``Create(CaseProposal)`` at the
``EvaluateCaseProposal`` call-out point and emits ``Reject(CaseProposal)``
when it declines. These tests pin five properties:

- The DETERMINISTIC default admits, so the pre-existing accept path is unchanged
  (BT-23-001, BT-23-011).
- A declining backend emits a Reject addressed to the vendor with the proposal
  inline (CP-05-004, CP-05-009).
- A decline writes **no** case state. The decline arm runs ahead of every effect,
  so no case is paired with a "declined" response (CLP-10-009).
- **A refusal never becomes an accept.** A decline whose Reject cannot be
  emitted rolls back and fails the tree rather than falling through into the
  accept flow. This is the regression worth guarding: a Selector falls through
  on FAILURE and ``_EmitSingleActivityBase.update()`` converts any exception
  into FAILURE, so an unguarded declining policy produced a *full accept* —
  case created, ``Accept`` + ``Create`` queued, status SUCCESS.
- An answered proposal is not re-adjudicated, whether it was accepted
  (CP-05-005, CP-05-006) or declined.
"""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, Never, cast

import py_trees
import pytest
from py_trees.common import Status
from pydantic import BaseModel

from test.support.act_runner import run_tree
from test.support.ledger import (
    commit_case_manager_closure,
    committed_semantic_types,
)
from test.support.objects import make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.call_out.answer import (
    REFUSAL_REASON_KEY,
    CallOutAnswer,
)
from vultron.core.behaviors.call_out.backend import CallOutBackend
from vultron.core.behaviors.call_out.bundles.case_proposal import (
    CASE_PROPOSAL_DETERMINISTIC,
    CaseProposalCallOutBundle,
)
from vultron.core.behaviors.call_out.capabilities.case_management import (
    CASE_PROPOSAL_DECLINE_REASON_KEY,
    EvaluateCaseProposalCapability,
)
from vultron.core.behaviors.case.case_proposal_received_tree import (
    CLOSED_CASE_DECLINE_REASON,
    create_case_proposal_received_tree,
    factory as case_proposal_factory,
)
from vultron.core.behaviors.case.case_proposal_received_tree.arms import (
    decline_proposal_arm,
)
from vultron.core.behaviors.case.nodes import proposal_case_lookup
from vultron.core.behaviors.case.nodes.proposal_admission_actions import (
    EmitRejectCaseProposalNode,
    RecordProposalDeclineNode,
)
from vultron.core.behaviors.case.nodes.proposal_admission_conditions import (
    CheckProposalCaseFullyClosedNode,
)
from vultron.core.behaviors.case.nodes.proposal_case_lookup import (
    accepted_case_id,
    activity_names_proposal,
    find_proposer_case,
    proposal_case_ids,
)
from vultron.core.behaviors.case.nodes.proposal_emits import (
    EmitAcceptCaseProposalNode,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.models.activity import VultronActivity
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_proposal_admission import (
    CaseProposalAdmissionRecord,
)
from vultron.core.models.case_proposal_decline import (
    CaseProposalDeclineRecord,
)
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report import VulnerabilityReport
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import StorableRecord
from vultron.core.services import report_statements
from vultron.core.use_cases.received.case_proposal import (
    CreateCaseProposalReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Create,
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_CASE_ACTOR_URI = "https://case.example.org/actors/case-actor"
_VENDOR_URI = "https://vendor.example.org/actors/vendor"
_REPORTER_URI = "https://finder.example.org/actors/finder"
_REPORT_URI = "https://finder.example.org/reports/r-001"
_PROPOSAL_URI = "https://vendor.example.org/proposals/p-001"

#: The rule the use case declares; the tree factory composes its guard.
_SENDER_RULE: SenderRule = CreateCaseProposalReceivedUseCase.sender_entitlement


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """Isolated store.

    ``clear_all()`` on both sides is required, not tidiness: the in-memory
    SQLite engine is shared within a process, so a fresh ``SqliteDataLayer``
    still sees another test's outbox rows.
    """
    _dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _dl.clear_all()
    yield _dl
    _dl.clear_all()
    _dl.close()


class _SpyBackend(CallOutBackend):
    """Records every ``answer()`` so a test can assert whether it was *ticked*.

    A factory-call counter would not answer the question: tree builders invoke
    the factory while composing the tree, so a bundle field is called even for a
    branch that never runs. Only ``answer()`` tells you the decision was made.
    """

    def __init__(
        self, name: str, ticks: list[str], verdict: CallOutAnswer
    ) -> None:
        super().__init__(name=name)
        self._ticks = ticks
        self._verdict = verdict

    def answer(self) -> CallOutAnswer:
        self._ticks.append(self.name)
        return self._verdict


def _spy_bundle(
    ticks: list[str], verdict: CallOutAnswer
) -> CaseProposalCallOutBundle:
    """Bundle whose admission backend returns *verdict* and records its ticks."""

    def _factory(name: str) -> py_trees.behaviour.Behaviour:
        return _SpyBackend(name, ticks, verdict)

    return CaseProposalCallOutBundle(
        evaluate_proposal_factory=_factory,
    )


def _declining_bundle(ticks: list[str]) -> CaseProposalCallOutBundle:
    return _spy_bundle(ticks, CallOutAnswer.no("admission policy declines"))


def _admitting_bundle(ticks: list[str]) -> CaseProposalCallOutBundle:
    return _spy_bundle(ticks, CallOutAnswer.yes())


def _proposal(
    proposal_uri: str = _PROPOSAL_URI,
    proposer_uri: str = _VENDOR_URI,
    reporter_uri: str = _REPORTER_URI,
) -> as_CaseProposal:
    """A proposal carrying its report inline, as CP-01-004 requires."""
    return make(
        as_CaseProposal,
        id_=proposal_uri,
        attributed_to=proposer_uri,
        object_=make(
            as_VulnerabilityReport, id_=_REPORT_URI, attributed_to=reporter_uri
        ),
        target=_CASE_ACTOR_URI,
    )


def _run_tree(
    dl: SqliteDataLayer,
    **kwargs: Any,
) -> Status:
    """Run the tree as :func:`_run_tree_result` does; return only its status."""
    return _run_tree_result(dl, **kwargs).status


def _run_tree_result(
    dl: SqliteDataLayer,
    *,
    call_out: CaseProposalCallOutBundle | None = None,
    report_id: str | None = _REPORT_URI,
    with_proposal_dict: bool = True,
    without_proposal_keys: tuple[str, ...] = (),
    with_trigger_port: bool = True,
    proposal_uri: str = _PROPOSAL_URI,
    proposer_uri: str = _VENDOR_URI,
    reporter_uri: str = _REPORTER_URI,
) -> BTExecutionResult:
    """Build and run the received-side tree the way the use case does.

    ``proposal_uri`` and ``proposer_uri`` let a test send a second proposal, from
    the same or another proposer, for the report an earlier one named.

    ``with_proposal_dict`` and ``with_trigger_port`` model the two ways the
    ``Reject`` emit can fail: a replay path that carries no wire proposal, and a
    caller that injected no ``TriggerActivityPort``.  ``without_proposal_keys``
    drops keys from the wire proposal the emit nodes embed, as a malformed
    peer proposal would arrive.
    """
    proposal = _proposal(proposal_uri, proposer_uri, reporter_uri)
    proposal_dict = proposal.model_dump(
        mode="json", by_alias=True, serialize_as_any=True
    )
    for key in without_proposal_keys:
        proposal_dict.pop(key, None)
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=proposer_uri),
        object_=proposal,
        to=[_CASE_ACTOR_URI],
    )
    event = received_event(activity).model_copy(
        update={"receiving_actor_id": _CASE_ACTOR_URI}
    )
    tree = create_case_proposal_received_tree(
        report_id=report_id,
        proposal_id=proposal_uri,
        proposer_uri=proposer_uri,
        proposal_dict=proposal_dict if with_proposal_dict else None,
        inline_report=make(
            VulnerabilityReport, id_=_REPORT_URI, attributed_to=reporter_uri
        ),
        call_out=call_out,
        sender_rule=_SENDER_RULE,
    )
    result = run_tree(
        BTBridge(
            datalayer=dl,
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=(
                TriggerActivityAdapter(dl) if with_trigger_port else None
            ),
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=tree,
        actor_id=_CASE_ACTOR_URI,
        activity=event,
        owner_profile=activity.actor,
    )
    return result


def _outbox_activities(
    dl: SqliteDataLayer,
) -> list[as_TransitiveActivity | VultronActivity]:
    """Return the stored activity objects currently queued in the outbox."""
    return [
        _activity(obj) for obj in (dl.read(i) for i in dl.outbox_list()) if obj
    ]


def _types_in_outbox(
    dl: SqliteDataLayer,
) -> list[str]:
    return [str(getattr(a, "type_", "")) for a in _outbox_activities(dl)]


def _cases(
    dl: SqliteDataLayer,
) -> list[VulnerabilityCase]:
    return [
        c
        for c in dl.list_objects("VulnerabilityCase")
        if isinstance(c, VulnerabilityCase)
    ]


# ---------------------------------------------------------------------------
# The default admits — the pre-existing path is unchanged
# ---------------------------------------------------------------------------


@pytest.mark.spec("CP-05-002")
@pytest.mark.spec("BT-23-001")
class TestDeterministicDefaultAdmits:
    def test_default_bundle_creates_the_case_and_accepts(
        self, dl: SqliteDataLayer
    ) -> None:
        """An unconfigured deployment admits every well-formed proposal."""
        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert len(_cases(dl)) == 1, "the accept flow must create the case"
        assert "Accept" in _types_in_outbox(dl)
        assert "Reject" not in _types_in_outbox(dl)

    def test_explicit_deterministic_singleton_matches_the_default(
        self, dl: SqliteDataLayer
    ) -> None:
        """Passing CASE_PROPOSAL_DETERMINISTIC is the same as passing nothing."""
        status = _run_tree(dl, call_out=CASE_PROPOSAL_DETERMINISTIC)

        assert status == Status.SUCCESS
        assert len(_cases(dl)) == 1
        assert "Reject" not in _types_in_outbox(dl)

    def test_admitting_backend_is_ticked_exactly_once(
        self, dl: SqliteDataLayer
    ) -> None:
        """The admission decision is made once, not once per Selector branch."""
        ticks: list[str] = []

        _run_tree(dl, call_out=_admitting_bundle(ticks))

        assert ticks == ["EvaluateCaseProposal"]


# ---------------------------------------------------------------------------
# A decline emits Reject and writes nothing
# ---------------------------------------------------------------------------


@pytest.mark.spec("CP-05-004")
class TestDeclineEmitsReject:
    def test_reject_is_queued_to_the_outbox(self, dl: SqliteDataLayer) -> None:
        """CP-05-004: declining sends Reject(CaseProposal)."""
        status = _run_tree(dl, call_out=_declining_bundle([]))

        assert status == Status.SUCCESS, (
            "a declined proposal is a completed protocol step, "
            "not a processing failure"
        )
        assert _types_in_outbox(dl) == ["Reject"]

    def test_reject_is_addressed_to_the_vendor(
        self, dl: SqliteDataLayer
    ) -> None:
        """The vendor that proposed is the one told it was declined."""
        _run_tree(dl, call_out=_declining_bundle([]))

        (reject,) = _outbox_activities(dl)
        assert reject.to == [_VENDOR_URI]
        assert reject.actor == _CASE_ACTOR_URI

    @pytest.mark.spec("CP-05-009")
    def test_reject_carries_the_proposal_inline(
        self, dl: SqliteDataLayer
    ) -> None:
        """AKM-03-003: the vendor cannot dereference a URI in our store.

        ``dl.read()`` rehydrates the stored activity, so the assertion reads the
        typed ``as_CaseProposal`` rather than the dict that was written. A bare
        URI would come back as a ``str``, which is the failure this pins.
        """
        _run_tree(dl, call_out=_declining_bundle([]))

        (reject,) = _outbox_activities(dl)
        proposal = reject.object_
        assert not isinstance(proposal, str), (
            f"object_ must not be a bare URI, got {proposal!r}"
        )
        assert getattr(proposal, "id_", None) == _PROPOSAL_URI
        # The report the proposal was about travels with it, so the vendor can
        # correlate the refusal without reading anything from our store.
        assert (
            getattr(getattr(proposal, "object_", None), "id_", None)
            == _REPORT_URI
        )

    def test_decline_still_emits_reject_without_a_report_uri(
        self, dl: SqliteDataLayer
    ) -> None:
        """The decision does not depend on the report URI being extractable."""
        status = _run_tree(dl, call_out=_declining_bundle([]), report_id=None)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"]


@pytest.mark.spec("CLP-10-009")
class TestDeclineWritesNoCaseState:
    """A refusal precedes every effect, so no case state is left behind."""

    def test_no_case_is_created(self, dl: SqliteDataLayer) -> None:
        _run_tree(dl, call_out=_declining_bundle([]))

        assert _cases(dl) == []

    def test_no_accept_is_sent(self, dl: SqliteDataLayer) -> None:
        """The vendor must not receive both an Accept and a Reject."""
        _run_tree(dl, call_out=_declining_bundle([]))

        assert "Accept" not in _types_in_outbox(dl)

    def test_no_create_is_queued(self, dl: SqliteDataLayer) -> None:
        """No case was created, so no Create(VulnerabilityCase) is sent."""
        _run_tree(dl, call_out=_declining_bundle([]))

        assert "Create" not in _types_in_outbox(dl)


# ---------------------------------------------------------------------------
# A refusal is terminal: a failed Reject must never become an accept
# ---------------------------------------------------------------------------


@pytest.mark.spec("CP-05-002")
@pytest.mark.spec("CLP-10-009")
class TestAFailedRejectDoesNotBecomeAnAccept:
    """The regression this arm's structure exists to prevent.

    ``_EmitSingleActivityBase.update()`` converts any exception into FAILURE, and
    a Selector falls through on FAILURE. A decline whose Reject could not be
    built once produced a *full accept*: case created, ledger entries committed,
    ``Accept`` + ``Create`` queued, status SUCCESS. A refusal gate whose failure
    direction is "admit" is worse than no gate.  The decline now records its
    decision and queues its Reject in one ``RefusalActTransaction``, which rolls
    back and fails the tree.
    """

    def test_no_wire_proposal_fails_instead_of_accepting(
        self, dl: SqliteDataLayer
    ) -> None:
        """A replay path with no wire proposal cannot build an inline Reject.

        The failed decline is an internal error, never a refusal or an admit
        (CLP-07-015).
        """
        result = _run_tree_result(
            dl, call_out=_declining_bundle([]), with_proposal_dict=False
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert _cases(dl) == [], "a declined proposal must create no case"
        assert _types_in_outbox(dl) == [], "nothing may be sent to the vendor"

    def test_missing_trigger_port_fails_instead_of_accepting(
        self, dl: SqliteDataLayer
    ) -> None:
        """A caller that injected no TriggerActivityPort cannot emit."""
        status = _run_tree(
            dl, call_out=_declining_bundle([]), with_trigger_port=False
        )

        assert status == Status.FAILURE
        assert _cases(dl) == []
        assert _types_in_outbox(dl) == []

    @pytest.mark.spec("CLP-07-015")
    def test_a_failed_emit_keeps_no_decline_record(
        self, dl: SqliteDataLayer
    ) -> None:
        """The record and its Reject are one act: "declined with nothing
        queued" is not a state the store can hold."""
        _run_tree(dl, call_out=_declining_bundle([]), with_proposal_dict=False)

        record_id = CaseProposalDeclineRecord.build_id(_PROPOSAL_URI)
        assert dl.read(record_id) is None
        assert _types_in_outbox(dl) == []

    @pytest.mark.spec("CLP-07-015")
    def test_a_redelivery_after_a_failed_decline_decides_afresh(
        self, dl: SqliteDataLayer
    ) -> None:
        """Nothing of the failed decline was kept, so the next delivery is
        adjudicated from the beginning and its Reject is queued."""
        _run_tree(dl, call_out=_declining_bundle([]), with_proposal_dict=False)

        ticks: list[str] = []
        status = _run_tree(dl, call_out=_declining_bundle(ticks))

        assert status == Status.SUCCESS
        assert ticks == ["EvaluateCaseProposal"]
        assert _types_in_outbox(dl) == ["Reject"]
        assert _cases(dl) == []

    @pytest.mark.spec("CLP-07-015")
    def test_a_reject_with_no_decline_record_raises(
        self, dl: SqliteDataLayer
    ) -> None:
        """A queued Reject whose record is missing means the act's order
        broke, so the node raises and the act rolls back the Reject."""
        node = EmitRejectCaseProposalNode(
            proposal_id=_PROPOSAL_URI, proposer_uri=_VENDOR_URI
        )
        node.datalayer = dl

        with pytest.raises(RuntimeError, match="no decline record"):
            node._on_success("https://example.org/reject/1", "{}")


@pytest.mark.spec("RF-08-001")
@pytest.mark.parametrize(
    "node_cls", [EmitAcceptCaseProposalNode, EmitRejectCaseProposalNode]
)
def test_an_answer_with_no_received_create_is_a_wiring_error(
    node_cls: type[EmitAcceptCaseProposalNode | EmitRejectCaseProposalNode],
    dl: SqliteDataLayer,
) -> None:
    """The answer names the received ``Create(CaseProposal)``; a run that put
    none on the blackboard cannot build one, so the node raises rather than
    send an answer naming nothing.  The node is ticked through the bridge, as
    its trees run it, so the raise is the one its own ``update`` reaches."""
    node = node_cls(
        proposal_id=_PROPOSAL_URI,
        proposer_uri=_VENDOR_URI,
        proposal_dict=_proposal(
            _PROPOSAL_URI, _VENDOR_URI, _REPORTER_URI
        ).model_dump(mode="json", by_alias=True, serialize_as_any=True),
    )

    result = run_tree(
        BTBridge(
            datalayer=dl,
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=node,
        actor_id=_CASE_ACTOR_URI,
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "RF-08-001" in result.feedback_message + " ".join(
        result.errors or []
    )
    assert _types_in_outbox(dl) == []


# ---------------------------------------------------------------------------
# A declined proposal is not re-adjudicated
# ---------------------------------------------------------------------------


@pytest.mark.spec("CP-05-004")
class TestDeclineIsIdempotent:
    def test_redelivery_does_not_queue_a_second_reject(
        self, dl: SqliteDataLayer
    ) -> None:
        """A retrying proposer gets one Reject, not one per delivery."""
        _run_tree(dl, call_out=_declining_bundle([]))
        assert _types_in_outbox(dl) == ["Reject"]

        ticks: list[str] = []
        status = _run_tree(dl, call_out=_declining_bundle(ticks))

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"]
        assert ticks == [], "the decision stands; do not consult the backend"

    def test_redelivery_after_the_reject_was_delivered_emits_nothing(
        self, dl: SqliteDataLayer
    ) -> None:
        """The bound holds *after* delivery, which is when the outbox empties.

        Delivery is what makes this hard. ``outbox_pop`` removes the ``Reject``
        while its stored copy remains, so "is one queued?" answers no for a
        refusal that was successfully delivered — indistinguishable from one
        that was never sent. A guard reading the outbox therefore re-emits on
        every later delivery, and nothing bounds that: whoever replays the
        proposal chooses how many ``Reject`` activities this service mints and
        stores. The answer has to come from the decline record's
        ``reject_activity_id``, which survives delivery.
        """
        _run_tree(dl, call_out=_declining_bundle([]))
        assert _types_in_outbox(dl) == ["Reject"]

        first = dl.outbox_pop()
        assert dl.outbox_list() == [], "the Reject has now been delivered"

        ticks: list[str] = []
        for _ in range(3):
            assert (
                _run_tree(dl, call_out=_declining_bundle(ticks))
                == Status.SUCCESS
            )
            assert _types_in_outbox(dl) == [], (
                "the proposer was already told; a redelivery must not mint a "
                "fresh Reject"
            )

        assert ticks == [], "the decision stands; do not consult the backend"
        rejects = [
            a
            for a in dl.list_objects("Reject")
            if str(getattr(a, "type_", "")) == "Reject"
        ]
        assert len(rejects) == 1, (
            "exactly one Reject was ever built; three redeliveries produced "
            "no more"
        )
        assert rejects[0].id_ == first

        record = dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI))
        assert isinstance(record, CaseProposalDeclineRecord)
        assert record.reject_activity_id == first, (
            "the record names what was queued — this is the fact the outbox "
            "cannot keep"
        )


# ---------------------------------------------------------------------------
# An answered proposal is never re-adjudicated (CP-05-005, CP-05-006)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CP-05-005")
@pytest.mark.spec("CP-05-006")
class TestAnsweredProposalsAreNotReAdjudicated:
    def test_duplicate_does_not_consult_the_call_out_point(
        self, dl: SqliteDataLayer
    ) -> None:
        """An Accept already sent is irrevocable, so no later decline may run."""
        _run_tree(dl)  # first delivery admits
        assert len(_cases(dl)) == 1

        ticks: list[str] = []
        status = _run_tree(dl, call_out=_declining_bundle(ticks))

        assert status == Status.SUCCESS
        assert ticks == [], (
            "a proposal already accepted must not be re-adjudicated — "
            "a later 'decline' would contradict the Accept already sent"
        )
        assert "Reject" not in _types_in_outbox(dl)

    def test_guard_survives_a_missing_report_uri(
        self, dl: SqliteDataLayer
    ) -> None:
        """The admission record answers the guard even with no report URI.

        The guard is keyed on the proposal, so a redelivery that names no
        report is still recognised; otherwise it could be Rejected after its
        Accept had gone out.
        """
        _run_tree(dl)
        assert "Accept" in _types_in_outbox(dl)

        ticks: list[str] = []
        _run_tree(dl, report_id=None, call_out=_declining_bundle(ticks))

        assert ticks == []
        assert "Reject" not in _types_in_outbox(dl)
        assert (
            dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI)) is None
        )
        # The accept arm finds the case through the stored Accept, so a
        # redelivery that names no report creates no second case (#4650).
        assert len(_cases(dl)) == 1


# ---------------------------------------------------------------------------
# Bundle wiring (BT-23-003, BT-23-008, BT-23-009)
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-23-008")
def test_deterministic_singleton_lives_in_core() -> None:
    """BT-23-008: the dataclass and DETERMINISTIC default are core concerns."""
    assert (
        CASE_PROPOSAL_DETERMINISTIC.__class__.__module__
        == "vultron.core.behaviors.call_out.bundles.case_proposal"
    )


@pytest.mark.spec("BT-23-009")
def test_stochastic_singleton_lives_in_the_simulation_layer() -> None:
    """BT-23-009: the probabilistic backend stays out of core."""
    from vultron.demo.fuzzer.bundles.case_proposal import (
        CASE_PROPOSAL_STOCHASTIC,
    )
    from vultron.demo.fuzzer.case_management import EvaluateCaseProposal

    node = CASE_PROPOSAL_STOCHASTIC.evaluate_proposal_factory(
        "EvaluateCaseProposal"
    )
    # The bundle base guards every factory (BT-18-011), so unwrap the decorator.
    inner = getattr(node, "decorated", node)
    assert isinstance(inner, EvaluateCaseProposal)


@pytest.mark.spec("BT-18-001")
def test_stochastic_backend_declares_its_blackboard_output() -> None:
    """BT-18-001: an Evaluator declares the keys given on yes."""
    from vultron.demo.fuzzer.case_management import EvaluateCaseProposal

    assert EvaluateCaseProposal.contract.outputs == {
        "evaluate_case_proposal_verdict": str
    }


_POLICY_REASON = "this service admits proposals only from enrolled vendors"


@pytest.mark.spec("CP-06-004")
@pytest.mark.spec("CP-05-004")
class TestDeclineReasonReachesTheProposer:
    """The admission backend's *no* reason reaches the record and the wire.

    The seam writes the reason to the capability's own refusal key; the
    decline record stores it, and the ``Reject`` reads its ``summary`` from
    that record (ADR-0183).  Nothing here seeds a record by hand.
    """

    def _decline(self, dl: SqliteDataLayer) -> Status:
        return _run_tree(
            dl,
            call_out=_spy_bundle([], CallOutAnswer.no(_POLICY_REASON)),
        )

    def test_the_decline_record_holds_the_backends_reason(
        self, dl: SqliteDataLayer
    ) -> None:
        assert self._decline(dl) == Status.SUCCESS

        record = dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI))
        assert isinstance(record, CaseProposalDeclineRecord)
        assert record.reason == _POLICY_REASON

    def test_the_reject_carries_the_reason_as_its_summary(
        self, dl: SqliteDataLayer
    ) -> None:
        self._decline(dl)

        (reject,) = _outbox_activities(dl)
        assert str(getattr(reject, "type_", "")) == "Reject"
        assert getattr(reject, "summary", None) == _POLICY_REASON

    def test_a_redelivery_keeps_the_first_reason(
        self, dl: SqliteDataLayer
    ) -> None:
        """The decision stands, so a later policy's reason does not replace
        it."""
        self._decline(dl)
        _run_tree(
            dl,
            call_out=_spy_bundle([], CallOutAnswer.no("a different reason")),
        )

        record = dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI))
        assert isinstance(record, CaseProposalDeclineRecord)
        assert record.reason == _POLICY_REASON

    def test_the_capability_names_its_own_reason_key(self) -> None:
        """Another call-out point's refusal cannot overwrite the reason."""
        contract = EvaluateCaseProposalCapability.contract
        assert contract.refusal_reason_key == CASE_PROPOSAL_DECLINE_REASON_KEY
        assert contract.refusal_reason_key != REFUSAL_REASON_KEY

    def test_a_bound_backends_reason_reaches_the_reject(
        self, dl: SqliteDataLayer
    ) -> None:
        """A backend bound to the capability writes the reason to the
        capability's own key, and the decline reads that key."""

        class _BoundNo(EvaluateCaseProposalCapability, CallOutBackend):
            def answer(self) -> CallOutAnswer:
                return CallOutAnswer.no(_POLICY_REASON)

        _run_tree(
            dl,
            call_out=CaseProposalCallOutBundle(
                evaluate_proposal_factory=_BoundNo
            ),
        )

        (reject,) = _outbox_activities(dl)
        assert getattr(reject, "summary", None) == _POLICY_REASON

    def test_a_tree_built_without_the_seam_is_a_wiring_error(self) -> None:
        """A bundle that is not a CallOutBundle hands out no seam, so there
        is no *no* reason to record and no *error* to hold on."""
        unguarded = SimpleNamespace(
            evaluate_proposal_factory=lambda name: _SpyBackend(
                name, [], CallOutAnswer.no(_POLICY_REASON)
            )
        )

        with pytest.raises(VultronWiringError, match="not a call-out seam"):
            decline_proposal_arm(
                proposal_id=_PROPOSAL_URI,
                proposer_uri=_VENDOR_URI,
                proposal_dict=None,
                bundle=cast(CaseProposalCallOutBundle, unguarded),
            )


@pytest.mark.spec("CP-05-002")
class TestADeclineWithNoReasonFailsTheTree:
    """A FAILURE that was not a *no* never becomes a permanent decline.

    The seam fails only on a *no*, which always writes its reason, so a
    decline that finds no reason was reached some other way.  The node
    raises, and the run is an internal error that writes no record.
    """

    def test_no_reason_raises_and_records_nothing(
        self, dl: SqliteDataLayer
    ) -> None:
        node = RecordProposalDeclineNode(
            proposal_id=_PROPOSAL_URI,
            proposer_uri=_VENDOR_URI,
            reason_key=CASE_PROPOSAL_DECLINE_REASON_KEY,
        )

        result = run_tree(
            BTBridge(datalayer=dl, wire_render_port=As2WireRenderAdapter()),
            tree=node,
            actor_id=_CASE_ACTOR_URI,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "no decline reason" in (result.feedback_message or "")
        assert (
            dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI)) is None
        )

    @pytest.mark.parametrize(
        "sources",
        [{}, {"reason": "fixed", "reason_key": "decline_reason_key"}],
        ids=["neither", "both"],
    )
    def test_a_decline_takes_exactly_one_reason_source(
        self, sources: dict[str, str]
    ) -> None:
        with pytest.raises(VultronWiringError, match="exactly one"):
            RecordProposalDeclineNode(
                proposal_id=_PROPOSAL_URI, proposer_uri=_VENDOR_URI, **sources
            )

    def test_a_fixed_reason_needs_no_call_out(
        self, dl: SqliteDataLayer
    ) -> None:
        node = RecordProposalDeclineNode(
            proposal_id=_PROPOSAL_URI,
            proposer_uri=_VENDOR_URI,
            reason=CLOSED_CASE_DECLINE_REASON,
        )

        result = run_tree(
            BTBridge(datalayer=dl, wire_render_port=As2WireRenderAdapter()),
            tree=node,
            actor_id=_CASE_ACTOR_URI,
        )

        assert result.status == Status.SUCCESS
        record = dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI))
        assert isinstance(record, CaseProposalDeclineRecord)
        assert record.reason == CLOSED_CASE_DECLINE_REASON
        assert node.recorded_reason == CLOSED_CASE_DECLINE_REASON

    def test_an_existing_record_reports_its_own_reason(
        self, dl: SqliteDataLayer
    ) -> None:
        """A record already present stands, and the node reports the reason
        that record states, not the one it was given (CP-05-004)."""
        dl.create(
            CaseProposalDeclineRecord(
                proposal_id=_PROPOSAL_URI,
                case_actor_id=_CASE_ACTOR_URI,
                proposer_uri=_VENDOR_URI,
                reason="the first reason",
            )
        )
        node = RecordProposalDeclineNode(
            proposal_id=_PROPOSAL_URI,
            proposer_uri=_VENDOR_URI,
            reason=CLOSED_CASE_DECLINE_REASON,
        )

        result = run_tree(
            BTBridge(datalayer=dl, wire_render_port=As2WireRenderAdapter()),
            tree=node,
            actor_id=_CASE_ACTOR_URI,
        )

        assert result.status == Status.SUCCESS
        assert node.recorded_reason == "the first reason"


# ---------------------------------------------------------------------------
# A store that cannot answer must fail the tree, never admit
# ---------------------------------------------------------------------------


class _AnsweredGuardFaults(SqliteDataLayer):
    """Store whose "was this already answered?" reads both fault."""

    def list_objects(self, type_key: str) -> list[PersistableModel]:
        if type_key == "Accept":
            raise RuntimeError("database is locked")
        return super().list_objects(type_key)

    def find_case_by_report_id(self, report_id: str) -> Never:
        raise RuntimeError("database is locked")


class _OutboxAppendFaults(SqliteDataLayer):
    """Store that persists an activity but cannot enqueue it."""

    fail = True

    def outbox_append(self, activity_id: str) -> bool:
        if self.fail:
            raise RuntimeError("queue write fault")
        return super().outbox_append(activity_id)


class _AcceptWriteFaults(SqliteDataLayer):
    """Store that fails only the ``Accept`` activity write."""

    fail = True

    def create(self, obj: StorableRecord | PersistableModel) -> None:
        if self.fail and str(getattr(obj, "type_", "")) == "Accept":
            raise ValueError("simulated Accept write fault")
        return super().create(obj)


def _fault_store[T: SqliteDataLayer](cls: type[T]) -> T:
    _dl = cls("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _dl.clear_all()
    return _dl


@pytest.mark.spec("CP-05-002")
class TestAnUnanswerableStoreFailsRatherThanAdmits:
    """In a Selector, both directions of "I could not tell" mean admit.

    A guard in a refusal arm that swallows its store error has no safe status to
    return: FAILURE runs the accept arm, and SUCCESS skips the refusal arm and
    runs it too. Letting the exception reach ``BTBridge`` is the only safe answer.
    """

    def test_unreadable_answered_guard_does_not_admit(self) -> None:
        dl = _fault_store(_AnsweredGuardFaults)
        try:
            ticks: list[str] = []
            status = _run_tree(dl, call_out=_declining_bundle(ticks))

            assert status == Status.FAILURE
            assert _cases(dl) == [], "an unanswerable store must not admit"
            assert _types_in_outbox(dl) == []
        finally:
            dl.clear_all()
            dl.close()

    def test_unrecordable_decline_does_not_admit(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """If the refusal cannot be made terminal, the tree fails.

        The write that cannot happen is ``RecordProposalDeclineNode``'s, in
        ``vultron.core.behaviors.case.nodes.proposal_admission_actions``.
        """

        def _boom(
            self: SqliteDataLayer, obj: StorableRecord | PersistableModel
        ) -> None:
            if str(getattr(obj, "type_", "")) == "CaseProposalDeclineRecord":
                raise ValueError("simulated decline-record write fault")
            return SqliteDataLayer.create(self, obj)

        monkeypatch.setattr(type(dl), "create", _boom, raising=False)

        status = _run_tree(dl, call_out=_declining_bundle([]))

        assert status == Status.FAILURE
        assert _cases(dl) == []
        assert "Accept" not in _types_in_outbox(dl)


@pytest.mark.spec("CP-05-004")
@pytest.mark.spec("CLP-07-015")
class TestAQueueFaultRollsTheDeclineBack:
    """The adapter persists the ``Reject`` and *then* enqueues it.

    A queue fault rolls the stored ``Reject`` and the decline record back with
    it, so no stored ``Reject`` is left that nobody will deliver, and the next
    delivery declines afresh.
    """

    def test_a_reject_that_was_never_enqueued_is_not_kept(self) -> None:
        dl = _fault_store(_OutboxAppendFaults)
        try:
            first = _run_tree(dl, call_out=_declining_bundle([]))
            assert first == Status.FAILURE
            assert _types_in_outbox(dl) == [], "the queue write faulted"
            assert (
                dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI))
                is None
            ), "the decision is rolled back with its Reject"
            assert [
                a
                for a in dl.list_objects("Reject")
                if str(getattr(a, "type_", "")) == "Reject"
            ] == []

            dl.fail = False
            status = _run_tree(dl, call_out=_declining_bundle([]))

            assert status == Status.SUCCESS
            assert _types_in_outbox(dl) == ["Reject"]
            assert _cases(dl) == []
        finally:
            dl.clear_all()
            dl.close()


@pytest.mark.spec("CLP-10-009")
class TestAFailedAcceptLeavesTheProposalUnanswered:
    """``main_flow`` creates the case before it emits the ``Accept``.

    The creation is one act (ADR-0146), so a fault before the ``Accept`` rolls
    the case and the admission record back with everything else the delivery
    wrote: the proposal is still unanswered, and a later delivery is
    adjudicated afresh.
    """

    @pytest.mark.spec("BTND-09-004")
    def test_a_malformed_proposal_refuses_rather_than_faults(
        self, dl: SqliteDataLayer
    ) -> None:
        """The proposal the Accept embeds is the peer's: one that does not
        validate refuses the sender's message, a ``VultronRefusalError``
        from the adapter, never an internal error, and nothing is sent."""
        result = _run_tree_result(
            dl,
            call_out=_admitting_bundle([]),
            without_proposal_keys=("attributedTo",),
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is False, result.feedback_message
        assert _types_in_outbox(dl) == []

    @pytest.mark.spec("CLP-07-013")
    def test_a_fault_before_the_accept_leaves_the_proposal_unanswered(
        self,
    ) -> None:
        dl = _fault_store(_AcceptWriteFaults)
        try:
            assert _run_tree(dl, call_out=_admitting_bundle([])) == (
                Status.FAILURE
            )
            assert _cases(dl) == [], "the case is rolled back with the fault"
            assert _types_in_outbox(dl) == []

            dl.fail = False
            status = _run_tree(dl, call_out=_declining_bundle([]))

            assert status == Status.SUCCESS
            assert _types_in_outbox(dl) == ["Reject"], (
                "nothing was answered or kept, so the decline is the answer"
            )
            assert _cases(dl) == []
        finally:
            dl.clear_all()
            dl.close()


@pytest.mark.spec("CP-05-002")
@pytest.mark.spec("CP-05-006")
class TestTheGateIsKeyedOnTheProposalNotTheReport:
    """A sender must not be able to skip admission by naming a known report.

    ``report_id`` reaches this tree as ``request.inner_object_id`` — the id of
    the report the *sender* embedded in its own proposal. So it is sender-chosen,
    and two proposals may name one report.

    That makes a report-keyed "has this been answered?" guard worse than useless:
    it answers SUCCESS for a proposal the service has never adjudicated, which
    short-circuits the decline arm *before* the admission call-out point is
    ticked and admits the proposal through the duplicate-reuse path. An actor
    that knows one report id this service already holds a case for could then
    obtain CASE_OWNER on that case while the deployment's admission policy was
    never consulted. A gate a sender can arrange to skip is not a gate.
    """

    def test_a_second_proposal_on_the_same_report_is_still_adjudicated(
        self,
    ) -> None:
        second_proposal_uri = "https://evil.example.org/proposals/p-002"
        second_proposer_uri = "https://evil.example.org/actors/attacker"

        _dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
        _dl.clear_all()
        try:
            # First proposal is admitted normally: a case now exists for
            # _REPORT_URI, which is the state the bypass fed on.
            assert _run_tree(_dl, call_out=_admitting_bundle([])) == (
                Status.SUCCESS
            )
            assert len(_cases(_dl)) == 1
            # Drain the first admission's mail: its Create and Accept, plus
            # the Add(CaseLedgerEntry) fan-out of every entry it
            # committed (SYNC-02-003).
            while _dl.outbox_list():
                _dl.outbox_pop()

            # A different proposal, from a different actor, naming the same
            # report. The deployment's policy refuses it.
            proposal = make(
                as_CaseProposal,
                id_=second_proposal_uri,
                attributed_to=second_proposer_uri,
                object_=make(
                    as_VulnerabilityReport,
                    id_=_REPORT_URI,
                    attributed_to=_REPORTER_URI,
                ),
                target=_CASE_ACTOR_URI,
            )
            activity = make(
                as_Create,
                actor=make(VultronOrganization, id_=second_proposer_uri),
                object_=proposal,
                to=[_CASE_ACTOR_URI],
            )
            event = received_event(activity).model_copy(
                update={"receiving_actor_id": _CASE_ACTOR_URI}
            )
            ticks: list[str] = []
            tree = create_case_proposal_received_tree(
                report_id=_REPORT_URI,
                proposal_id=second_proposal_uri,
                proposer_uri=second_proposer_uri,
                proposal_dict=proposal.model_dump(
                    mode="json", by_alias=True, serialize_as_any=True
                ),
                inline_report=make(
                    VulnerabilityReport,
                    id_=_REPORT_URI,
                    attributed_to=_REPORTER_URI,
                ),
                call_out=_declining_bundle(ticks),
                sender_rule=_SENDER_RULE,
            )
            status = run_tree(
                BTBridge(
                    datalayer=_dl,
                    wire_render_port=As2WireRenderAdapter(),
                    trigger_activity=TriggerActivityAdapter(_dl),
                    sync_port=SyncActivityAdapter(_dl),
                ),
                tree=tree,
                actor_id=_CASE_ACTOR_URI,
                activity=event,
                owner_profile=activity.actor,
            ).status

            assert ticks == ["EvaluateCaseProposal"], (
                "the admission policy MUST be consulted: this proposal has "
                "never been adjudicated, and an existing case for a "
                "sender-supplied report id is not an answer to it"
            )
            assert status == Status.SUCCESS
            assert _types_in_outbox(_dl) == ["Reject"], (
                "the refusal must reach the wire, addressed to the actor that "
                "proposed"
            )
            assert (
                _dl.read(
                    CaseProposalDeclineRecord.build_id(second_proposal_uri)
                )
                is not None
            )
            assert len(_cases(_dl)) == 1, (
                "no second case, and the first is untouched"
            )
            participants = [
                p
                for p in _dl.list_objects("CaseParticipant")
                if second_proposer_uri in str(getattr(p, "actor_id", ""))
            ]
            assert participants == [], (
                "a refused actor must not end up on the roster of the case it "
                "was refused from"
            )
        finally:
            _dl.clear_all()
            _dl.close()


# ---------------------------------------------------------------------------
# A new proposal id for an accepted report is a new request (CP-05-008)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CP-05-020")
def test_second_proposer_for_an_accepted_report_gets_its_own_case(
    dl: SqliteDataLayer,
) -> None:
    """Reuse is keyed on (report, proposer), never on the report alone.

    The first proposer's case stays its own: the second proposer is admitted
    through the normal gate, gets a separate case it owns, and is not added to
    the first proposer's roster.
    """
    second_proposal_uri = "https://other.example.org/proposals/p-002"
    second_proposer_uri = "https://other.example.org/actors/other-vendor"

    _run_tree(dl)  # the first proposer's proposal is accepted
    first_case = _cases(dl)[0]

    status = _run_tree(
        dl,
        proposal_uri=second_proposal_uri,
        proposer_uri=second_proposer_uri,
    )

    assert status == Status.SUCCESS
    cases = _cases(dl)
    assert len(cases) == 2, "each proposer gets a case of its own"
    owners = {str(c.attributed_to) for c in cases}
    assert owners == {_VENDOR_URI, second_proposer_uri}
    on_first_roster = [
        p
        for p in dl.list_objects("CaseParticipant")
        if second_proposer_uri in str(getattr(p, "actor_id", ""))
        and str(getattr(p, "context", "")) == str(first_case.id_)
    ]
    assert on_first_roster == [], (
        "the second proposer must not join the first proposer's case"
    )


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CP-05-016")
@pytest.mark.spec("CP-05-017")
def test_new_proposal_id_from_the_owner_reuses_its_case(
    dl: SqliteDataLayer,
) -> None:
    """The owner's second proposal for its own report is answered, not re-created.

    It gets its own ``Accept`` (a new proposal is a new request) whose result
    names the existing case; no second case is created, and committing the
    canonical ledger entries again does not raise "log entry already exists".
    """
    second_proposal_uri = "https://vendor.example.org/proposals/p-002"

    assert _run_tree(dl) == Status.SUCCESS
    (first_case,) = _cases(dl)
    ledger_before = len(list(dl.list_objects("CaseLedgerEntry")))
    types_before = _types_in_outbox(dl)

    status = _run_tree(dl, proposal_uri=second_proposal_uri)

    assert status == Status.SUCCESS
    assert [c.id_ for c in _cases(dl)] == [first_case.id_], (
        "the owner's case is reused, never duplicated"
    )
    all_accepts = list(dl.list_objects("Accept"))
    assert len(all_accepts) == 2, "each proposal is answered by its own Accept"
    assert len({a.id_ for a in all_accepts}) == 2
    assert {_result_id(a) for a in all_accepts} == {str(first_case.id_)}, (
        "both Accepts name the one case"
    )
    creates = [
        c
        for c in dl.list_objects("Create")
        if str(first_case.id_) in str(getattr(c, "object_", ""))
    ]
    assert len(creates) == 1, "no second Create(VulnerabilityCase)"
    # The native ledger commits are skipped, not re-run: a re-run reuses each
    # recorded entry but fans it out to every recipient a second time.
    assert len(list(dl.list_objects("CaseLedgerEntry"))) == ledger_before
    new_types = _types_in_outbox(dl)[len(types_before) :]
    assert new_types == ["Accept"], (
        "the new proposal is answered with its Accept and nothing else"
    )


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CBT-06-002")
@pytest.mark.spec("CP-05-017")
def test_second_proposer_re_proposing_reuses_its_own_case(
    dl: SqliteDataLayer,
) -> None:
    """The report-only fast path returns the first proposer's case; the second
    proposer's own case is still found, not duplicated.
    """
    second_proposer_uri = "https://other.example.org/actors/other-vendor"

    assert _run_tree(dl) == Status.SUCCESS
    assert (
        _run_tree(
            dl,
            proposal_uri="https://other.example.org/proposals/p-002",
            proposer_uri=second_proposer_uri,
        )
        == Status.SUCCESS
    )
    assert len(_cases(dl)) == 2

    status = _run_tree(
        dl,
        proposal_uri="https://other.example.org/proposals/p-003",
        proposer_uri=second_proposer_uri,
    )

    assert status == Status.SUCCESS
    cases = _cases(dl)
    assert len(cases) == 2, "the second proposer's own case is reused"
    assert sorted(str(c.attributed_to) for c in cases) == sorted(
        [_VENDOR_URI, second_proposer_uri]
    )


# ---------------------------------------------------------------------------
# A proposal that resolves to a fully closed case is declined
# (CP-05-014, CP-05-018, CM-23-013)
# ---------------------------------------------------------------------------

_SECOND_PROPOSAL_URI = "https://vendor.example.org/proposals/p-002"
_OTHER_PROPOSER_URI = "https://other.example.org/actors/other-vendor"
_OTHER_PROPOSAL_URI = "https://other.example.org/proposals/p-001"


def _drain_outbox(dl: SqliteDataLayer) -> None:
    """Deliver everything queued, so the next assertion sees only new sends."""
    while dl.outbox_pop() is not None:
        pass


def _accepted_then_closed(dl: SqliteDataLayer) -> VulnerabilityCase:
    """Accept the first proposal, deliver its answers, then close its case."""
    assert _run_tree(dl) == Status.SUCCESS
    (case,) = _cases(dl)
    assert isinstance(case, VulnerabilityCase)
    _drain_outbox(dl)
    commit_case_manager_closure(dl, str(case.id_))
    return case


def _case_state(dl: SqliteDataLayer) -> list[str]:
    """Every case and participant row, serialised, to detect any write."""
    rows = list(dl.list_objects("VulnerabilityCase")) + list(
        dl.list_objects("CaseParticipant")
    )
    return sorted(_dump(row) for row in rows)


def _dump(row: PersistableModel) -> str:
    assert isinstance(row, BaseModel)
    return row.model_dump_json()


def _activity(
    obj: PersistableModel,
) -> as_TransitiveActivity | VultronActivity:
    assert isinstance(obj, (as_TransitiveActivity, VultronActivity))
    return obj


def _result_id(accept: PersistableModel) -> str:
    result = _activity(accept).result
    return str(getattr(result, "id_", result))


def _ledger_count(dl: SqliteDataLayer) -> int:
    return len(list(dl.list_objects("CaseLedgerEntry")))


def _proposal_id_of(activity: PersistableModel) -> str:
    object_ = _activity(activity).object_
    return str(getattr(object_, "id_", object_))


def _decline_record(
    dl: SqliteDataLayer, proposal_uri: str
) -> CaseProposalDeclineRecord:
    record = dl.read(CaseProposalDeclineRecord.build_id(proposal_uri))
    assert isinstance(record, CaseProposalDeclineRecord)
    return record


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CM-23-013")
@pytest.mark.spec("CP-05-004")
@pytest.mark.spec("CP-05-018")
@pytest.mark.spec("CP-05-019")
class TestTheOwnersNewProposalForAClosedCaseIsDeclined:
    """A new proposal id from the owner of a fully closed case is declined.

    Before #4468 the accept arm reused the closed case and sent an ``Accept``
    for it.
    """

    def test_it_is_answered_with_a_reject_and_nothing_else(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)

        status = _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"], (
            "a closed case's owner gets a Reject: no Accept, no Create"
        )
        (reject,) = _outbox_activities(dl)
        assert _proposal_id_of(reject) == _SECOND_PROPOSAL_URI
        assert not [
            a
            for a in dl.list_objects("Accept")
            if activity_names_proposal(a, _SECOND_PROPOSAL_URI)
        ], "no Accept is even stored for the new proposal"

    def test_the_reject_carries_the_proposal_inline_and_a_reason(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)

        _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

        (reject,) = _outbox_activities(dl)
        assert isinstance(reject.object_, as_CaseProposal)
        assert reject.summary == CLOSED_CASE_DECLINE_REASON

    def test_nothing_is_written_for_the_case(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)
        ledger_before = _ledger_count(dl)
        state_before = _case_state(dl)

        _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

        assert _ledger_count(dl) == ledger_before, (
            "no CaseLedgerEntry for the closed case (CM-23-013)"
        )
        assert _case_state(dl) == state_before, (
            "no new case and no case or participant change"
        )
        assert "Create" not in _types_in_outbox(dl)

    def test_the_decline_is_recorded_on_the_proposal(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)

        _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

        record = _decline_record(dl, _SECOND_PROPOSAL_URI)
        assert record.reject_activity_id is not None
        assert record.reason == CLOSED_CASE_DECLINE_REASON
        assert (
            dl.read(CaseProposalAdmissionRecord.build_id(_SECOND_PROPOSAL_URI))
            is None
        ), "the accept path never began"

    def test_the_admission_policy_is_not_consulted(
        self, dl: SqliteDataLayer
    ) -> None:
        """The case's closure decides; the admission backend is not ticked."""
        _accepted_then_closed(dl)
        ticks: list[str] = []

        _run_tree(
            dl,
            proposal_uri=_SECOND_PROPOSAL_URI,
            call_out=_admitting_bundle(ticks),
        )

        assert ticks == []


@pytest.mark.spec("CP-05-006")
@pytest.mark.spec("CM-23-013")
@pytest.mark.spec("ASK-08-001")
@pytest.mark.spec("CP-05-014")
@pytest.mark.spec("CP-05-015")
class TestARedeliveryAfterCloseIsDeclined:
    """The original proposal, accepted before close, is declined on redelivery.

    The ``Reject`` declines only the redelivery; the stored ``Accept`` stands
    (CP-05-005) and is not re-sent.
    """

    def test_it_is_answered_with_a_reject_not_the_stored_accept(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)
        (stored_accept,) = list(dl.list_objects("Accept"))

        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"]
        (reject,) = _outbox_activities(dl)
        assert _proposal_id_of(reject) == _PROPOSAL_URI
        assert [a.id_ for a in dl.list_objects("Accept")] == [
            stored_accept.id_
        ], "the stored Accept is kept, not revoked or re-minted"

    def test_nothing_is_written_for_the_case(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)
        ledger_before = _ledger_count(dl)
        state_before = _case_state(dl)

        _run_tree(dl)

        assert _ledger_count(dl) == ledger_before
        assert _case_state(dl) == state_before

    def test_a_second_redelivery_is_answered_from_the_record(
        self, dl: SqliteDataLayer
    ) -> None:
        """The decision is not re-made and the Reject is not sent twice."""
        _accepted_then_closed(dl)
        _run_tree(dl)
        first = _decline_record(dl, _PROPOSAL_URI)
        _drain_outbox(dl)
        ledger_before = _ledger_count(dl)

        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == [], (
            "the Reject already went out; the record answers the redelivery"
        )
        assert _decline_record(dl, _PROPOSAL_URI) == first
        assert _ledger_count(dl) == ledger_before

    def test_a_former_owner_is_declined_after_an_ownership_transfer(
        self, dl: SqliteDataLayer
    ) -> None:
        """The proposal's own Accept names the case, not the current owner.

        After a transfer the owner lookup finds nothing for the former owner,
        so without the Accept lookup the redelivery would build a new case.
        """
        case = _accepted_then_closed(dl)
        dl.save(case.model_copy(update={"attributed_to": _OTHER_PROPOSER_URI}))

        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"]
        assert [c.id_ for c in _cases(dl)] == [case.id_]


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CM-23-013")
@pytest.mark.spec("CP-05-018")
class TestTheClosedCaseCheckFailsTowardRefusal:
    """The closure check sits on a refusal arm, so it fails the tree, never admits.

    See ``notes/bt-pitfalls.md`` § "A Refusal Arm in a Selector Fails Toward
    'Admit'".
    """

    def test_an_unreadable_ledger_fails_the_tree(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        case = _accepted_then_closed(dl)
        ledger_before = _ledger_count(dl)
        real_list = SqliteDataLayer.list_objects

        def _locked(
            self: SqliteDataLayer, type_key: str
        ) -> list[PersistableModel]:
            if type_key == "CaseLedgerEntry":
                raise RuntimeError("database is locked")
            return real_list(self, type_key)

        monkeypatch.setattr(type(dl), "list_objects", _locked, raising=False)

        status = _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

        monkeypatch.undo()
        assert status == Status.FAILURE
        assert _types_in_outbox(dl) == [], "no Accept, no Reject"
        assert [c.id_ for c in _cases(dl)] == [case.id_]
        assert _ledger_count(dl) == ledger_before
        assert (
            dl.read(CaseProposalAdmissionRecord.build_id(_SECOND_PROPOSAL_URI))
            is None
        ), "the accept arm never began"

    @pytest.mark.spec("CP-05-006")
    @pytest.mark.spec("CM-23-013")
    def test_a_case_the_store_does_not_hold_is_not_closed(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A proposal resolving to a case this store does not hold names no
        closed case here (Regime 2, ADR-0087), so the decline arm is not
        taken."""
        from vultron.core.behaviors.case.nodes import (
            proposal_admission_conditions,
        )

        monkeypatch.setattr(
            proposal_admission_conditions,
            "proposal_case_ids",
            lambda *args, **kwargs: iter(["https://example.org/cases/unheld"]),
        )
        node = CheckProposalCaseFullyClosedNode(
            proposal_id=_PROPOSAL_URI,
            proposer_uri=_VENDOR_URI,
            report_id=_REPORT_URI,
        )
        node.datalayer = dl

        assert node.update() == Status.FAILURE
        assert node.closed_case_id is None

    def test_a_missing_datalayer_raises_rather_than_answering(self) -> None:
        """With no store the node cannot tell, so neither status is safe."""
        node = CheckProposalCaseFullyClosedNode(
            proposal_id=_PROPOSAL_URI,
            proposer_uri=_VENDOR_URI,
            report_id=_REPORT_URI,
        )

        with pytest.raises(VultronWiringError):
            node.update()

    @pytest.mark.parametrize(
        "broken_emit",
        [{"with_proposal_dict": False}, {"with_trigger_port": False}],
        ids=["no-wire-proposal", "no-trigger-port"],
    )
    def test_a_failed_reject_does_not_reuse_the_closed_case(
        self, dl: SqliteDataLayer, broken_emit: dict[str, bool]
    ) -> None:
        _accepted_then_closed(dl)
        ledger_before = _ledger_count(dl)
        state_before = _case_state(dl)

        status = _run_tree(
            dl, proposal_uri=_SECOND_PROPOSAL_URI, **broken_emit
        )

        assert status == Status.FAILURE
        assert _types_in_outbox(dl) == []
        assert _ledger_count(dl) == ledger_before
        assert _case_state(dl) == state_before
        assert (
            dl.read(CaseProposalDeclineRecord.build_id(_SECOND_PROPOSAL_URI))
            is None
        ), "the decline is rolled back with its Reject (CLP-07-015)"

    def test_the_next_delivery_declines_afresh(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)
        _run_tree(
            dl, proposal_uri=_SECOND_PROPOSAL_URI, with_trigger_port=False
        )

        status = _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"]


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CP-05-020")
def test_another_proposer_for_a_closed_cases_report_gets_its_own_case(
    dl: SqliteDataLayer,
) -> None:
    """Another party's closed case does not decline this proposer (CP-05-008)."""
    closed = _accepted_then_closed(dl)
    closed_ledger = committed_semantic_types(dl, str(closed.id_))

    status = _run_tree(
        dl,
        proposal_uri=_OTHER_PROPOSAL_URI,
        proposer_uri=_OTHER_PROPOSER_URI,
    )

    assert status == Status.SUCCESS
    assert "Accept" in _types_in_outbox(dl)
    assert "Reject" not in _types_in_outbox(dl)
    owners = sorted(str(c.attributed_to) for c in _cases(dl))
    assert owners == sorted([_VENDOR_URI, _OTHER_PROPOSER_URI])
    assert committed_semantic_types(dl, str(closed.id_)) == closed_ledger, (
        "the closed case gains nothing"
    )


@pytest.mark.spec("CP-05-008")
@pytest.mark.spec("CP-05-018")
def test_the_accept_scan_is_skipped_when_the_owners_case_is_closed(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner's closed case decides; the ``Accept`` rows are not scanned."""
    _accepted_then_closed(dl)

    def _no_scan(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the Accept scan ran after the owner's case")

    monkeypatch.setattr(proposal_case_lookup, "accepted_case_id", _no_scan)

    status = _run_tree(dl, proposal_uri=_SECOND_PROPOSAL_URI)

    assert status == Status.SUCCESS
    assert _types_in_outbox(dl) == ["Reject"]


class _AcceptStore:
    """A store stub that holds one ``Accept`` for the proposal."""

    def __init__(self, result: object) -> None:
        self._accept = SimpleNamespace(
            type_="Accept", object_=_PROPOSAL_URI, result=result
        )

    def list_objects(self, type_key: str) -> list[object]:
        return [self._accept] if type_key == "Accept" else []


_CASE_ID = "https://case-actor.example.org/cases/c-001"


@pytest.mark.spec("CP-05-006")
@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (_CASE_ID, _CASE_ID),
        (SimpleNamespace(id_=_CASE_ID), _CASE_ID),
        ({"id": _CASE_ID}, _CASE_ID),
        (None, None),
        ("", None),
        ({"type": "VulnerabilityCase"}, None),
        (SimpleNamespace(id_=None), None),
    ],
    ids=[
        "bare-id",
        "object",
        "dict",
        "no-result",
        "empty-id",
        "dict-without-id",
        "object-without-id",
    ],
)
def test_accepted_case_id_reads_every_result_shape(
    result: object, expected: str | None
) -> None:
    store = cast(CasePersistence, _AcceptStore(result))

    assert accepted_case_id(store, _PROPOSAL_URI) == expected


def test_accepted_case_id_is_none_without_a_stored_accept() -> None:
    store = cast(CasePersistence, _AcceptStore(_CASE_ID))

    assert accepted_case_id(store, _SECOND_PROPOSAL_URI) is None


def _lookup_store(*cases: VulnerabilityCase) -> CasePersistence:
    """A store holding *cases* for ``_REPORT_URI``, the first on the fast path."""
    return cast(
        CasePersistence,
        SimpleNamespace(
            find_case_by_report_id=lambda _report_id: cases[0],
            list_objects=lambda _type_key: list(cases),
        ),
    )


@pytest.mark.spec("CP-05-006")
@pytest.mark.parametrize("fast_path", [True, False], ids=["fast", "scan"])
def test_find_proposer_case_matches_the_owner_however_it_is_spelled(
    fast_path: bool,
) -> None:
    """The owner comparison is ``same_actor_id``, the sender guard's (#4772)."""
    own = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        attributed_to=_VENDOR_URI,
        vulnerability_reports=[_REPORT_URI],
    )
    other = make(
        VulnerabilityCase,
        id_=_CASE_ID + "-other",
        attributed_to=_OTHER_PROPOSER_URI,
        vulnerability_reports=[_REPORT_URI],
    )
    store = _lookup_store(*((own,) if fast_path else (other, own)))

    # The stored owner is canonical (#5919); the proposer may arrive in
    # either spelling.
    assert find_proposer_case(store, _REPORT_URI, _VENDOR_URI) is own
    assert find_proposer_case(store, _REPORT_URI, _VENDOR_URI + "/") is own


@pytest.mark.spec("CP-05-010")
@pytest.mark.parametrize(
    ("recorded", "expected"),
    [
        (_VENDOR_URI + "/", [_CASE_ID]),
        (_OTHER_PROPOSER_URI, []),
    ],
    ids=["same-actor-slash", "another-actor"],
)
def test_the_admission_record_check_uses_same_actor_id(
    monkeypatch: pytest.MonkeyPatch, recorded: str, expected: list[str]
) -> None:
    """The accepted case is reused only for the recorded proposer, compared as
    ``SenderIsProposalAuthorNode`` compares it (#4772)."""
    record = CaseProposalAdmissionRecord(
        id_=CaseProposalAdmissionRecord.build_id(_PROPOSAL_URI),
        proposal_id=_PROPOSAL_URI,
        case_actor_id=_CASE_ACTOR_URI,
        proposer_uri=recorded,
    )
    store = cast(
        CasePersistence,
        SimpleNamespace(read=lambda _id: record),
    )
    monkeypatch.setattr(
        proposal_case_lookup, "accepted_case_id", lambda _dl, _pid: _CASE_ID
    )

    found = proposal_case_ids(
        store,
        _PROPOSAL_URI,
        _VENDOR_URI,
        None,
        admission_record_is_prior=True,
        accepted_for_proposer_only=True,
    )

    assert list(found) == expected


# ---------------------------------------------------------------------------
# A former owner's redelivery reuses the accepted case (CP-05-006, #4650)
# ---------------------------------------------------------------------------


def _participants_of(
    dl: SqliteDataLayer, case_id: str, actor_uri: str
) -> list:
    return [
        p
        for p in dl.list_objects("CaseParticipant")
        if str(getattr(p, "attributed_to", "")) == actor_uri
        and str(getattr(p, "context", "")) == case_id
    ]


def _accepted_then_transferred(dl: SqliteDataLayer) -> VulnerabilityCase:
    """Accept the first proposal, deliver its answers, then move ownership.

    The transfer is applied as CM-21-002/003 leave it: the case is attributed
    to the new owner, and the former owner stays a participant (CM-21-009)
    without ``CASE_OWNER``.
    """
    assert _run_tree(dl) == Status.SUCCESS
    (case,) = _cases(dl)
    assert isinstance(case, VulnerabilityCase)
    _drain_outbox(dl)
    for participant in _participants_of(dl, str(case.id_), _VENDOR_URI):
        dl.save(
            participant.model_copy(
                update={
                    "case_roles": [
                        r
                        for r in participant.case_roles
                        if r != CVDRole.CASE_OWNER
                    ]
                }
            )
        )
    transferred = case.model_copy(
        update={"attributed_to": _OTHER_PROPOSER_URI}
    )
    dl.save(transferred)
    return transferred


@pytest.mark.spec("CP-05-006")
@pytest.mark.spec("ASK-08-001")
@pytest.mark.spec("ASK-08-002")
@pytest.mark.spec("CM-21-001")
@pytest.mark.spec("CP-05-013")
class TestAFormerOwnersRedeliveryReusesTheAcceptedCase:
    """The original proposal, redelivered after an ownership transfer.

    The owner lookup finds nothing for the former owner, so the case is found
    through the proposal's stored ``Accept`` instead.  Before #4650 the
    redelivery created a second case and then failed.
    """

    def test_no_second_case_is_created(self, dl: SqliteDataLayer) -> None:
        case = _accepted_then_transferred(dl)

        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert [c.id_ for c in _cases(dl)] == [case.id_], (
            "the redelivery must not create a second case (CP-05-006)"
        )
        (stored,) = _cases(dl)
        assert str(stored.attributed_to) == _OTHER_PROPOSER_URI

    def test_it_is_answered_with_the_stored_accept_unchanged(
        self, dl: SqliteDataLayer
    ) -> None:
        case = _accepted_then_transferred(dl)
        (stored_accept,) = list(dl.list_objects("Accept"))
        sealed_before = read_sealed_body_dict(dl, str(stored_accept.id_))
        assert sealed_before is not None

        _run_tree(dl)

        assert _types_in_outbox(dl) == ["Accept"], (
            "the stored Accept is re-sent, and nothing else"
        )
        (resent,) = _outbox_activities(dl)
        assert resent.id_ == stored_accept.id_
        assert [a.id_ for a in dl.list_objects("Accept")] == [
            stored_accept.id_
        ], "no second Accept is minted"
        assert read_sealed_body_dict(dl, str(resent.id_)) == sealed_before, (
            "the outbound body is the original, unchanged (ASK-08-001)"
        )
        assert accepted_case_id(dl, _PROPOSAL_URI) == str(case.id_)

    def test_nothing_is_written_for_the_case(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_transferred(dl)
        ledger_before = _ledger_count(dl)
        state_before = _case_state(dl)

        _run_tree(dl)

        assert _ledger_count(dl) == ledger_before
        assert _case_state(dl) == state_before, (
            "the former owner is not made CASE_OWNER again (CM-21-001)"
        )

    def test_a_former_owner_off_the_roster_is_not_made_case_owner(
        self, dl: SqliteDataLayer
    ) -> None:
        """Native initialization adds a CASE_OWNER only for the case's owner.

        CM-21-009 keeps the former owner on the roster, so this state is not
        reached in practice; it pins that the owner step is keyed on the
        case's owner, not on the proposer (CM-21-001, CP-09-001).
        """
        case = _accepted_then_transferred(dl)
        index = dict(case.actor_participant_index)
        index.pop(_VENDOR_URI)
        dl.save(case.model_copy(update={"actor_participant_index": index}))
        rows_before = len(_participants_of(dl, str(case.id_), _VENDOR_URI))

        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert [c.id_ for c in _cases(dl)] == [case.id_]
        (stored,) = _cases(dl)
        assert _VENDOR_URI not in stored.actor_participant_index
        assert (
            len(_participants_of(dl, str(case.id_), _VENDOR_URI))
            == rows_before
        ), "no new participant is created for the former owner"


_UNSEEN_REPORT_URI = "https://finder.example.org/reports/r-999"


@pytest.mark.spec("CP-05-006")
@pytest.mark.spec("ASK-08-002")
@pytest.mark.spec("CP-05-013")
class TestARedeliveryNamingAnotherReportReusesTheAcceptedCase:
    """A redelivery is found through the stored ``Accept``, whatever it names.

    ``report_id`` is chosen by the sender.  A redelivery that names a report
    with no case must still resolve to the case the proposal's stored
    ``Accept`` names, so the ``Accept`` scan is gated on the admission record
    the *earlier* delivery wrote, not only on the report (#4650).
    """

    def test_no_second_case_is_created(self, dl: SqliteDataLayer) -> None:
        assert _run_tree(dl) == Status.SUCCESS
        (case,) = _cases(dl)
        _drain_outbox(dl)

        _run_tree(dl, report_id=_UNSEEN_REPORT_URI)

        assert [c.id_ for c in _cases(dl)] == [case.id_], (
            "the redelivery must not create a second case (CP-05-006)"
        )

    def test_it_is_answered_with_the_stored_accept(
        self, dl: SqliteDataLayer
    ) -> None:
        assert _run_tree(dl) == Status.SUCCESS
        (stored_accept,) = list(dl.list_objects("Accept"))
        _drain_outbox(dl)

        status = _run_tree(dl, report_id=_UNSEEN_REPORT_URI)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Accept"]
        (resent,) = _outbox_activities(dl)
        assert resent.id_ == stored_accept.id_


@pytest.mark.spec("CP-05-006")
@pytest.mark.spec("CP-05-010")
@pytest.mark.spec("CM-21-001")
@pytest.mark.spec("CP-05-022")
class TestAnotherSendersReuseOfAnAcceptedProposalId:
    """Another sender's reuse of an accepted proposal id never reaches its case.

    The proposal id is chosen by the sender.  ``LoadExistingCaseNode`` reuses
    the case the stored ``Accept`` names only for the proposer the proposal
    was admitted for, so another sender is not led into that case and its
    native initialization does not write to it (#4650).
    """

    def test_the_accepted_case_is_not_written(
        self, dl: SqliteDataLayer
    ) -> None:
        assert _run_tree(dl) == Status.SUCCESS
        (case,) = _cases(dl)
        _drain_outbox(dl)
        ledger_before = _ledger_count(dl)
        case_rows_before = _case_rows(dl, str(case.id_))

        _run_tree(dl, proposer_uri=_OTHER_PROPOSER_URI)

        assert _ledger_count(dl) == ledger_before, (
            "no CaseLedgerEntry is committed for the other sender"
        )
        assert _case_rows(dl, str(case.id_)) == case_rows_before, (
            "the accepted case and its participants are unchanged"
        )

    @pytest.mark.spec("HP-01-006")
    def test_no_second_case_is_created(self, dl: SqliteDataLayer) -> None:
        assert _run_tree(dl) == Status.SUCCESS
        (case,) = _cases(dl)
        _drain_outbox(dl)

        _run_tree(dl, proposer_uri=_OTHER_PROPOSER_URI)

        assert [c.id_ for c in _cases(dl)] == [case.id_]

    def test_the_original_proposer_is_still_answered(
        self, dl: SqliteDataLayer
    ) -> None:
        assert _run_tree(dl) == Status.SUCCESS
        _drain_outbox(dl)
        _run_tree(dl, proposer_uri=_OTHER_PROPOSER_URI)
        _drain_outbox(dl)

        status = _run_tree(dl)

        assert status == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Accept"]

    @pytest.mark.spec("HP-01-006")
    def test_the_other_sender_is_refused_and_sent_nothing(
        self, dl: SqliteDataLayer
    ) -> None:
        assert _run_tree(dl) == Status.SUCCESS
        _drain_outbox(dl)

        status = _run_tree(dl, proposer_uri=_OTHER_PROPOSER_URI)

        assert status == Status.FAILURE, "the sender guard refuses it"
        assert _types_in_outbox(dl) == [], "nothing is sent to anyone"
        admission = dl.read(
            CaseProposalAdmissionRecord.build_id(_PROPOSAL_URI)
        )
        assert isinstance(admission, CaseProposalAdmissionRecord)
        assert admission.proposer_uri == _VENDOR_URI, (
            "the admission record still names the original proposer"
        )
        assert (
            dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI)) is None
        )


@pytest.mark.spec("CP-05-006")
@pytest.mark.spec("CP-05-010")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("CP-05-022")
class TestAnotherSendersReuseOfAClosedCasesProposalId:
    """The closed-case arm never declines on another proposer's proposal id.

    The proposal id is chosen by the sender.  Before the sender guard, the
    closed-case arm wrote a ``CaseProposalDeclineRecord`` on the original
    proposer's proposal id for the other sender, and sent it a ``Reject``
    (#4719, AC-3).
    """

    def test_no_decline_record_is_written(self, dl: SqliteDataLayer) -> None:
        _accepted_then_closed(dl)

        status = _run_tree(dl, proposer_uri=_OTHER_PROPOSER_URI)

        assert status == Status.FAILURE
        assert (
            dl.read(CaseProposalDeclineRecord.build_id(_PROPOSAL_URI)) is None
        )
        assert _types_in_outbox(dl) == []

    def test_the_original_proposer_is_still_declined(
        self, dl: SqliteDataLayer
    ) -> None:
        _accepted_then_closed(dl)
        _run_tree(dl, proposer_uri=_OTHER_PROPOSER_URI)

        assert _run_tree(dl) == Status.SUCCESS
        assert _types_in_outbox(dl) == ["Reject"]
        assert _decline_record(dl, _PROPOSAL_URI).proposer_uri == _VENDOR_URI


@pytest.mark.spec("CP-05-006")
@pytest.mark.spec("CP-05-010")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("CP-05-022")
class TestAnotherSendersReuseOfADeclinedProposalId:
    """A declined proposal id reused by another sender is refused, not
    answered from the decline record."""

    def test_the_other_sender_is_refused_and_sent_nothing(
        self, dl: SqliteDataLayer
    ) -> None:
        assert _run_tree(dl, call_out=_declining_bundle([])) == Status.SUCCESS
        record_before = _decline_record(dl, _PROPOSAL_URI).model_dump_json()
        _drain_outbox(dl)

        status = _run_tree(
            dl,
            proposer_uri=_OTHER_PROPOSER_URI,
            call_out=_declining_bundle([]),
        )

        assert status == Status.FAILURE
        assert _types_in_outbox(dl) == []
        assert (
            _decline_record(dl, _PROPOSAL_URI).model_dump_json()
            == record_before
        )
        assert _cases(dl) == []


@pytest.mark.spec("CP-05-006")
@pytest.mark.parametrize(
    ("first_uri", "redelivery_uri"),
    [
        pytest.param(_VENDOR_URI, _VENDOR_URI + "/", id="redelivery-slash"),
        pytest.param(_VENDOR_URI + "/", _VENDOR_URI, id="first-slash"),
    ],
)
def test_a_redelivery_naming_the_proposer_with_a_trailing_slash_is_answered(
    dl: SqliteDataLayer, first_uri: str, redelivery_uri: str
) -> None:
    """A redelivery from the proposer is answered the same way however its
    actor id is written.

    ``same_actor_id`` treats a trailing slash as the same actor, so the
    guard admits the redelivery; the accept path must then treat it as that
    proposer's redelivery too: the stored ``Accept`` alone, and no new case,
    participant or ledger entry (#4772).
    """
    assert _run_tree(dl, proposer_uri=first_uri) == Status.SUCCESS
    (case,) = _cases(dl)
    _drain_outbox(dl)
    state, ledger = _case_state(dl), _ledger_count(dl)

    status = _run_tree(dl, proposer_uri=redelivery_uri)

    assert status == Status.SUCCESS
    assert _types_in_outbox(dl) == ["Accept"]
    assert [c.id_ for c in _cases(dl)] == [case.id_]
    assert _case_state(dl) == state
    assert _ledger_count(dl) == ledger


@pytest.mark.spec("CP-05-006")
def test_a_proposer_id_with_a_trailing_slash_is_recorded_canonically(
    dl: SqliteDataLayer,
) -> None:
    """The proposer's id is stored without its trailing slash.

    Every proposer-keyed record and the CASE_OWNER participant name the
    actor in the spelling ``normalise_actor_id`` gives, so a later lookup
    by either spelling finds it (#4772).
    """
    assert _run_tree(dl, proposer_uri=_VENDOR_URI + "/") == Status.SUCCESS
    (case,) = _cases(dl)

    record = dl.read(CaseProposalAdmissionRecord.build_id(_PROPOSAL_URI))
    assert isinstance(record, CaseProposalAdmissionRecord)
    assert record.proposer_uri == _VENDOR_URI
    assert str(case.attributed_to) == _VENDOR_URI
    assert _VENDOR_URI in case.actor_participant_index
    assert _VENDOR_URI + "/" not in case.actor_participant_index
    assert len(_participants_of(dl, str(case.id_), _VENDOR_URI)) == 1


@pytest.mark.spec("CP-05-006")
def test_a_proposer_who_reported_with_a_trailing_slash_is_one_participant(
    dl: SqliteDataLayer,
) -> None:
    """A report attributed to the proposer, in another spelling, adds no
    second participant for the same actor.

    The reporter is read from the report's ``attributed_to`` and the owner
    from the sender; both are stored in the canonical spelling, so the
    reporter node finds the owner's participant (#4772).
    """
    status = _run_tree(dl, reporter_uri=_VENDOR_URI + "/")

    assert status == Status.SUCCESS
    (case,) = _cases(dl)
    assert len(_participants_of(dl, str(case.id_), _VENDOR_URI)) == 1
    assert _participants_of(dl, str(case.id_), _VENDOR_URI + "/") == []


@pytest.mark.spec("OID-01-006", "ARCH-10-001")
@pytest.mark.parametrize(
    ("proposer_uri", "reporter_uri"),
    [
        pytest.param(_VENDOR_URI + "/", _REPORTER_URI, id="proposer-slash"),
        pytest.param(_VENDOR_URI, _REPORTER_URI + "/", id="reporter-slash"),
    ],
)
def test_a_proposal_cannot_store_the_slash_spelling_unnormalised(
    dl: SqliteDataLayer,
    monkeypatch: pytest.MonkeyPatch,
    proposer_uri: str,
    reporter_uri: str,
) -> None:
    """A writer that skipped normalisation is refused, not stored (#5919).

    The case and participant records type their actor ids
    ``NormalisedActorId``, so the shape a store held before #4772 — the
    sender's trailing-slash spelling — can no longer be written.  No such
    store is converted: one written before the change is reset (AC-3).
    """
    monkeypatch.setattr(
        case_proposal_factory, "normalise_actor_id", lambda a: a
    )
    # The reporter lookup normalises in one place (report_sender_id).
    monkeypatch.setattr(report_statements, "normalise_actor_id", lambda a: a)

    result = _run_tree_result(
        dl, proposer_uri=proposer_uri, reporter_uri=reporter_uri
    )

    assert result.status == Status.FAILURE
    refusal = " ".join([result.feedback_message, *(result.errors or [])])
    assert "trailing slash" in refusal, refusal
    assert _cases(dl) == []


def _case_rows(dl: SqliteDataLayer, case_id: str) -> list[str]:
    """The case and its participant rows, serialised, to detect any write."""
    case = dl.read(case_id)
    assert case is not None
    rows = [case] + [
        p
        for p in dl.list_objects("CaseParticipant")
        if str(getattr(p, "context", "")) == case_id
    ]
    return sorted(_dump(row) for row in rows)
