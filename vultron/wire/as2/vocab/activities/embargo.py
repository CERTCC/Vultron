#!/usr/bin/env python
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
"""
Provides Vultron Activity Streams Vocabulary classes for Embargo activities
"""

from typing import ClassVar

from pydantic import Field

from vultron.primitives import NonEmptyString
from vultron.wire.as2.vocab.activities.base import (
    DeferredBuild,
    RepliesToObject,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Announce,
    as_Create,
    as_Invite,
    as_Leave,
    as_Reject,
    as_Undo,
    as_Update,
)
from vultron.wire.as2.vocab.objects.embargo_consent import (
    as_EmbargoConsent,
)
from vultron.wire.as2.vocab.objects.embargo_event import (
    as_EmbargoEvent,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCaseRef,
)


class _EmProposeEmbargoActivity(DeferredBuild, as_Invite):
    """The actor is proposing an embargo on the case.
    This corresponds to the Vultron Message Types EP and EV
    object_: as_EmbargoEvent, or its URI when the sender named the terms by
        reference.  An Invite received that way is answered once the
        receiver fetches the terms, and not at all when the fetch fails: the
        ``Reject`` names the Invite by id (EMB-01-002, ADR-0123).
    """

    object_: as_EmbargoEvent | NonEmptyString = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None


class _EmAcceptEmbargoActivity(DeferredBuild, RepliesToObject, as_Accept):
    """The actor is accepting an embargo proposal.
    It is the sender's own consent to those terms and carries no protocol
    shorthand: EA and EC are the Case Owner's decision,
    ``Update(EmbargoEvent{status: ACTIVE})`` (MSM-02-010, ADR-0199).
    Per ActivityStreams convention: Accept(Invite(EmbargoEvent)) — the actor accepts
    the proposal activity itself, not the as_EmbargoEvent being proposed.

    object_: the _EmProposeEmbargoActivity activity being accepted (inline typed
        object required — bare string IDs are rejected at construction time)
    context: the VulnerabilityCase for which the embargo was proposed
    """

    object_: _EmProposeEmbargoActivity = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None


class _EmRejectEmbargoActivity(DeferredBuild, RepliesToObject, as_Reject):
    """The actor is rejecting an embargo proposal.
    A Participant's Reject is its own consent, declining those terms, and
    carries no protocol shorthand: ER and EJ are the Case Owner's decision,
    ``Update(EmbargoEvent{status: REJECTED})`` (MSM-02-010, ADR-0199).  The
    CASE_MANAGER's own Reject abandons the proposal and is ER (MSM-02-006,
    EMB-16-001).
    Per ActivityStreams convention: Reject(Invite(EmbargoEvent)) — the actor rejects
    the proposal activity itself, not the as_EmbargoEvent being proposed.

    object_: the _EmProposeEmbargoActivity activity being rejected (inline typed
        object required — bare string IDs are rejected at construction time)
    context: the VulnerabilityCase for which the embargo was proposed
    """

    object_: _EmProposeEmbargoActivity = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None


class _EmUndoEmbargoInviteActivity(DeferredBuild, as_Undo):
    """The CASE_MANAGER withdraws an embargo Invite it sent (EMB-16-001).

    ``Undo(Invite(EmbargoEvent)[target=Actor, context=VulnerabilityCase])``: an actor
    undoes only an activity it performed, so withdrawing an invitation one
    sent is an ``Undo`` and declining one received is a ``Reject``
    (ADR-0152).  The CASE_MANAGER sends it when it abandons an open
    proposal once P/X/A is set: one for each Invite it relayed, and, when it
    made the proposal itself, one for that proposal too.

    object_: the _EmProposeEmbargoActivity being withdrawn (inline typed
        object required — bare string IDs are rejected at construction time)
    context: the VulnerabilityCase the embargo was proposed for
    """

    object_: _EmProposeEmbargoActivity = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None


class _OwnerEmbargoDecisionMixin(DeferredBuild, as_Update):
    """The Case Owner's decision on a proposed embargo (ADR-0199).

    ``Update(EmbargoEvent)[context=VulnerabilityCase]`` setting the
    embargo's ``status``: the owner decides, so it sends the act itself, to
    the CASE_MANAGER, which admits it as the ledger entry or refuses it.
    The embargo is carried inline with its terms as proposed and the status
    the decision sets; an activation also carries it starting at its own
    ``published``, the moment it was accepted (VP-05-003).  An ``Update``
    that changes a term is refused, since terms change only by a revision
    proposal.  Only the case owner sends it.

    object_: the as_EmbargoEvent decided, inline, its ``status`` set
        (VAM-05-010)
    context: the VulnerabilityCase the embargo was proposed for
    in_reply_to: the id of the proposer's own ``Invite(EmbargoEvent)``,
        never an Invite the CASE_MANAGER relayed from it (RF-08-001, #6626)
    """

    object_: as_EmbargoEvent = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None
    in_reply_to: NonEmptyString = Field(default=...)

    # The status the embargo sets is the message (ADR-0199); collapsed to an
    # id on store, it would read back as the held record, with no status,
    # and match no pattern.
    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"object_"})


# Each decision names ``as_Update`` again after the shared base, so the docs
# ratchet that reads a class's verb from its last ``as_`` base finds it
# (``test/architecture/test_docs_activity_verbs.py``).
class _ActivateEmbargoActivity(_OwnerEmbargoDecisionMixin, as_Update):
    """The case owner activates a proposed embargo on the case (EA, EC).

    ``Update(EmbargoEvent{status: ACTIVE})``: the proposal already put the
    embargo on the case's register, so its activation is a change of its
    status (ADR-0199, ADR-0202).  A participant's consent is an answer to
    the Invite, ``Accept(Invite(EmbargoEvent))``.
    """


class _RejectEmbargoProposalActivity(_OwnerEmbargoDecisionMixin, as_Update):
    """The case owner rejects a proposed embargo on the case (ER, EJ).

    ``Update(EmbargoEvent{status: REJECTED})`` (ADR-0199), so a ``Reject``
    from the owner only ever means its own consent,
    ``Reject(Invite(EmbargoEvent))``.
    """


class _WithdrawFromEmbargoActivity(DeferredBuild, as_Leave):
    """A signatory withdraws from the embargo in force (MSM-07-010).

    ``Leave(EmbargoEvent)[context=VulnerabilityCase]``: the sender ends its
    own consent to the case's active embargo, which stays in force for
    everyone else (ADR-0122).  It answers no Invite, so it covers every
    signatory, including one made by seeding or by joining.  The case owner
    does not send it: it ends an embargo by terminating it.
    object_: the as_EmbargoEvent in force (inline, VAM-05-012)
    context: the VulnerabilityCase the embargo is on
    """

    object_: as_EmbargoEvent = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None


class _TerminateEmbargoActivity(DeferredBuild, as_Update):
    """The embargo in force on a case ends (ET; ADR-0203).

    ``Update(EmbargoEvent{status: TERMINATED, termination})[context=
    VulnerabilityCase]``: the embargo stays on the case, and its status
    changes.  The receiver terminates the embargo the ``Update`` carries when
    it is the one in force, cancelling every open proposal in the same step,
    so EM derives ``EXITED`` (MSM-07-006, ADR-0122).  The embargo is carried
    inline with its terms unchanged, its ``status`` set to ``TERMINATED``
    and its termination: the required cause (``END_TIME_REACHED`` included),
    and a human reason (``summary``) (EMB-13-010, ADR-0202); the act that
    caused the end is this activity's ``inReplyTo`` (RF-08-005).  The
    CASE_MANAGER sends it for an end it makes itself, and the Case Owner
    sends it to the CASE_MANAGER for its own early end, which the
    CASE_MANAGER admits as the ledger entry or refuses (ADR-0199).

    object_: the as_EmbargoEvent ended, inline, its ``status`` and
        ``termination`` set (VAM-05-010)
    context: the VulnerabilityCase the embargo is on
    """

    object_: as_EmbargoEvent = Field(
        default=..., validation_alias="object", serialization_alias="object"
    )
    context: as_VulnerabilityCaseRef = None

    # The status and termination the embargo carries are the message; an id
    # alone would read back as the held record and match no pattern.
    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"object_"})


class _AnnounceEmbargoTerminationActivity(DeferredBuild, as_Announce):
    """The CASE_MANAGER announces the end of an embargo (ADR-0203).

    ``Announce(<the termination Update>)``: sent after the ``Update``
    commits, to every active participant and every signatory the ledger
    fan-out no longer reaches (EMB-19-003, CM-31-009).  The ``Update``
    travels inline exactly as it was ledgered, its author's proof included
    (SIG-01-004), and ``inReplyTo`` names it, because its commit caused the
    ``Announce`` (ADR-0204).  It is the shared ``Announce`` of an admitted act
    (``announce_admitted_act_activity``), whose object is a termination.

    object_: the termination ``Update(EmbargoEvent)``, inline
    in_reply_to: that ``Update``'s id
    context: the VulnerabilityCase the embargo is on
    """

    object_: _TerminateEmbargoActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    in_reply_to: NonEmptyString = Field(default=...)
    context: as_VulnerabilityCaseRef = Field(...)

    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"object_"})


class _AnnounceEmbargoActivationActivity(DeferredBuild, as_Announce):
    """The CASE_MANAGER announces a shorter revision now in force (CM-31-030).

    ``Announce(<the activating Update>)``: sent to each signatory the ledger
    fan-out no longer reaches when a revision that ends no later than the
    embargo it replaced goes into force (ADR-0203).  The ``Update`` travels
    inline exactly as it was ledgered (SIG-01-004), and ``inReplyTo`` names
    it (ADR-0204).

    object_: the activating ``Update(EmbargoEvent)``, inline
    in_reply_to: that ``Update``'s id
    context: the VulnerabilityCase the embargo is on
    """

    object_: _ActivateEmbargoActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    in_reply_to: NonEmptyString = Field(default=...)
    context: as_VulnerabilityCaseRef = Field(...)

    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"object_"})


class _CreateEmbargoEventActivity(DeferredBuild, as_Create):
    """The CASE_MANAGER brought an embargo into existence with its case.

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying, in
    full, an ``EmbargoEvent`` the case's creation wrote, such as the default
    embargo (EP-04-002, CLP-07-013), labelled ``create_embargo_event``.  It
    follows the genesis entry.  The registry recognizes it, but no received
    use case handles it (ADR-0140): a participant takes the embargo from the
    ledger.

    object_: as_EmbargoEvent
    """

    object_: as_EmbargoEvent = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _CreateEmbargoConsentActivity(DeferredBuild, as_Create):
    """The CASE_MANAGER brought a consent row into existence (ADR-0122).

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying the
    row in full, such as the ``UNINVITED`` row a proposal writes for a
    participant (CLP-07-013), labelled ``create_embargo_consent``.  The
    registry recognizes it, but no received use case handles it (ADR-0140).

    object_: as_EmbargoConsent
    """

    object_: as_EmbargoConsent = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _UpdateEmbargoConsentActivity(DeferredBuild, as_Update):
    """The CASE_MANAGER changed a consent row (ADR-0122).

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying the
    changed row in full, such as a ``CARRY_OVER`` at activation or the
    CASE_MANAGER's own policy consent (CLP-07-013), labelled
    ``update_embargo_consent``.  The registry recognizes it, but no received
    use case handles it (ADR-0140).

    object_: as_EmbargoConsent
    """

    object_: as_EmbargoConsent = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
