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


"""record_participant_consent — PEC-only operations that leave EM state alone
(consent.py), including the Reject that never withdraws (MSM-07-014) and the
withdrawal that ``Leave(EmbargoEvent)`` records (MSM-07-010)."""

from dataclasses import dataclass
from datetime import timedelta
from typing import cast

import pytest

from test.support.embargo_register import (
    activate,
    propose,
    reject,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.embargo_case_file import (
    read_embargo_case_file,
    save_case_file,
)
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_apply import (
    ConsentRowChange,
    apply_embargo_change,
)
from vultron.core.models.embargo_consent_move import consent_row_move
from vultron.core.services.embargo_lifecycle import (
    EmbargoLifecycle,
)
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState as ECS,
    PEC_Trigger,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronOwnRecordMissingError,
    VultronValidationError,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    _consent_of,
    _consents_of,
    _is_signatory,
    _make_actor,
    _make_case,
    _make_embargo,
    _seed_consent,
)


def test_record_participant_consent_accept_trigger(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """AGREE moves the INVITED row for that embargo to AGREED."""
    owner, dl = owner_and_dl
    case, participants = _make_case(dl, owner.id_)
    owner_participant_id = participants[0].id_
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    _seed_consent(dl, owner_participant_id, embargo.id_, ECS.INVITED)

    lifecycle = EmbargoLifecycle(persistence=dl)
    result = lifecycle.record_participant_consent(
        case_id=case.id_,
        embargo_id=embargo.id_,
        actor_id=owner.id_,
        pec_trigger=PEC_Trigger.AGREE,
    )

    assert result.case_changed is False
    assert result.case_embargo_changed is False
    assert [
        (c.embargo_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    ] == [(embargo.id_, "INVITED", "AGREED")]
    assert _consent_of(dl, owner_participant_id, embargo.id_) == "AGREED"


def test_record_participant_consent_decline_trigger(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """DECLINE moves an AGREED row to DECLINED and touches no other row."""
    owner, dl = owner_and_dl
    case, participants = _make_case(dl, owner.id_)
    owner_participant_id = participants[0].id_
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    other = _make_embargo(dl, case.id_, days=90)
    _seed_consent(dl, owner_participant_id, embargo.id_, ECS.AGREED)
    _seed_consent(dl, owner_participant_id, other.id_, ECS.AGREED)

    lifecycle = EmbargoLifecycle(persistence=dl)
    lifecycle.record_participant_consent(
        case_id=case.id_,
        embargo_id=embargo.id_,
        actor_id=owner.id_,
        pec_trigger=PEC_Trigger.DECLINE,
    )

    assert _consents_of(dl, owner_participant_id) == {
        embargo.id_: "DECLINED",
        other.id_: "AGREED",
    }


def test_record_participant_consent_actor_not_in_case(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Actor without a CaseParticipant: result has no changes, no crash."""
    owner, dl = owner_and_dl
    outsider = _make_actor(dl, "Outsider Org")
    case, _ = _make_case(dl, owner.id_)
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)

    lifecycle = EmbargoLifecycle(persistence=dl)
    result = lifecycle.record_participant_consent(
        case_id=case.id_,
        embargo_id=embargo.id_,
        actor_id=outsider.id_,  # not in case
        pec_trigger=PEC_Trigger.AGREE,
    )

    assert result.participant_changes == []
    assert result.case_changed is False


def test_record_participant_consent_illegal_trigger_raises(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """AC-5: illegal trigger raises VultronInvalidStateTransitionError.

    TIME_OUT from AGREED is not a valid consent transition.
    apply_pec_transition() is fail-closed and raises; this test pins that
    behavior and confirms record_participant_consent propagates it, leaving
    the row as it was.
    """
    owner, dl = owner_and_dl
    case, participants = _make_case(dl, owner.id_)
    owner_participant_id = participants[0].id_
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    _seed_consent(dl, owner_participant_id, embargo.id_, ECS.AGREED)

    lifecycle = EmbargoLifecycle(persistence=dl)
    with pytest.raises(VultronInvalidStateTransitionError):
        lifecycle.record_participant_consent(
            case_id=case.id_,
            embargo_id=embargo.id_,
            actor_id=owner.id_,
            pec_trigger=PEC_Trigger.TIME_OUT,  # illegal from AGREED
        )
    assert _consent_of(dl, owner_participant_id, embargo.id_) == "AGREED"


# ---------------------------------------------------------------------------
# Tests: record_embargo_rejection — the consent half of a Reject (MSM-07-004)
# ---------------------------------------------------------------------------


def _active_with_revision(
    dl: SqliteDataLayer, owner: as_Service
) -> tuple[VulnerabilityCase, as_Service, str, str, str, str]:
    """Owner (AGREED A) and a finder (AGREED A and B); A active, B proposed."""
    finder = _make_actor(dl, "Finder Org")
    case, (owner_p, finder_p) = _make_case(
        dl, owner.id_, extra_participant_ids=[finder.id_]
    )
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, owner_p.id_, active.id_, ECS.AGREED)
    _seed_consent(dl, finder_p.id_, active.id_, ECS.AGREED)
    _seed_consent(dl, finder_p.id_, revision.id_, ECS.AGREED)
    return case, finder, owner_p.id_, finder_p.id_, active.id_, revision.id_


def _move(
    dl: SqliteDataLayer,
    case_id: str,
    actor_id: str,
    embargo_id: str,
    trigger: PEC_Trigger,
) -> ConsentRowChange | None:
    """Decide the row *trigger* leaves and apply it through the apply function.

    The decide-then-copy path the CASE_MANAGER's expiry and honour nodes take
    once their entries commit (ADR-0124); ``None`` when nothing moves.
    """
    before = read_embargo_case_file(dl, case_id)
    change = consent_row_move(before, actor_id, embargo_id, trigger)
    if change is not None:
        save_case_file(dl, before, apply_embargo_change(before, change))
    return change


@pytest.mark.spec("MSM-07-004")
@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("MSM-07-014")
def test_record_embargo_rejection_of_the_active_embargo_is_not_withdrawal(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A signatory's Reject of the embargo in force is refused, writing nothing.

    Withdrawal is ``record_embargo_withdrawal`` (``Leave(EmbargoEvent)``,
    MSM-07-010).
    """
    owner, dl = owner_and_dl
    case, finder, _owner_p, finder_p, active_id, _rev = _active_with_revision(
        dl, owner
    )
    before = _consents_of(dl, finder_p)

    with pytest.raises(VultronValidationError, match="Leave"):
        EmbargoLifecycle(persistence=dl).record_embargo_rejection(
            case_id=case.id_, actor_id=finder.id_, embargo_id=active_id
        )

    assert _consents_of(dl, finder_p) == before
    assert _is_signatory(dl, case.id_, finder_p)


@pytest.mark.spec("MSM-07-004")
@pytest.mark.spec("MSM-07-015")
def test_record_embargo_rejection_of_a_proposed_revision_keeps_a_signatory(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_and_dl
    case, finder, _owner_p, finder_p, active_id, rev = _active_with_revision(
        dl, owner
    )

    result = EmbargoLifecycle(persistence=dl).record_embargo_rejection(
        case_id=case.id_, actor_id=finder.id_, embargo_id=rev
    )

    assert [
        (c.embargo_id, c.consent_after) for c in result.participant_changes
    ] == [(rev, "DECLINED")]
    assert _consents_of(dl, finder_p) == {
        active_id: "AGREED",
        rev: "DECLINED",
    }
    assert _is_signatory(dl, case.id_, finder_p)
    # Recording consent decides nothing: B stays an open proposal.
    assert cast(VulnerabilityCase, dl.read(case.id_)).proposed_embargo_ids == [
        rev
    ]


@pytest.mark.spec("MSM-07-004")
def test_record_embargo_rejection_by_the_owner_declines_its_own_row(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The owner's Reject(Invite) of a revision is its consent (ADR-0122).

    It declines row(B) like anyone's; the owner stays a signatory of A, and
    B stays open — the owner's decision is ``reject_embargo_proposal``.
    """
    owner, dl = owner_and_dl
    case, _finder, owner_p, _finder_p, active_id, rev = _active_with_revision(
        dl, owner
    )

    result = EmbargoLifecycle(persistence=dl).record_embargo_rejection(
        case_id=case.id_, actor_id=owner.id_, embargo_id=rev
    )

    assert [
        (c.embargo_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    ] == [(rev, "UNINVITED", "DECLINED")]
    assert _consents_of(dl, owner_p) == {
        active_id: "AGREED",
        rev: "DECLINED",
    }
    assert _is_signatory(dl, case.id_, owner_p)
    assert cast(VulnerabilityCase, dl.read(case.id_)).proposed_embargo_ids == [
        rev
    ]


def test_record_embargo_rejection_of_an_unknown_embargo_raises(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_and_dl
    case, finder, _o, finder_p, active_id, rev = _active_with_revision(
        dl, owner
    )
    stranger = _make_embargo(dl, case.id_, days=10)

    with pytest.raises(VultronValidationError, match="neither the active"):
        EmbargoLifecycle(persistence=dl).record_embargo_rejection(
            case_id=case.id_, actor_id=finder.id_, embargo_id=stranger.id_
        )
    assert _consents_of(dl, finder_p) == {
        active_id: "AGREED",
        rev: "AGREED",
    }


# ---------------------------------------------------------------------------
# record_embargo_invite — the relay's and the replay's one rule (EP-09-004)
# ---------------------------------------------------------------------------


@pytest.mark.spec("EP-09-004")
@pytest.mark.spec("CM-28-013")
def test_record_embargo_invite_invites_an_unasked_participant(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Invitee")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    activate(case, _make_embargo(dl, case.id_).id_)
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    deadline = days_from_now(7)

    result = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_,
        invitee_id=invitee.id_,
        embargo_id=embargo.id_,
        rsvp_deadline=deadline,
    )

    assert result.em_before == result.em_after == EM.REVISE
    assert [
        (c.embargo_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    ] == [(embargo.id_, "UNINVITED", "INVITED")]
    record = cast(CaseParticipant, dl.read(participants[1].id_))
    assert record.consent_for(embargo.id_) == ECS.INVITED
    assert record.rsvp_deadline_for(embargo.id_) == deadline


@pytest.mark.spec("EP-09-004")
def test_record_embargo_invite_on_a_signatory_keeps_the_active_row_and_adds_the_revision(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A signatory asked about a revision stays bound and gains INVITED(B).

    The row belongs to the embargo the Invite names, so the AGREED row for
    the embargo in force is untouched (EP-09-004 is natural, not a no-op).
    """
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Signatory")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, participants[1].id_, active.id_, ECS.AGREED)

    result = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_, invitee_id=invitee.id_, embargo_id=revision.id_
    )

    assert [
        (c.embargo_id, c.consent_after) for c in result.participant_changes
    ] == [(revision.id_, "INVITED")]
    assert _consents_of(dl, participants[1].id_) == {
        active.id_: "AGREED",
        revision.id_: "INVITED",
    }
    assert _is_signatory(dl, case.id_, participants[1].id_)


@pytest.mark.spec("CM-28-013")
def test_a_fresh_invite_without_a_deadline_drops_a_stale_one(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A passed deadline must not time out the row a new Invite just re-sent.

    The row is still INVITED, so the Invite moves no state; it replaces the
    row's deadline with its own (none here), and the stale one is gone.
    """
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Signatory")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, participants[1].id_, active.id_, ECS.AGREED)
    _seed_consent(
        dl,
        participants[1].id_,
        revision.id_,
        ECS.INVITED,
        rsvp_deadline=now_utc() - timedelta(days=1),
    )

    invited = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_, invitee_id=invitee.id_, embargo_id=revision.id_
    )
    result = EmbargoLifecycle(persistence=dl).detect_and_apply_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=revision.id_,
        now=now_utc(),
    )

    assert invited.participant_changes == []
    assert result.participant_changes == []
    record = cast(CaseParticipant, dl.read(participants[1].id_))
    assert record.consent_for(revision.id_) == ECS.INVITED
    assert record.rsvp_deadline_for(revision.id_) is None


@pytest.mark.spec("CM-28-013")
def test_a_fresh_invite_restamps_an_invited_rows_deadline(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """An Invite re-sent to an INVITED row replaces that row's deadline."""
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Invitee")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    first = days_from_now(3)
    second = days_from_now(7)
    lifecycle = EmbargoLifecycle(persistence=dl)

    lifecycle.record_embargo_invite(
        case_id=case.id_,
        invitee_id=invitee.id_,
        embargo_id=embargo.id_,
        rsvp_deadline=first,
    )
    again = lifecycle.record_embargo_invite(
        case_id=case.id_,
        invitee_id=invitee.id_,
        embargo_id=embargo.id_,
        rsvp_deadline=second,
    )

    assert again.participant_changes == []
    record = cast(CaseParticipant, dl.read(participants[1].id_))
    assert record.consent_for(embargo.id_) == ECS.INVITED
    assert record.rsvp_deadline_for(embargo.id_) == second


@pytest.mark.spec("EP-09-004")
def test_record_embargo_invite_leaves_an_agreed_row_for_that_embargo(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """INVITE is illegal from AGREED on the same embargo: recorded no-op."""
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Signatory")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    _seed_consent(dl, participants[1].id_, embargo.id_, ECS.AGREED)

    result = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_, invitee_id=invitee.id_, embargo_id=embargo.id_
    )

    assert result.participant_changes == []
    assert _consent_of(dl, participants[1].id_, embargo.id_) == "AGREED"


def test_record_embargo_invite_raises_for_an_unknown_invitee(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_and_dl
    case, _ = _make_case(dl, owner.id_)

    with pytest.raises(VultronOwnRecordMissingError):
        EmbargoLifecycle(persistence=dl).record_embargo_invite(
            case_id=case.id_,
            invitee_id="https://example.org/users/nobody",
            embargo_id="https://example.org/embargoes/e1",
        )


# ---------------------------------------------------------------------------
# Invite expiry — one invitation's row times out (CM-28-001, CM-28-013)
# ---------------------------------------------------------------------------


def _invited_to_two(
    dl: SqliteDataLayer,
    owner: as_Service,
    *,
    active_deadline_in_days: int,
    revision_deadline_in_days: int,
) -> tuple[VulnerabilityCase, as_Service, str, str, str]:
    """A participant INVITED to A (active) and B (proposed), each with a deadline."""
    invitee = _make_actor(dl, "Invitee")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    invitee_p = participants[1]
    for embargo_id, days in (
        (active.id_, active_deadline_in_days),
        (revision.id_, revision_deadline_in_days),
    ):
        _seed_consent(
            dl,
            invitee_p.id_,
            embargo_id,
            ECS.INVITED,
            rsvp_deadline=now_utc() + timedelta(days=days),
        )
    return case, invitee, invitee_p.id_, active.id_, revision.id_


@pytest.mark.spec("CM-28-001", "CM-28-013", "CM-18-002")
def test_an_expiry_times_out_only_the_invitations_row(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A deadline belongs to one invitation: TIME_OUT moves only that row."""
    owner, dl = owner_and_dl
    case, invitee, pid, active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=-1, revision_deadline_in_days=-1
    )

    change = _move(dl, case.id_, invitee.id_, active_id, PEC_Trigger.TIME_OUT)

    assert change is not None
    assert (change.row.embargo_id, change.row.state) == (
        active_id,
        ECS.TIMED_OUT,
    )
    assert _consents_of(dl, pid) == {
        active_id: "TIMED_OUT",
        rev_id: "INVITED",
    }
    # Idempotent: the row is no longer INVITED, so nothing moves.
    assert (
        _move(dl, case.id_, invitee.id_, active_id, PEC_Trigger.TIME_OUT)
        is None
    )


@pytest.mark.spec("CM-28-001", "CM-28-012", "CM-28-013")
def test_concurrent_invitations_time_out_at_their_own_deadlines(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Two invitations with different deadlines: only the earlier times out."""
    owner, dl = owner_and_dl
    case, invitee, pid, active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=1, revision_deadline_in_days=5
    )
    lifecycle = EmbargoLifecycle(persistence=dl)
    at_earlier = now_utc() + timedelta(days=2)

    assessed = {
        embargo_id: lifecycle.assess_invite_expiry(
            case_id=case.id_,
            actor_id=invitee.id_,
            embargo_id=embargo_id,
            now=at_earlier,
        )
        for embargo_id in (active_id, rev_id)
    }
    assert assessed == {active_id: (True, True), rev_id: (False, False)}

    for embargo_id, (_, needs_apply) in assessed.items():
        if needs_apply:
            _move(dl, case.id_, invitee.id_, embargo_id, PEC_Trigger.TIME_OUT)

    assert _consents_of(dl, pid) == {active_id: "TIMED_OUT", rev_id: "INVITED"}
    record = cast(CaseParticipant, dl.read(pid))
    assert record.rsvp_deadline_for(active_id) is None
    assert record.rsvp_deadline_for(rev_id) is not None


@pytest.mark.spec("CM-28-013", "CM-18-002")
def test_detect_and_apply_expiry_times_out_the_row_after_its_deadline(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_and_dl
    case, invitee, pid, active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=1, revision_deadline_in_days=1
    )
    lifecycle = EmbargoLifecycle(persistence=dl)

    before = lifecycle.detect_and_apply_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=active_id,
        now=now_utc(),
    )
    assert before.is_expired is False
    assert before.participant_changes == []
    assert _consents_of(dl, pid) == {active_id: "INVITED", rev_id: "INVITED"}

    after = lifecycle.detect_and_apply_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=active_id,
        now=now_utc() + timedelta(days=2),
    )
    assert after.is_expired is True
    assert len(after.participant_changes) == 1
    assert _consents_of(dl, pid) == {active_id: "TIMED_OUT", rev_id: "INVITED"}


@pytest.mark.spec("CM-28-013", "CM-18-002")
def test_a_signatory_past_its_deadline_is_not_reported_expired(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """AGREED(active) wins over a passed deadline; the revision row times out."""
    owner, dl = owner_and_dl
    case, invitee, pid, active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=-1, revision_deadline_in_days=-1
    )
    _seed_consent(dl, pid, active_id, ECS.AGREED)
    lifecycle = EmbargoLifecycle(persistence=dl)

    assessed = lifecycle.assess_invite_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=rev_id,
        now=now_utc(),
    )
    result = lifecycle.detect_and_apply_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=rev_id,
        now=now_utc(),
    )

    assert assessed == (False, True)
    assert result.is_expired is False
    assert _consents_of(dl, pid) == {active_id: "AGREED", rev_id: "TIMED_OUT"}


@pytest.mark.spec("CM-28-013")
def test_an_invited_row_for_a_final_entry_never_times_out(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A row whose entry was rejected is frozen, past its deadline or not."""
    owner, dl = owner_and_dl
    case, invitee, pid, _active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=5, revision_deadline_in_days=-1
    )
    reject(case, rev_id)
    dl.save(case)
    lifecycle = EmbargoLifecycle(persistence=dl)

    assert lifecycle.assess_invite_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=rev_id,
        now=now_utc(),
    ) == (True, False)
    assert (
        _move(dl, case.id_, invitee.id_, rev_id, PEC_Trigger.TIME_OUT) is None
    )
    assert _consents_of(dl, pid)[rev_id] == "INVITED"


@pytest.mark.spec("CM-23-014")
def test_pending_invitations_lists_every_open_invited_row(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Every INVITED row on an open entry, whatever its deadline (CM-23-014)."""
    owner, dl = owner_and_dl
    case, _invitee, pid, active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=365, revision_deadline_in_days=-1
    )

    pending = EmbargoLifecycle(persistence=dl).pending_invitations(case.id_)

    assert [(p.id_, embargo_id) for p, embargo_id in pending] == [
        (pid, active_id),
        (pid, rev_id),
    ]


@pytest.mark.spec("CM-23-014")
def test_pending_invitations_skips_frozen_and_answered_rows(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A row on a final entry is frozen, and a TIMED_OUT row is answered."""
    owner, dl = owner_and_dl
    case, invitee, _pid, active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=5, revision_deadline_in_days=5
    )
    reject(case, rev_id)
    dl.save(case)
    lifecycle = EmbargoLifecycle(persistence=dl)
    _move(dl, case.id_, invitee.id_, active_id, PEC_Trigger.TIME_OUT)

    assert lifecycle.pending_invitations(case.id_) == []


# ---------------------------------------------------------------------------
# honouring a late Accept — EMB-17-001, ADR-0118
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-17-001")
@pytest.mark.spec("EMB-17-002")
@pytest.mark.parametrize(
    ("seed", "expected"),
    [
        (
            ECS.TIMED_OUT,
            [("TIMED_OUT", "AGREED")],
        ),
        (
            ECS.DECLINED,
            [("DECLINED", "AGREED")],
        ),
    ],
)
def test_honouring_a_late_accept_agrees_to_the_active_embargo(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
    seed: ECS,
    expected: list[tuple[str, str]],
) -> None:
    """A late Accept is honoured from TIMED_OUT or DECLINED, in one step."""
    owner, dl = owner_and_dl
    late = _make_actor(dl, "Late")
    case, participants = _make_case(dl, owner.id_, [late.id_])
    active = _make_embargo(dl, case.id_)
    activate(case, active)
    dl.save(case)
    pid = participants[1].id_
    _seed_consent(dl, pid, active.id_, seed)
    assert not _is_signatory(dl, case.id_, pid)

    change = _move(dl, case.id_, late.id_, active.id_, PEC_Trigger.AGREE)

    assert change is not None
    assert [(seed.value, change.row.state.value)] == expected
    assert _consent_of(dl, pid, active.id_) == "AGREED"
    assert _is_signatory(dl, case.id_, pid)
    assert _move(dl, case.id_, late.id_, active.id_, PEC_Trigger.AGREE) is None


@pytest.mark.spec("EMB-17-003")
def test_an_invitation_to_a_final_entry_is_closed_before_its_deadline(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Rejected terms close their invitation: expired for routing, no time-out.

    The row is frozen, so there is nothing to apply; the caller's EMB-17
    routing answers the Accept with an invitation to the current embargo.
    """
    owner, dl = owner_and_dl
    case, invitee, pid, _active_id, rev_id = _invited_to_two(
        dl, owner, active_deadline_in_days=5, revision_deadline_in_days=5
    )
    reject(case, rev_id)
    dl.save(case)

    assert EmbargoLifecycle(persistence=dl).assess_invite_expiry(
        case_id=case.id_,
        actor_id=invitee.id_,
        embargo_id=rev_id,
        now=now_utc(),
    ) == (True, False)
    assert _consent_of(dl, pid, rev_id) == "INVITED"


# ---------------------------------------------------------------------------
# record_embargo_withdrawal — Leave(EmbargoEvent) (MSM-07-010), and the Reject
# that never withdraws (MSM-07-014)
# ---------------------------------------------------------------------------


@dataclass
class _Revising:
    """A case at EM.REVISE: embargo *active* in force, revisions open."""

    dl: SqliteDataLayer
    case_id: str
    owner_id: str
    owner_pid: str
    finder_id: str
    finder_pid: str
    active: str
    agreed_revision: str
    invited_revision: str


@pytest.fixture
def revising(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> _Revising:
    """The finder is AGREED on the active embargo and on one open revision.

    It is only INVITED to the other open revision.
    """
    owner, dl = owner_and_dl
    finder = _make_actor(dl, "Finder Org")
    case, (owner_p, _) = _make_case(
        dl, owner.id_, extra_participant_ids=[finder.id_]
    )
    active = _make_embargo(dl, case.id_).id_
    agreed_revision = _make_embargo(dl, case.id_, days=90).id_
    invited_revision = _make_embargo(dl, case.id_, days=120).id_
    activate(case, active)
    propose(case, agreed_revision, invited_revision)
    dl.save(case)
    write_consent_rows(dl, case)
    finder_pid = case.actor_participant_index[finder.id_]
    _seed_consent(dl, finder_pid, active, ECS.AGREED)
    _seed_consent(dl, finder_pid, agreed_revision, ECS.AGREED)
    _seed_consent(dl, finder_pid, invited_revision, ECS.INVITED)
    _seed_consent(dl, owner_p.id_, active, ECS.AGREED)
    assert case.em_state is EM.REVISE
    return _Revising(
        dl=dl,
        case_id=case.id_,
        owner_id=owner.id_,
        owner_pid=owner_p.id_,
        finder_id=finder.id_,
        finder_pid=finder_pid,
        active=active,
        agreed_revision=agreed_revision,
        invited_revision=invited_revision,
    )


def _register(dl: SqliteDataLayer, case_id: str) -> list[tuple[str, str]]:
    case = cast(VulnerabilityCase, dl.read(case_id))
    return [(e.id_, e.status.value) for e in case.embargo_register]


@pytest.mark.spec("MSM-07-010", "VP-13-017")
def test_withdrawal_declines_the_active_row_and_every_agreed_revision(
    revising: _Revising,
) -> None:
    """The active row and the agreed revision decline; the invited one stays."""
    dl = revising.dl
    register_before = _register(dl, revising.case_id)

    result = EmbargoLifecycle(persistence=dl).record_embargo_withdrawal(
        case_id=revising.case_id,
        actor_id=revising.finder_id,
        embargo_id=revising.active,
    )

    assert _consents_of(dl, revising.finder_pid) == {
        revising.active: "DECLINED",
        revising.agreed_revision: "DECLINED",
        revising.invited_revision: "INVITED",
    }
    assert {c.embargo_id for c in result.participant_changes} == {
        revising.active,
        revising.agreed_revision,
    }
    # No register entry moves, so EM and the embargo in force are unchanged.
    assert result.em_before == result.em_after == EM.REVISE
    assert result.case_changed is False
    assert _register(dl, revising.case_id) == register_before
    case = cast(VulnerabilityCase, dl.read(revising.case_id))
    assert case.active_embargo_id == revising.active
    # The owner's consent is untouched: the embargo stays in force for it.
    assert _consents_of(dl, revising.owner_pid)[revising.active] == "AGREED"


@pytest.mark.spec("MSM-07-010")
def test_withdrawal_of_an_embargo_not_in_force_is_refused(
    revising: _Revising,
) -> None:
    with pytest.raises(VultronValidationError, match="not the embargo in"):
        EmbargoLifecycle(persistence=revising.dl).record_embargo_withdrawal(
            case_id=revising.case_id,
            actor_id=revising.finder_id,
            embargo_id=revising.agreed_revision,
        )
    assert (
        _consents_of(revising.dl, revising.finder_pid)[
            revising.agreed_revision
        ]
        == "AGREED"
    )


@pytest.mark.spec("MSM-07-010")
@pytest.mark.parametrize(
    "row", [ECS.INVITED, ECS.TIMED_OUT, ECS.DECLINED, ECS.UNINVITED]
)
def test_withdrawal_from_a_row_that_never_agreed_is_refused(
    revising: _Revising, row: ECS
) -> None:
    _seed_consent(revising.dl, revising.finder_pid, revising.active, row)

    with pytest.raises(VultronValidationError, match="not AGREED"):
        EmbargoLifecycle(persistence=revising.dl).record_embargo_withdrawal(
            case_id=revising.case_id,
            actor_id=revising.finder_id,
            embargo_id=revising.active,
        )
    assert (
        _consents_of(revising.dl, revising.finder_pid)[
            revising.agreed_revision
        ]
        == "AGREED"
    )


@pytest.mark.spec("MSM-07-010", "CM-02-005")
def test_the_case_owner_cannot_withdraw(revising: _Revising) -> None:
    """The owner ends an embargo by terminating it, not by leaving it."""
    with pytest.raises(VultronValidationError, match="case owner"):
        EmbargoLifecycle(persistence=revising.dl).record_embargo_withdrawal(
            case_id=revising.case_id,
            actor_id=revising.owner_id,
            embargo_id=revising.active,
        )
    assert _consents_of(revising.dl, revising.owner_pid)[revising.active] == (
        "AGREED"
    )


@pytest.mark.spec("MSM-07-010")
def test_withdrawal_with_no_embargo_in_force_is_refused(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    owner, dl = owner_and_dl
    finder = _make_actor(dl, "Finder Org")
    case, _ = _make_case(dl, owner.id_, extra_participant_ids=[finder.id_])
    proposal = _make_embargo(dl, case.id_).id_
    propose(case, proposal)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(
        dl, case.actor_participant_index[finder.id_], proposal, ECS.AGREED
    )

    with pytest.raises(VultronValidationError, match="No embargo is in force"):
        EmbargoLifecycle(persistence=dl).record_embargo_withdrawal(
            case_id=case.id_, actor_id=finder.id_, embargo_id=proposal
        )


@pytest.mark.spec("MSM-07-014")
def test_a_reject_of_the_active_embargo_from_an_agreed_row_is_refused(
    revising: _Revising,
) -> None:
    """A Reject never withdraws: withdrawal is ``Leave(EmbargoEvent)``."""
    with pytest.raises(VultronValidationError, match="Leave"):
        EmbargoLifecycle(persistence=revising.dl).record_embargo_rejection(
            case_id=revising.case_id,
            actor_id=revising.finder_id,
            embargo_id=revising.active,
        )
    assert _consents_of(revising.dl, revising.finder_pid) == {
        revising.active: "AGREED",
        revising.agreed_revision: "AGREED",
        revising.invited_revision: "INVITED",
    }


@pytest.mark.spec("MSM-07-004")
@pytest.mark.parametrize("row", [ECS.INVITED, ECS.TIMED_OUT])
def test_a_reject_of_the_active_embargo_from_another_row_declines_it_only(
    revising: _Revising, row: ECS
) -> None:
    """Refusing the terms in force declines that row; no revision follows."""
    _seed_consent(revising.dl, revising.finder_pid, revising.active, row)

    EmbargoLifecycle(persistence=revising.dl).record_embargo_rejection(
        case_id=revising.case_id,
        actor_id=revising.finder_id,
        embargo_id=revising.active,
    )

    assert _consents_of(revising.dl, revising.finder_pid) == {
        revising.active: "DECLINED",
        revising.agreed_revision: "AGREED",
        revising.invited_revision: "INVITED",
    }


@pytest.mark.spec("MSM-07-004")
@pytest.mark.spec("MSM-07-015")
def test_a_signatorys_reject_of_a_revision_keeps_it_bound(
    revising: _Revising,
) -> None:
    """Refusing proposed terms is not withdrawal from the embargo in force."""
    EmbargoLifecycle(persistence=revising.dl).record_embargo_rejection(
        case_id=revising.case_id,
        actor_id=revising.finder_id,
        embargo_id=revising.invited_revision,
    )

    assert _consents_of(revising.dl, revising.finder_pid) == {
        revising.active: "AGREED",
        revising.agreed_revision: "AGREED",
        revising.invited_revision: "DECLINED",
    }
