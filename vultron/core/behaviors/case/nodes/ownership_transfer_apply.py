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

"""The CASE_MANAGER's application of an accepted ownership transfer (CM-21).

- :class:`AcceptCaseOwnershipTransferNode` — transfers ownership to a named
  actor.
- :class:`AcceptRecordedOwnershipOfferNode` — transfers ownership to the
  transferee of the Offer the CASE_MANAGER recorded (CM-21-011).

Both commit each changed object as its own ledger entry (CLP-07-013,
ADR-0124), then move ``CVDRole.CASE_OWNER`` and ``attributed_to`` in one
write (CM-21-004), all in the node's one transaction (ADR-0146).
Re-exported from ``ownership_transfer``.
"""

import logging
from typing import TYPE_CHECKING, Any, cast

from py_trees.common import Status

from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_entries import (
    ComposesLedgerCommits,
    PlannedLedgerEntry,
)
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_semantic_types import (
    UPDATE_CASE_OWNER_SEMANTIC_TYPE,
    UPDATE_CASE_PARTICIPANT_SEMANTIC_TYPE,
)
from vultron.core.participants.ownership_offer import recorded_ownership_offer
from vultron.core.participants.recipients import listed_participant_record
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.sync_helpers import at_stored_position
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronBTInternalError,
    VultronNotFoundError,
    VultronOwnRecordMissingError,
    VultronRefusalError,
    VultronWiringError,
    own_record_expected,
)
from vultron.primitives import normalise_actor_id

if TYPE_CHECKING:
    from vultron.core.ports.trigger_activity import TriggerActivityPort

logger = logging.getLogger(__name__)


class _TransferCaseOwnershipNode(
    ReceivedRequestInputMixin, ComposesLedgerCommits, StateWriteCapable
):
    """Apply an ownership-transfer acceptance to the case record.

    Enforces the at-most-one CASE_OWNER invariant atomically (CM-21-001,
    CM-21-004) by:

    1. Reading all objects that need mutation (case + affected participants).
    2. Applying all role changes in memory.
    3. Recording each changed object as its own CASE_MANAGER-authored ledger
       entry, after the ``Accept`` entry the commit tree wrote (CLP-07-013,
       ADR-0124): the previous owner's participant record, the new owner's,
       then the case.  Each entry is an ``Update`` carrying the object in
       full, so a replica copies it and derives nothing (CM-23-016).  The
       entries are handed, in that order, to the commit loop this node holds
       as its child (:class:`~vultron.core.behaviors.sync.commit_entries.ComposesLedgerCommits`,
       BT-25-001); the case entry is built only once the participant entries
       have committed, as it carries the case at the position they moved it
       to (SYNC-16-005).
    4. Saving every mutated object in a single ``save_many`` call, once
       every entry has committed, so no partial state is ever visible to
       other readers (CM-21-004).

    The entries, the save and the step run in the node's one DataLayer
    transaction (ADR-0146), so a change is never made without its entry:
    when any entry is refused, the entries committed before it roll back
    with the rest and nothing changes.  The entries' ids derive from the act
    they follow, so a run that commits an entry its earlier run committed
    records nothing new (ID-04-004).

    Specifically:

    * Removes ``CVDRole.CASE_OWNER`` from the previous owner's participant
      record (CM-21-003).
    * Updates ``VulnerabilityCase.attributed_to`` to the new owner's ID.
    * Adds ``CVDRole.CASE_OWNER`` to the new owner's participant record
      (CM-21-002).

    The previous owner retains all other roles and remains a case participant.
    Role-gated nodes (e.g. ``create_case_manager_gated_tree``) read
    ``CaseParticipant.case_roles`` — not ``attributed_to`` — so both fields
    must be kept in sync (CM-21-002).

    The entries are recorded in that order so no replica holds two owners
    between them (CM-21-001, CM-21-023).  A previous owner whose record the case does
    not index is not changed, so it has no entry.  A new owner with no
    record is a fault, not a skip: the strip would leave the case with no
    ``CASE_OWNER`` holder at all, so the node raises before it changes
    anything (CM-21-001, CM-21-004).  The Accept's guards admit only an
    active transferee (CM-21-022), so reaching it means the store lost the
    record the guards read.

    Idempotent: when the case is already owned by the new owner, returns
    ``SUCCESS`` without mutation.

    Returns ``FAILURE`` when the DataLayer is unavailable or the case is not
    found, when the new owner cannot be named, when an entry's build is
    refused, or when the ledger refuses an entry; ``SUCCESS`` otherwise.
    A missing
    trigger-activity port raises before this node changes anything: without
    it no entry can be built (ARCH-15-001).  So does a new owner with no
    participant record (``VultronBTInternalError``, above).  The node is an effect of the
    received ``Accept``, so that entry is already committed by then.

    Subclasses name the new owner through :meth:`_new_owner_id`, and the act
    the entries follow through :meth:`_cause_id`.  Each entry names the
    received ``Accept`` that caused it in ``inReplyTo`` (ADR-0204,
    CM-24-023).
    """

    def __init__(self, case_id: str, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self._to_save: list[Any] = []
        self._transfer_ids: tuple[str | None, str] = (None, "")

    def _new_owner_id(self) -> str:
        """The actor that becomes the Case Owner.

        Raises:
            VultronNotFoundError: the new owner cannot be named.
        """
        raise NotImplementedError

    def _cause_id(self) -> str:
        """The act the consequence entries follow; their ids derive from it.

        One transfer's change to one object is one entry, so a re-run names
        the entry its first run committed (ID-04-004).
        """
        raise NotImplementedError

    def _read_case(self) -> VulnerabilityCase | None:
        # Regime 1 (ADR-0087): canonical FAILURE feedback+log via the helper;
        # this method maps the failure to its None → caller-FAILURE contract.
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return None
        return case

    def _resolve_participant(
        self, actor_id: str, case: VulnerabilityCase
    ) -> CaseParticipant | None:
        """Return the ``CaseParticipant`` for *actor_id*, or ``None``.

        Read through the lookup the Accept's active-transferee guard uses
        (:func:`~vultron.core.participants.recipients.listed_participant_record`),
        so a record the guard admitted, stored or carried inline, is the one
        this node changes (CM-21-022).
        """
        assert self.datalayer is not None
        if actor_id not in case.actor_participant_index:
            self.logger.warning(
                "%s: actor '%s' not found in actor_participant_index for"
                " case '%s' — CVDRole.CASE_OWNER role update skipped",
                self.name,
                actor_id,
                self.case_id,
            )
            return None
        participant = listed_participant_record(case, self.datalayer, actor_id)
        if participant is None:
            self.logger.warning(
                "%s: actor '%s' has no CaseParticipant record in case '%s'"
                " — CVDRole.CASE_OWNER role update skipped",
                self.name,
                actor_id,
                self.case_id,
            )
            return None
        return participant

    def _require_new_owner(
        self, new_owner_id: str, case: VulnerabilityCase
    ) -> CaseParticipant:
        """Return the new owner's ``CaseParticipant``; there must be one.

        Raises:
            VultronBTInternalError: *case* holds no record for the new
                owner, so granting it ``CASE_OWNER`` is impossible and the
                strip would leave the case with no owner (CM-21-001).
        """
        participant = self._resolve_participant(new_owner_id, case)
        if participant is None:
            raise VultronBTInternalError(
                f"{self.name}: new owner '{new_owner_id}' has no"
                f" CaseParticipant record in case '{self.case_id}'; moving"
                " ownership would leave the case with no CASE_OWNER"
                " (CM-21-001, CM-21-004)"
            )
        return participant

    def update(self) -> Status:
        self._to_save = []
        if (f := self._require_datalayer()) is not None:
            self.logger.error("%s: DataLayer not available", self.name)
            return f
        try:
            # The new owner is named in a received or recorded activity, in
            # its writer's spelling; the case and its index take the
            # canonical one (OID-01-006, #5919).
            new_owner_id = normalise_actor_id(self._new_owner_id())
        except VultronNotFoundError as exc:
            self.feedback_message = f"{self.name}: no new owner to name: {exc}"
            self.logger.warning("%s", self.feedback_message)
            return Status.FAILURE
        return self._transfer(new_owner_id)

    def _transfer(self, new_owner_id: str) -> Status:
        case = self._read_case()
        if case is None:
            return Status.FAILURE

        current_owner_id = case.attributed_to
        if current_owner_id == new_owner_id:
            self.logger.info(
                "%s: case '%s' already owned by '%s' — skipping (idempotent)",
                self.name,
                self.case_id,
                new_owner_id,
            )
            return Status.SUCCESS

        # Every change gets an entry, so the port that builds them must be
        # here before anything is changed (CLP-07-013).
        trigger_activity = self._require_trigger_activity_port()

        # --- Read phase: collect every object that must change ---------------
        to_save: list[Any] = []

        old_participant: CaseParticipant | None = None
        if current_owner_id is not None:
            old_participant = self._resolve_participant(current_owner_id, case)

        new_participant = self._require_new_owner(new_owner_id, case)

        # --- Mutate phase: all changes in memory, nothing written yet --------

        # CM-21-003: strip CASE_OWNER from the previous owner.
        if old_participant is not None:
            old_participant.remove_role(CVDRole.CASE_OWNER)
            to_save.append(old_participant)
            self.logger.info(
                "%s: will remove CVDRole.CASE_OWNER from participant '%s'"
                " (case '%s') — CM-21-003",
                self.name,
                case.actor_participant_index.get(current_owner_id),
                self.case_id,
            )

        # CM-21-024: update attributed_to.

        case.attributed_to = new_owner_id
        to_save.append(case)

        # CM-21-002: grant CASE_OWNER to the new owner.
        new_participant.add_role(CVDRole.CASE_OWNER)
        to_save.append(new_participant)
        self.logger.info(
            "%s: will grant CVDRole.CASE_OWNER to participant '%s'"
            " (case '%s') — CM-21-002",
            self.name,
            new_participant.id_,
            self.case_id,
        )

        # --- Record phase: one entry per changed object, committed by the
        # loop after this step and before the change is saved (CLP-07-013)
        try:
            entries = self._consequence_entries(
                trigger_activity,
                [p for p in (old_participant, new_participant) if p],
                case,
            )
        except VultronRefusalError as exc:
            self.feedback_message = f"{self.name}: {exc}"
            self.logger.debug("%s", self.feedback_message)
            return Status.FAILURE
        self._to_save = to_save
        self._transfer_ids = (current_owner_id, new_owner_id)
        self._publish_entries(entries)
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        """Save every changed object in one ``save_many`` (CM-21-004)."""
        # Saved at the position the commits moved it to (SYNC-16-005).
        datalayer = cast(CaseOutboxPersistence, self.datalayer)
        datalayer.save_many(
            [
                (
                    at_stored_position(obj, datalayer)
                    if isinstance(obj, VulnerabilityCase)
                    else obj
                )
                for obj in self._to_save
            ]
        )
        current_owner_id, new_owner_id = self._transfer_ids
        self.logger.info(
            "%s: atomically transferred ownership of case '%s' from '%s'"
            " to '%s' (%d object(s) saved) — CM-21-004",
            self.name,
            self.case_id,
            current_owner_id,
            new_owner_id,
            len(self._to_save),
        )
        return Status.SUCCESS

    def _on_commit_refused(self, reason: str) -> Status:
        """``FAILURE`` naming the refused entry; nothing is changed.

        The tick's writes, the entries committed before the refused one
        included, are already rolled back.  The base class has logged the
        refusal; only the received runner reports it (SL-03-002).  A refused
        build of the case entry names no entry: its reason is the refusal's.

        Raises:
            VultronWiringError: the loop stopped at no entry of this node.
        """
        refused = self._refused_entry()
        if refused is None and self._refused_index() is not None:
            self.feedback_message = f"{self.name}: {reason}"
            return Status.FAILURE
        if refused is None:
            raise VultronWiringError(
                f"{self.name}: a refused commit stopped at no entry of the"
                f" transfer of case '{self.case_id}': {reason}"
            )
        self.feedback_message = (
            f"{self.name}: ledger commit failed for"
            f" {refused.semantic_type}/{refused.object_id}: {reason}"
        )
        return Status.FAILURE

    def _consequence_entries(
        self,
        trigger_activity: TriggerActivityPort,
        participants: list[CaseParticipant],
        case: VulnerabilityCase,
    ) -> list[LedgerEntryToCommit | PlannedLedgerEntry]:
        """Each changed participant record's entry, then the changed *case*'s.

        The participant entries are built now; the case entry is built only
        once they have committed, because it carries the case at the ledger
        position they moved it to (SYNC-16-005).

        Raises:
            VultronError: a participant entry could not be built.
        """
        actor_id = cast(str, self.actor_id)
        cause_id = self._cause_id()
        in_reply_to = self._followed_act_id()
        entries: list[LedgerEntryToCommit | PlannedLedgerEntry] = [
            self._entry(
                UPDATE_CASE_PARTICIPANT_SEMANTIC_TYPE,
                trigger_activity.record_case_participant_updated(
                    participant=participant,
                    case_id=self.case_id,
                    actor=actor_id,
                    cause_id=cause_id,
                    in_reply_to=in_reply_to,
                    at=self._require_act_instant(),
                ),
            )
            for participant in participants
        ]

        def _build_case_entry() -> LedgerEntryToCommit:
            return self._entry(
                UPDATE_CASE_OWNER_SEMANTIC_TYPE,
                trigger_activity.record_case_owner_updated(
                    case=at_stored_position(
                        case, cast(CaseOutboxPersistence, self.datalayer)
                    ),
                    actor=actor_id,
                    cause_id=cause_id,
                    in_reply_to=in_reply_to,
                    at=self._require_act_instant(),
                ),
            )

        entries.append(
            PlannedLedgerEntry(
                build=_build_case_entry, refused_build_fails=True
            )
        )
        return entries

    def _entry(
        self, semantic_type: str, built: tuple[str, str]
    ) -> LedgerEntryToCommit:
        """The entry recording one built ``(activity_id, sealed_blob)``."""
        activity_id, blob = built
        return self._sent_activity_entry(
            case_id=self.case_id,
            activity_id=activity_id,
            activity_blob=blob,
            semantic_type=semantic_type,
        )


class AcceptCaseOwnershipTransferNode(_TransferCaseOwnershipNode):
    """Transfer the case's ownership to a named actor (CM-21-001 – CM-21-004).

    *cause_id* names the act the transfer answers, from which the
    consequence entries' ids derive (see :meth:`_cause_id`).
    """

    def __init__(
        self,
        case_id: str,
        new_owner_id: str,
        cause_id: str,
        name: str | None = None,
    ) -> None:
        super().__init__(case_id=case_id, name=name)
        self.new_owner_id = new_owner_id
        self.cause_id = cause_id

    def _new_owner_id(self) -> str:
        return self.new_owner_id

    def _cause_id(self) -> str:
        return self.cause_id


class AcceptRecordedOwnershipOfferNode(_TransferCaseOwnershipNode):
    """Transfer the case's ownership to the transferee of a recorded Offer.

    The new owner is read from the ownership-transfer Offer the CASE_MANAGER
    made and recorded, which *offer_id* names (CM-21-005), never from the
    sender of the Accept (CM-21-011).  Runs only
    at the CASE_MANAGER, so the executing actor is the Offer's issuer.  The
    consequence entries follow the Offer the Accept names.
    """

    def __init__(
        self,
        case_id: str,
        offer_id: str | None,
        name: str | None = None,
    ) -> None:
        super().__init__(case_id=case_id, name=name)
        self.offer_id = offer_id

    def _new_owner_id(self) -> str:
        assert self.datalayer is not None
        if self.offer_id is None or self.actor_id is None:
            raise VultronOwnRecordMissingError(
                "Ownership-transfer Offer", str(self.offer_id)
            )
        # The guards found the Offer recorded earlier in this run, so a miss
        # on this re-read is this actor's own (#6922).
        with own_record_expected():
            return recorded_ownership_offer(
                self.datalayer, self.case_id, self.offer_id
            ).transferee_id

    def _cause_id(self) -> str:
        # _new_owner_id already refused an Accept naming no Offer.
        return cast(str, self.offer_id)


__all__ = [
    "AcceptCaseOwnershipTransferNode",
    "AcceptRecordedOwnershipOfferNode",
    "_TransferCaseOwnershipNode",
]
