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

"""The consent row a trigger leaves, as a row change an entry can carry.

The CASE_MANAGER decides each consent-row change before it commits it
(ADR-0124): :func:`consent_row_move` names the row one ``PEC_Trigger`` leaves,
as the :class:`~vultron.core.models.embargo_apply.ConsentRowChange` that the
CASE_MANAGER's ``Update(EmbargoConsent)`` entry carries, or that applies what
an actor's own activity states (CLP-07-013).  It writes nothing: the change
is applied through
:func:`~vultron.core.models.embargo_apply.apply_embargo_change`.

Two activities state an agreement themselves, so the same rule runs on the
CASE_MANAGER and on every replica, on the same case file at the same ledger
position, and both write the same row (CM-23-016):

- :func:`owner_agreement` — the case owner's
  ``Update(EmbargoEvent{status: ACTIVE})`` is its agreement to the embargo it
  activates (MSM-07-028).  The CASE_MANAGER refuses an activation from a
  ``DECLINED`` row before the commit (:func:`assert_owner_has_not_declined`,
  MSM-07-037), so it never decides one; a replica copies what a committed
  activation states, whatever row it holds (CM-23-016).
- :func:`joiner_agreement` — an invitee's ``Accept`` of the stub Invite
  agrees to the embargo in force; a ``DECLINED`` row is left as it is, as
  seeding never overrides an answer the participant gave (CM-10-001).
- :func:`joiner_decline` — an invitee's ``Reject`` of the stub Invite
  declines the embargo in force (CM-11-007).

Reads only the case file: no id is minted beyond the row's derived one, no
clock is read and no store is read.
"""

from vultron.core.models.embargo_apply import (
    ConsentRowChange,
    ConsentRowVerb,
    EmbargoCaseFile,
)
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.states.embargo_register import FINAL_REGISTER_STATUSES
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_after,
    consent_trigger_is_legal,
)
from vultron.errors import VultronInvalidStateTransitionError


def consent_row_move(
    case_file: EmbargoCaseFile,
    actor_id: str,
    embargo_id: str,
    trigger: PEC_Trigger,
) -> ConsentRowChange | None:
    """The ``Update`` *trigger* makes to *actor_id*'s row for *embargo_id*.

    ``None`` when the move is not made: the case file holds no participant
    record for *actor_id* (a partial replica, ADR-0087); the register holds
    no entry for *embargo_id*, or a final one (ADR-0122); or *trigger* is
    not legal from the row's state (CM-18-003).  A move out of ``INVITED``
    drops the invitation's deadline (CM-28-013).

    Raises:
        VultronOwnRecordMissingError: the participant holds no row for an
            embargo the register holds, a broken invariant (ADR-0122).
    """
    participant = case_file.participants.get(actor_id)
    entry = case_file.case.registered_embargo(embargo_id)
    if participant is None or entry is None:
        return None
    # Every register entry has a row on every participant (ADR-0122): a
    # missing one is a defect, never "not asked", so it raises.
    held_state = participant.consent_for(embargo_id)
    if entry.status in FINAL_REGISTER_STATUSES or not consent_trigger_is_legal(
        held_state, trigger
    ):
        return None
    return ConsentRowChange(
        verb=ConsentRowVerb.UPDATE,
        row=EmbargoConsent(
            embargo_id=embargo_id,
            state=consent_after(held_state, trigger),
            attributed_to=actor_id,
        ),
    )


def owner_agreement(
    case_file: EmbargoCaseFile, embargo_id: str
) -> ConsentRowChange | None:
    """The case owner's ``AGREED`` row its activation of *embargo_id* states.

    *case_file* is the case as the ``ACTIVATE`` step leaves it.  ``None``
    when the owner's row already reads ``AGREED``, or the case file holds no
    record of the owner (ADR-0087).  The CASE_MANAGER decides an activation
    only from a row that holds no answer the owner gave: it refuses one from
    ``DECLINED`` first (:func:`assert_owner_has_not_declined`, MSM-07-037).
    A replica copies the committed activation's statement as it is, so it
    agrees with the entry whatever row it holds (CM-23-016).
    """
    return consent_row_move(
        case_file, case_file.case.attributed_to, embargo_id, PEC_Trigger.AGREE
    )


def owner_declined(case_file: EmbargoCaseFile, embargo_id: str) -> bool:
    """Whether the case owner's row for *embargo_id* reads ``DECLINED``.

    ``False`` when the case file holds no record of the owner (ADR-0087) or
    the register holds no entry for *embargo_id*, so no row either: the
    register refuses that activation itself (ADR-0122).

    Raises:
        VultronOwnRecordMissingError: the owner holds no row for an embargo the
            register holds, a broken invariant (ADR-0122).
    """
    owner = case_file.participants.get(case_file.case.attributed_to)
    if owner is None or case_file.case.registered_embargo(embargo_id) is None:
        return False
    return owner.consent_for(embargo_id) == EmbargoConsentState.DECLINED


def assert_owner_has_not_declined(
    case_file: EmbargoCaseFile, embargo_id: str
) -> None:
    """Refuse the owner's activation of an embargo it declined (MSM-07-037).

    The owner's decline is an answer it sent and the ledger holds.  An
    activation that moved the row to ``AGREED`` would be both the case's
    decision and a change of the owner's own answer (ADR-0180), so the
    owner accepts the invitation first and then activates.  The raised
    reason says so; the refusal notice carries it (CLP-05-001).

    Raises:
        VultronInvalidStateTransitionError: the owner's row for
            *embargo_id* reads ``DECLINED``.
        VultronOwnRecordMissingError: the owner holds no row for *embargo_id*
            (ADR-0122).
    """
    if owner_declined(case_file, embargo_id):
        raise VultronInvalidStateTransitionError(
            f"Cannot activate embargo '{embargo_id}' on case"
            f" '{case_file.case.id_}': the case owner"
            f" '{case_file.case.attributed_to}' declined it. Accept the"
            " invitation to the embargo first (Accept(Invite(EmbargoEvent))),"
            " then activate it (MSM-07-037)."
        )


def joiner_agreement(
    case_file: EmbargoCaseFile, actor_id: str
) -> ConsentRowChange | None:
    """The ``AGREED`` row an invitee's ``Accept`` of the stub Invite states.

    Its agreement to the embargo in force (CM-10-001).  ``None`` with no
    embargo in force, when the row already reads ``AGREED``, or when it
    reads ``DECLINED``: an explicit refusal outranks the consent that
    joining implies, so joining leaves a decline unchanged (CM-11-001).

    Raises:
        VultronOwnRecordMissingError: the participant holds no row for the
            embargo in force (ADR-0122).
    """
    case = case_file.case
    embargo_id = case.active_embargo_id
    if embargo_id is None:
        return None
    participant = case_file.participants.get(actor_id)
    if (
        participant is not None
        and participant.consent_for(embargo_id) == EmbargoConsentState.DECLINED
    ):
        return None
    return consent_row_move(case_file, actor_id, embargo_id, PEC_Trigger.AGREE)


def joiner_decline(
    case_file: EmbargoCaseFile, actor_id: str
) -> ConsentRowChange | None:
    """The ``DECLINED`` row an invitee's ``Reject`` of the stub Invite states.

    Its refusal of the embargo in force (CM-11-007).  ``None`` with no
    embargo in force, or when ``DECLINE`` is not a legal move from the row
    (CM-18-003), such as a row that already declined.

    Raises:
        VultronOwnRecordMissingError: the participant holds no row for the
            embargo in force (ADR-0122).
    """
    embargo_id = case_file.case.active_embargo_id
    if embargo_id is None:
        return None
    return consent_row_move(
        case_file, actor_id, embargo_id, PEC_Trigger.DECLINE
    )


__all__ = [
    "assert_owner_has_not_declined",
    "consent_row_move",
    "joiner_agreement",
    "joiner_decline",
    "owner_agreement",
    "owner_declined",
]
