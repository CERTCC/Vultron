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
"""The lookups the suggest-actor and direct-invite triggers run first (BT-25-009).

The use-case tests run them inside their triggers; these run each node
alone, so a declaration or a branch is pinned where it lives.
"""

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.case_manager import (
    CASE_MANAGER_ID,
    make_case_with_case_manager,
)
from test.support.objects import make
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    CSAF_VENDOR_NAMES,
    INVITEE_ID,
    OFFERED_ROLES,
    ORIGINAL_REPORT_CLAIMS_READINGS,
    REPORT_STATEMENTS,
)
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes.invite_trigger_lookups import (
    FindInviteeReportStatementsNode,
    RefuseCaseManagerChosenSummaryNode,
    RefuseOwnerSuggestionNode,
    RequireAskableInviteNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.report import VulnerabilityReport
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant

ACTOR_ID = "https://example.org/actors/vendor"
INVITEE = "https://example.org/actors/invitee"


def _seat(
    bt_scenario: BTTestScenario,
    case: VulnerabilityCase,
    actor_id: str,
    role: CVDRole,
    joined: bool = True,
) -> None:
    """Put *actor_id* on *case*'s roster with *role*, and save the case."""
    record = make(
        as_CaseParticipant,
        attributed_to=actor_id,
        context=case.id_,
        case_roles=[role],
        joined=joined,
    )
    bt_scenario.dl.create(record)
    case.actor_participant_index[actor_id] = record.id_
    case.case_participants.append(record.id_)
    bt_scenario.dl.save(case)


@pytest.fixture
def case(bt_scenario: BTTestScenario) -> VulnerabilityCase:
    return make_case_with_case_manager(bt_scenario.dl)


@pytest.fixture
def owned_case(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> VulnerabilityCase:
    """A case the executing actor owns."""
    _seat(bt_scenario, case, ACTOR_ID, CVDRole.CASE_OWNER)
    return case


# ---------------------------------------------------------------------------
# Declarations (BT-25-007, BT-25-011)
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-011")
def test_the_lookups_declare_their_keys() -> None:
    assert RefuseOwnerSuggestionNode.READS == (CASE_ID,)
    assert RefuseOwnerSuggestionNode.SEEDED == ()
    assert RefuseCaseManagerChosenSummaryNode.READS == (CASE_ID,)
    assert RefuseCaseManagerChosenSummaryNode.SEEDED == ()
    assert RequireAskableInviteNode.SEEDED == (INVITEE_ID,)
    assert FindInviteeReportStatementsNode.SEEDED == (
        INVITEE_ID,
        CSAF_VENDOR_NAMES,
        ORIGINAL_REPORT_CLAIMS_READINGS,
        OFFERED_ROLES,
    )
    assert FindInviteeReportStatementsNode.PUBLISHED == (REPORT_STATEMENTS,)


# ---------------------------------------------------------------------------
# RefuseOwnerSuggestionNode
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-17-007")
def test_the_owners_suggestion_is_refused(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RefuseOwnerSuggestionNode(out), case_id=owned_case.id_
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "is the Case Owner" in str(out["error"])


@pytest.mark.spec("CM-17-007")
def test_a_participants_suggestion_passes(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    _seat(bt_scenario, case, ACTOR_ID, CVDRole.VENDOR)
    out: dict[str, object] = {}
    result = bt_scenario.run(RefuseOwnerSuggestionNode(out), case_id=case.id_)
    bt_scenario.assert_success(result)
    assert "error" not in out


# ---------------------------------------------------------------------------
# RefuseCaseManagerChosenSummaryNode
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-17-020")
def test_the_case_managers_chosen_summary_is_refused(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    _seat(bt_scenario, case, ACTOR_ID, CVDRole.CASE_MANAGER)
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RefuseCaseManagerChosenSummaryNode(out), case_id=case.id_
    )
    bt_scenario.assert_failure(result)
    error = out["error"]
    assert isinstance(error, VultronValidationError)
    assert str(error) == (
        f"'{ACTOR_ID}' is the CASE_MANAGER of case '{case.id_}': its stub"
        " Invite shows the case's own summary, which it sets with"
        " set-stub-summary, not in the Invite request (CM-17-010, CM-17-020)"
    )


@pytest.mark.spec("CM-17-020")
def test_an_owners_chosen_summary_passes(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RefuseCaseManagerChosenSummaryNode(out), case_id=owned_case.id_
    )
    bt_scenario.assert_success(result)
    assert "error" not in out


# ---------------------------------------------------------------------------
# RequireAskableInviteNode
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-17-007")
def test_an_invite_from_a_non_owner_is_refused(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    _seat(bt_scenario, case, ACTOR_ID, CVDRole.VENDOR)
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireAskableInviteNode(out), case_id=case.id_, invitee_id=INVITEE
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "does not hold CASE_OWNER" in str(out["error"])


@pytest.mark.spec("CM-17-015")
@pytest.mark.parametrize("invitee", [ACTOR_ID, CASE_MANAGER_ID])
def test_an_invite_of_the_owner_or_case_manager_is_refused(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase, invitee: str
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireAskableInviteNode(out),
        case_id=owned_case.id_,
        invitee_id=invitee,
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "CM-17-015" in str(out["error"])


@pytest.mark.spec("CM-11-043")
def test_an_invite_of_a_joined_participant_is_refused(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    _seat(bt_scenario, owned_case, INVITEE, CVDRole.VENDOR, joined=True)
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireAskableInviteNode(out),
        case_id=owned_case.id_,
        invitee_id=INVITEE,
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronInvalidStateTransitionError)
    assert "has already joined" in str(out["error"])


@pytest.mark.spec("CM-17-007")
def test_the_owners_invite_of_a_new_actor_passes(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireAskableInviteNode(out),
        case_id=owned_case.id_,
        invitee_id=INVITEE,
    )
    bt_scenario.assert_success(result)
    assert "error" not in out


# ---------------------------------------------------------------------------
# FindInviteeReportStatementsNode
# ---------------------------------------------------------------------------


def _statements_run(
    bt_scenario: BTTestScenario,
    case: VulnerabilityCase,
    names: list[str],
    out: dict[str, object],
) -> tuple[BTExecutionResult, object]:
    return bt_scenario.run_capturing(
        FindInviteeReportStatementsNode(out),
        REPORT_STATEMENTS.name,
        case_id=case.id_,
        invitee_id=INVITEE,
        csaf_vendor_names=names,
        original_report_claims_readings=[],
        offered_roles=[CVDRole.VENDOR],
    )


@pytest.mark.spec("BT-25-009")
def test_no_vendor_name_publishes_no_statements(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result, published = _statements_run(bt_scenario, owned_case, [], out)
    bt_scenario.assert_success(result)
    assert published is None
    assert FindInviteeReportStatementsNode.RESULT_KEY not in out


@pytest.mark.spec("CSAF-02-001")
def test_a_vendor_name_with_no_csaf_report_is_refused(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result, published = _statements_run(bt_scenario, owned_case, ["Acme"], out)
    bt_scenario.assert_failure(result)
    assert published is None
    assert isinstance(out["error"], VultronValidationError)
    assert "carries no CSAF document" in str(out["error"])


@pytest.mark.spec("CSAF-02-011")
def test_an_original_report_with_no_sender_is_refused(
    bt_scenario: BTTestScenario, owned_case: VulnerabilityCase
) -> None:
    """A report that names no sender has no statements to carry."""
    report = make(VulnerabilityReport, name="R1", content="c")
    bt_scenario.dl.create(report)
    owned_case.vulnerability_reports.append(report.id_)
    bt_scenario.dl.save(owned_case)
    out: dict[str, object] = {}

    result, _ = _statements_run(bt_scenario, owned_case, ["Acme"], out)

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "names no sender" in str(out["error"])
