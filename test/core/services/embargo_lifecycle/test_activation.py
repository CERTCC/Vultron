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


"""activate_embargo (activation.py).

Activation: EM to ACTIVE, the proposal that carried the embargo decided
(EP-08-003), and — when it replaces an embargo already in force — the
EP-05-003 containment carry-over.  Also covers decide_termination
(decide-only, no write).
"""

from typing import cast

import pytest

from test.support.act_clock import ACT_AT
from test.support.embargo_register import (
    activate,
    propose,
    terminate,
    write_consent_rows,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.services.embargo_lifecycle import (
    EmbargoLifecycle,
    TransitionMode,
    activation as activation_module,
)
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState as ECS,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    UNHELD_EMBARGO_ID,
    _assert_activation_wrote_nothing,
    _case_awaiting_activation,
    _consent_of,
    _consents_of,
    _has_lapsed,
    _is_signatory,
    _make_actor,
    _make_case,
    _make_embargo,
    _seed_consent,
)


@pytest.mark.spec("EP-08-003")
def test_activate_embargo_prunes_the_proposal_from_both_records(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Activation decides the proposal that carried the embargo.

    ``activate_embargo`` is the received-side ``Update(EmbargoEvent{status: ACTIVE})`` path
    (case creation uses ``initialize_creation_embargo``); after it the
    embargo is active and no longer an open proposal in either record
    (EP-08-003, #3470).
    """
    owner, dl = owner_and_dl
    case, _ = _make_case(dl, owner.id_)
    embargo = _make_embargo(dl, case.id_)
    other = _make_embargo(dl, case.id_)
    propose(case, embargo.id_, other.id_)
    case.pending_embargo_proposal_index = {
        embargo.id_: f"{case.id_}/embargo_proposals/1",
        other.id_: f"{case.id_}/embargo_proposals/2",
    }
    dl.save(case)
    write_consent_rows(dl, case)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=embargo.id_,
        actor_id=owner.id_,
    )

    # The other proposal is still open, so it is now a revision of the
    # embargo in force: EM derives REVISE (ADR-0122).
    assert result.em_after == EM.REVISE
    activated = cast(VulnerabilityCase, dl.read(case.id_))
    assert activated.active_embargo_id == embargo.id_
    # The decided proposal left both records; the other stays open.
    assert activated.proposed_embargo_ids == [other.id_]
    assert activated.pending_embargo_proposal_index == {
        other.id_: f"{case.id_}/embargo_proposals/2"
    }


@pytest.mark.spec("EP-05-001")
@pytest.mark.spec("MSM-07-005")
@pytest.mark.spec("EP-05-003")
def test_activate_embargo_replacing_a_longer_one_carries_signatories_over(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """``activate_embargo`` runs the containment carry-over (shorter arm).

    A B ending before A asks nothing new of a signatory to A, so both the
    owner and the silent signatory gain AGREED(B); each change is reported.
    """
    owner, dl = owner_and_dl
    signer = _make_actor(dl, "Signer")
    case, (owner_p, signer_p) = _make_case(
        dl, owner.id_, extra_participant_ids=[signer.id_]
    )
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=30)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, owner_p.id_, active.id_, ECS.AGREED)
    _seed_consent(dl, signer_p.id_, active.id_, ECS.AGREED)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=revision.id_,
        actor_id=owner.id_,
    )

    assert result.em_after == EM.ACTIVE
    assert {
        (c.participant_id, c.embargo_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    } == {
        (pid, revision.id_, "UNINVITED", "AGREED")
        for pid in (owner_p.id_, signer_p.id_)
    }
    for pid in (owner_p.id_, signer_p.id_):
        assert _consents_of(dl, pid) == {
            active.id_: "AGREED",
            revision.id_: "AGREED",
        }
        assert _is_signatory(dl, case.id_, pid)


@pytest.mark.spec("EP-05-001")
@pytest.mark.spec("MSM-07-005")
@pytest.mark.spec("CM-18-016")
@pytest.mark.spec("MSM-07-020")
def test_activate_embargo_replacing_a_shorter_one_lapses_non_acceptors(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Longer arm, OBSERVED (a replica syncing an activation): nothing is written.

    The owner already holds AGREED(B), so no row changes at all.  The
    signatory that never agreed to B is no longer a signatory and
    ``has_lapsed`` holds by derivation; the early agreer stays bound.
    """
    owner, dl = owner_and_dl
    signer = _make_actor(dl, "Signer")
    acceptor = _make_actor(dl, "Acceptor")
    case, (owner_p, signer_p, acceptor_p) = _make_case(
        dl,
        owner.id_,
        extra_participant_ids=[signer.id_, acceptor.id_],
    )
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    for p in (owner_p, signer_p, acceptor_p):
        _seed_consent(dl, p.id_, active.id_, ECS.AGREED)
    _seed_consent(dl, owner_p.id_, revision.id_, ECS.AGREED)
    _seed_consent(dl, acceptor_p.id_, revision.id_, ECS.AGREED)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=revision.id_,
        actor_id=owner.id_,
        transition_mode=TransitionMode.OBSERVED,
    )

    assert result.em_after == EM.ACTIVE
    assert result.participant_changes == []
    assert _consents_of(dl, signer_p.id_) == {
        active.id_: "AGREED",
        revision.id_: "UNINVITED",
    }
    assert _is_signatory(dl, case.id_, owner_p.id_)
    assert _is_signatory(dl, case.id_, acceptor_p.id_)
    assert not _is_signatory(dl, case.id_, signer_p.id_)
    assert _has_lapsed(dl, case.id_, signer_p.id_)


@pytest.mark.spec("EP-05-001")
@pytest.mark.spec("CM-18-016")
def test_activate_embargo_first_activation_writes_only_the_owners_agreement(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """PROPOSED -> ACTIVE replaces nothing; the owner's agreement is the one write.

    The activation is the case owner's decision, so its row for B becomes
    AGREED (ADR-0122).  Holders of AGREED(B) (the proposer, an early agreer)
    are signatories by lookup with no advance step; a merely INVITED
    participant is not, and has not lapsed either.
    """
    owner, dl = owner_and_dl
    proposer = _make_actor(dl, "Proposer")
    invitee = _make_actor(dl, "Invitee")
    case, (owner_p, proposer_p, invitee_p) = _make_case(
        dl,
        owner.id_,
        extra_participant_ids=[proposer.id_, invitee.id_],
    )
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, proposer_p.id_, embargo.id_, ECS.AGREED)
    _seed_consent(dl, invitee_p.id_, embargo.id_, ECS.INVITED)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=embargo.id_,
        actor_id=owner.id_,
    )

    assert result.em_after == EM.ACTIVE
    assert [
        (c.participant_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    ] == [(owner_p.id_, "UNINVITED", "AGREED")]
    assert _consents_of(dl, owner_p.id_) == {embargo.id_: "AGREED"}
    assert _is_signatory(dl, case.id_, owner_p.id_)
    assert _consents_of(dl, proposer_p.id_) == {embargo.id_: "AGREED"}
    assert _consents_of(dl, invitee_p.id_) == {embargo.id_: "INVITED"}
    assert _is_signatory(dl, case.id_, proposer_p.id_)
    assert not _is_signatory(dl, case.id_, invitee_p.id_)
    assert not _has_lapsed(dl, case.id_, invitee_p.id_)


@pytest.mark.spec("VP-05-003")
@pytest.mark.spec("CLP-07-015")
def test_an_activation_whose_held_record_write_fails_writes_nothing(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The entry, the held record's start and the consent rows commit as one.

    A paused replica activates with no act transaction around it.  If
    restarting the held record fails after the case was saved, the entry
    must not stay started with the record at the proposal's start: a
    redelivery finds the entry in place and would never repair it.
    """
    owner, dl = owner_and_dl
    case, (owner_p,) = _make_case(dl, owner.id_)
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)

    def _fail(*_args: object, **_kwargs: object) -> None:
        raise VultronValidationError("held record write failed")

    monkeypatch.setattr(activation_module, "start_held_embargo", _fail)
    with pytest.raises(VultronValidationError, match="held record write"):
        EmbargoLifecycle(persistence=dl).activate_embargo(
            accepted_at=ACT_AT,
            case_id=case.id_,
            embargo_id=embargo.id_,
            actor_id=owner.id_,
            transition_mode=TransitionMode.OBSERVED,
        )

    _assert_activation_wrote_nothing(
        dl, case, owner_p, active_id=None, activated_id=embargo.id_
    )


@pytest.mark.spec("EP-05-001")
def test_activate_embargo_records_the_owners_acceptance_of_a_longer_revision(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Activating B is the owner's decision, so the owner never lapses by it.

    A paused replica applying an announced revision (OBSERVED, CM-31-010)
    sees the owner AGREED on A and UNINVITED on B; the owner gains
    AGREED(B) and stays a signatory while a silent signatory lapses by
    derivation.  The owner's row is the only one written.
    """
    owner, dl = owner_and_dl
    signer = _make_actor(dl, "Signer")
    case, (owner_p, signer_p) = _make_case(
        dl, owner.id_, extra_participant_ids=[signer.id_]
    )
    active = _make_embargo(dl, case.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, active)
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, owner_p.id_, active.id_, ECS.AGREED)
    _seed_consent(dl, signer_p.id_, active.id_, ECS.AGREED)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=revision.id_,
        actor_id="https://example.org/actors/replica",
        transition_mode=TransitionMode.OBSERVED,
    )

    assert _consents_of(dl, owner_p.id_) == {
        active.id_: "AGREED",
        revision.id_: "AGREED",
    }
    assert _is_signatory(dl, case.id_, owner_p.id_)
    assert _consents_of(dl, signer_p.id_) == {
        active.id_: "AGREED",
        revision.id_: "UNINVITED",
    }
    assert _has_lapsed(dl, case.id_, signer_p.id_)
    assert [
        (c.participant_id, c.embargo_id, c.consent_after)
        for c in result.participant_changes
    ] == [(owner_p.id_, revision.id_, "AGREED")]


@pytest.mark.spec("EP-05-001")
@pytest.mark.spec("EP-05-003")
def test_activate_embargo_of_equal_terms_carries_signatories_over(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Equal end times count as "no later": the carry-over applies."""
    owner, dl = owner_and_dl
    signer = _make_actor(dl, "Signer")
    case, (owner_p, signer_p) = _make_case(
        dl, owner.id_, extra_participant_ids=[signer.id_]
    )
    active = _make_embargo(dl, case.id_)
    same = _make_embargo(dl, case.id_, end_time=active.end_time)
    activate(case, active)
    propose(case, same)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, signer_p.id_, active.id_, ECS.AGREED)

    EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=same.id_,
        actor_id=owner.id_,
    )

    assert _consent_of(dl, signer_p.id_, same.id_) == "AGREED"
    assert _is_signatory(dl, case.id_, signer_p.id_)
    assert _is_signatory(dl, case.id_, owner_p.id_)


@pytest.mark.spec("EMB-18-003")
@pytest.mark.parametrize(
    "mode", [TransitionMode.STRICT, TransitionMode.OBSERVED], ids=str
)
@pytest.mark.spec("EMB-18-010")
@pytest.mark.spec("EMB-18-011")
def test_activate_embargo_with_an_unreadable_previous_embargo_changes_nothing(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
    mode: TransitionMode,
) -> None:
    """The A-vs-B read fails closed *before* EM or active_embargo move."""
    owner, dl = owner_and_dl
    case, _ = _make_case(dl, owner.id_)
    revision = _make_embargo(dl, case.id_, days=90)
    activate(case, "https://example.org/embargoes/not-replicated")
    propose(case, revision)
    dl.save(case)

    with pytest.raises(VultronNotFoundError):
        EmbargoLifecycle(persistence=dl).activate_embargo(
            accepted_at=ACT_AT,
            case_id=case.id_,
            embargo_id=revision.id_,
            actor_id=owner.id_,
            transition_mode=mode,
        )

    untouched = cast(VulnerabilityCase, dl.read(case.id_))
    assert untouched.current_status.em.state == EM.REVISE
    assert untouched.active_embargo_id == (
        "https://example.org/embargoes/not-replicated"
    )
    assert untouched.proposed_embargo_ids == [revision.id_]


@pytest.mark.spec("EMB-18-003")
@pytest.mark.parametrize(
    "mode", [TransitionMode.STRICT, TransitionMode.OBSERVED], ids=str
)
@pytest.mark.parametrize(
    "replaces", [False, True], ids=["first-activation", "revision"]
)
@pytest.mark.spec("EMB-18-010")
@pytest.mark.spec("EMB-18-011")
def test_activation_of_an_unheld_embargo_writes_nothing(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
    mode: TransitionMode,
    replaces: bool,
) -> None:
    """The activated embargo is read first: an unheld one raises, no write."""
    owner, dl = owner_and_dl
    case, owner_p, active_id = _case_awaiting_activation(
        dl, owner.id_, replaces=replaces, activated_id=UNHELD_EMBARGO_ID
    )

    with pytest.raises(VultronNotFoundError) as excinfo:
        EmbargoLifecycle(persistence=dl).activate_embargo(
            accepted_at=ACT_AT,
            case_id=case.id_,
            embargo_id=UNHELD_EMBARGO_ID,
            actor_id=owner.id_,
            transition_mode=mode,
        )

    assert excinfo.value.resource_id == UNHELD_EMBARGO_ID
    _assert_activation_wrote_nothing(
        dl,
        case,
        owner_p,
        active_id=active_id,
        activated_id=UNHELD_EMBARGO_ID,
    )


@pytest.mark.spec("EMB-18-003")
@pytest.mark.parametrize(
    "mode", [TransitionMode.STRICT, TransitionMode.OBSERVED], ids=str
)
@pytest.mark.parametrize(
    "replaces", [False, True], ids=["first-activation", "revision"]
)
def test_activation_of_a_non_embargo_record_writes_nothing(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
    mode: TransitionMode,
    replaces: bool,
) -> None:
    """An id that resolves to something other than an EmbargoEvent fails closed."""
    owner, dl = owner_and_dl
    stranger = _make_actor(dl, "not an embargo")
    case, owner_p, active_id = _case_awaiting_activation(
        dl, owner.id_, replaces=replaces, activated_id=stranger.id_
    )

    with pytest.raises(VultronValidationError):
        EmbargoLifecycle(persistence=dl).activate_embargo(
            accepted_at=ACT_AT,
            case_id=case.id_,
            embargo_id=stranger.id_,
            actor_id=owner.id_,
            transition_mode=mode,
        )

    _assert_activation_wrote_nothing(
        dl,
        case,
        owner_p,
        active_id=active_id,
        activated_id=stranger.id_,
    )


def _declined_by_owner(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> tuple[as_Service, SqliteDataLayer, VulnerabilityCase, str, str]:
    """A proposal its owner declined: ``(owner, dl, case, owner_p, embargo)``."""
    owner, dl = owner_and_dl
    case, (owner_p,) = _make_case(dl, owner.id_)
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, owner_p.id_, embargo.id_, ECS.DECLINED)
    return owner, dl, case, owner_p.id_, embargo.id_


@pytest.mark.spec("MSM-07-037")
def test_a_strict_activation_by_an_owner_that_declined_it_is_refused(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The owner accepts the invitation first; nothing is written (ADR-0180)."""
    owner, dl, case, owner_p_id, embargo_id = _declined_by_owner(owner_and_dl)

    with pytest.raises(
        VultronInvalidStateTransitionError, match="Accept the invitation"
    ):
        EmbargoLifecycle(persistence=dl).activate_embargo(
            accepted_at=ACT_AT,
            case_id=case.id_,
            embargo_id=embargo_id,
            actor_id=owner.id_,
        )

    stored = cast(VulnerabilityCase, dl.read(case.id_))
    assert stored.em_state == EM.PROPOSED
    assert stored.proposed_embargo_ids == [embargo_id]
    assert _consents_of(dl, owner_p_id) == {embargo_id: "DECLINED"}


@pytest.mark.spec("CM-23-016")
def test_an_observed_activation_copies_the_owners_agreement(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A replica copies what the committed activation states (CM-23-016).

    The CASE_MANAGER never commits an activation from a DECLINED owner row
    (MSM-07-037); a replica that copies one agrees with its entry.
    """
    owner, dl, case, owner_p_id, embargo_id = _declined_by_owner(owner_and_dl)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=embargo_id,
        actor_id=owner.id_,
        transition_mode=TransitionMode.OBSERVED,
    )

    activated = cast(VulnerabilityCase, dl.read(case.id_))
    assert activated.active_embargo_id == embargo_id
    assert _consents_of(dl, owner_p_id) == {embargo_id: "AGREED"}
    assert (owner_p_id, "DECLINED", "AGREED") in {
        (c.participant_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    }


@pytest.mark.spec("CM-18-001", "EP-09-007")
def test_a_refused_observed_activation_of_an_unrecorded_embargo_writes_no_row(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A replica refusing the activation saves no row for the embargo either.

    Proposing the unrecorded embargo would save an ``UNINVITED`` row on every
    participant, so both steps are checked before either lands: a refused
    activation leaves no row for an entry the case never records (ADR-0122).
    """
    owner, dl = owner_and_dl
    case, (owner_p,) = _make_case(dl, owner.id_)
    ended = _make_embargo(dl, case.id_)
    activate(case, ended)
    terminate(case)
    dl.save(case)
    write_consent_rows(dl, case)
    unrecorded = _make_embargo(dl, case.id_, days=90)

    result = EmbargoLifecycle(persistence=dl).activate_embargo(
        accepted_at=ACT_AT,
        case_id=case.id_,
        embargo_id=unrecorded.id_,
        actor_id=owner.id_,
        transition_mode=TransitionMode.OBSERVED,
    )

    assert result.case_changed is False
    assert unrecorded.id_ not in _consents_of(dl, owner_p.id_)


@pytest.mark.spec("CLP-07-013")
def test_decide_termination_names_the_step_and_writes_nothing(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The decide half of a termination (ADR-0124): the ``TERMINATE`` step
    of the embargo in force, the threat signals resolved, and no write."""
    from vultron.core.models.embargo_apply import RegisterStepKind
    from vultron.core.models.embargo_termination import (
        ThreatSignal,
        ThreatSignalTermination,
    )
    from vultron.core.services.embargo_lifecycle import decide_termination

    owner, dl = owner_and_dl
    case, _ = _make_case(dl, owner.id_)
    embargo = _make_embargo(dl, case.id_)
    activate(case, embargo)
    dl.save(case)

    step = decide_termination(
        case,
        ThreatSignalTermination(signals=[ThreatSignal.X]),
        None,
    )

    assert step.kind is RegisterStepKind.TERMINATE
    assert step.embargo_id == embargo.id_
    assert step.termination == EmbargoTermination.threat([ThreatSignal.X])
    assert cast(VulnerabilityCase, dl.read(case.id_)).em_state is EM.ACTIVE


@pytest.mark.parametrize(
    "termination",
    ["no embargo", "no threat signal", "end time not reached"],
)
def test_decide_termination_refuses(
    owner_and_dl: tuple[as_Service, SqliteDataLayer], termination: str
) -> None:
    from vultron.core.models._helpers import now_utc
    from vultron.core.models.embargo_termination import (
        ThreatSignalTermination,
    )
    from vultron.core.services.embargo_lifecycle import decide_termination

    owner, dl = owner_and_dl
    case, _ = _make_case(dl, owner.id_)
    embargo = _make_embargo(dl, case.id_)
    if termination != "no embargo":
        activate(case, embargo)
    request: EmbargoTermination | ThreatSignalTermination = (
        ThreatSignalTermination()
        if termination == "no threat signal"
        else EmbargoTermination.end_time_reached()
        if termination == "end time not reached"
        else EmbargoTermination.other()
    )

    with pytest.raises(VultronInvalidStateTransitionError):
        decide_termination(case, request, now_utc())
