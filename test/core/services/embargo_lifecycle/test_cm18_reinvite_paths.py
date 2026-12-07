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
"""The paths back to ``INVITED`` from an answered consent row (CM-18-004).

An ``AGREED`` row never returns to ``INVITED``; a ``DECLINED`` or
``TIMED_OUT`` row does, by a re-invite.  A participant that lapsed is
re-invited on its row for the new embargo, and its ``AGREED`` row for the
old one is left as it is.  Each case is driven through the participant's
one consent-write path (``apply_pec_transition``) and through the
``EmbargoLifecycle`` operation that records an embargo Invite.
"""

from typing import cast

import pytest

from test.support.embargo_register import (
    activate,
    propose,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_participant import (
    CaseParticipant,
    VendorParticipant,
)
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState as ECS,
    PEC_Trigger,
)
from vultron.errors import VultronInvalidStateTransitionError
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    _consents_of,
    _make_actor,
    _make_case,
    _make_embargo,
    _seed_consent,
)

_EMBARGO = "https://example.org/cases/cm18-004/embargoes/e1"

#: Rows that hold an answer, or a lapsed invitation: every state but the
#: unasked ``UNINVITED`` and the open ``INVITED``.
_RESOLVED = (ECS.AGREED, ECS.DECLINED, ECS.TIMED_OUT)

#: The only (resolved state, trigger) pairs CM-18-004 lets reach INVITED.
_BACK_TO_INVITED = {
    (ECS.DECLINED, PEC_Trigger.INVITE),
    (ECS.TIMED_OUT, PEC_Trigger.INVITE),
}


def _participant_at(state: ECS) -> CaseParticipant:
    """A participant whose one row, for an open proposal, is at *state*."""
    return make(
        VendorParticipant,
        attributed_to="https://example.org/vendors/cm18-004",
        context="https://example.org/cases/cm18-004",
        embargo_consents=[EmbargoConsent(embargo_id=_EMBARGO, state=state)],
    )


@pytest.mark.spec("CM-18-004")
def test_an_agreed_row_refuses_a_re_invite() -> None:
    """``INVITE`` on an ``AGREED`` row raises and leaves the row agreed."""
    participant = _participant_at(ECS.AGREED)

    with pytest.raises(VultronInvalidStateTransitionError, match="invite"):
        participant.apply_pec_transition(
            _EMBARGO,
            PEC_Trigger.INVITE,
            entry_status=EmbargoRegisterStatus.PROPOSED,
            rsvp_deadline=days_from_now(7),
        )

    assert participant.consent_for(_EMBARGO) == ECS.AGREED
    assert participant.rsvp_deadline_for(_EMBARGO) is None


@pytest.mark.spec("CM-18-004")
@pytest.mark.parametrize("state", _RESOLVED, ids=lambda s: s.value)
@pytest.mark.parametrize("trigger", list(PEC_Trigger), ids=lambda t: t.name)
def test_a_resolved_row_reaches_invited_only_by_a_re_invite(
    state: ECS, trigger: PEC_Trigger
) -> None:
    """Every trigger, from every resolved row: only two pairs reach INVITED.

    ``DECLINED`` and ``TIMED_OUT`` move to ``INVITED`` on ``INVITE``; no
    trigger, ``INVITE`` included, takes an ``AGREED`` row there.
    """
    participant = _participant_at(state)

    participant.apply_pec_transition_if_legal(
        _EMBARGO, trigger, entry_status=EmbargoRegisterStatus.PROPOSED
    )

    reached = participant.consent_for(_EMBARGO) == ECS.INVITED
    assert reached == ((state, trigger) in _BACK_TO_INVITED)


@pytest.mark.spec("CM-18-004")
@pytest.mark.parametrize(
    "state", [ECS.DECLINED, ECS.TIMED_OUT], ids=lambda s: s.value
)
def test_a_declined_or_timed_out_participant_is_invited_again(
    owner_and_dl: tuple[as_Service, SqliteDataLayer], state: ECS
) -> None:
    """The recorded Invite moves the row back to ``INVITED``, with its deadline."""
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Invitee")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    embargo = _make_embargo(dl, case.id_)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, participants[1].id_, embargo.id_, state)
    deadline = days_from_now(7)

    result = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_,
        invitee_id=invitee.id_,
        embargo_id=embargo.id_,
        rsvp_deadline=deadline,
    )

    assert [
        (c.embargo_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    ] == [(embargo.id_, state.value, ECS.INVITED.value)]
    record = cast(CaseParticipant, dl.read(participants[1].id_))
    assert record.consent_for(embargo.id_) == ECS.INVITED
    assert record.rsvp_deadline_for(embargo.id_) == deadline


@pytest.mark.spec("CM-18-004")
def test_an_agreed_participant_is_not_invited_again(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The recorded Invite to the embargo it agreed to changes nothing."""
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Signatory")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    embargo = _make_embargo(dl, case.id_)
    activate(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, participants[1].id_, embargo.id_, ECS.AGREED)

    result = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_,
        invitee_id=invitee.id_,
        embargo_id=embargo.id_,
        rsvp_deadline=days_from_now(7),
    )

    assert result.participant_changes == []
    record = cast(CaseParticipant, dl.read(participants[1].id_))
    assert record.consent_for(embargo.id_) == ECS.AGREED
    assert record.rsvp_deadline_for(embargo.id_) is None


@pytest.mark.spec("CM-18-004")
def test_a_lapsed_participant_is_invited_on_the_new_embargos_row(
    owner_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The re-invite writes the new embargo's row; the old AGREED row stays."""
    owner, dl = owner_and_dl
    invitee = _make_actor(dl, "Signatory")
    case, participants = _make_case(dl, owner.id_, [invitee.id_])
    old = _make_embargo(dl, case.id_, days=30)
    new = _make_embargo(dl, case.id_, days=90)
    activate(case, old)
    dl.save(case)
    write_consent_rows(dl, case)
    _seed_consent(dl, participants[1].id_, old.id_, ECS.AGREED)
    # The longer revision takes effect; the signatory never answered it.
    activate(case, new)
    dl.save(case)
    write_consent_rows(dl, case)
    lapsed = cast(CaseParticipant, dl.read(participants[1].id_))
    assert lapsed.has_lapsed(case.embargo_register)
    old_row = lapsed.held_row(old.id_)
    assert old_row is not None
    assert old_row.state == ECS.AGREED
    deadline = days_from_now(7)

    result = EmbargoLifecycle(persistence=dl).record_embargo_invite(
        case_id=case.id_,
        invitee_id=invitee.id_,
        embargo_id=new.id_,
        rsvp_deadline=deadline,
    )

    assert [
        (c.embargo_id, c.consent_before, c.consent_after)
        for c in result.participant_changes
    ] == [(new.id_, ECS.UNINVITED.value, ECS.INVITED.value)]
    assert _consents_of(dl, participants[1].id_) == {
        old.id_: ECS.AGREED.value,
        new.id_: ECS.INVITED.value,
    }
    record = cast(CaseParticipant, dl.read(participants[1].id_))
    assert record.held_row(old.id_) == old_row
    assert record.rsvp_deadline_for(new.id_) == deadline
