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

"""Unit tests for seating an inert invitee, ``SeatOwnerInvitedInviteeNode`` (CM-11-006,
BTND-05-003).

The node seats the stub-Invite invitee as an inert participant and builds and
attaches the record through the shared ``_create_and_attach_participant``
helper (BTND-05-003).  These tests pin the seating result and the idempotency
on an existing record, so the routing through the helper preserves behaviour.
"""

from typing import cast
from unittest.mock import patch

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.embargo_register import activate
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import INVITEE_ID as INVITEE_ID_KEY
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes import invite_inert_participant
from vultron.core.behaviors.case.nodes.owner_invite import (
    SeatOwnerInvitedInviteeNode,
)
from vultron.core.models.activity_ids import derived_object_id
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_vf
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

MANAGER_ID = "https://example.org/actors/vendor"
INVITEE_ID = "https://example.org/actors/invitee"
CASE_ID = "https://example.org/cases/case-001"
#: The id the seat gives the invitee's record: derived from the case and the
#: whole invitee id, never from a part of it (MV-05-002).
PARTICIPANT_ID = derived_object_id(
    invite_inert_participant.INVITEE_PARTICIPANT_KIND, CASE_ID, INVITEE_ID
)


@pytest.fixture
def scenario() -> BTTestScenario:
    s = BTTestScenario(actor_id=MANAGER_ID)
    s.seed(
        make(VultronService, id_=MANAGER_ID, name="Vendor Co"),
        make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Test Case",
            attributed_to=MANAGER_ID,
        ),
    )
    return s


def _run(
    scenario: BTTestScenario, roles: list[str] | None
) -> BTExecutionResult:
    return scenario.run(
        with_act_keys(
            SeatOwnerInvitedInviteeNode(offered_roles=roles or []),
            {INVITEE_ID_KEY: INVITEE_ID},
        ),
        case_id=CASE_ID,
    )


def _case(scenario: BTTestScenario) -> VulnerabilityCase:
    return cast(VulnerabilityCase, scenario.dl.read_case(CASE_ID))


def _participant(scenario: BTTestScenario) -> CaseParticipant:
    return cast(CaseParticipant, scenario.dl.read(PARTICIPANT_ID))


def _seed_existing(
    scenario: BTTestScenario, *, joined: bool, rm: RM = RM.ACCEPTED
) -> None:
    """Seat a pre-existing record for the invitee at *rm*."""
    existing = make(
        CaseParticipant,
        id_=PARTICIPANT_ID,
        attributed_to=INVITEE_ID,
        context=CASE_ID,
        case_roles=[CVDRole.REPORTER],
        participant_statuses=[
            make(
                ParticipantStatus,
                context=CASE_ID,
                attributed_to=INVITEE_ID,
                rm=RmDimension(state=rm),
                cvd_role=[CVDRole.REPORTER],
            )
        ],
        joined=joined,
    )
    scenario.dl.create(existing)
    case = _case(scenario)
    case.add_participant(existing)
    scenario.dl.save(case)


class TestSeating:
    @pytest.mark.spec("CM-11-026")
    @pytest.mark.spec("BT-10-005")
    def test_seats_inert_vendor_invitee_at_rm_received(
        self, scenario: BTTestScenario
    ) -> None:
        scenario.assert_success(_run(scenario, ["VENDOR"]))

        case = _case(scenario)
        assert case.actor_participant_index[INVITEE_ID] == PARTICIPANT_ID
        participant = _participant(scenario)
        assert participant.joined is False
        assert participant.case_roles == [CVDRole.VENDOR]
        assert len(participant.participant_statuses) == 1
        status = participant.participant_statuses[0]
        assert status.rm.state == RM.RECEIVED
        assert status.vf is not None
        assert status.vf.state == CS_vf.vf

    @pytest.mark.spec("OID-01-006")
    def test_a_slash_spelled_invitee_is_seated_under_the_canonical_id(
        self, scenario: BTTestScenario
    ) -> None:
        """The inviter's spelling is normalised before the record is built.

        The record's ``attributed_to`` refuses a trailing slash (#5919), and
        its roster key and its id both derive from the canonical id.
        """
        scenario.assert_success(
            scenario.run(
                with_act_keys(
                    SeatOwnerInvitedInviteeNode(offered_roles=["VENDOR"]),
                    {INVITEE_ID_KEY: f"{INVITEE_ID}/"},
                ),
                case_id=CASE_ID,
            )
        )

        assert _case(scenario).actor_participant_index == {
            INVITEE_ID: PARTICIPANT_ID
        }
        assert _participant(scenario).attributed_to == INVITEE_ID

    @pytest.mark.spec("MV-05-002")
    @pytest.mark.spec("CM-19-003")
    def test_two_invitees_sharing_a_last_segment_get_two_records(
        self, scenario: BTTestScenario
    ) -> None:
        """Ids are opaque, so a shared last path segment names nothing shared.

        Two actors on different hosts whose ids both end in ``/vendor`` are
        two invitees: each is seated on its own record, attributed to it.
        """
        invitees = (
            "https://a.example/actors/vendor",
            "https://b.example/actors/vendor",
        )
        for invitee in invitees:
            scenario.assert_success(
                scenario.run(
                    with_act_keys(
                        SeatOwnerInvitedInviteeNode(offered_roles=["VENDOR"]),
                        {INVITEE_ID_KEY: invitee},
                    ),
                    case_id=CASE_ID,
                )
            )

        index = _case(scenario).actor_participant_index
        assert set(index) == set(invitees)
        assert index[invitees[0]] != index[invitees[1]]
        for invitee in invitees:
            record = scenario.dl.read(index[invitee])
            assert isinstance(record, CaseParticipant)
            assert record.attributed_to == invitee

    def test_non_vendor_invitee_has_no_vf_dimension(
        self, scenario: BTTestScenario
    ) -> None:
        scenario.assert_success(_run(scenario, ["REPORTER"]))

        status = _participant(scenario).participant_statuses[0]
        assert status.vf is None

    @pytest.mark.spec("CM-11-026")
    def test_active_embargo_gives_invited_consent_row(
        self, scenario: BTTestScenario
    ) -> None:
        embargo = make(
            EmbargoEvent, context=CASE_ID, end_time=days_from_now(45)
        )
        scenario.dl.create(embargo)
        case = _case(scenario)
        activate(case, embargo)
        scenario.dl.save(case)

        scenario.assert_success(_run(scenario, ["VENDOR"]))

        participant = _participant(scenario)
        assert (
            participant.consent_for(embargo.id_) == EmbargoConsentState.INVITED
        )
        assert not participant.is_signatory(embargo.id_)

    def test_no_embargo_gives_no_consent_row(
        self, scenario: BTTestScenario
    ) -> None:
        scenario.assert_success(_run(scenario, ["VENDOR"]))

        assert _participant(scenario).embargo_consents == []

    @pytest.mark.spec("BTND-05-003")
    def test_create_and_attach_goes_through_shared_helper(
        self, scenario: BTTestScenario
    ) -> None:
        real = invite_inert_participant._create_and_attach_participant
        with patch.object(
            invite_inert_participant,
            "_create_and_attach_participant",
            side_effect=real,
        ) as spy:
            scenario.assert_success(_run(scenario, ["VENDOR"]))

        spy.assert_called_once()
        assert spy.call_args.kwargs["case_id"] == CASE_ID
        assert spy.call_args.kwargs["actor_id_for_index"] == INVITEE_ID


class TestRefusals:
    @pytest.mark.spec("CM-11-049")
    @pytest.mark.spec("CM-11-019")
    def test_no_roles_fails_and_writes_nothing(
        self, scenario: BTTestScenario
    ) -> None:
        result = _run(scenario, None)

        assert result.status == Status.FAILURE
        assert "CM-11-019" in (result.feedback_message or "")
        scenario.assert_object_absent(PARTICIPANT_ID)
        assert INVITEE_ID not in _case(scenario).actor_participant_index

    def test_case_gone_at_attach_fails(self, scenario: BTTestScenario) -> None:
        """The helper finds no case to attach to: FAILURE, case not saved."""
        with patch.object(
            invite_inert_participant,
            "_create_and_attach_participant",
            return_value=None,
        ):
            result = _run(scenario, ["VENDOR"])

        assert result.status == Status.FAILURE
        assert "vanished" in (result.feedback_message or "")
        assert INVITEE_ID not in _case(scenario).actor_participant_index

    @pytest.mark.spec("CM-14-007")
    def test_missing_case_fails(self) -> None:
        scenario = BTTestScenario(actor_id=MANAGER_ID)
        scenario.seed(make(VultronService, id_=MANAGER_ID, name="Vendor Co"))

        result = _run(scenario, ["VENDOR"])

        assert result.status == Status.FAILURE
        scenario.assert_object_absent(PARTICIPANT_ID)


class TestIdempotency:
    @pytest.mark.spec("ID-04-004")
    def test_a_rerun_after_a_half_finished_seat_leaves_one_record(
        self, scenario: BTTestScenario
    ) -> None:
        """A re-run names the record its first run stored (ID-04-004).

        The first run stored the record but not the case that indexes it.
        The id is derived from the case and the invitee, so the re-run
        attaches that same record and stores no second one beside it.
        """
        scenario.assert_success(_run(scenario, ["VENDOR"]))
        case = _case(scenario)
        case.case_participants.clear()
        case.actor_participant_index.clear()
        scenario.dl.save(case)

        scenario.assert_success(_run(scenario, ["VENDOR"]))

        case = _case(scenario)
        assert case.actor_participant_index == {INVITEE_ID: PARTICIPANT_ID}
        assert case.case_participants == [PARTICIPANT_ID]

    def test_joined_participant_is_left_unchanged(
        self, scenario: BTTestScenario
    ) -> None:
        """A joined participant is never re-seated, even with no roles."""
        _seed_existing(scenario, joined=True)

        scenario.assert_success(_run(scenario, None))

        participant = _participant(scenario)
        assert participant.joined is True
        assert participant.case_roles == [CVDRole.REPORTER]
        assert participant.participant_statuses[-1].rm.state == RM.ACCEPTED

    @pytest.mark.spec("CM-11-015")
    def test_existing_inert_record_is_kept(
        self, scenario: BTTestScenario
    ) -> None:
        """An existing inert record is kept, not reset (same record, CM-11-015).

        The node seats nothing new, writes no consent row, and does not
        raise on the duplicate id.
        """
        _seed_existing(scenario, joined=False)
        embargo = make(
            EmbargoEvent, context=CASE_ID, end_time=days_from_now(45)
        )
        scenario.dl.create(embargo)
        case = _case(scenario)
        activate(case, embargo)
        scenario.dl.save(case)

        scenario.assert_success(_run(scenario, ["VENDOR"]))

        participant = _participant(scenario)
        assert participant.joined is False
        assert participant.case_roles == [CVDRole.REPORTER]
        assert len(participant.participant_statuses) == 1
        assert participant.participant_statuses[0].rm.state == RM.ACCEPTED
        case = _case(scenario)
        assert case.actor_participant_index[INVITEE_ID] == PARTICIPANT_ID
        assert participant.embargo_consents == []

    @pytest.mark.spec("CM-11-043")
    @pytest.mark.parametrize("joined", [False, True])
    def test_closed_record_is_refused(
        self, scenario: BTTestScenario, joined: bool
    ) -> None:
        """A record at RM.CLOSED is terminal, joined or not: no rejoin.

        Nothing is re-seated: the roles, status history, and consent rows
        are left as they were, even under an active embargo.
        """
        _seed_existing(scenario, joined=joined, rm=RM.CLOSED)
        embargo = make(
            EmbargoEvent, context=CASE_ID, end_time=days_from_now(45)
        )
        scenario.dl.create(embargo)
        case = _case(scenario)
        activate(case, embargo)
        scenario.dl.save(case)

        result = _run(scenario, ["VENDOR"])

        assert result.status == Status.FAILURE
        assert "CM-11-015" in (result.feedback_message or "")
        participant = _participant(scenario)
        assert participant.rm_closed
        assert participant.joined is joined
        assert participant.case_roles == [CVDRole.REPORTER]
        assert len(participant.participant_statuses) == 1
        assert participant.embargo_consents == []
