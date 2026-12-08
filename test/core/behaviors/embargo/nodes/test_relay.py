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

"""Relay nodes for an adjudicated embargo proposal (``nodes/relay.py``).

The CASE_MANAGER relays a proposal to every participant except the proposer,
committing each emission and applying the invitee's consent ``INVITE`` where
CM-18-003 allows it (EP-09-002, EP-09-004, ADR-0113).  These tests pin the
leaves: the read-only EM guard, the recipient roster, and the per-recipient
factory → outbox → commit → consent chain — including that a failure anywhere
in that chain fails the node rather than queuing a partial relay (BT-14-001).
"""

from datetime import datetime, timedelta
from typing import cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyWatch, BTTestScenario
from test.support.act_runner import run_tree
from test.support.embargo_register import activate, propose, terminate
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.config.actor import ActorConfig
from vultron.core.behaviors import act_keys
from vultron.core.behaviors.act_key_scope import unscoped, with_act_keys
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.path_branch import OnPaths
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.embargo.nodes.proposal_repeat import (
    EmbargoTermsNotHeldNode,
)
from vultron.core.behaviors.embargo.nodes.proposer_port import (
    EMBARGO_PROPOSER_KEY,
    PublishEmbargoProposerNode,
)
from vultron.core.behaviors.embargo.nodes.relay import (
    EMBARGO_INVITE_SEMANTIC_TYPE,
    CollectEmbargoInviteRecipientsNode,
    EmbargoProposalNotYetRecordedNode,
    EmStateAdmitsProposalNode,
    RelayEmbargoInviteToEachNode,
    case_manager_admits_proposal_guard,
)
from vultron.core.behaviors.embargo.nodes.relay_guards import (
    ProposedEmbargoIsTheCasesNode,
)
from vultron.core.behaviors.helpers import TRIGGER_FACTORY_UNAVAILABLE
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)

CASE_ID = "https://example.org/cases/relay-nodes"
EMBARGO_ID = f"{CASE_ID}/embargo_events/revision"
MANAGER = "https://example.org/actors/relay-manager"
PROPOSER = "https://example.org/actors/relay-proposer"
OTHER_A = "https://example.org/actors/relay-a"
OTHER_B = "https://example.org/actors/relay-b"
ACTIVE_ID = f"{CASE_ID}/embargo_events/active"
OTHER_PROPOSAL_ID = f"{CASE_ID}/embargo_events/other-proposal"
#: The proposer's Invite the relay carries out (CM-24-020).
PROPOSAL_INVITE_ID = "https://example.org/activities/relay-proposal"


def _participant(
    actor_id: str,
    consent: EmbargoConsentState | None = None,
    *,
    signatory: bool = False,
) -> CaseParticipant:
    """A roster record: a row for the relayed embargo (*consent*, ``None`` for
    no answer) and, for a *signatory*, an AGREED row for the embargo in force.

    Every other register entry gets its ``UNINVITED`` row from
    :func:`_seed_case` (ADR-0122)."""
    rows = [
        EmbargoConsent(embargo_id=embargo_id, state=state)
        for embargo_id, state in (
            (EMBARGO_ID, consent),
            (ACTIVE_ID, EmbargoConsentState.AGREED if signatory else None),
        )
        if state is not None
    ]
    return make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}",
        attributed_to=actor_id,
        context=CASE_ID,
        embargo_consents=rows,
        case_roles=(
            [CVDRole.CASE_MANAGER] if actor_id == MANAGER else [CVDRole.VENDOR]
        ),
    )


def _seed_case(
    scenario: BTTestScenario,
    *,
    em_state: EM = EM.ACTIVE,
    participants: dict[str, EmbargoConsentState | None] | None = None,
    signatories: tuple[str, ...] = (),
    relayed: bool = False,
) -> VulnerabilityCase:
    """A case at *em_state* with the manager, the proposer and *participants*.

    *participants* maps an actor to its consent row for the relayed embargo
    (``None`` for ``UNINVITED``); *signatories* also hold an AGREED row for the
    embargo in force, ``ACTIVE_ID`` (so they need EM ``ACTIVE`` or
    ``REVISE``).  With *relayed* the relayed embargo is an open proposal, as
    it is once its proposal is recorded and the relay runs (EP-09-002).
    """
    roster: dict[str, EmbargoConsentState | None] = {
        MANAGER: None,
        PROPOSER: None,
    }
    roster.update(participants or {})
    records = [
        _participant(actor, consent, signatory=actor in signatories)
        for actor, consent in roster.items()
    ]
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Relay nodes",
        attributed_to=MANAGER,
        case_participants=[p.id_ for p in records],
        actor_participant_index={
            cast(str, p.attributed_to): p.id_ for p in records
        },
    )
    embargo = make(
        as_EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(60),
    )
    active = make(
        as_EmbargoEvent,
        id_=ACTIVE_ID,
        context=CASE_ID,
        end_time=days_from_now(30),
    )
    if signatories and em_state not in (EM.ACTIVE, EM.REVISE):
        raise ValueError("signatories need an embargo in force")
    _drive_register_to(case, em_state)
    if relayed:
        propose(case, EMBARGO_ID)
    if case.embargo_register:
        scenario.seed(active)
    for record in records:
        # The rows the proposals wrote (ADR-0122).
        record.write_uninvited_rows(e.id_ for e in case.embargo_register)
    scenario.seed(*records, case, embargo)
    return case


def _drive_register_to(case: VulnerabilityCase, em_state: EM) -> None:
    """Step *case*'s register until its derived EM is *em_state* (ADR-0122).

    ``ACTIVE_ID`` is the embargo in force; an open proposal other than the
    relayed ``EMBARGO_ID`` (``OTHER_PROPOSAL_ID``) makes EM ``PROPOSED`` or,
    beside an active embargo, ``REVISE``; ``EXITED`` terminates ``ACTIVE_ID``.
    """
    if em_state == EM.NONE:
        return
    if em_state == EM.PROPOSED:
        propose(case, OTHER_PROPOSAL_ID)
        return
    activate(case, ACTIVE_ID)
    if em_state == EM.REVISE:
        propose(case, OTHER_PROPOSAL_ID)
    elif em_state == EM.EXITED:
        terminate(case)


def _consent(
    scenario: BTTestScenario, actor_id: str, embargo_id: str = EMBARGO_ID
) -> EmbargoConsentState:
    case = cast(VulnerabilityCase, scenario.dl.read(CASE_ID))
    participant = scenario.dl.read(case.actor_participant_index[actor_id])
    assert isinstance(participant, CaseParticipant)
    return participant.consent_for(embargo_id)


def _queued_invites(scenario: BTTestScenario) -> list[VultronActivity]:
    return [
        a
        for a in (
            cast(VultronActivity, scenario.dl.read(i))
            for i in scenario.dl.outbox_list()
        )
        if a.type_ == "Invite"
    ]


_RECIPIENTS_KEY = "/embargo_invite_recipients"


def _collect_recipients(
    scenario: BTTestScenario, proposer: str
) -> tuple[BTExecutionResult, list[str]]:
    """Run the collect node and read the roster it published.

    The bridge restores the key when the run returns (BT-17-020), so a
    probe in the same run reads it.
    """
    result, recipients = scenario.run_capturing(
        CollectEmbargoInviteRecipientsNode(case_id=CASE_ID),
        _RECIPIENTS_KEY,
        embargo_proposer_id=proposer,
    )
    return result, cast(list[str], recipients)


def _ledger_semantic_types(scenario: BTTestScenario) -> list[str]:
    return [
        cast(CaseLedgerEntry, e).semantic_type
        for e in scenario.dl.list_objects("CaseLedgerEntry")
    ]


class TestEmStateAdmitsProposalNode:
    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.parametrize(
        "em_state", [EM.NONE, EM.PROPOSED, EM.ACTIVE, EM.REVISE]
    )
    def test_states_the_em_machine_can_propose_from_pass(
        self, bt_scenario: BTTestScenario, em_state: EM
    ) -> None:
        _seed_case(bt_scenario, em_state=em_state)
        result = bt_scenario.run(EmStateAdmitsProposalNode(case_id=CASE_ID))
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EP-09-001")
    def test_exited_admits_no_proposal(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, em_state=EM.EXITED)
        result = bt_scenario.run(EmStateAdmitsProposalNode(case_id=CASE_ID))
        assert result.status == Status.FAILURE
        assert "EXITED" in result.feedback_message

    @pytest.mark.executes_as(MANAGER)
    def test_missing_case_fails(self, bt_scenario: BTTestScenario) -> None:
        result = bt_scenario.run(EmStateAdmitsProposalNode(case_id=CASE_ID))
        assert result.status == Status.FAILURE


_OTHER_CASE_ID = "https://example.org/cases/relay-other"


def _embargo_guard(
    embargo: as_EmbargoEvent | None,
) -> py_trees.behaviour.Behaviour:
    """The EMB-18-004 guard as the Invite tree seeds it."""
    return with_act_keys(
        ProposedEmbargoIsTheCasesNode(),
        {
            act_keys.CASE_ID: CASE_ID,
            act_keys.EMBARGO_ID: embargo.id_ if embargo else EMBARGO_ID,
            act_keys.EMBARGO: embargo,
        },
    )


class TestProposedEmbargoIsTheCasesNode:
    """The Invite's inline embargo routes as sent (ADR-0224), so the guard
    reads the record held under its id: both must be the case's (EMB-18-004,
    HP-08-006)."""

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EMB-18-004")
    def test_an_inline_embargo_of_the_case_passes(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario)
        carried = make(
            as_EmbargoEvent,
            id_=f"{CASE_ID}/embargo_events/new",
            context=CASE_ID,
            end_time=days_from_now(50),
        )
        result = bt_scenario.run(_embargo_guard(carried))
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EMB-18-004")
    def test_an_inline_embargo_of_another_case_is_refused(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario)
        carried = make(
            as_EmbargoEvent,
            id_=f"{_OTHER_CASE_ID}/embargo_events/e1",
            context=_OTHER_CASE_ID,
            end_time=days_from_now(50),
        )
        result = bt_scenario.run(_embargo_guard(carried))
        assert result.status == Status.FAILURE
        assert "EMB-18-004" in result.feedback_message

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EMB-18-004")
    def test_an_inline_embargo_reusing_a_held_id_of_another_case_is_refused(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The carried copy names the case, but the record held under its id
        is another case's: the held record is read by id, never trusted
        through the routed copy, and the proposal is refused."""
        _seed_case(bt_scenario)
        reused_id = "https://example.org/embargoes/reused"
        bt_scenario.seed(
            make(
                as_EmbargoEvent,
                id_=reused_id,
                context=_OTHER_CASE_ID,
                end_time=days_from_now(20),
            )
        )
        carried = make(
            as_EmbargoEvent,
            id_=reused_id,
            context=CASE_ID,
            end_time=days_from_now(50),
        )
        result = bt_scenario.run(_embargo_guard(carried))
        assert result.status == Status.FAILURE
        assert _OTHER_CASE_ID in result.feedback_message

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EMB-18-015")
    def test_an_inline_embargo_reusing_a_held_id_with_other_terms_is_refused(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """One id names one embargo (ID-01-001): other terms under the id of
        an embargo the case holds are refused, read from the held record."""
        _seed_case(bt_scenario)
        held = cast(as_EmbargoEvent, bt_scenario.dl.read(EMBARGO_ID))
        carried = held.model_copy(
            update={"end_time": held.end_time + timedelta(days=10)}
        )
        result = bt_scenario.run(_embargo_guard(carried))
        assert result.status == Status.FAILURE
        assert "EMB-18-015" in result.feedback_message

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EMB-18-015")
    def test_an_inline_embargo_repeating_a_held_one_passes(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """Only the terms are compared: the held record's register state is
        not the sender's to state."""
        _seed_case(bt_scenario)
        held = cast(as_EmbargoEvent, bt_scenario.dl.read(EMBARGO_ID))
        held_active = held.with_register_state(EmbargoRegisterStatus.ACTIVE)
        bt_scenario.dl.save(held_active)
        result = bt_scenario.run(_embargo_guard(held))
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EMB-18-015")
    @pytest.mark.spec("VP-05-003")
    def test_an_inline_embargo_differing_only_in_its_start_passes(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The start is register state its acceptance sets, not a term (#6985)."""
        _seed_case(bt_scenario)
        held = cast(as_EmbargoEvent, bt_scenario.dl.read(EMBARGO_ID))
        assert held.start_time is not None
        restarted = held.with_register_state(
            start_time=held.start_time + timedelta(days=1)
        )
        result = bt_scenario.run(_embargo_guard(restarted))
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(MANAGER)
    def test_a_bare_id_the_store_does_not_hold_is_left_to_the_terms_read(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario)
        result = bt_scenario.run(
            with_act_keys(
                ProposedEmbargoIsTheCasesNode(),
                {
                    act_keys.CASE_ID: CASE_ID,
                    act_keys.EMBARGO_ID: f"{CASE_ID}/embargo_events/unheld",
                },
            )
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(MANAGER)
    def test_a_case_the_store_does_not_hold_is_left_to_the_path_stage(
        self, bt_scenario: BTTestScenario
    ) -> None:
        result = bt_scenario.run(_embargo_guard(None))
        assert result.status == Status.SUCCESS


class TestCaseManagerAdmitsProposalGuard:
    """The guard is declared on the manager path alone (HP-01-038).

    It is an ``OnPaths`` declaration, not a behaviour: the received-tree
    factory builds its branch from the path stage's answer, so the guard
    itself only names the path it belongs to and the node it runs there.
    """

    @pytest.mark.spec("HP-01-038")
    def test_it_declares_the_manager_path_and_the_em_check(self) -> None:
        declared = case_manager_admits_proposal_guard(CASE_ID, EMBARGO_ID)

        assert isinstance(declared, OnPaths)
        assert declared.paths == frozenset({ReceivedPath.CASE_MANAGER})
        em_check, terms_check = declared.children
        assert isinstance(em_check, EmStateAdmitsProposalNode)
        # EP-09-032: the terms repeat check runs on the same path.
        assert isinstance(unscoped(terms_check), EmbargoTermsNotHeldNode)

    @pytest.mark.executes_as(MANAGER)
    def test_the_manager_is_refused_at_exited(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, em_state=EM.EXITED)
        guard = case_manager_admits_proposal_guard(
            CASE_ID, EMBARGO_ID
        ).children[0]
        result = bt_scenario.run(guard)
        assert result.status == Status.FAILURE


class TestPublishEmbargoProposerNode:
    """The proposer the adjudication reads is published in the tree."""

    @staticmethod
    def _published(
        scenario: BTTestScenario,
        sender: str | None,
        attributed_to: str | None,
    ) -> str:
        node = with_act_keys(
            PublishEmbargoProposerNode(
                executing_actor_proposes=sender is None
            ),
            {
                act_keys.SENDER_ID: sender,
                act_keys.CASE_ID: CASE_ID,
                act_keys.INVITE_ID: f"{CASE_ID}/embargo_proposals/p1",
                act_keys.ATTRIBUTED_TO: attributed_to,
            },
        )
        seen: list[object] = []

        class _ReadsTheProposer(py_trees.behaviour.Behaviour):
            def update(self) -> Status:
                storage = py_trees.blackboard.Blackboard.storage
                seen.append(storage.get(f"/{EMBARGO_PROPOSER_KEY}"))
                return Status.SUCCESS

        result = scenario.run(
            py_trees.composites.Sequence(
                name="PublishThenRead",
                memory=False,
                children=[node, _ReadsTheProposer(name="ReadsTheProposer")],
            )
        )
        assert result.status == Status.SUCCESS
        (published,) = seen
        # Scoped to its run: the next run finds no proposer (CM-24-002).
        assert (
            f"/{EMBARGO_PROPOSER_KEY}"
            not in py_trees.blackboard.Blackboard.storage
        )
        return cast(str, published)

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-24-002")
    def test_an_unattributed_proposal_is_the_senders(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario)
        assert self._published(bt_scenario, PROPOSER, None) == PROPOSER

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-24-002")
    def test_the_case_managers_relay_names_the_attributed_proposer(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, participants={OTHER_A: None})
        assert self._published(bt_scenario, MANAGER, OTHER_A) == OTHER_A

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-24-002")
    @pytest.mark.spec("PCR-08-010")
    def test_a_participant_cannot_attribute_its_proposal_to_another(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, participants={OTHER_A: None})
        assert self._published(bt_scenario, PROPOSER, OTHER_A) == PROPOSER

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-24-002")
    def test_with_no_sender_seeded_the_executing_actor_proposes(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """A trigger's node seeds no ``/sender_id`` and is built to name its
        own actor as the proposer."""
        _seed_case(bt_scenario)
        assert self._published(bt_scenario, None, None) == MANAGER

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BTND-01-008")
    def test_an_attributed_proposal_with_no_invite_seeded_is_a_wiring_fault(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The relay's Invite is read only to check an attribution, so it is
        required exactly when ``/attributed_to`` is seeded."""
        _seed_case(bt_scenario, participants={OTHER_A: None})
        node = with_act_keys(
            PublishEmbargoProposerNode(),
            {
                act_keys.SENDER_ID: MANAGER,
                act_keys.CASE_ID: CASE_ID,
                act_keys.ATTRIBUTED_TO: OTHER_A,
            },
        )
        result = bt_scenario.run(node)

        assert result.internal_error is True
        assert any(
            act_keys.INVITE_ID.path in error for error in result.errors or []
        ), result

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-24-002")
    def test_a_node_reading_an_unpublished_proposer_is_a_wiring_fault(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The collect node never guesses the proposer: no publisher, an
        internal error, and no recipients."""
        _seed_case(bt_scenario, participants={OTHER_A: None})
        watch = BlackboardKeyWatch(
            CollectEmbargoInviteRecipientsNode(case_id=CASE_ID),
            _RECIPIENTS_KEY,
        )
        result = bt_scenario.run(watch)
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert watch.ran
        assert watch.value == []


class TestCollectEmbargoInviteRecipientsNode:
    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EP-09-002")
    def test_excludes_the_proposer_and_the_manager_itself(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(
            bt_scenario,
            participants={OTHER_A: None, OTHER_B: None},
            signatories=(OTHER_B,),
        )
        result, recipients = _collect_recipients(bt_scenario, PROPOSER)
        assert result.status == Status.SUCCESS
        assert sorted(recipients) == sorted([OTHER_A, OTHER_B])

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-10-009")
    def test_reaches_inert_participants_but_not_a_closed_one(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """An Invite asks for consent, so inert participants get it (#4046).

        OTHER_A has not joined and OTHER_B has not accepted the embargo — both inert, both
        invited.  A participant at RM.CLOSED receives nothing further.
        """
        from vultron.core.models.dimensions import RmDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM

        closed_actor = "https://example.org/actors/relay-closed"
        case = _seed_case(
            bt_scenario,
            participants={
                OTHER_A: None,
                OTHER_B: EmbargoConsentState.INVITED,
            },
        )
        unjoined = cast(
            CaseParticipant,
            bt_scenario.dl.read(case.actor_participant_index[OTHER_A]),
        ).model_copy(update={"joined": False})
        closed = make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/relay-closed",
            attributed_to=closed_actor,
            context=CASE_ID,
            participant_statuses=[
                make(
                    ParticipantStatus,
                    context=CASE_ID,
                    attributed_to=closed_actor,
                    rm=RmDimension(state=RM.CLOSED),
                )
            ],
        )
        bt_scenario.dl.save(unjoined)
        case.add_participant(closed)
        bt_scenario.dl.save(closed)
        bt_scenario.dl.save(case)

        result, recipients = _collect_recipients(bt_scenario, PROPOSER)
        assert result.status == Status.SUCCESS
        assert sorted(recipients) == sorted([OTHER_A, OTHER_B])

    @pytest.mark.executes_as(MANAGER)
    def test_a_proposal_from_the_manager_itself_invites_everyone_else(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, participants={OTHER_A: None})
        result, recipients = _collect_recipients(bt_scenario, MANAGER)
        assert result.status == Status.SUCCESS
        assert sorted(recipients) == sorted([PROPOSER, OTHER_A])

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BT-19-003")
    def test_a_missing_factory_fails_before_any_state_moves(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The routing guard fails closed so the EM write never runs."""
        _seed_case(bt_scenario, participants={OTHER_A: None})
        bare = BTBridge(datalayer=bt_scenario.dl)
        result = run_tree(
            bare,
            tree=CollectEmbargoInviteRecipientsNode(case_id=CASE_ID),
            actor_id=MANAGER,
            embargo_proposer_id=PROPOSER,
        )
        assert result.status == Status.FAILURE
        assert TRIGGER_FACTORY_UNAVAILABLE in result.feedback_message


class TestRelayEmbargoInviteToEachNode:
    def _relay(
        self,
        scenario: BTTestScenario,
        recipients: list[str],
        actor_config: ActorConfig | None = None,
        answers: str | None = PROPOSAL_INVITE_ID,
    ) -> BTExecutionResult:
        return scenario.run(
            RelayEmbargoInviteToEachNode(
                case_id=CASE_ID,
                embargo_id=EMBARGO_ID,
                actor_config=actor_config,
                answers=answers,
            ),
            embargo_invite_recipients=recipients,
            embargo_proposer_id=PROPOSER,
        )

    def _deadline(
        self, scenario: BTTestScenario, actor_id: str
    ) -> datetime | None:
        case = cast(VulnerabilityCase, scenario.dl.read(CASE_ID))
        record = scenario.dl.read(case.actor_participant_index[actor_id])
        assert isinstance(record, CaseParticipant)
        return record.rsvp_deadline_for(EMBARGO_ID)

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-28-012")
    @pytest.mark.spec("CM-28-013")
    def test_each_invite_carries_the_managers_deadline_and_records_it(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """``endTime`` = ``published`` + the window, recorded as emitted."""
        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
            signatories=(OTHER_B,),
        )
        result = self._relay(bt_scenario, [OTHER_A, OTHER_B])
        bt_scenario.assert_success(result)
        invites = _queued_invites(bt_scenario)
        assert len(invites) == 2
        for invite in invites:
            assert invite.published is not None
            assert invite.end_time is not None
            assert invite.end_time - invite.published == timedelta(days=7)
            (invitee,) = invite.to or []
            # The record takes exactly what the wire carried, signatory too.
            assert self._deadline(bt_scenario, invitee) == invite.end_time

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-28-012")
    def test_the_configured_window_sets_the_deadline(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        result = self._relay(
            bt_scenario,
            [OTHER_A],
            actor_config=ActorConfig(default_rsvp_window=timedelta(days=10)),
        )
        bt_scenario.assert_success(result)
        (invite,) = _queued_invites(bt_scenario)
        assert invite.end_time is not None
        assert invite.published is not None
        assert invite.end_time - invite.published == timedelta(days=10)

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-28-012")
    @pytest.mark.spec("EP-07-006")
    def test_the_deadline_never_passes_the_embargo_end(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """A window longer than the embargo is capped at the embargo's end."""
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        result = self._relay(
            bt_scenario,
            [OTHER_A],
            actor_config=ActorConfig(default_rsvp_window=timedelta(days=90)),
        )
        bt_scenario.assert_success(result)
        embargo = bt_scenario.dl.read(EMBARGO_ID)
        (invite,) = _queued_invites(bt_scenario)
        assert invite.end_time == getattr(embargo, "end_time", None)

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-28-013")
    @pytest.mark.spec("EP-09-007")
    def test_the_committed_entry_carries_the_deadline_for_replay(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """A replica records the deadline from the entry, so it must be there."""
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        result = self._relay(bt_scenario, [OTHER_A])
        bt_scenario.assert_success(result)
        (invite,) = _queued_invites(bt_scenario)
        (entry,) = [
            cast(CaseLedgerEntry, e)
            for e in bt_scenario.dl.list_objects("CaseLedgerEntry")
            if cast(CaseLedgerEntry, e).semantic_type
            == EMBARGO_INVITE_SEMANTIC_TYPE
        ]
        assert invite.end_time is not None
        assert (
            datetime.fromisoformat(entry.payload_snapshot["endTime"])
            == invite.end_time
        )

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EP-09-002")
    @pytest.mark.spec("CM-24-001")
    @pytest.mark.spec("CM-24-002")
    @pytest.mark.spec("CM-24-005")
    @pytest.mark.spec("CM-24-020")
    def test_one_invite_per_recipient_as_the_manager_attributed_to_the_proposer(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
        )
        result = self._relay(bt_scenario, [OTHER_A, OTHER_B])
        bt_scenario.assert_success(result)
        invites = _queued_invites(bt_scenario)
        assert sorted(r for a in invites for r in (a.to or [])) == sorted(
            [OTHER_A, OTHER_B]
        )
        assert {a.actor for a in invites} == {MANAGER}
        assert {a.attributed_to for a in invites} == {PROPOSER}
        # Each names the proposer's Invite it carries out (CM-24-020).
        assert [a.in_reply_to for a in invites] == [PROPOSAL_INVITE_ID] * len(
            invites
        )

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EP-09-002")
    @pytest.mark.spec("EP-09-022")
    def test_each_emission_is_committed_as_a_canonical_entry(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
        )
        result = self._relay(bt_scenario, [OTHER_A, OTHER_B])
        bt_scenario.assert_success(result)
        semantic_types = _ledger_semantic_types(bt_scenario)
        assert semantic_types.count(EMBARGO_INVITE_SEMANTIC_TYPE) == 2
        assert EMBARGO_INVITE_SEMANTIC_TYPE == "invite_to_embargo_on_case"

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EP-09-002")
    @pytest.mark.spec("SYNC-09-002")
    @pytest.mark.spec("EP-09-022")
    def test_each_invite_is_queued_before_it_is_committed(
        self, bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from test.support.ledger import record_sends_and_commits

        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
        )
        events = record_sends_and_commits(monkeypatch, MANAGER)

        bt_scenario.assert_success(
            self._relay(bt_scenario, [OTHER_A, OTHER_B])
        )

        invite_ids = [a.id_ for a in _queued_invites(bt_scenario)]
        assert len(invite_ids) == 2
        for invite_id in invite_ids:
            assert events.index(("queued", invite_id)) < events.index(
                (EMBARGO_INVITE_SEMANTIC_TYPE, invite_id)
            )

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("SYNC-18-002")
    @pytest.mark.spec("BT-25-002")
    def test_each_invite_states_the_tail_after_the_previous_recipients_entries(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """Each Invite is built at its turn, so it states the tail then.

        With an empty ledger, three recipients each get an Invite and a row
        entry: the Invites state indexes -1, 1 and 3, each the entry just
        before its own (SYNC-18-002), as the nested commits did.
        """
        from test.support.ledger import ledger_entries

        other_c = "https://example.org/actors/relay-c"
        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None, other_c: None},
        )

        bt_scenario.assert_success(
            self._relay(bt_scenario, [OTHER_A, OTHER_B, other_c])
        )

        invites = [
            entry
            for entry in ledger_entries(bt_scenario.dl, CASE_ID)
            if entry.semantic_type == EMBARGO_INVITE_SEMANTIC_TYPE
        ]
        stated = [
            entry.payload_snapshot["ledgerPosition"]["logIndex"]
            for entry in invites
        ]
        assert stated == [-1, 1, 3]
        assert stated == [entry.log_index - 1 for entry in invites]

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BT-25-002")
    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("EP-09-004")
    def test_each_invite_is_sent_and_committed_then_its_row_in_turn(
        self, bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One recipient's Invite and row commit before the next is sent.

        The node's work-list loop keeps the per-recipient order the nested
        commits had: queue the Invite, commit it, commit the invitee's row,
        then the next recipient (ADR-0119, CLP-07-013).
        """
        from test.support.ledger import record_sends_and_commits
        from vultron.core.models.embargo_consent_semantic_types import (
            UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
        )

        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
        )
        events = record_sends_and_commits(monkeypatch, MANAGER)

        bt_scenario.assert_success(
            self._relay(bt_scenario, [OTHER_A, OTHER_B])
        )

        first, second = [a.id_ for a in _queued_invites(bt_scenario)]
        kinds = [
            kind if kind != "queued" else f"queued {object_id}"
            for kind, object_id in events
            if kind != "queued" or object_id in (first, second)
        ]
        assert kinds == [
            f"queued {first}",
            EMBARGO_INVITE_SEMANTIC_TYPE,
            UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
            f"queued {second}",
            EMBARGO_INVITE_SEMANTIC_TYPE,
            UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
        ]
        committed = [o for k, o in events if k == EMBARGO_INVITE_SEMANTIC_TYPE]
        assert committed == [first, second]

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("SYNC-09-002")
    @pytest.mark.spec("CLP-07-015")
    def test_an_invite_whose_commit_fails_is_not_left_in_the_outbox(
        self,
        bt_scenario: BTTestScenario,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The Invite is built, queued and committed in one transaction
        (ADR-0146): a failed commit takes the stored and queued Invite back
        out with it, so no participant is sent an Invite the ledger does not
        record."""
        from test.support.ledger import fail_commits

        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        failed = fail_commits(
            monkeypatch,
            when=lambda kw: (
                kw["semantic_type"] == EMBARGO_INVITE_SEMANTIC_TYPE
            ),
        )

        result = self._relay(bt_scenario, [OTHER_A], answers=EMBARGO_ID)

        assert result.internal_error, result
        (invite_id,) = failed
        assert _queued_invites(bt_scenario) == []
        assert bt_scenario.dl.read(invite_id) is None, "nor left stored"

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("OX-06-002")
    def test_a_rerun_for_the_same_request_sends_and_records_each_invite_once(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """*answers* derives each Invite's id, so a rerun rebuilds them."""
        from vultron.core.models.activity_ids import derived_activity_id

        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
        )
        request = "https://example.org/activities/proposal-under-relay"

        for _ in range(2):
            bt_scenario.assert_success(
                self._relay(bt_scenario, [OTHER_A, OTHER_B], answers=request)
            )

        expected = {
            derived_activity_id(
                EMBARGO_INVITE_SEMANTIC_TYPE,
                MANAGER,
                CASE_ID,
                request,
                EMBARGO_ID,
                recipient,
            )
            for recipient in (OTHER_A, OTHER_B)
        }
        assert {a.id_ for a in _queued_invites(bt_scenario)} == expected
        assert len(_queued_invites(bt_scenario)) == 2
        assert (
            _ledger_semantic_types(bt_scenario).count(
                EMBARGO_INVITE_SEMANTIC_TYPE
            )
            == 2
        )

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-23-014")
    def test_the_owner_close_settle_step_finds_each_relayed_invite(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The settle step reads the invite id from the real relay entry."""
        from vultron.core.behaviors.case.nodes.leave.settle import (
            latest_invite_id,
        )
        from vultron.core.sync_helpers import recorded_entries_for_case

        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
        )
        bt_scenario.assert_success(
            self._relay(bt_scenario, [OTHER_A, OTHER_B])
        )
        entries = recorded_entries_for_case(case_id=CASE_ID, dl=bt_scenario.dl)
        by_invitee = {
            invitee: invite.id_
            for invite in _queued_invites(bt_scenario)
            for invitee in (invite.to or [])
        }
        assert set(by_invitee) == {OTHER_A, OTHER_B}
        for invitee, invite_id in by_invitee.items():
            assert latest_invite_id(entries, invitee, EMBARGO_ID) == invite_id

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("EP-09-004")
    @pytest.mark.spec("CM-18-003")
    def test_invite_asks_an_unasked_participant_and_keeps_a_signatorys_acceptance(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(
            bt_scenario,
            relayed=True,
            participants={OTHER_A: None, OTHER_B: None},
            signatories=(OTHER_B,),
        )
        result = self._relay(bt_scenario, [OTHER_A, OTHER_B])
        bt_scenario.assert_success(result)
        assert _consent(bt_scenario, OTHER_A) is EmbargoConsentState.INVITED
        # A signatory is asked about the revision and keeps its acceptance of
        # the embargo in force (EP-09-004).
        assert _consent(bt_scenario, OTHER_B) is EmbargoConsentState.INVITED
        assert _consent(bt_scenario, OTHER_B, ACTIVE_ID) is (
            EmbargoConsentState.AGREED
        )
        # Both were still asked: consent state is not what decides the relay.
        assert len(_queued_invites(bt_scenario)) == 2

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-18-003")
    @pytest.mark.parametrize(
        "prior", [EmbargoConsentState.TIMED_OUT, EmbargoConsentState.DECLINED]
    )
    def test_invite_re_invites_timed_out_and_declined(
        self, bt_scenario: BTTestScenario, prior: EmbargoConsentState
    ) -> None:
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: prior})
        result = self._relay(bt_scenario, [OTHER_A])
        bt_scenario.assert_success(result)
        assert _consent(bt_scenario, OTHER_A) is EmbargoConsentState.INVITED

    @pytest.mark.executes_as(MANAGER)
    def test_no_recipients_is_a_successful_no_op(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario, relayed=True)
        result = self._relay(bt_scenario, [])
        bt_scenario.assert_success(result)
        assert _queued_invites(bt_scenario) == []
        assert _ledger_semantic_types(bt_scenario) == []

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BT-14-001")
    def test_a_factory_failure_is_an_internal_error_and_queues_nothing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """Not a refusal: the node catches nothing, so the bridge classifies it."""
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        factory = MagicMock()
        factory.propose_embargo.side_effect = RuntimeError("factory down")
        result = bt_scenario.run(
            RelayEmbargoInviteToEachNode(
                case_id=CASE_ID,
                embargo_id=EMBARGO_ID,
                answers=PROPOSAL_INVITE_ID,
            ),
            embargo_invite_recipients=[OTHER_A],
            embargo_proposer_id=PROPOSER,
            trigger_activity_factory=factory,
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "factory down" in result.feedback_message
        assert bt_scenario.dl.outbox_list() == []
        assert _consent(bt_scenario, OTHER_A) is EmbargoConsentState.UNINVITED

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BT-14-001")
    def test_a_record_missing_while_the_entries_commit_is_an_internal_error(
        self, bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A not-found in the loop is the manager's own fault, never REFUSED."""
        from test.support.ledger import fail_commits
        from vultron.errors import VultronNotFoundError

        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        fail_commits(
            monkeypatch, raises=VultronNotFoundError("CaseLedgerEntry", "x")
        )

        result = self._relay(bt_scenario, [OTHER_A])

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "missing from the CASE_MANAGER's store" in (
            result.feedback_message
        )
        assert bt_scenario.dl.outbox_list() == []
        assert _consent(bt_scenario, OTHER_A) is EmbargoConsentState.UNINVITED

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("OID-01-004")
    def test_with_nothing_answered_the_minted_invite_id_is_the_rows_cause(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The id is minted before the build, and the row's entry names it."""
        from test.support.ledger import ledger_entries

        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})

        # The manager's own ask answers nothing (CM-24-021).
        bt_scenario.assert_success(
            bt_scenario.run(
                RelayEmbargoInviteToEachNode(
                    case_id=CASE_ID, embargo_id=EMBARGO_ID, answers=None
                ),
                embargo_invite_recipients=[OTHER_A],
                embargo_proposer_id=MANAGER,
            )
        )

        (invite,) = _queued_invites(bt_scenario)
        assert invite.id_.startswith("urn:uuid:")
        (row,) = [
            entry
            for entry in ledger_entries(bt_scenario.dl, CASE_ID)
            if entry.semantic_type != EMBARGO_INVITE_SEMANTIC_TYPE
        ]
        assert row.payload_snapshot["inReplyTo"] == invite.id_

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BT-14-001")
    def test_an_invite_built_under_another_id_is_an_internal_error(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The row names the planned id, so a build under another is a fault."""
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )

        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        real = TriggerActivityAdapter(bt_scenario.dl)
        factory = MagicMock(wraps=real)
        factory.propose_embargo.side_effect = lambda **kw: (
            real.propose_embargo(
                **{**kw, "activity_id": f"{CASE_ID}/invites/elsewhere"}
            )
        )

        result = bt_scenario.run(
            RelayEmbargoInviteToEachNode(
                case_id=CASE_ID,
                embargo_id=EMBARGO_ID,
                answers=PROPOSAL_INVITE_ID,
            ),
            embargo_invite_recipients=[OTHER_A],
            embargo_proposer_id=PROPOSER,
            trigger_activity_factory=factory,
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "was built as" in result.feedback_message
        assert bt_scenario.dl.outbox_list() == []

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("BT-14-001")
    def test_a_recipient_without_a_participant_record_is_an_internal_error(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The roster named it, so its absence is a fault, not a lenient skip."""
        _seed_case(bt_scenario, relayed=True)
        stranger = "https://example.org/actors/relay-stranger"
        result = self._relay(bt_scenario, [stranger])
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert stranger in result.feedback_message

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-28-012")
    def test_an_embargo_missing_from_the_managers_store_is_an_internal_error(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The stamp's missing embargo is the manager's fault, never REFUSED."""
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        missing = f"{CASE_ID}/embargoes/relay-missing"
        result = bt_scenario.run(
            RelayEmbargoInviteToEachNode(case_id=CASE_ID, embargo_id=missing),
            embargo_invite_recipients=[OTHER_A],
            embargo_proposer_id=PROPOSER,
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert missing in result.feedback_message
        assert bt_scenario.dl.outbox_list() == []
        assert _consent(bt_scenario, OTHER_A) is EmbargoConsentState.UNINVITED

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CM-24-002")
    def test_an_unpublished_proposer_is_a_wiring_fault_and_relays_nothing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The relay reads the proposer when it starts, never a guess."""
        _seed_case(bt_scenario, relayed=True, participants={OTHER_A: None})
        result = bt_scenario.run(
            RelayEmbargoInviteToEachNode(
                case_id=CASE_ID, embargo_id=EMBARGO_ID
            ),
            embargo_invite_recipients=[OTHER_A],
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert bt_scenario.dl.outbox_list() == []
        assert _consent(bt_scenario, OTHER_A) is EmbargoConsentState.UNINVITED


class TestEmbargoProposalNotYetRecordedNode:
    INVITE_ID = f"{CASE_ID}/embargo_proposals/p1"

    def _guard(self) -> EmbargoProposalNotYetRecordedNode:
        return EmbargoProposalNotYetRecordedNode(
            case_id=CASE_ID, embargo_id=EMBARGO_ID, invite_id=self.INVITE_ID
        )

    @pytest.mark.executes_as(MANAGER)
    def test_a_fresh_proposal_passes(
        self, bt_scenario: BTTestScenario
    ) -> None:
        _seed_case(bt_scenario)
        assert bt_scenario.run(self._guard()).status == Status.SUCCESS

    @pytest.mark.executes_as(MANAGER)
    @pytest.mark.spec("CLP-13-001")
    @pytest.mark.spec("HP-01-003")
    def test_the_same_invite_again_fails_silently(
        self, bt_scenario: BTTestScenario
    ) -> None:
        case = _seed_case(bt_scenario)
        case.pending_embargo_proposal_index = {EMBARGO_ID: self.INVITE_ID}
        bt_scenario.dl.save(case)
        result = bt_scenario.run(self._guard())
        assert result.status == Status.FAILURE
        assert self.INVITE_ID in result.feedback_message
        assert _ledger_semantic_types(bt_scenario) == []

    @pytest.mark.executes_as(MANAGER)
    def test_a_new_proposal_of_an_indexed_embargo_passes(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """Same terms re-proposed under a new Invite id is a counter, not a repeat."""
        case = _seed_case(bt_scenario)
        case.pending_embargo_proposal_index = {
            EMBARGO_ID: f"{CASE_ID}/embargo_proposals/older"
        }
        bt_scenario.dl.save(case)
        assert bt_scenario.run(self._guard()).status == Status.SUCCESS

    @pytest.mark.executes_as(OTHER_A)
    def test_an_unknown_case_cannot_be_a_repeat(
        self, bt_scenario: BTTestScenario
    ) -> None:
        assert bt_scenario.run(self._guard()).status == Status.SUCCESS
