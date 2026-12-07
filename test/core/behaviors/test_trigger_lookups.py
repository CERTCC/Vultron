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
"""The lookups a trigger tree runs first (BT-25-009).

Each lookup finds a value the trigger's request names by id, or records the
trigger's own not-found or refused error in ``result_out["error"]`` and
fails, so the use case raises what it raised when it read the store before
the run.
"""

import logging

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe, BTTestScenario
from test.support.act_runner import run_tree
from test.support.case_manager import (
    CASE_MANAGER_ID,
    make_case_with_case_manager,
)
from test.support.objects import authored_at, make
from test.support.received import archive_received, case_stub
from vultron.core.behaviors.act_inputs import tree_inputs
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    INVITE_ID,
    OBJECT_ID,
    OFFER_ID,
    REPORT_ID,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.content_offer_lookups import (
    RequireAdmissibleContentOfferNode,
)
from vultron.core.behaviors.report.nodes.offer_lookup import (
    FindOfferedReportNode,
)
from vultron.core.behaviors.trigger_lookups import (
    RecordExecutingActorRMStateNode,
    RequireCaseManagerNode,
    RequireExecutingActorNode,
    RequireExecutingActorRoleNode,
    RequireHeldCaseInviteNode,
    RequireStoredObjectNode,
    RequireStoredReportNode,
    RequireTriggerCaseNode,
    with_trigger_lookups,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report import VulnerabilityReport
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronNotFoundError,
    VultronValidationError,
    VultronWiringError,
)
from vultron.wire.as2.factories import rm_invite_to_case_activity

ACTOR_ID = "https://example.org/actors/vendor"
OTHER_ID = "https://example.org/actors/other"


@pytest.fixture
def actor(bt_scenario: BTTestScenario) -> VultronService:
    vendor = make(VultronService, id_=ACTOR_ID, name="Vendor")
    bt_scenario.seed(vendor)
    return vendor


@pytest.fixture
def report(bt_scenario: BTTestScenario) -> VulnerabilityReport:
    stored = make(VulnerabilityReport, name="R1", content="c")
    bt_scenario.seed(stored)
    return stored


@pytest.fixture
def case(bt_scenario: BTTestScenario) -> VulnerabilityCase:
    stored = make(VulnerabilityCase, name="Case", attributed_to=ACTOR_ID)
    bt_scenario.seed(stored)
    return stored


def _offer_record(
    report_id: str, to: list[str] | None = None
) -> VultronOfferRecord:
    return VultronOfferRecord(
        offer_id="https://example.org/offers/o-1",
        report_id=report_id,
        offer_actor_id=OTHER_ID,
        offer_to=to if to is not None else [ACTOR_ID],
    )


# ---------------------------------------------------------------------------
# The executing actor and the case
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
def test_executing_actor_found(
    bt_scenario: BTTestScenario, actor: VultronService
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireExecutingActorNode(out))
    bt_scenario.assert_success(result)
    assert "error" not in out


@pytest.mark.spec("BT-25-009")
def test_unknown_executing_actor_is_not_found(
    bt_scenario: BTTestScenario,
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireExecutingActorNode(out))
    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronNotFoundError)
    assert "Actor" in str(error)
    assert ACTOR_ID in str(error)


@pytest.mark.spec("BT-25-009")
def test_case_found(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireTriggerCaseNode(out), case_id=case.id_)
    bt_scenario.assert_success(result)
    assert "error" not in out


@pytest.mark.spec("BT-25-009")
def test_unknown_case_is_not_found(bt_scenario: BTTestScenario) -> None:
    out: dict[str, object] = {}
    missing = "https://example.org/cases/missing"
    result = bt_scenario.run(RequireTriggerCaseNode(out), case_id=missing)
    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronNotFoundError)
    assert "VulnerabilityCase" in str(error)
    assert missing in str(error)


@pytest.mark.spec("PCR-08-011")
def test_a_case_naming_its_case_manager_passes(
    bt_scenario: BTTestScenario,
) -> None:
    managed = make_case_with_case_manager(bt_scenario.dl, CASE_MANAGER_ID)
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireCaseManagerNode(out), case_id=managed.id_)
    bt_scenario.assert_success(result)
    assert "error" not in out


@pytest.mark.spec("PCR-08-011")
def test_a_held_case_naming_no_case_manager_is_internal(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    """Our own case breaks CM-02-014: an internal error, not the client's
    404, and no refusal recorded for the trigger to re-raise (#6922)."""
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireCaseManagerNode(out), case_id=case.id_)
    bt_scenario.assert_failure(
        result, reason="VultronOwnStateError", allow_internal=True
    )
    assert result.internal_error is True
    assert case.id_ in (result.feedback_message or "")
    assert "error" not in out


def test_a_case_gone_since_the_case_lookup_is_a_failure_not_a_refusal(
    bt_scenario: BTTestScenario,
) -> None:
    """A Regime 1 anomaly (ADR-0087): the node fails on the missing case and
    records no ``error``, so it is never a not-found refusal."""
    gone = "https://example.org/cases/gone"
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireCaseManagerNode(out), case_id=gone)
    bt_scenario.assert_failure(
        result, reason=f"case '{gone}' not found in DataLayer"
    )
    assert "error" not in out


@pytest.mark.spec("BT-25-009")
@pytest.mark.executes_as(CASE_MANAGER_ID)
def test_an_actor_holding_the_role_passes(
    bt_scenario: BTTestScenario,
) -> None:
    managed = make_case_with_case_manager(bt_scenario.dl, CASE_MANAGER_ID)
    out: dict[str, object] = {}
    node = RequireExecutingActorRoleNode(CVDRole.CASE_MANAGER, "why", out)

    result = bt_scenario.run(node, case_id=managed.id_)

    bt_scenario.assert_success(result)
    assert "error" not in out


@pytest.mark.spec("BT-25-009")
def test_an_actor_without_the_role_is_refused_with_the_reason(
    bt_scenario: BTTestScenario,
) -> None:
    managed = make_case_with_case_manager(bt_scenario.dl, CASE_MANAGER_ID)
    out: dict[str, object] = {}
    node = RequireExecutingActorRoleNode(
        CVDRole.CASE_MANAGER, "only it decides (CM-34-004)", out
    )

    result = bt_scenario.run(node, case_id=managed.id_)

    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronValidationError)
    assert str(error) == (
        f"'{ACTOR_ID}' is not the CASE_MANAGER of case '{managed.id_}':"
        " only it decides (CM-34-004)"
    )


def test_a_lookup_that_reads_no_trigger_port_has_none() -> None:
    """Only a lookup declaring the port reads through it."""
    with pytest.raises(VultronWiringError, match="not available"):
        RequireExecutingActorNode({})._trigger_port()


def test_a_lookup_that_reads_the_trigger_port_needs_one_in_the_run(
    bt_scenario: BTTestScenario,
) -> None:
    """A run with no port is a wiring fault, never the client's refusal."""
    managed = make_case_with_case_manager(bt_scenario.dl, CASE_MANAGER_ID)
    out: dict[str, object] = {}
    portless = BTBridge(datalayer=bt_scenario.dl)

    result = run_tree(
        portless,
        tree=with_act_keys(
            RequireAdmissibleContentOfferNode(out),
            {CASE_ID: managed.id_, OFFER_ID: f"{managed.id_}/offers/o-1"},
        ),
        actor_id=bt_scenario.actor_id,
    )

    assert result.status == Status.FAILURE
    assert result.internal_error
    assert "not available" in result.feedback_message
    assert "error" not in out


def test_case_lookup_declares_no_seeded_case_key() -> None:
    """The case key is seeded per node, never by the runner (BT-25-011)."""
    assert tree_inputs(RequireTriggerCaseNode({})).sources == {}


# ---------------------------------------------------------------------------
# Stored objects and reports
# ---------------------------------------------------------------------------


def test_stored_lookups_declare_their_key_seeded() -> None:
    """Each stored-object lookup is seeded its key from the request."""
    assert RequireStoredObjectNode.SEEDED == (OBJECT_ID,)
    assert RequireStoredReportNode.SEEDED == (REPORT_ID,)
    assert OBJECT_ID.name in RequireStoredObjectNode.INPUT_PORTS
    assert REPORT_ID.name in RequireStoredReportNode.INPUT_PORTS


@pytest.mark.spec("BT-25-009")
def test_stored_object_found(
    bt_scenario: BTTestScenario, report: VulnerabilityReport
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireStoredObjectNode(out), object_id=report.id_
    )
    bt_scenario.assert_success(result)


@pytest.mark.spec("BT-25-009")
def test_unknown_stored_object_is_not_found(
    bt_scenario: BTTestScenario,
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireStoredObjectNode(out), object_id="https://example.org/x"
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronNotFoundError)
    assert "AS2Object" in str(out["error"])


@pytest.mark.spec("BT-25-009")
def test_stored_report_found(
    bt_scenario: BTTestScenario, report: VulnerabilityReport
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireStoredReportNode(out), report_id=report.id_
    )
    bt_scenario.assert_success(result)


@pytest.mark.spec("BT-25-009")
def test_unknown_report_is_not_found(bt_scenario: BTTestScenario) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireStoredReportNode(out), report_id="https://example.org/x"
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronNotFoundError)
    assert "VulnerabilityReport" in str(out["error"])


@pytest.mark.spec("BT-25-009")
def test_a_case_named_as_the_report_is_refused(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(RequireStoredReportNode(out), report_id=case.id_)
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "is not a VulnerabilityReport" in str(out["error"])


# ---------------------------------------------------------------------------
# TriggerLookupNode: ports come from the class keys alone
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# A received case Invite
# ---------------------------------------------------------------------------


def test_held_invite_lookup_declares_its_key_seeded() -> None:
    assert RequireHeldCaseInviteNode.SEEDED == (INVITE_ID,)
    assert INVITE_ID.name in RequireHeldCaseInviteNode.INPUT_PORTS


@pytest.mark.spec("BT-25-009")
def test_held_invite_found(
    bt_scenario: BTTestScenario, actor: VultronService
) -> None:
    invite = rm_invite_to_case_activity(
        actor,
        case=case_stub("https://example.org/cases/c-1"),
        actor=OTHER_ID,
        to=[ACTOR_ID],
        at=authored_at(),
    )
    archive_received(bt_scenario.dl, invite)
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireHeldCaseInviteNode(out), invite_id=invite.id_
    )
    bt_scenario.assert_success(result)
    assert "error" not in out


@pytest.mark.spec("BT-25-009")
def test_an_invite_never_received_is_not_found(
    bt_scenario: BTTestScenario,
) -> None:
    out: dict[str, object] = {}
    missing = "https://example.org/activities/no-such-invite"
    result = bt_scenario.run(RequireHeldCaseInviteNode(out), invite_id=missing)
    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronNotFoundError)
    assert "RmInviteToCaseActivity" in str(error)
    assert missing in str(error)


@pytest.mark.spec("BTND-03-010")
def test_a_lookup_declaring_its_own_ports_is_refused() -> None:
    """Its ports would be replaced by the keys' without a word."""
    from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
    from vultron.core.behaviors.trigger_lookups import TriggerLookupNode

    with pytest.raises(TypeError, match="INPUT_PORTS"):

        class _OwnPorts(TriggerLookupNode):
            INPUT_PORTS = dict(DataLayerConditionWithPorts.INPUT_PORTS)


@pytest.mark.spec("BTND-03-010")
def test_a_lookup_seeding_a_key_it_does_not_read_is_refused() -> None:
    """A seeded key with no port would be seeded and never read."""
    from vultron.core.behaviors.trigger_lookups import TriggerLookupNode

    with pytest.raises(TypeError, match="does not read"):

        class _SeedsUnread(TriggerLookupNode):
            SEEDED = (OBJECT_ID,)


# ---------------------------------------------------------------------------
# The executing actor's RM state before the act
# ---------------------------------------------------------------------------


@pytest.mark.spec("SL-04-006")
def test_rm_state_is_start_for_a_non_participant(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RecordExecutingActorRMStateNode(out), case_id=case.id_
    )
    bt_scenario.assert_success(result)
    assert out[RecordExecutingActorRMStateNode.RESULT_KEY] is RM.START


@pytest.mark.spec("SL-04-006")
def test_rm_state_is_the_participants_latest(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    participant = make(
        CaseParticipant,
        attributed_to=ACTOR_ID,
        context=case.id_,
        participant_statuses=[
            make(
                ParticipantStatus,
                attributed_to=ACTOR_ID,
                context=case.id_,
                rm=RmDimension(state=RM.RECEIVED),
            )
        ],
    )
    case.case_participants.append(participant.id_)
    case.actor_participant_index[ACTOR_ID] = participant.id_
    bt_scenario.dl.save(case)
    bt_scenario.seed(participant)
    out: dict[str, object] = {}

    result = bt_scenario.run(
        RecordExecutingActorRMStateNode(out), case_id=case.id_
    )

    bt_scenario.assert_success(result)
    assert out[RecordExecutingActorRMStateNode.RESULT_KEY] is RM.RECEIVED


@pytest.mark.spec("SL-03-001")
def test_rm_state_refuses_a_diverged_participant_index(
    bt_scenario: BTTestScenario,
    case: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An index naming a participant the list lacks is refused, not read.

    A store record that contradicts itself is a fault, logged at WARNING.
    """
    case.actor_participant_index[ACTOR_ID] = "https://example.org/p/ghost"
    bt_scenario.dl.save(case)
    out: dict[str, object] = {}

    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(
            RecordExecutingActorRMStateNode(out), case_id=case.id_
        )

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert _warnings_of(caplog, "RecordExecutingActorRMStateNode") == 1


@pytest.mark.spec("SL-03-003")
def test_a_lookup_miss_logs_its_facts_at_debug(
    bt_scenario: BTTestScenario, caplog: pytest.LogCaptureFixture
) -> None:
    """A miss is the client's request refused, never a WARNING fault."""
    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(RequireExecutingActorNode({}))

    bt_scenario.assert_failure(result)
    assert _warnings_of(caplog, "RequireExecutingActorNode") == 0
    assert _debug_lines_of(caplog, "RequireExecutingActorNode", "not found")


def _debug_lines_of(
    caplog: pytest.LogCaptureFixture, node_class: str, text: str
) -> list[logging.LogRecord]:
    """*node_class*'s DEBUG lines that carry *text*."""
    return [
        record
        for record in caplog.records
        if record.name.endswith(f".{node_class}")
        and record.levelno == logging.DEBUG
        and text in record.getMessage()
    ]


def _warnings_of(caplog: pytest.LogCaptureFixture, node_class: str) -> int:
    """How many WARNING-or-above lines *node_class*'s logger wrote."""
    return sum(
        1
        for record in caplog.records
        if record.name.endswith(f".{node_class}")
        and record.levelno >= logging.WARNING
    )


# ---------------------------------------------------------------------------
# with_trigger_lookups
# ---------------------------------------------------------------------------


def test_no_lookups_leaves_the_tree_as_built() -> None:
    tree = py_trees.behaviours.Success(name="Tree")
    assert with_trigger_lookups(tree, []) is tree


@pytest.mark.spec("BT-25-009")
def test_the_tree_runs_only_after_every_lookup_found_its_value(
    bt_scenario: BTTestScenario,
) -> None:
    """A miss fails the run before the trigger's own tree ticks."""
    out: dict[str, object] = {}
    tree = py_trees.behaviours.Success(name="Tree")
    wrapped = with_trigger_lookups(tree, [RequireExecutingActorNode(out)])

    result = bt_scenario.run(wrapped)

    bt_scenario.assert_failure(result)
    assert tree.status == Status.INVALID
    assert isinstance(out["error"], VultronNotFoundError)


def test_the_lookups_run_in_order_ahead_of_the_tree(
    bt_scenario: BTTestScenario, actor: VultronService
) -> None:
    tree = py_trees.behaviours.Success(name="Tree")
    first = RequireExecutingActorNode({})
    wrapped = with_trigger_lookups(tree, [first])

    result = bt_scenario.run(wrapped)

    bt_scenario.assert_success(result)
    assert list(wrapped.children) == [first, tree]
    assert tree.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# The report a report trigger's Offer carries
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
@pytest.mark.spec("BTND-01-008")
def test_offered_report_is_published(
    bt_scenario: BTTestScenario, report: VulnerabilityReport
) -> None:
    record = _offer_record(report.id_)
    bt_scenario.seed(record)
    probed, probe = BlackboardKeyProbe.after(
        FindOfferedReportNode("ack-report", {}), REPORT_ID.name
    )

    result = bt_scenario.run(probed, offer_id=record.offer_id)

    bt_scenario.assert_success(result)
    assert probe.value == report.id_


def test_offered_report_lookup_declares_offer_in_report_out() -> None:
    sources = tree_inputs(FindOfferedReportNode("ack-report", {})).sources
    assert set(sources) == {OFFER_ID, REPORT_ID}


@pytest.mark.spec("BT-25-009")
def test_an_offer_with_no_record_is_not_found(
    bt_scenario: BTTestScenario, caplog: pytest.LogCaptureFixture
) -> None:
    """An Offer this store never received is the client's miss (DEBUG)."""
    out: dict[str, object] = {}
    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(
            FindOfferedReportNode("ack-report", out),
            offer_id="https://example.org/offers/x",
        )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronNotFoundError)
    assert "Offer" in str(out["error"])
    assert _warnings_of(caplog, "FindOfferedReportNode") == 0
    assert _debug_lines_of(caplog, "FindOfferedReportNode", str(out["error"]))


@pytest.mark.spec("BT-25-009")
def test_another_type_under_the_record_id_is_refused(
    bt_scenario: BTTestScenario, caplog: pytest.LogCaptureFixture
) -> None:
    """The record's id is derived, so another type there is a fault."""
    offer_id = "https://example.org/offers/o-1"
    bt_scenario.seed(
        make(
            VulnerabilityReport,
            id_=VultronOfferRecord.build_id(offer_id),
            name="Not a record",
            content="c",
        )
    )
    out: dict[str, object] = {}

    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(
            FindOfferedReportNode("ack-report", out), offer_id=offer_id
        )

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "is not a VultronOfferRecord" in str(out["error"])
    assert _warnings_of(caplog, "FindOfferedReportNode") == 1


@pytest.mark.spec("BT-25-009")
def test_a_record_naming_no_stored_report_is_an_internal_error(
    bt_scenario: BTTestScenario,
) -> None:
    """Our own record naming nothing stored is our fault: internal (#6922)."""
    record = _offer_record("https://example.org/reports/gone")
    bt_scenario.seed(record)
    out: dict[str, object] = {}

    result = bt_scenario.run(
        FindOfferedReportNode("ack-report", out), offer_id=record.offer_id
    )

    bt_scenario.assert_failure(
        result, reason="VultronOwnRecordMissingError", allow_internal=True
    )
    assert "VulnerabilityReport" in result.feedback_message
    assert "error" not in out


def test_a_record_naming_a_non_report_is_refused(
    bt_scenario: BTTestScenario,
    case: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Our own record naming a non-report is a fault, logged at WARNING."""
    record = _offer_record(case.id_)
    bt_scenario.seed(record)
    out: dict[str, object] = {}

    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(
            FindOfferedReportNode("ack-report", out), offer_id=record.offer_id
        )

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "is not a VulnerabilityReport" in str(out["error"])
    assert _warnings_of(caplog, "FindOfferedReportNode") == 1


@pytest.mark.spec("CM-11-020")
def test_an_actor_the_offer_was_sent_to_may_answer_it(
    bt_scenario: BTTestScenario, report: VulnerabilityReport
) -> None:
    record = _offer_record(report.id_)
    bt_scenario.seed(record)
    out: dict[str, object] = {}

    result = bt_scenario.run(
        FindOfferedReportNode("ack-report", out),
        offer_id=record.offer_id,
    )

    bt_scenario.assert_success(result)
    assert "error" not in out


@pytest.mark.spec("CM-11-020")
def test_an_actor_the_offer_was_not_sent_to_is_refused(
    bt_scenario: BTTestScenario,
    report: VulnerabilityReport,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A refusal of the client's request, logged at DEBUG (SL-03-003)."""
    record = _offer_record(report.id_, to=[OTHER_ID])
    bt_scenario.seed(record)
    out: dict[str, object] = {}

    with caplog.at_level(logging.DEBUG, logger="vultron"):
        result = bt_scenario.run(
            FindOfferedReportNode("ack-report", out),
            offer_id=record.offer_id,
        )

    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronValidationError)
    assert "ack-report refused" in str(error)
    assert "full-case Invite" in str(error)
    assert _warnings_of(caplog, "FindOfferedReportNode") == 0
    assert _debug_lines_of(
        caplog, "FindOfferedReportNode", "ack-report refused"
    )


@pytest.mark.spec("CM-11-020")
def test_a_missing_report_fails_before_the_addressee(
    bt_scenario: BTTestScenario,
) -> None:
    """The record and its report are found first, then the addressee."""
    record = _offer_record("https://example.org/reports/gone", to=[OTHER_ID])
    bt_scenario.seed(record)
    out: dict[str, object] = {}

    result = bt_scenario.run(
        FindOfferedReportNode("ack-report", out), offer_id=record.offer_id
    )

    bt_scenario.assert_failure(
        result, reason="VultronOwnRecordMissingError", allow_internal=True
    )
    assert "VulnerabilityReport" in result.feedback_message
