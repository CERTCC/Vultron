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

"""The entries on the CASE_MANAGER's side of the stub path (ADR-0114).

The ledger holds the wire messages exchanged: the invitee's Accept is already
the entry for the consent row it signs and its ``joined`` mark, so those two
writes commit nothing of their own (they take the Accept's ``published`` as the
record's time).  Creating the record is the CASE_MANAGER's own act, with its own
``add_case_participant_to_case`` entry.  The vendor's VF status is a CASE_MANAGER
-written object, so ``CommitInviteeAcceptEntriesNode`` ledgers it as an
``add_participant_status_to_participant`` entry.  VF is a vendor-only status: no
entry carries one for any other role (CM-11-006, CM-11-009, CM-31-041).
"""

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.embargo_register import activate
from test.support.ledger import fail_commits
from test.support.objects import make
from vultron.adapters.outbox_sealed_body import read_sealed_body
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import INVITEE_ID as INVITEE_ID_KEY
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes.invite_embargo_consent import (
    _SignEmbargoConsentLeafNode,
)
from vultron.core.behaviors.case.nodes.invite_inert_participant import (
    AdvanceInviteeVFToVendorAwareNode,
)
from vultron.core.behaviors.case.nodes.invite_ledger_backfill import (
    EmitAnnounceCaseToInviteeNode,
)
from vultron.core.behaviors.case.nodes.invite_participant_persist import (
    ActivateInviteeParticipantNode,
    CommitInviteeAcceptEntriesNode,
)
from vultron.core.behaviors.case.nodes.owner_invite import (
    SeatOwnerInvitedInviteeNode,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.states.cs import CS_vf
from vultron.enums.roles import CVDRole

MANAGER_ID = "https://example.org/actors/manager"
INVITEE_ID = "https://example.org/actors/invitee"
CASE_ID = "https://example.org/cases/accept-entries"
EMBARGO_ID = f"{CASE_ID}/embargo_events/active"
ACCEPT_PUBLISHED = datetime(2099, 10, 9, 13, 0, 0, tzinfo=UTC)
ACCEPT = SimpleNamespace(
    activity_id="https://example.org/activities/accept-1",
    activity=SimpleNamespace(published=ACCEPT_PUBLISHED),
)

ROLES = [
    pytest.param([CVDRole.VENDOR], id="vendor"),
    pytest.param([CVDRole.COORDINATOR], id="coordinator"),
    pytest.param([CVDRole.VENDOR, CVDRole.COORDINATOR], id="vendor+other"),
]


#: The Case Owner's received Invite the CASE_MANAGER's seating follows.
OWNER_INVITE = SimpleNamespace(
    activity_id="https://example.org/activities/owner-invite-1",
    actor_id="https://example.org/actors/owner",
)


def _scenario(
    roles: list[CVDRole], embargo: bool, received: object = OWNER_INVITE
) -> BTTestScenario:
    case = make(
        VulnerabilityCase, id_=CASE_ID, name="Case", attributed_to=MANAGER_ID
    )
    if embargo:
        activate(case, EMBARGO_ID)
    s = BTTestScenario(actor_id=MANAGER_ID).seed(
        make(VultronService, id_=MANAGER_ID, name="Manager"), case
    )
    s.assert_success(
        s.run(
            with_act_keys(
                SeatOwnerInvitedInviteeNode(
                    offered_roles=[r.value for r in roles]
                ),
                {INVITEE_ID_KEY: INVITEE_ID},
            ),
            case_id=CASE_ID,
            activity=received,
        )
    )
    return s


def _record(s: BTTestScenario) -> CaseParticipant:
    case = s.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    record = s.dl.read(case.actor_participant_index[INVITEE_ID])
    assert isinstance(record, CaseParticipant)
    return record


def _entries(s: BTTestScenario) -> list[CaseLedgerEntry]:
    found = [
        e
        for e in s.dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry) and e.context == CASE_ID
    ]
    return sorted(found, key=lambda e: e.log_index)


def _accept(s: BTTestScenario, embargo: bool = True) -> Status:
    return _accept_result(s, embargo).status


def _accept_result(
    s: BTTestScenario, embargo: bool = True
) -> BTExecutionResult:
    record = _record(s)
    sign = (
        [_SignEmbargoConsentLeafNode(invitee_id=INVITEE_ID)] if embargo else []
    )
    tree = py_trees.composites.Sequence(
        name="Accept",
        memory=False,
        children=[
            *sign,
            ActivateInviteeParticipantNode(
                case_id=CASE_ID, invitee_id=INVITEE_ID
            ),
            AdvanceInviteeVFToVendorAwareNode(
                case_id=CASE_ID, invitee_id=INVITEE_ID
            ),
            CommitInviteeAcceptEntriesNode(
                case_id=CASE_ID, invitee_id=INVITEE_ID
            ),
        ],
    )
    return s.run(
        tree,
        case_id=CASE_ID,
        new_invite_participant=record,
        invitee_case=s.dl.read(CASE_ID),
        activity=ACCEPT,
    )


@pytest.mark.spec("CM-11-024")
@pytest.mark.spec("CM-11-023")
@pytest.mark.parametrize("roles", ROLES)
def test_creating_the_record_emits_its_own_entry_carrying_it(
    roles: list[CVDRole],
) -> None:
    s = _scenario(roles, embargo=True)

    created = [
        e
        for e in _entries(s)
        if e.semantic_type == "add_case_participant_to_case"
    ]
    assert len(created) == 1
    carried = created[0].payload_snapshot["object"]
    stored = _record(s)
    assert carried["id"] == stored.id_
    assert carried["joined"] is False
    statuses = carried["participantStatuses"]
    assert [x["id"] for x in statuses] == [
        x.id_ for x in stored.participant_statuses
    ]
    # VF is a vendor-only status: only a vendor's birth status carries one.
    assert any("vfState" in x for x in statuses) is (CVDRole.VENDOR in roles)


@pytest.mark.spec("CM-31-041")
@pytest.mark.spec("CM-11-009")
@pytest.mark.spec("CSB-09-002")
@pytest.mark.parametrize("roles", ROLES)
@pytest.mark.parametrize("embargo", [True, False])
def test_the_accept_commits_only_a_vendors_status_entry(
    roles: list[CVDRole], embargo: bool
) -> None:
    """Consent and ``joined`` are the Accept's entry; only VF is a new entry."""
    s = _scenario(roles, embargo)
    before = len(_entries(s))

    assert _accept(s, embargo) == Status.SUCCESS

    new = [e.semantic_type for e in _entries(s)[before:]]
    assert new == (
        ["add_participant_status_to_participant"]
        if CVDRole.VENDOR in roles
        else []
    )
    record = _record(s)
    assert record.joined is True
    # The record's time is the Accept's ``published``, never the local clock.
    assert record.updated == ACCEPT_PUBLISHED
    vfs = [x.vf.state for x in record.participant_statuses if x.vf]
    assert vfs == ([CS_vf.vf, CS_vf.Vf] if CVDRole.VENDOR in roles else [])
    if embargo:
        assert record.is_signatory(EMBARGO_ID)


@pytest.mark.spec("CM-31-012")
def test_a_repeated_accept_that_changes_nothing_emits_nothing() -> None:
    s = _scenario([CVDRole.VENDOR], embargo=True)
    assert _accept(s) == Status.SUCCESS
    before = len(_entries(s))

    assert _accept(s) == Status.SUCCESS

    assert len(_entries(s)) == before


def _of_type(s: BTTestScenario, semantic_type: str) -> list[CaseLedgerEntry]:
    return [e for e in _entries(s) if e.semantic_type == semantic_type]


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CM-24-023")
def test_the_seating_entry_names_the_owners_invite() -> None:
    """The seated record's ``Add`` names the received act that caused it."""
    s = _scenario([CVDRole.VENDOR], embargo=True)

    (seated,) = _of_type(s, "add_case_participant_to_case")
    assert seated.payload_snapshot["inReplyTo"] == OWNER_INVITE.activity_id


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("RF-08-006")
def test_a_seating_that_follows_no_act_names_none() -> None:
    """Nothing was received and nothing committed before it in the run, so
    the seating starts the thread."""
    s = _scenario([CVDRole.VENDOR], embargo=True, received=None)

    (seated,) = _of_type(s, "add_case_participant_to_case")
    assert "inReplyTo" not in seated.payload_snapshot


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CM-24-023")
def test_the_accepts_status_entry_names_the_accept() -> None:
    s = _scenario([CVDRole.VENDOR], embargo=True)
    before = len(_of_type(s, "add_participant_status_to_participant"))

    assert _accept(s) == Status.SUCCESS

    added = _of_type(s, "add_participant_status_to_participant")[before:]
    assert [e.payload_snapshot["inReplyTo"] for e in added] == [
        ACCEPT.activity_id
    ]


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CM-24-023")
def test_the_joiners_case_copy_names_the_accept() -> None:
    """The ``Announce(VulnerabilityCase)`` to the joiner answers its Accept."""
    s = _scenario([CVDRole.VENDOR], embargo=False)
    s.assert_success(
        s.run(
            EmitAnnounceCaseToInviteeNode(
                case_id=CASE_ID, invitee_id=INVITEE_ID
            ),
            case_id=CASE_ID,
            activity=ACCEPT,
        )
    )

    announces = [
        json.loads(body.body)
        for item in s.dl.outbox_list()
        if (body := read_sealed_body(s.dl, item)) is not None
        and json.loads(body.body).get("type") == "Announce"
    ]
    assert [a["inReplyTo"] for a in announces] == [ACCEPT.activity_id]


@pytest.mark.spec("BT-25-001")
def test_an_internal_error_in_the_vf_writer_is_the_acts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The VF writer is a child of the act's tree, so its crash is the act's.

    Run through a nested bridge, the crash came back to the node as a plain
    ``FAILURE``, which no caller could tell from a refusal.
    """
    from vultron.core.behaviors.case.nodes.participant.status import (
        CreateParticipantStatusNode,
    )

    s = _scenario([CVDRole.VENDOR], embargo=False)

    def _broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("VF writer broke")

    monkeypatch.setattr(
        CreateParticipantStatusNode, "_persist_status", _broken
    )
    result = s.run(
        AdvanceInviteeVFToVendorAwareNode(
            case_id=CASE_ID, invitee_id=INVITEE_ID
        ),
        activity=ACCEPT,
    )

    assert result.internal_error
    s.assert_failure(result, reason="VF writer broke", allow_internal=True)
    assert all(
        ps.vf is None or ps.vf.state is CS_vf.vf
        for ps in _record(s).participant_statuses
    )


@pytest.mark.spec("CLP-07-013")
def test_a_vf_write_that_reports_no_status_id_fails_the_advance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Vf write the advance cannot name fails, never publishes ``""``.

    The id is what the accept commit ledgers, so a write without one would
    be a state change no entry records.
    """
    from vultron.core.behaviors.case.nodes.participant.status import (
        CreateParticipantStatusNode,
    )

    s = _scenario([CVDRole.VENDOR], embargo=False)
    monkeypatch.setattr(
        CreateParticipantStatusNode, "update", lambda _self: Status.SUCCESS
    )
    result = s.run(
        AdvanceInviteeVFToVendorAwareNode(
            case_id=CASE_ID, invitee_id=INVITEE_ID
        ),
        activity=ACCEPT,
    )

    s.assert_failure(result, reason="reported no status id")


def _refusal_logged_at_debug(caplog: pytest.LogCaptureFixture) -> None:
    """The refused commit's reason is one DEBUG fact, never ERROR (SL-03-003)."""
    lines = [r for r in caplog.records if "ForcedCommitFailure" in r.message]
    assert any(r.levelno == logging.DEBUG for r in lines), lines
    assert not [r for r in lines if r.levelno >= logging.ERROR], lines


def _is_entry_of(semantic_type: str) -> Callable[[dict[str, Any]], bool]:
    return lambda entry: entry["semantic_type"] == semantic_type


@pytest.mark.spec("BT-25-001")
@pytest.mark.spec("CLP-07-013")
@pytest.mark.spec("SL-03-003")
def test_a_refused_seating_entry_keeps_no_record(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The seating commits in the act's tree: a refusal takes the record back.

    No replica could learn of a record no entry carries, so the refused
    commit leaves the case without it, and the node fails as a refusal,
    never as an internal error.
    """
    case = make(
        VulnerabilityCase, id_=CASE_ID, name="Case", attributed_to=MANAGER_ID
    )
    s = BTTestScenario(actor_id=MANAGER_ID).seed(
        make(VultronService, id_=MANAGER_ID, name="Manager"), case
    )
    attempted = fail_commits(
        monkeypatch, when=_is_entry_of("add_case_participant_to_case")
    )

    caplog.set_level(logging.DEBUG)
    result = s.run(
        with_act_keys(
            SeatOwnerInvitedInviteeNode(offered_roles=[CVDRole.VENDOR.value]),
            {INVITEE_ID_KEY: INVITEE_ID},
        ),
        case_id=CASE_ID,
        activity=OWNER_INVITE,
    )

    assert len(attempted) == 1
    assert result.status == Status.FAILURE
    assert result.internal_error is False
    stored = s.dl.read(CASE_ID)
    assert isinstance(stored, VulnerabilityCase)
    assert INVITEE_ID not in stored.actor_participant_index
    assert s.dl.list_objects("CaseParticipant") == []
    assert "ForcedCommitFailure" in (result.feedback_message or "")
    _refusal_logged_at_debug(caplog)


@pytest.mark.spec("BT-25-001")
@pytest.mark.spec("SL-03-003")
def test_a_refused_vf_status_entry_fails_the_accept(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The VF status commits in the act's tree; its refusal is the Accept's.

    The node writes only the entry and its announcements, so the refused
    commit leaves neither: no entry records the VF status and nothing is
    queued for delivery.  (The VF status itself is an earlier node's write,
    taken back by the received tree's act, which this bare tree does not
    open.)
    """
    s = _scenario([CVDRole.VENDOR], embargo=False)
    before = len(_entries(s))
    queued = len(s.dl.outbox_list())
    attempted = fail_commits(
        monkeypatch,
        when=_is_entry_of("add_participant_status_to_participant"),
    )
    caplog.set_level(logging.DEBUG)

    result = _accept_result(s, embargo=False)

    assert result.status == Status.FAILURE
    assert result.internal_error is False
    assert len(attempted) == 1
    assert len(_entries(s)) == before, "no entry of the refused act is kept"
    vf_status = next(
        x
        for x in _record(s).participant_statuses
        if x.vf and x.vf.state == CS_vf.Vf
    )
    assert not [e for e in _entries(s) if e.log_object_id == vf_status.id_]
    assert len(s.dl.outbox_list()) == queued, "no announcement is queued"
    _refusal_logged_at_debug(caplog)
    # The node's reason names it (the bare Sequence root carries none).
    assert any(
        "CommitInviteeAcceptEntriesNode: " in r.message
        and "ForcedCommitFailure" in r.message
        for r in caplog.records
    )
