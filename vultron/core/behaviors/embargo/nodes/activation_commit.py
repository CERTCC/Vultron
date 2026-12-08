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

"""The CASE_MANAGER's activation: decide, commit the entries, then apply.

The case owner's ``Update(EmbargoEvent{status: ACTIVE})`` activates a proposal
(ADR-0180).  As the CASE_MANAGER, :class:`CommitAndApplyEmbargoActivationNode`
follows the copy model (ADR-0124, #4294):

1. **Decide** —
   :meth:`~vultron.core.services.embargo_lifecycle.EmbargoLifecycle.decide_activation`
   checks the proposal is open and P/X/A is clear (EMB-02-002), decides the
   EP-05-001 / EP-05-003 arm and names every change; nothing is written.
2. **Trial, commit, apply** — the node trial-applies every change through
   the one apply function, its child (the work-list loop over the commit
   subtree, BT-25-002) commits the entries in order, and only then is the
   result saved
   (:class:`~vultron.core.behaviors.embargo_entry_commits.ComposesEmbargoEntryCommits`):

   - the activation, which is the whole ``ACTIVATE`` register step, the
     ``SUPERSEDE`` of the embargo in force included, and states the owner's
     ``AGREED`` row (CLP-07-013, MSM-07-028).  On the trigger path the node
     builds and commits it; on the received path the guarded commit
     committed it, in this act's transaction, before this node runs
     (ADR-0151), so it has no commit step here;
   - one CASE_MANAGER ``Update(EmbargoConsent)`` per ``CARRY_OVER`` row
     (EP-05-003), after the activation.

A commit that fails leaves every change unwritten (CLP-07-013, ADR-0146):
with the activation unrecorded, the register, EM and the consent rows are as
they were.
"""

from datetime import datetime
from typing import cast

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO_ID
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.embargo.copy_commit import (
    PlannedEmbargoEntry,
    consent_row_entry,
    read_embargo_case_file,
    trial_apply,
)
from vultron.core.behaviors.embargo.nodes.activation_effect import (
    EMBARGO_ACTIVATION_SEMANTIC_TYPE,
)
from vultron.core.behaviors.embargo.nodes.manager_commit import (
    EmbargoActivityBuilder,
)
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.narrative_log import log_em_transition
from vultron.core.behaviors.node_logger import fail_with_error
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_entries import PlannedLedgerEntry
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.embargo_apply import (
    ConsentRowChange,
    EmbargoCaseFile,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.base import VultronEvent
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.services.carried_embargo import start_held_embargo
from vultron.core.services.embargo_lifecycle import (
    ActivationDecision,
    EmbargoLifecycle,
    EmbargoLifecycleResult,
    ParticipantConsentChange,
)
from vultron.errors import (
    VultronError,
    VultronRefusalError,
    VultronWiringError,
)


def received_acceptance_instant(node_name: str, event: object) -> datetime:
    """The moment the owner accepted, read from its received activation.

    The ``published`` of the owner's ``Update(EmbargoEvent{status: ACTIVE})``
    as received: the instant the owner made its act, which the activated
    entry stores as its start (VP-05-003).  Every replica copying the
    ledger entry reads the same ``published`` from the entry's payload.
    The activation carries the embargo starting then, or states no start
    and leaves the ``published`` to be its start (VAM-05-008).  One whose
    embargo states another start is refused: every node stores the
    ``published``, and the ledgered ``Update`` must not say otherwise.

    Raises:
        VultronWiringError: *event* is not a received event carrying its
            activity, so the tree was built without ``/activity``
            (ARCH-15-001).
        VultronRefusalError: the carried embargo states a start other than
            the activation's ``published`` (VAM-05-008).
    """
    if not isinstance(event, VultronEvent) or event.activity is None:
        raise VultronWiringError(
            f"{node_name}: no received activation on the blackboard to read"
            " its acceptance instant from (ARCH-15-001)"
        )
    accepted_at = event.activity.published
    # The received activation carries its embargo inline: the event's
    # required slot refuses a bare id at the edge (VAM-05-010).
    carried = event.activity.object_
    if (
        isinstance(carried, EmbargoEvent)
        and (stated := carried.start_time) is not None
        and stated != accepted_at
    ):
        raise VultronRefusalError(
            f"the activation of embargo '{carried.id_}' states"
            f" its start as {stated.isoformat()}, not its own published"
            f" {accepted_at.isoformat()}: an embargo begins at the moment it"
            " is accepted, so the activation carries it starting then, or"
            " states no start (VP-05-003, VAM-05-008)"
        )
    return accepted_at


class CommitAndApplyEmbargoActivationNode(
    _CommitCaseManagerActivityBase, StateWriteCapable
):
    """Activate a proposal as the CASE_MANAGER, committing before writing.

    *builder* is the trigger use case's activation builder: the node commits
    the activation it builds, addressed to nobody, since every replica
    learns it from the entry (EP-09-007).  ``None`` on the received path,
    where the guarded commit has already committed the owner's activation,
    in the same act's transaction; the received
    activity on ``/activity`` names the cause of the carry-over entries.

    FAILURE, with the error in ``result_out["error"]`` and nothing committed
    or written, when the decision or the trial apply refuses the activation.
    A commit that fails raises, as every CASE_MANAGER commit does
    (BT-14-001), and so do an activation that cannot be built because the
    case vanished after the decision (``VultronOwnStateError``) and a
    miswired tree (no factory, or no received activity to name as the
    carry-overs' cause).  Either way nothing the act wrote is kept: the
    entries commit through the node's work-list loop, in its one
    transaction (ADR-0146).  On SUCCESS ``result_out``
    holds ``em_before``, ``em_after`` and the ``lifecycle_result`` the
    trigger use case reports.  The activated entry and the held record
    start at the moment the owner accepted (VP-05-003).  The case is read
    from ``/case_id`` and the embargo from ``/embargo_id`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_CommitCaseManagerActivityBase.INPUT_PORTS,
        **act_key_ports(EMBARGO_ID),
        "activity": PortInformation(data_type=object, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(EMBARGO_ID),
            "activity": "/activity",
        }

    def __init__(
        self,
        result_out: dict[str, object],
        builder: EmbargoActivityBuilder | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(
            semantic_type=EMBARGO_ACTIVATION_SEMANTIC_TYPE,
            name=name,
        )
        self._result_out = result_out
        self._builder = builder
        self._event: object | None = None
        self._accept_id: str | None = None
        self._decided: tuple[EmbargoCaseFile, ActivationDecision] | None = None

    def initialise(self) -> None:
        super().initialise()
        self._embargo_id = act_value(self, EMBARGO_ID, str)
        self._event = self._try_get_input("activity")
        self._accept_id = None

    def _build(self, to: list[str] | None) -> tuple[str, str]:
        assert self._builder is not None  # only the trigger path commits
        activity_id, blob = self._builder(to)
        self._accept_id = activity_id
        return activity_id, blob

    def _accepted_at(self) -> datetime:
        """The moment the owner accepted the embargo (VP-05-003).

        On the trigger path the owner is this act's actor, so it is the act's
        instant, the ``published`` of the activation it commits; on the
        received path, the received activation's ``published``.
        """
        if self._builder is not None:
            return self._require_act_instant()
        return received_acceptance_instant(self.name, self._event)

    def _cause_id(self) -> str:
        """The activation the carry-over entries follow."""
        if self._builder is not None:
            assert self._accept_id is not None  # committed first
            return self._accept_id
        event = self._event
        if not isinstance(event, VultronEvent):
            raise VultronWiringError(
                f"{self.name}: no received activation on the blackboard to name"
                " as the cause of the carry-over entries (ARCH-15-001)"
            )
        return event.activity_id

    def _row_commit(self, change: ConsentRowChange) -> PlannedLedgerEntry:
        """A carry-over row's entry, built once the activation committed."""

        def _build() -> LedgerEntryToCommit:
            commit = consent_row_entry(
                trigger_activity=self._require_trigger_activity_port(),
                actor_id=cast(str, self.actor_id),
                case_id=self._act_case_id(),
                change=change,
                cause_id=self._cause_id(),
                # The activation they follow, received or the trigger's own:
                # a later step names the act it follows (RF-08-005,
                # ADR-0204).
                in_reply_to=self._cause_id(),
                at=self._require_act_instant(),
            ).commit
            assert commit is not None  # a consent-row entry always commits
            return commit.build()

        return PlannedLedgerEntry(build=_build)

    def _planned(
        self, decision: ActivationDecision
    ) -> list[PlannedEmbargoEntry]:
        accept = self._built_act_entry() if self._builder is not None else None
        return [
            PlannedEmbargoEntry(change=decision.step, commit=accept),
            *(
                [PlannedEmbargoEntry(change=decision.owner_agreement)]
                if decision.owner_agreement is not None
                else []
            ),
            *(
                PlannedEmbargoEntry(change=row, commit=self._row_commit(row))
                for row in decision.carry_overs
            ),
        ]

    def _refuse(self, exc: VultronError) -> Status:
        self._result_out["error"] = exc
        return fail_with_error(self, exc)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        dl = cast(CaseOutboxPersistence, self.datalayer)
        self._decided = None
        try:
            before = read_embargo_case_file(dl, self._act_case_id())
            decision = EmbargoLifecycle(persistence=dl).decide_activation(
                before, self._embargo_id, accepted_at=self._accepted_at()
            )
            # The trial applies every entry before the first commit, so a
            # refused step commits nothing.  A commit that fails raises past
            # this: it is not a refusal (BT-14-001).
            self._plan_embargo_entries(
                self._act_case_id(), self._planned(decision)
            )
        except VultronRefusalError as exc:
            return self._refuse(exc)
        self._decided = (before, decision)
        return Status.SUCCESS

    def _after_embargo_entries(self) -> Status:
        status = super()._after_embargo_entries()
        assert self._decided is not None  # planned by update()
        before, decision = self._decided
        if status == Status.SUCCESS:
            # The held record starts as its register entry now does
            # (VP-05-003), as every replica's will from the same entry.
            assert decision.step.start_time is not None  # required on ACTIVATE
            start_held_embargo(
                cast(CaseOutboxPersistence, self.datalayer),
                self._embargo_id,
                decision.step.start_time,
            )
        participant_ids = {
            actor_id: record.id_
            for actor_id, record in before.participants.items()
        }
        self._result_out["em_before"] = decision.em_before
        self._result_out["em_after"] = decision.em_after
        self._result_out["lifecycle_result"] = EmbargoLifecycleResult(
            em_before=decision.em_before,
            em_after=decision.em_after,
            case_changed=True,
            case_embargo_changed=True,
            participant_changes=[
                ParticipantConsentChange(
                    participant_id=participant_ids[row.actor_id],
                    embargo_id=row.row.embargo_id,
                    consent_before=before.participants[row.actor_id]
                    .consent_for(row.row.embargo_id)
                    .value,
                    consent_after=row.row.state.value,
                )
                for row in decision.consent_rows
            ],
        )
        self.feedback_message = (
            f"CASE_MANAGER activated embargo '{self._embargo_id}' on case"
            f" '{self._act_case_id()}' after committing its Add"
            f" ({len(decision.carry_overs)} carry-over entr(ies),"
            f" EM {decision.em_before} → {decision.em_after})"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        log_em_transition(
            self.logger,
            cast(str, self.actor_id),
            self._act_case_id(),
            decision.em_before,
            decision.em_after,
        )
        return status


class ActivationAppliesNode(
    ReceivedRequestInputMixin, DataLayerConditionWithPorts
):
    """Guard: the CASE_MANAGER's decision and trial apply admit the activation.

    The received owner's activation is committed by the guarded commit before
    its effects run (ADR-0111), so its trial runs here, among the guards: a step
    the register refuses refuses the act, and no entry is committed for it
    (ADR-0124).  Read-only.  The case is read from ``/case_id``, the
    embargo from ``/embargo_id`` and the received activation, whose
    ``published`` the activation starts at (VP-05-003), from ``/activity``
    (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, EMBARGO_ID),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID, EMBARGO_ID),
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id = act_value(self, CASE_ID, str)
        self._embargo_id = act_value(self, EMBARGO_ID, str)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        dl = cast(CaseOutboxPersistence, self.datalayer)
        try:
            before = read_embargo_case_file(dl, self._case_id)
            decision = EmbargoLifecycle(persistence=dl).decide_activation(
                before,
                self._embargo_id,
                accepted_at=received_acceptance_instant(
                    self.name, self._received
                ),
            )
            trial_apply(before, [decision.step, *decision.consent_rows])
        except VultronRefusalError as exc:
            return fail_with_error(self, exc)
        return Status.SUCCESS


__all__ = [
    "ActivationAppliesNode",
    "CommitAndApplyEmbargoActivationNode",
    "received_acceptance_instant",
]
