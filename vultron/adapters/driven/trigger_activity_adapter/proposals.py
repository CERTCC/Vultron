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

"""CaseProposal trigger activity methods for :class:`TriggerActivityAdapter`.

The ``Create(CaseProposal)`` a report receiver sends to a case-actor service,
the ``Accept``/``Reject`` the CASE_MANAGER answers with, and the prepared
``Create(VulnerabilityCase)`` it re-sends after a crash (CP-05, CP-09).
Split from ``cases.py`` at the CS-18-001 module-size cap.
"""

import logging
from datetime import datetime
from typing import Any, cast

from pydantic import ValidationError

from vultron.adapters.received_archive import read_held_as_received
from vultron.core.models.activity import VultronCreateCaseActivity
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.actor import CoreActor
from vultron.core.models.case_proposal import CaseProposal
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.errors import (
    VultronActivityConstructionError,
    VultronAlreadyExistsError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.wire.as2.errors import VultronParseError
from vultron.wire.as2.factories import (
    embedded_as_received,
    object_as_carried,
    parse_submit_report_offer,
)
from vultron.wire.as2.factories.case import (
    accept_case_proposal_activity,
    create_case_proposal_activity,
    reject_case_proposal_activity,
)
from vultron.wire.as2.parser import parse_activity, parse_inline_object
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal

from ._base import (
    _create_and_seal,
    _seal,
    _stamped,
)

logger = logging.getLogger(__name__)


def _proposal_as_received(proposal: dict, label: str) -> as_CaseProposal:
    """*proposal* as the reply embeds it: exactly the JSON given.

    The proposal is another actor's object, so the reply carries it exactly
    as it sat in the signed ``Create`` that carried it, the Reporter's
    ``Offer`` in its ``inReplyTo`` included with that author's proof, never
    a re-dump of a parsed copy (SIG-01-004, ADR-0222).  Core hands that JSON
    on (``CreateCaseProposalReceivedUseCase``); it is validated as an
    ``as_CaseProposal`` for the reply's construction, and the copy's AS2
    form is the JSON itself (:func:`object_as_carried`).

    Raises:
        VultronValidationError: *proposal*, or the Offer it carries, is not
            valid.  The proposal is peer-supplied, so a malformed one refuses
            the sender's message (a ``VultronRefusalError``), never an
            internal error (BTND-09-004).
    """
    try:
        # Validated as the parser validated it on arrival: a key no
        # vocabulary names, such as an extension or the Offer's proof, is
        # set aside and stays in the JSON the reply embeds (MV-11-003).
        wire_proposal = parse_inline_object(proposal, as_CaseProposal)
        offer_body = proposal.get("inReplyTo")
        if isinstance(offer_body, dict):
            # The Offer is the Reporter's act: it must parse as one.
            parse_submit_report_offer(
                cast(
                    as_Offer, parse_activity(cast(dict[str, Any], offer_body))
                )
            )
    except (
        ValidationError,
        VultronParseError,
        VultronActivityConstructionError,
    ) as exc:
        raise VultronValidationError(
            f"{label}: the proposal to embed is not a valid as_CaseProposal"
        ) from exc
    return object_as_carried(wire_proposal, proposal)


class _ProposalsMixin:
    """CaseProposal round-trip methods (CP-05-002/003/004/005)."""

    _dl: CaseOutboxPersistence

    def create_case_proposal(
        self,
        proposal: CaseProposal,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Render and persist *proposal* as a ``Create(CaseProposal)``.

        *proposal* is the report receiver's core ``CaseProposal``, as its
        conversion built it or as the receiver changed it since (CP-01-026);
        its ``caseInputs`` travel as given.

        When ``inReplyTo`` names an ``Offer(VulnerabilityReport)`` this store
        holds, it is carried whole, as received (CP-01-008): the case-actor
        has never seen it, and a sender inlines what it introduces
        (ADR-0107).  That is how the Reporter's proposed embargo terms reach
        case creation (EP-04-004).  Otherwise the id alone is carried.

        The proposer's own profile, read from this store with its
        ``embargo_policy`` when it has published one, travels inline as the
        Create's ``actor`` (CP-01-010): it is the only place the CASE_MANAGER
        reads the CASE_OWNER's actor default from.

        Per CP-04-001, CP-04-002.

        Raises:
            ValueError: when the proposer's own profile is not in this
                store.
            TypeError: when the proposer's record is not an actor.
        """
        # Before anything is persisted: a proposal without the profile would
        # be refused at the CASE_MANAGER's parse edge (CP-01-010).
        sender = self._sender_profile(proposal.attributed_to)
        offer_id = proposal.in_reply_to
        if isinstance(offer_id, str):
            report = proposal.object_
            report_id = report if isinstance(report, str) else report.id_
            held = self._held_report_offer(offer_id, report_id)
            if held is not None:
                # A copy, so the caller's proposal is left as it gave it;
                # the assignment is validated (CP-01-008, ARCH-21-001).
                proposal = proposal.model_copy()
                proposal.in_reply_to = held
        # Persist the proposal so the outbox expansion path can find it
        # when the as_Create activity is read back from the DataLayer.
        try:
            self._dl.create(proposal)
        except VultronAlreadyExistsError:
            logger.debug(
                "create_case_proposal: proposal '%s' already exists"
                " — skipping",
                proposal.id_,
            )
        recipients = to if to is not None else [proposal.target]
        activity = create_case_proposal_activity(
            actor=sender,
            proposal=proposal,
            to=recipients,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "create_case_proposal")

    def _held_report_offer(
        self, offer_id: str, report_id: str
    ) -> as_Offer | None:
        """The ``Offer(VulnerabilityReport)`` *offer_id* as this actor holds it.

        A received Offer is parsed from the body its intake recorded, never
        read under the id its sender chose (DL-06-006); an Offer this actor
        sent is held under its own id (:func:`read_held_as_received`).  A
        received Offer is carried as the Reporter sent it, every field
        included, so the case-actor reads the Reporter's own terms (CP-01-008,
        DL-06-004).  ``None``, with a warning, when the store holds no such
        Offer: the proposal then names the Offer by id only (CP-01-007).
        """
        try:
            held = read_held_as_received(
                self._dl, offer_id, "Offer(VulnerabilityReport)"
            )
            _, offer = parse_submit_report_offer(cast(as_Offer, held))
            offer = embedded_as_received(offer, held)
        except (VultronNotFoundError, VultronActivityConstructionError) as exc:
            logger.warning(
                "create_case_proposal: offer '%s' for report '%s' is not"
                " in this store as an Offer (%s); the proposal names it"
                " by id only (CP-01-007)",
                offer_id,
                report_id,
                exc,
            )
            return None
        return offer

    def _sender_profile(self, actor_id: str) -> CoreActor | as_Actor:
        """Return *actor_id*'s own profile from this store (CP-01-010).

        Raises:
            ValueError: when the store holds no record for *actor_id*.
            TypeError: when the record for *actor_id* is not an actor.

        A proposal without the profile would be refused at the CASE_MANAGER's
        parse edge, so it is not built.
        """
        profile = self._dl.read(actor_id)
        if profile is None:
            raise ValueError(
                f"create_case_proposal: the proposing actor '{actor_id}' has"
                " no actor record in its own store to send inline as the"
                " Create's actor (CP-01-010)"
            )
        if not isinstance(profile, (CoreActor, as_Actor)):
            raise TypeError(
                f"create_case_proposal: the record for '{actor_id}' is a"
                f" {type(profile).__name__}, not an actor profile to send"
                " inline as the Create's actor (CP-01-010)"
            )
        return profile

    def reject_case_proposal(
        self,
        actor: str,
        proposal: dict,
        to: list[str] | None = None,
        summary: str | None = None,
        *,
        in_reply_to: str,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a ``Reject(CaseProposal)`` activity.

        Rebuilds the ``as_CaseProposal`` from the wire dict the inbound
        ``Create`` carried, so the Reject embeds the proposal inline exactly as
        the report receiver sent it (CP-05-004, CP-05-009).

        The proposal is persisted alongside the activity for the same reason
        ``create_case_proposal`` persists it: storage dehydrates an inline
        Activity sub-field to its URI, so the outbox expansion path resolves the
        proposal by reading it back. Without the stored object the report receiver would
        receive a Reject whose ``object_`` is a bare URI it cannot dereference —
        the AKM-03-003 failure that #2482 found on the Create side.  Storing an
        activity payload is not case state; declining still creates no case,
        participant, or ledger entry.

        *in_reply_to* names the ``Create(CaseProposal)`` the Reject answers
        (RF-08-001).

        Per CP-05-002, CP-05-004.
        """
        # `attributed_to` is a required `NonEmptyString` (CP-01-003), so a
        # proposal with no proposer is refused here rather than needing a
        # downstream guard for a case that cannot reach one.
        #
        # Wrapped as a VultronValidationError: the proposal is peer-supplied,
        # so a malformed one refuses the sender's message.  Any other error
        # crossing the port boundary, a bare ValidationError or a
        # construction error included, is one BTBridge classifies as
        # internal_error=True — reporting someone else's bad message as a
        # fault in this service (BTND-09-004).
        wire_proposal = _proposal_as_received(proposal, "reject_case_proposal")
        try:
            self._dl.create(wire_proposal)
        except VultronAlreadyExistsError:
            logger.debug(
                "reject_case_proposal: proposal '%s' already exists — skipping",
                wire_proposal.id_,
            )
        # The proposing report receiver is the only party owed the refusal.
        recipients = (
            to if to is not None else [str(wire_proposal.attributed_to)]
        )
        extra: dict[str, Any] = {}
        if summary is not None:
            extra["summary"] = summary
        activity = reject_case_proposal_activity(
            actor_id=actor,
            proposal=wire_proposal,
            to=recipients,
            in_reply_to=in_reply_to,
            **extra,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "reject_case_proposal")

    def accept_case_proposal(
        self,
        actor: str,
        proposal: dict,
        to: list[str],
        result: str | None = None,
        *,
        in_reply_to: str,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist an ``Accept(CaseProposal)`` activity.

        The CASE_MANAGER sends this to acknowledge that it will open (or has
        already opened) a case for the report receiver's proposal (CP-05-002).  The
        proposal is embedded inline exactly as the report receiver sent it (AKM-03-003),
        and *result* carries the URI of the case the Accept ties to — the
        existing case for a duplicate proposal (CP-05-006), the new one
        otherwise.  *in_reply_to* names the ``Create(CaseProposal)`` the
        Accept answers (RF-08-001).

        The Accept's id is derived from the proposal, so a duplicate proposal
        is answered with the stored Accept under its original id and sealed
        body, never a second Accept (CP-05-006, ID-04-004).  That body names
        the ``Create`` the first delivery carried, even when the duplicate
        came in another ``Create``.
        """
        wire_proposal = _proposal_as_received(proposal, "accept_case_proposal")
        # Persisted alongside the activity for the reason ``reject_case_proposal``
        # gives: storage dehydrates an inline sub-object to its URI, and a
        # read-back of the Accept should still show the proposal it answers.
        # Delivery does not depend on this — the sealed body carries the
        # proposal inline regardless (VM-08-003).
        try:
            self._dl.create(wire_proposal)
        except VultronAlreadyExistsError:
            logger.debug(
                "accept_case_proposal: proposal '%s' already exists — skipping",
                wire_proposal.id_,
            )
        extra: dict[str, Any] = {}
        if result is not None:
            extra["result"] = result
        activity = accept_case_proposal_activity(
            actor_id=actor,
            proposal=wire_proposal,
            to=to,
            id_=derived_activity_id(
                "accept-case-proposal", actor, wire_proposal.id_
            ),
            in_reply_to=in_reply_to,
            **extra,
            at=at,
        )
        # One transaction: the sender sequence the stamp allocates is used
        # only when the body carrying it is sealed (SYNC-21-003).
        with self._dl.transaction():
            activity = _stamped(self._dl, activity)
            try:
                self._dl.create(activity)
            except VultronAlreadyExistsError:
                logger.info(
                    "accept_case_proposal: activity '%s' already exists"
                    " — skipping",
                    activity.id_,
                )
            return _seal(self._dl, activity)

    def emit_prepared_create_case(self, payload: dict) -> tuple[str, str]:
        """Persist and seal a ``Create(VulnerabilityCase)`` the node prepared.

        ``EmitCreateVulnerabilityCaseNode`` builds the activity, with the
        inline case and an id derived from the proposal (CP-05-005), and
        passes its AS2 rendering as *payload*.  Rebuilding it here rather than
        in the emitting node keeps the persist-and-seal step in the adapter,
        where every other outbound activity gets it, so the body the outbox
        delivers is the body sealed here (VM-08-003).

        Persisting is idempotent on the activity id: a redelivered proposal
        finds the record already present and seals nothing new.
        """
        try:
            activity = VultronCreateCaseActivity.model_validate(payload)
        except ValidationError as exc:
            raise VultronActivityConstructionError(
                "emit_prepared_create_case: the stored payload is not a valid"
                " Create(VulnerabilityCase)"
            ) from exc
        if self._dl.read(activity.id_) is None:
            self._dl.create(activity)
        return _seal(self._dl, activity)
