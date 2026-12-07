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

"""The CASE_MANAGER's own consent row at the proposal commit (EP-09-024, #4180).

The relay never invites the manager, so a manager that is also a stakeholder
writes its own row when it adjudicates a proposal: ``AGREED`` or
``DECLINED`` by its policy call-out, nothing when it is the proposer (the
proposal already recorded it, ADR-0093), the case owner (EP-09-005), or a bare
container with no stake.
"""

from types import SimpleNamespace
from typing import cast

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.call_out import no as call_out_no
from test.support.embargo_register import propose
from test.support.future_dates import days_from_now
from test.support.ledger import (
    committed_semantic_types,
    fail_commits,
    ledger_entries,
)
from test.support.objects import make
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.call_out.bundles.embargo import (
    EmbargoCallOutBundle,
)
from vultron.core.behaviors.embargo.nodes.manager_consent import (
    record_manager_embargo_consent_tree,
)
from vultron.core.behaviors.sync import commit_tree
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

CASE_ID = "https://example.org/cases/manager-consent"
EMBARGO_ID = f"{CASE_ID}/embargo_events/proposed"
MANAGER = "https://example.org/actors/mc-manager"
PROPOSER = "https://example.org/actors/mc-proposer"
OWNER = "https://example.org/actors/mc-owner"
PROPOSAL_ID = f"{CASE_ID}/proposals/the-proposal"


def _declining_bundle() -> EmbargoCallOutBundle:
    return EmbargoCallOutBundle(evaluate_embargo_proposal_factory=call_out_no)


def _seed(
    scenario: BTTestScenario,
    manager_roles: list[CVDRole],
    *,
    owner: str = OWNER,
) -> None:
    records = [
        make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/{actor.rsplit('/', 1)[-1]}",
            attributed_to=actor,
            context=CASE_ID,
            case_roles=roles,
        )
        for actor, roles in (
            (MANAGER, manager_roles),
            (PROPOSER, [CVDRole.VENDOR]),
            (OWNER, [CVDRole.CASE_OWNER]),
        )
    ]
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Manager consent",
        attributed_to=owner,
        case_participants=[p.id_ for p in records],
        actor_participant_index={
            cast(str, p.attributed_to): p.id_ for p in records
        },
    )
    propose(case, EMBARGO_ID)
    for record in records:
        # The row the proposal wrote for every participant (ADR-0122).
        record.write_uninvited_rows([EMBARGO_ID])
    embargo = make(
        as_EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(30),
    )
    scenario.seed(*records, case, embargo)


def _managers_row(scenario: BTTestScenario) -> EmbargoConsentState:
    case = cast(VulnerabilityCase, scenario.dl.read(CASE_ID))
    participant = scenario.dl.read(case.actor_participant_index[MANAGER])
    assert isinstance(participant, CaseParticipant)
    return participant.consent_for(EMBARGO_ID)


def _run(
    scenario: BTTestScenario,
    proposer_id: str = PROPOSER,
    call_out: EmbargoCallOutBundle | None = None,
    received: object = None,
) -> BTExecutionResult:
    kwargs = {"call_out": call_out} if call_out is not None else {}
    return scenario.run(
        record_manager_embargo_consent_tree(
            case_id=CASE_ID,
            embargo_id=EMBARGO_ID,
            cause_id=PROPOSAL_ID,
            **kwargs,
        ),
        embargo_proposer_id=proposer_id,
        activity=received,
    )


@pytest.mark.executes_as(MANAGER)
@pytest.mark.spec("EP-09-002")
@pytest.mark.spec("EP-09-024")
class TestManagerConsentAtCommit:
    def test_a_stakeholder_manager_accepts_by_default_policy(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        assert _run(bt_scenario).status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.AGREED

    def test_a_coordinator_manager_with_a_stake_is_covered(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed(
            bt_scenario,
            [CVDRole.CASE_MANAGER, CVDRole.COORDINATOR, CVDRole.DEPLOYER],
        )
        assert _run(bt_scenario).status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.AGREED

    def test_a_declining_policy_records_declined(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        result = _run(bt_scenario, call_out=_declining_bundle())
        assert result.status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.DECLINED

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.parametrize("agree", [True, False], ids=["agree", "decline"])
    def test_the_policy_answer_is_committed_as_its_own_entry(
        self, bt_scenario: BTTestScenario, agree: bool
    ) -> None:
        """A decision from local policy is its own CASE_MANAGER entry (#4715)."""
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        before = committed_semantic_types(bt_scenario.dl, CASE_ID)
        call_out = None if agree else _declining_bundle()

        assert _run(bt_scenario, call_out=call_out).status == Status.SUCCESS

        after = committed_semantic_types(bt_scenario.dl, CASE_ID)
        assert after[len(before) :] == [UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE]

    @pytest.mark.spec("RF-08-005")
    @pytest.mark.spec("CM-24-023")
    def test_the_policy_answer_names_the_received_proposal(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The manager's row follows the received proposal (ADR-0204)."""
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        received = SimpleNamespace(activity_id=PROPOSAL_ID, actor_id=PROPOSER)

        assert _run(bt_scenario, received=received).status == Status.SUCCESS

        (row,) = [
            e
            for e in ledger_entries(bt_scenario.dl, CASE_ID)
            if e.semantic_type == UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE
        ]
        assert row.payload_snapshot["inReplyTo"] == PROPOSAL_ID

    def test_a_policy_answer_whose_commit_fails_writes_no_row(
        self, bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No row moves without its entry (CLP-07-013)."""
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        fail_commits(monkeypatch, commit_tree)

        result = _run(bt_scenario)

        assert result.status == Status.FAILURE
        assert result.internal_error
        assert _managers_row(bt_scenario) == EmbargoConsentState.UNINVITED

    def test_a_bare_container_manager_writes_nothing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.COORDINATOR])
        assert _run(bt_scenario).status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.UNINVITED

    def test_the_owner_manager_is_left_to_its_owner_decision(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed(
            bt_scenario,
            [CVDRole.CASE_MANAGER, CVDRole.VENDOR],
            owner=MANAGER,
        )
        assert _run(bt_scenario).status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.UNINVITED

    def test_the_proposer_manager_is_not_written_here(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """Its AGREE comes from the proposal (ADR-0093); this leaf adds none."""
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        result = _run(
            bt_scenario, proposer_id=MANAGER, call_out=_declining_bundle()
        )
        assert result.status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.UNINVITED

    def test_an_existing_row_is_left_alone(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        assert _run(bt_scenario).status == Status.SUCCESS
        # A redelivered proposal: the policy now says no, the row stays.
        result = _run(bt_scenario, call_out=_declining_bundle())
        assert result.status == Status.SUCCESS
        assert _managers_row(bt_scenario) == EmbargoConsentState.AGREED

    @pytest.mark.spec("CM-24-002")
    def test_an_unpublished_proposer_is_a_wiring_fault_not_no_stake(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The stake guard sits under an Inverter, so a missing proposer must
        surface as an internal error, never read as "no stake"."""
        _seed(bt_scenario, [CVDRole.CASE_MANAGER, CVDRole.VENDOR])
        result = bt_scenario.run(
            record_manager_embargo_consent_tree(
                case_id=CASE_ID, embargo_id=EMBARGO_ID, cause_id=PROPOSAL_ID
            )
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert _managers_row(bt_scenario) == EmbargoConsentState.UNINVITED
