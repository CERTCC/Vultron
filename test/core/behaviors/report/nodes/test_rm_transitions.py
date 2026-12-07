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

"""Unit tests for report RM transition nodes."""

import logging
from typing import Any

import pytest
from py_trees.common import Status
from py_trees.composites import Sequence
from sqlalchemy.exc import OperationalError

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.missing_case_log import missing_case_errors
from test.support.objects import make
from test.support.participant_status import advance_participant_rm
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import REPORT_ID
from vultron.core.behaviors.report.nodes.case_creation import (
    CreateCaseNode,
)
from vultron.core.behaviors.report.nodes.conditions import (
    CheckRMStateReceivedOrInvalid,
    CheckRMStateValid,
    EvaluateReportCredibility,
    EvaluateReportValidity,
)
from vultron.core.behaviors.report.nodes.rm_transitions import (
    TransitionRMtoClosed,
    TransitionRMtoInvalid,
    TransitionRMtoValid,
)
from vultron.core.behaviors.report.nodes.rm_transitions.report_phase import (
    _ReportPhaseRMTransition,
)
from vultron.core.models.activity import VultronOffer
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole


@pytest.mark.spec("RMB-15-001")
@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_valid(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
) -> None:
    """TransitionRMtoValid updates report status to VALID.

    ``RM.VALID`` is case-scoped, so the case replica must be in this actor's own
    store and ``/case_id`` must be published for it (ISSUE-2548).
    """
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id=case_with_participant.id_,
    )
    bt_scenario.assert_success(result)
    bt_scenario.assert_rm_state(report.id_, RM.VALID, actor_id=actor.id_)


@pytest.mark.spec("RMB-15-001")
@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_invalid(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    report_case_link: VultronReportCaseLink,
) -> None:
    """TransitionRMtoInvalid updates report status to INVALID."""
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoInvalid(
                offer_id=offer.id_, sender_actor_id=actor.id_
            ),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
    )
    bt_scenario.assert_success(result)
    bt_scenario.assert_rm_state(report.id_, RM.INVALID, actor_id=actor.id_)


@pytest.mark.spec("BT-10-001")
@pytest.mark.spec("BT-03-004")
def test_full_validation_workflow(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
) -> None:
    """Test full validation workflow using all nodes in sequence."""
    bt_scenario.assert_failure(
        bt_scenario.run(
            with_act_keys(CheckRMStateValid(), {REPORT_ID: report.id_}),
            actor_id=actor.id_,
        )
    )

    bt_scenario.assert_success(
        bt_scenario.run(
            with_act_keys(
                CheckRMStateReceivedOrInvalid(), {REPORT_ID: report.id_}
            ),
            actor_id=actor.id_,
        )
    )

    bt_scenario.assert_success(
        bt_scenario.run(
            EvaluateReportCredibility(report_id=report.id_),
            actor_id=actor.id_,
        )
    )

    bt_scenario.assert_success(
        bt_scenario.run(
            EvaluateReportValidity(report_id=report.id_),
            actor_id=actor.id_,
        )
    )

    bt_scenario.assert_success(
        bt_scenario.run(
            with_act_keys(
                TransitionRMtoValid(
                    offer_id=offer.id_, sender_actor_id=actor.id_
                ),
                {REPORT_ID: report.id_},
            ),
            actor_id=actor.id_,
            case_id=case_with_participant.id_,
        )
    )

    actions = Sequence(
        "ValidationActions",
        memory=True,
        children=[
            CreateCaseNode(report_id=report.id_),
        ],
    )
    bt_scenario.assert_success(bt_scenario.run(actions, actor_id=actor.id_))

    bt_scenario.assert_rm_state(report.id_, RM.VALID, actor_id=actor.id_)


# ---------------------------------------------------------------------------
# AC-2: RM transitions write the correct rm_state on VultronReportCaseLink
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_valid_sets_link_rm_state(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
) -> None:
    """TransitionRMtoValid writes RM.VALID to VultronReportCaseLink.rm_state."""
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id=case_with_participant.id_,
    )
    bt_scenario.assert_success(result)
    bt_scenario.assert_rm_state(report.id_, RM.VALID)


@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_invalid_sets_link_rm_state(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    report_case_link: VultronReportCaseLink,
) -> None:
    """TransitionRMtoInvalid writes RM.INVALID to VultronReportCaseLink.rm_state."""
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoInvalid(
                offer_id=offer.id_, sender_actor_id=actor.id_
            ),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
    )
    bt_scenario.assert_success(result)
    bt_scenario.assert_rm_state(report.id_, RM.INVALID)


@pytest.mark.spec("BTND-10-001")
@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_closed_sets_link_rm_state(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    report_case_link: VultronReportCaseLink,
) -> None:
    """TransitionRMtoClosed writes RM.CLOSED to VultronReportCaseLink.rm_state.

    Pre-seeds RM.INVALID so INVALID→CLOSED is a valid transition (BTND-10-001).
    """
    bt_scenario.dl.save(
        VultronReportCaseLink(report_id=report.id_, rm_state=RM.INVALID)
    )
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoClosed(
                offer_id=offer.id_, sender_actor_id=actor.id_
            ),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
    )
    bt_scenario.assert_success(result)
    bt_scenario.assert_rm_state(report.id_, RM.CLOSED)


# ---------------------------------------------------------------------------
# AC-1: _ReportPhaseRMTransition base-class contract
# ---------------------------------------------------------------------------


def test_transition_rm_to_invalid_is_subclass_of_base() -> None:
    """TransitionRMtoInvalid inherits _ReportPhaseRMTransition."""
    assert issubclass(TransitionRMtoInvalid, _ReportPhaseRMTransition)


def test_transition_rm_to_closed_is_subclass_of_base() -> None:
    """TransitionRMtoClosed inherits _ReportPhaseRMTransition."""
    assert issubclass(TransitionRMtoClosed, _ReportPhaseRMTransition)


def test_transition_rm_to_valid_is_single_atomic_node() -> None:
    """TransitionRMtoValid is one node, not a Sequence (issue #3267).

    It performs the case-scoped participant write (through the sole writer,
    CreateParticipantStatusNode) and the ReportCaseLink latch in a single
    execution, so a partial failure cannot leave the two records disagreeing.
    The writer is pre-built in __init__ (BTND-10-004), never constructed inside
    update().
    """
    import py_trees

    from vultron.core.behaviors.case.nodes.participant.status import (
        CreateParticipantStatusNode,
    )

    node = TransitionRMtoValid(
        offer_id="https://example.org/offers/o-001",
        sender_actor_id="https://example.org/actors/vendor-001",
    )
    assert not isinstance(node, py_trees.composites.Sequence)
    assert isinstance(node, py_trees.behaviour.Behaviour)
    assert isinstance(node._status_node, CreateParticipantStatusNode)


def test_transition_rm_to_invalid_target_rm() -> None:
    """TransitionRMtoInvalid._target_rm is RM.INVALID."""
    from vultron.core.states.rm import RM

    assert TransitionRMtoInvalid._target_rm is RM.INVALID


def test_transition_rm_to_closed_target_rm() -> None:
    """TransitionRMtoClosed._target_rm is RM.CLOSED."""
    from vultron.core.states.rm import RM

    assert TransitionRMtoClosed._target_rm is RM.CLOSED


@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_valid_without_case_fails_without_updating_link(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    report_case_link: VultronReportCaseLink,
) -> None:
    """No case in this actor's store ⇒ FAILURE, ReportCaseLink not updated.

    ISSUE-2548.  RM.VALID is case-scoped: when the case replica has not arrived
    yet, the node fails at the case-scoped write and never reaches the link
    latch — so VultronReportCaseLink.rm_state must stay at RM.RECEIVED
    (ID-04-005, ARCH-15-001).
    """
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_), {REPORT_ID: report.id_}
        ),
        actor_id=actor.id_,
    )
    bt_scenario.assert_failure(result)

    link_id = VultronReportCaseLink.build_id(report.id_)
    link = bt_scenario.dl.read(link_id)
    if isinstance(link, VultronReportCaseLink):
        assert link.rm_state != RM.VALID, (
            "TransitionRMtoValid updated ReportCaseLink.rm_state to RM.VALID even"
            " though the case-participant half of the transition never ran (ISSUE-2548)"
        )


@pytest.mark.spec("SL-03-002")
def test_transition_rm_to_valid_reports_a_missing_case_once(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    report_case_link: VultronReportCaseLink,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A ``/case_id`` naming no stored case is one ERROR, the writer's.

    The already-VALID guard only decides whether the write runs, so it
    reads the case quietly and leaves the report to the writer.
    """
    caplog.set_level(logging.ERROR)
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id="urn:uuid:no-such-case",
    )

    bt_scenario.assert_failure(result)
    assert missing_case_errors(caplog) == 1


def test_transition_rm_to_valid_without_participant_fails_without_updating_link(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
) -> None:
    """Case present but actor not a participant ⇒ FAILURE, link not updated.

    ISSUE-2548, second half.  The case-scoped write fails when the actor is
    absent from case.actor_participant_index; the node never reaches the link
    latch — ReportCaseLink.rm_state must stay at RM.RECEIVED.
    """
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_), {REPORT_ID: report.id_}
        ),
        actor_id=actor.id_,
        case_id=case.id_,
    )
    bt_scenario.assert_failure(result)

    link_id = VultronReportCaseLink.build_id(report.id_)
    link = bt_scenario.dl.read(link_id)
    if isinstance(link, VultronReportCaseLink):
        assert link.rm_state != RM.VALID, (
            "TransitionRMtoValid updated ReportCaseLink.rm_state to RM.VALID even"
            " though the case-participant RM update was blocked (ISSUE-2548)"
        )


def test_transition_rm_to_valid_names_the_writers_reason(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
) -> None:
    """A failed participant write reports the writer's own reason."""
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id=case.id_,
    )

    bt_scenario.assert_failure(result)
    assert "No participant record" in result.feedback_message


@pytest.mark.spec("BT-03-004")
def test_transition_rm_to_valid_absent_link_advances_without_latching(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
) -> None:
    """Absent ReportCaseLink: advance the participant, do NOT latch the link.

    Issue #3283.  The #3267 rewrite gated the participant advance behind a
    successful link read, so a store that reached the VALID transition without a
    prior link-seeding node (e.g. the CaseActor advancing a participant it
    tracks) was stranded at RM.RECEIVED.  The pre-#3267 design advanced the
    participant regardless.  But because the link is report-scoped *per store*,
    latching an absent link to VALID for one participant would make
    ``CheckRMStateValid`` short-circuit every sibling participant in a shared
    CaseActor store (the rcvcv/rvcv-handoff regression).  So the node advances
    the participant's own record while leaving the absent link unpersisted.
    This fixture omits the ``report_case_link`` fixture: no link exists, but the
    case + participant do.
    """
    from vultron.core.models.participant_status import (
        participant_status_rm_state,
    )

    # Precondition: no link in the store.
    link_id = VultronReportCaseLink.build_id(report.id_)
    assert not isinstance(
        bt_scenario.dl.read(link_id), VultronReportCaseLink
    ), (
        "test setup error: a ReportCaseLink was seeded despite omitting the fixture"
    )

    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id=case_with_participant.id_,
    )
    bt_scenario.assert_success(result)

    # The participant's own record advanced to RM.VALID.
    participant_id = case_with_participant.actor_participant_index[actor.id_]
    participant = bt_scenario.dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    assert (
        participant_status_rm_state(participant.participant_status) == RM.VALID
    )

    # The absent report-scoped link was NOT latched to VALID — otherwise it
    # would short-circuit sibling participants' validate in a shared store.
    link = bt_scenario.dl.read(link_id)
    assert not (
        isinstance(link, VultronReportCaseLink) and link.rm_state == RM.VALID
    ), "an absent report link must not be latched to VALID (issue #3283)"


@pytest.mark.spec("BT-03-004")
def test_two_participants_one_report_both_reach_valid_in_shared_store(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
) -> None:
    """rcvcv-in-miniature: two participants on one report both reach RM.VALID.

    Issue #3283 / #3266.  The CaseActor's store holds every participant of the
    one report but only one report-scoped ``ReportCaseLink``.  If the first
    participant's validate latches that shared link to VALID, ``CheckRMStateValid``
    short-circuits the second participant's validate and it never advances — the
    rcvcv/rvcv-handoff regression.  With no link pre-seeded, advancing participant
    A must leave the shared link unlatched so participant B still advances.
    """
    from vultron.core.models.participant_status import (
        participant_status_rm_state,
    )

    case = case_with_participant
    actor_a = actor.id_  # already a participant at RECEIVED (the fixture)
    actor_b = "https://example.org/actors/second-participant"
    participant_b = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/second",
        attributed_to=actor_b,
        context=case.id_,
        case_roles=[CVDRole.VENDOR],
    )
    advance_participant_rm(participant_b, RM.RECEIVED, actor_b, case.id_)
    case.add_participant(participant_b)
    bt_scenario.dl.create(participant_b)
    bt_scenario.dl.save(case)

    # No ReportCaseLink in the shared store (the CaseActor never received Offer).
    link_id = VultronReportCaseLink.build_id(report.id_)
    assert not isinstance(bt_scenario.dl.read(link_id), VultronReportCaseLink)

    # Participant A validates first.
    bt_scenario.assert_success(
        bt_scenario.run(
            with_act_keys(
                TransitionRMtoValid(
                    offer_id=offer.id_, sender_actor_id=actor_a
                ),
                {REPORT_ID: report.id_},
            ),
            actor_id=actor_a,
            case_id=case.id_,
        )
    )
    # The idempotency gate must NOT report the report valid yet — otherwise B
    # would be short-circuited.
    bt_scenario.assert_failure(
        bt_scenario.run(
            with_act_keys(
                CheckRMStateValid(sender_actor_id=actor_b),
                {REPORT_ID: report.id_},
            ),
            actor_id=actor_a,
        )
    )
    # Participant B validates and also advances.
    bt_scenario.assert_success(
        bt_scenario.run(
            with_act_keys(
                TransitionRMtoValid(
                    offer_id=offer.id_, sender_actor_id=actor_b
                ),
                {REPORT_ID: report.id_},
            ),
            actor_id=actor_a,
            case_id=case.id_,
        )
    )

    pa = bt_scenario.dl.read(case.actor_participant_index[actor_a])
    pb = bt_scenario.dl.read(case.actor_participant_index[actor_b])
    assert isinstance(pa, CaseParticipant)
    assert isinstance(pb, CaseParticipant)
    assert participant_status_rm_state(pa.participant_status) == RM.VALID
    assert participant_status_rm_state(pb.participant_status) == RM.VALID


# ---------------------------------------------------------------------------
# A store fault is the receiver's own (BTND-09-004)
# ---------------------------------------------------------------------------


def _fail_link_saves(
    monkeypatch: pytest.MonkeyPatch, bt_scenario: BTTestScenario
) -> None:
    """Make every save of a ``VultronReportCaseLink`` hit a store fault.

    Patched on the class: the node reads the store through the act's view of
    it, not the scenario's instance.
    """
    store_cls = type(bt_scenario.dl)
    real_save = store_cls.save

    def save(
        self_dl: SqliteDataLayer,
        obj: PersistableModel,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        if isinstance(obj, VultronReportCaseLink):
            raise OperationalError(
                "UPDATE", {}, Exception("database is locked")
            )
        return real_save(self_dl, obj, *args, **kwargs)

    monkeypatch.setattr(store_cls, "save", save)


@pytest.mark.spec("BTND-09-004")
def test_transition_rm_to_valid_store_fault_is_internal(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A link save fault leaves the tree as internal, never a plain FAILURE."""
    _fail_link_saves(monkeypatch, bt_scenario)

    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id=case_with_participant.id_,
    )

    assert result.internal_error is True
    assert "database is locked" in result.feedback_message


@pytest.mark.spec("BTND-09-004")
@pytest.mark.spec("BT-25-001")
def test_transition_rm_to_valid_writer_crash_is_the_acts_internal_error(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crash in the composed participant writer is the act's internal error.

    The writer is a child of the node's own subtree, not a nested run, so
    its error leaves the act's one tree rather than becoming the node's bare
    ``FAILURE`` (BTND-09-004, ADR-0223, ADR-0207).  The link is not latched.
    """
    node = TransitionRMtoValid(offer_id=offer.id_, sender_actor_id=actor.id_)
    assert node._status_node in list(node.iterate())

    def crash() -> Status:
        raise RuntimeError("store is gone")

    monkeypatch.setattr(node._status_node, "update", crash)

    result = bt_scenario.run(
        with_act_keys(node, {REPORT_ID: report.id_}),
        actor_id=actor.id_,
        case_id=case_with_participant.id_,
    )

    assert result.internal_error is True
    assert "store is gone" in result.feedback_message
    link = bt_scenario.dl.read(VultronReportCaseLink.build_id(report.id_))
    assert isinstance(link, VultronReportCaseLink)
    assert link.rm_state != RM.VALID


@pytest.mark.spec("RSH-08-002")
def test_transition_rm_to_valid_records_a_restated_valid_once(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
) -> None:
    """A second run on a participant already at VALID appends no rung.

    With no link in the store the link check cannot short-circuit, so the
    already-recorded guard is what skips the write (RSH-08-002).
    """

    def run() -> None:
        bt_scenario.assert_success(
            bt_scenario.run(
                with_act_keys(
                    TransitionRMtoValid(
                        offer_id=offer.id_, sender_actor_id=actor.id_
                    ),
                    {REPORT_ID: report.id_},
                ),
                actor_id=actor.id_,
                case_id=case_with_participant.id_,
            )
        )

    def rungs() -> int:
        participant = bt_scenario.dl.read(
            case_with_participant.actor_participant_index[actor.id_]
        )
        assert isinstance(participant, CaseParticipant)
        return len(participant.participant_statuses)

    run()
    after_first = rungs()

    run()

    assert rungs() == after_first


@pytest.mark.spec("RSH-08-006")
def test_transition_rm_to_valid_check_only_needs_a_sender(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    case_with_participant: VulnerabilityCase,
    report_case_link: VultronReportCaseLink,
) -> None:
    """The trigger side checks the named sender's move; no sender fails it."""
    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoValid(offer_id=offer.id_, record_participant=False),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
        case_id=case_with_participant.id_,
    )

    bt_scenario.assert_failure(result)
    assert "no sender_actor_id" in result.feedback_message


@pytest.mark.spec("BTND-09-004")
def test_transition_rm_to_invalid_store_fault_is_internal(
    bt_scenario: BTTestScenario,
    actor: VultronService,
    report: VulnerabilityReport,
    offer: VultronOffer,
    report_case_link: VultronReportCaseLink,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A report-phase link save fault leaves the tree as internal."""
    _fail_link_saves(monkeypatch, bt_scenario)

    result = bt_scenario.run(
        with_act_keys(
            TransitionRMtoInvalid(
                offer_id=offer.id_, sender_actor_id=actor.id_
            ),
            {REPORT_ID: report.id_},
        ),
        actor_id=actor.id_,
    )

    assert result.internal_error is True
    assert "database is locked" in result.feedback_message
