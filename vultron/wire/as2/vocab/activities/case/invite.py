#!/usr/bin/env python
# pyright: reportGeneralTypeIssues=false
#  Copyright (c) 2023-2025 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Case invitations: the stub Invite, the full-case Invite and their replies."""

from typing import ClassVar, Self

from pydantic import Field, model_validator

from vultron.wire.as2.vocab.activities.base import (
    DeferredBuild,
    RepliesToObject,
    reply_to_object,
)
from vultron.wire.as2.vocab.activities.case.named_case import PreviewedCase
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Invite,
    as_Reject,
    as_TentativeReject,
)
from vultron.wire.as2.vocab.base.objects.actors import (
    as_CarriedActor,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)


class _RmInviteToCaseActivity(DeferredBuild, as_Invite):
    """The CASE_MANAGER invites an actor to a case: the stub Invite.

    ``Invite(<case>)[target=<invitee>]`` (VAM-04-004, CM-17-001, ADR-0205).
    This corresponds to the Vultron Message Type RS when a case already exists.
    See also _RmSubmitReportActivity for the scenario when a case does not exist yet.

    object_: the typed reference naming the case by its ``id`` and carrying
        the case's preview, the case stub (CM-17-010); required, so an Invite
        whose object is a URI or a whole case is not this class
    target: the Actor being invited
    roles: inherited from as_Offer through as_Invite (CM-17-003)

    Declares ``target`` in :attr:`inline_required_refs` (DL-08-003). The
    invitee is by definition a *peer* — under ADR-0073 its record lives in the
    store of whichever actor knows it, and the sender here is the Case Actor,
    which does not. Dehydrating the invitee to its id therefore had nothing to
    read it back from, so the stored Invite came back carrying a bare string and
    outbox delivery refused it (AKM-03-003) after exhausting its retries. The
    invitation never arrived, and the invitee's ``reject-case-invite`` then
    answered 404 for an invite it had never been told about (#2548, rcv-reject).
    """

    object_: PreviewedCase = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_CarriedActor = Field(...)

    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"target"})


class _RmAcceptInviteToCaseActivity(DeferredBuild, RepliesToObject, as_Accept):
    """The actor is accepting an invitation to a case.
    This corresponds to the Vultron Message Type RV when the case already exists.
    See also _RmValidateReportActivity for the scenario when the case does not exist yet.

    object_: the _RmInviteToCaseActivity being accepted (inline typed object
        required — bare string IDs are rejected at construction time)
    """

    object_: _RmInviteToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _RmRejectInviteToCaseActivity(DeferredBuild, RepliesToObject, as_Reject):
    """The actor is rejecting an invitation to a case.
    This corresponds to the Vultron Message Type RI when the case already exists.
    See also _RmInvalidateReportActivity for the scenario when the case does not exist yet.

    `object_`: the `_RmInviteToCaseActivity` being rejected (inline typed
        object required — bare string IDs are rejected at construction time)
    """

    object_: _RmInviteToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


def _check_ledger_position(activity: as_Activity, what: str) -> None:
    """Require *activity* to state its sender's ledger position.

    The full-case Invite and its replies carry it in ``ledgerPosition``, the
    property every case activity states (SYNC-18-001, VAM-04-011, ADR-0156);
    the field itself validates its shape, so only its absence is checked.
    """
    if activity.ledger_position is None:
        raise ValueError(f"{what} must carry its `ledgerPosition`")


class _RmInviteToFullCaseActivity(DeferredBuild, as_Invite):
    """The CASE_MANAGER asks a joined participant to judge the case.

    ``Invite(<case>)[target=<invitee>]`` — the full-case Invite (VAM-04-011,
    CM-11-010, ADR-0121, ADR-0205).  The ``object`` is the whole case: the
    invitee is a joined participant, entitled to it (CM-10-004).  The
    CASE_MANAGER's ledger position when it issued the Invite, the floor the
    participant's reply must reach, is its ``ledgerPosition`` (SYNC-18-001).

    Declares ``target`` in :attr:`inline_required_refs`: the invitee is a
    peer the sender holds no record of (see :class:`_RmInviteToCaseActivity`).
    """

    object_: as_VulnerabilityCase = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_CarriedActor = Field(...)

    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"target"})

    @model_validator(mode="after")
    def _states_a_ledger_position(self) -> Self:
        _check_ledger_position(self, "the full-case Invite")
        return self


def _check_full_case_reply(
    reply: _RmAcceptFullCaseInviteActivity
    | _RmTentativeRejectFullCaseInviteActivity
    | _RmRejectFullCaseInviteActivity,
) -> None:
    """Shared rules of the three replies to the full-case Invite.

    A reply carries the replier's ledger position in ``ledgerPosition``
    (CM-11-011, SYNC-18-001) and answers the Invite it embeds.
    """
    _check_ledger_position(reply, "a reply to the full-case Invite")
    reply_to_object(reply)


class _RmAcceptFullCaseInviteActivity(DeferredBuild, as_Accept):
    """The participant judges the case valid: RV, ``RECEIVED → VALID``.

    `object_`: the `_RmInviteToFullCaseActivity` being accepted.  Carries the
    replier's ledger position (VAM-04-012, CM-11-034).
    """

    object_: _RmInviteToFullCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )

    @model_validator(mode="after")
    def _validate_reply(self) -> Self:
        _check_full_case_reply(self)
        return self


class _RmTentativeRejectFullCaseInviteActivity(
    DeferredBuild, as_TentativeReject
):
    """The participant judges the case invalid: RI, ``RECEIVED → INVALID``.

    Carries the replier's ledger position (VAM-04-013, CM-11-034).
    """

    object_: _RmInviteToFullCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )

    @model_validator(mode="after")
    def _validate_reply(self) -> Self:
        _check_full_case_reply(self)
        return self


class _RmRejectFullCaseInviteActivity(DeferredBuild, as_Reject):
    """The participant closes the case: RC, ``RECEIVED → CLOSED``.

    Carries the replier's ledger position (VAM-04-014, CM-11-034).
    """

    object_: _RmInviteToFullCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )

    @model_validator(mode="after")
    def _validate_reply(self) -> Self:
        _check_full_case_reply(self)
        return self
