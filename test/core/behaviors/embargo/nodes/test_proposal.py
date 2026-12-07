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

"""``RecordParticipantRejectionNode`` (nodes/proposal.py).

The received-side twin of ``RecordParticipantAcceptanceNode``: it records a
participant's Reject through ``EmbargoLifecycle.record_embargo_rejection`` and
reports the outcomes the handler maps to dispositions — SUCCESS on a recorded
or no-op answer, FAILURE plus an already-``DECLINED`` record for a repeat
(→ SKIPPED, HP-01-014), FAILURE for an unknown embargo or a missing case
(→ REFUSED).  The consent rule itself is pinned in
``test/core/services/embargo_lifecycle/test_consent.py``.
"""

import logging
from types import SimpleNamespace
from typing import cast

import py_trees
import pytest

from test.core.behaviors.embargo.nodes.conftest import (
    make_case_and_embargo,
    setup_blackboard,
)
from test.support.act_runner import in_act
from test.support.embargo_register import propose
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_KEY,
    EMBARGO_ID as EMBARGO_KEY,
    SENDER_ID as SENDER_KEY,
)
from vultron.core.behaviors.embargo.nodes.proposal import (
    ALREADY_DECLINED_PREFIX,
    RecordParticipantAcceptanceNode,
    RecordParticipantRejectionNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import VultronOwnRecordMissingError
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

REJECTER = "https://example.org/actors/rejecter"
OWNER = "https://example.org/actors/owner"
#: The received answer the node records; its id is the row entry's cause.
_ANSWER = SimpleNamespace(activity_id="https://example.org/activities/answer")


def _tick(
    node: py_trees.behaviour.Behaviour,
    *,
    case_id: str,
    embargo_id: str,
    sender_id: str,
) -> py_trees.common.Status:
    """Tick *node* with the answer's case, embargo and sender seeded."""
    scope = with_act_keys(
        node,
        {CASE_KEY: case_id, EMBARGO_KEY: embargo_id, SENDER_KEY: sender_id},
    )
    bt = py_trees.trees.BehaviourTree(root=scope)
    bt.setup()
    with in_act():
        bt.tick()
    return node.status


def _case_with_rejecter(
    dl: SqliteDataLayer, *, consent: EmbargoConsentState
) -> tuple[VulnerabilityCase, str, str]:
    """An ACTIVE case whose embargo is in force, plus a rejecter whose row
    for that embargo is *consent*."""
    case, embargo = make_case_and_embargo("rpr1", em_state=EM.ACTIVE)
    participant = make(
        as_CaseParticipant,
        attributed_to=REJECTER,
        context=case.id_,
        embargo_consents=[
            EmbargoConsent(embargo_id=embargo.id_, state=consent)
        ],
    )
    case.actor_participant_index[REJECTER] = participant.id_
    case.case_participants = [*case.case_participants, participant.id_]
    dl.create(case)
    dl.create(embargo)
    dl.create(participant)
    return case, embargo.id_, participant.id_


class TestRecordParticipantRejectionNode:
    def test_records_a_rejection_of_the_embargo_in_force_and_succeeds(
        self, dl: SqliteDataLayer
    ) -> None:
        """An INVITED row refuses the terms in force: that row declines."""
        case, embargo_id, participant_id = _case_with_rejecter(
            dl, consent=EmbargoConsentState.INVITED
        )
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantRejectionNode()

        assert (
            _tick(
                node,
                case_id=case.id_,
                embargo_id=embargo_id,
                sender_id=REJECTER,
            )
            == py_trees.common.Status.SUCCESS
        )
        participant = cast(CaseParticipant, dl.read(participant_id))
        assert (
            participant.consent_for(embargo_id) is EmbargoConsentState.DECLINED
        )

    @pytest.mark.spec("MSM-07-014")
    def test_a_signatorys_reject_of_the_embargo_in_force_fails(
        self, dl: SqliteDataLayer
    ) -> None:
        """A Reject never withdraws: withdrawal is ``Leave(EmbargoEvent)``."""
        case, embargo_id, participant_id = _case_with_rejecter(
            dl, consent=EmbargoConsentState.AGREED
        )
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantRejectionNode()

        assert (
            _tick(
                node,
                case_id=case.id_,
                embargo_id=embargo_id,
                sender_id=REJECTER,
            )
            == py_trees.common.Status.FAILURE
        )
        assert "Leave(EmbargoEvent)" in node.feedback_message
        participant = cast(CaseParticipant, dl.read(participant_id))
        assert participant.is_signatory(embargo_id)

    def test_a_rejecter_without_a_record_is_refused(
        self, dl: SqliteDataLayer
    ) -> None:
        """No record for the rejecter: the row its Reject states cannot be
        written, so the answer is refused, not recorded (ADR-0122)."""
        case, embargo = make_case_and_embargo("rpr2", em_state=EM.ACTIVE)
        dl.create(case)
        dl.create(embargo)
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantRejectionNode()

        assert (
            _tick(
                node,
                case_id=case.id_,
                embargo_id=embargo.id_,
                sender_id=REJECTER,
            )
            == py_trees.common.Status.FAILURE
        )
        assert "records no consent" in node.feedback_message

    @pytest.mark.spec("HP-01-003")
    def test_repeat_from_declined_fails_naming_the_repeat(
        self, dl: SqliteDataLayer
    ) -> None:
        """The handler reads this FAILURE's prefix as SKIPPED, not REFUSED."""
        case, embargo_id, _participant_id = _case_with_rejecter(
            dl, consent=EmbargoConsentState.DECLINED
        )
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantRejectionNode()

        assert (
            _tick(
                node,
                case_id=case.id_,
                embargo_id=embargo_id,
                sender_id=REJECTER,
            )
            == py_trees.common.Status.FAILURE
        )
        assert node.feedback_message.startswith(ALREADY_DECLINED_PREFIX)

    def test_unknown_embargo_fails(self, dl: SqliteDataLayer) -> None:
        case, embargo_id, participant_id = _case_with_rejecter(
            dl, consent=EmbargoConsentState.INVITED
        )
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantRejectionNode()

        assert (
            _tick(
                node,
                case_id=case.id_,
                embargo_id=f"{case.id_}/embargo_events/stranger",
                sender_id=REJECTER,
            )
            == py_trees.common.Status.FAILURE
        )
        assert "neither the active" in node.feedback_message
        participant = cast(CaseParticipant, dl.read(participant_id))
        assert (
            participant.consent_for(embargo_id) is EmbargoConsentState.INVITED
        )

    def test_missing_case_fails(self, dl: SqliteDataLayer) -> None:
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantRejectionNode()

        assert (
            _tick(
                node,
                case_id="https://example.org/cases/missing",
                embargo_id="https://example.org/cases/missing/embargo_events/e",
                sender_id=REJECTER,
            )
            == py_trees.common.Status.FAILURE
        )


class TestRecordParticipantAcceptanceNode:
    """An Accept(Invite) is the sender's consent, the owner's included (ADR-0122)."""

    def _revise_case(
        self, dl: SqliteDataLayer, *, active_replicated: bool
    ) -> tuple[VulnerabilityCase, str, str, str]:
        """A REVISE case owned by OWNER: active A (maybe unheld), proposed B."""
        case, active = make_case_and_embargo(
            "rpa1", em_state=EM.ACTIVE, attributed_to=OWNER
        )
        revision = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e2",
            context=case.id_,
            end_time=days_from_now(90),
        )
        propose(case, revision)
        owner_p = make(
            as_CaseParticipant,
            attributed_to=OWNER,
            context=case.id_,
            embargo_consents=[
                EmbargoConsent(
                    embargo_id=active.id_,
                    state=EmbargoConsentState.AGREED,
                ),
                # The row the revision's proposal wrote (ADR-0122).
                EmbargoConsent(
                    embargo_id=revision.id_,
                    state=EmbargoConsentState.UNINVITED,
                ),
            ],
        )
        case.actor_participant_index[OWNER] = owner_p.id_
        case.case_participants = [owner_p.id_]
        dl.create(case)
        dl.create(revision)
        dl.create(owner_p)
        if active_replicated:
            dl.create(active)
        return case, active.id_, revision.id_, owner_p.id_

    @pytest.mark.spec("MSM-07-003")
    @pytest.mark.spec("MSM-07-011")
    def test_owners_accept_of_a_revision_is_consent_and_reads_no_embargo(
        self, dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The owner's Accept(Invite) of B marks row(B) and activates nothing.

        Activation is the owner's separate ``Update(EmbargoEvent{status: ACTIVE})``, so the
        node needs neither A nor B readable: even with A unreplicated here
        it succeeds, logs no ERROR, and leaves the register as it was.
        """
        case, active_id, revision_id, owner_p_id = self._revise_case(
            dl, active_replicated=False
        )
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantAcceptanceNode()

        with caplog.at_level(logging.WARNING):
            assert (
                _tick(
                    node,
                    case_id=case.id_,
                    embargo_id=revision_id,
                    sender_id=OWNER,
                )
                == py_trees.common.Status.SUCCESS
            )
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
        untouched = cast(VulnerabilityCase, dl.read(case.id_))
        assert untouched.current_status.em.state == EM.REVISE
        assert untouched.active_embargo_id == active_id
        assert untouched.proposed_embargo_ids == [revision_id]
        owner_p = cast(CaseParticipant, dl.read(owner_p_id))
        assert owner_p.is_signatory(active_id)
        assert owner_p.consent_for(revision_id) is EmbargoConsentState.AGREED

    @pytest.mark.spec("MSM-07-003")
    def test_accept_of_an_embargo_the_register_does_not_hold_writes_no_row(
        self, dl: SqliteDataLayer
    ) -> None:
        """An embargo with no register entry gets no row (ADR-0122).

        The Accept states a row the case cannot take, so it is refused; the
        received tree refuses it before the commit (EmbargoAnswerAppliesNode).
        """
        case, active_id, revision_id, owner_p_id = self._revise_case(
            dl, active_replicated=True
        )
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        stranger = f"{case.id_}/embargo_events/stranger"
        node = RecordParticipantAcceptanceNode()

        assert (
            _tick(node, case_id=case.id_, embargo_id=stranger, sender_id=OWNER)
            == py_trees.common.Status.FAILURE
        )
        owner_p = cast(CaseParticipant, dl.read(owner_p_id))
        assert {r.embargo_id: r.state for r in owner_p.embargo_consents} == {
            active_id: EmbargoConsentState.AGREED,
            revision_id: EmbargoConsentState.UNINVITED,
        }

    def test_a_missing_case_is_internal(self, dl: SqliteDataLayer) -> None:
        """The path door read the case first, so a miss here is our own
        fault: it leaves the node, never a FAILURE read as a refusal
        (#6922)."""
        setup_blackboard(dl, dl.actor_id, commits=True, activity=_ANSWER)
        node = RecordParticipantAcceptanceNode()

        with pytest.raises(VultronOwnRecordMissingError):
            _tick(
                node,
                case_id="https://example.org/cases/missing",
                embargo_id="https://example.org/cases/missing/embargo_events/e",
                sender_id=OWNER,
            )
