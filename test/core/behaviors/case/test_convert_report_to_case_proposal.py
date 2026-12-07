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
"""The receiver's conversion and marking nodes fail on what they lack.

``ConvertReportToCaseProposalNode`` fails, and so nothing is sent, when the
CaseActor service is not configured or the report is not held
(CP-01-026).
"""

from collections.abc import Iterator, Sequence
from unittest.mock import patch

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.config.app import reload_config
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import REPORT_ID
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes import (
    ConvertReportToCaseProposalNode,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_claims import ClaimsReading

_URL_ENV = "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL"


@pytest.fixture
def case_actor_url(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv(_URL_ENV, "http://case-actor:7999/api/v2")
    reload_config()
    yield
    monkeypatch.undo()
    reload_config()


def _convert(
    bridge: BTBridge,
    actor_id: str,
    report_id: str,
    readings: Sequence[ClaimsReading] = (),
) -> tuple[BTExecutionResult, ConvertReportToCaseProposalNode]:
    node = ConvertReportToCaseProposalNode(readings=readings)
    result = run_tree(
        bridge,
        tree=with_act_keys(node, {REPORT_ID: report_id}),
        actor_id=actor_id,
    )
    return result, node


@pytest.mark.spec("CP-04-005")
def test_no_case_actor_service_is_a_fault(
    monkeypatch: pytest.MonkeyPatch,
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    actor: VultronService,
    report: VulnerabilityReport,
) -> None:
    monkeypatch.delenv(_URL_ENV, raising=False)
    reload_config()
    try:
        result, node = _convert(bridge, actor.id_, report.id_)
    finally:
        monkeypatch.undo()
        reload_config()

    assert result.status is Status.FAILURE
    assert "case_actor_service_url" in node.feedback_message


@pytest.mark.spec("CP-01-004")
def test_a_report_not_held_is_a_fault(
    case_actor_url: None, bridge: BTBridge, actor: VultronService
) -> None:
    result, _node = _convert(
        bridge, actor.id_, "https://example.org/reports/not-held"
    )

    # An earlier node of the received run stores the report, so a missing
    # one is this actor's own fault: internal, not a refusal (#6922).
    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "VultronOwnRecordMissingError" in (result.feedback_message or "")


_CONVERT = (
    "vultron.core.behaviors.case.nodes.proposal.case_proposal_from_report"
)


@pytest.mark.spec("BTND-09-004")
def test_a_report_that_makes_no_valid_proposal_is_refused(
    case_actor_url: None,
    bridge: BTBridge,
    actor: VultronService,
    report: VulnerabilityReport,
) -> None:
    """The model's own validation refusing the proposal is a refusal."""
    from vultron.core.models.case_proposal import CaseProposal

    def _invalid(*_args: object, **_kwargs: object) -> CaseProposal:
        return CaseProposal.model_validate({})

    with patch(_CONVERT, side_effect=_invalid):
        result, node = _convert(bridge, actor.id_, report.id_)

    assert result.status is Status.FAILURE
    assert result.internal_error is False
    assert "CP-01-004" in node.feedback_message


@pytest.mark.spec("BTND-09-004")
def test_a_bug_converting_the_report_leaves_the_tree(
    case_actor_url: None,
    bridge: BTBridge,
    actor: VultronService,
    report: VulnerabilityReport,
) -> None:
    """A bare ``ValueError`` is our own bug, never the report's refusal."""
    with patch(_CONVERT, side_effect=ValueError("an invariant broke")):
        result, _node = _convert(bridge, actor.id_, report.id_)

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "an invariant broke" in (result.feedback_message or "")
