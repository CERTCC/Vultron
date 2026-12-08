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

"""Ledger recording of the participant statuses a CASE_MANAGER act wrote.

Every change the CASE_MANAGER makes to the case file is committed as its own
entry carrying the changed object in full (CLP-07-021, ADR-0124).  When a
received act moves a participant's RM state — a report verdict, an engagement
decision, a reply to the full-case Invite, a Leave's closure — the act's own
entry records the act, and each ``ParticipantStatus`` the CASE_MANAGER wrote as
its consequence follows as its own ``add_participant_status_to_participant``
entry, built from the very object it stored.  A replica copies that status,
id and times included, and derives nothing (CM-23-016).

:class:`CommitParticipantStatusEntriesNode` is that recording step.  The
writer just before it reports the id of each status it wrote in a shared list;
this node commits one entry per id, in order.  Both run inside the received
act's ``ActTransaction``, so a status whose entry does not commit is rolled
back with the rest of the act (CLP-07-015).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, SENDER_ID
from vultron.core.behaviors.case.participant_ledger import (
    participant_status_added_entry,
)
from vultron.core.behaviors.helpers import (
    TRIGGER_FACTORY_UNAVAILABLE,
    DataLayerActionWithPorts,
    PortInformation,
    require_latched,
)
from vultron.core.behaviors.node_logger import (
    fail_with_fault,
    fail_with_reason,
)
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_entries import ComposesLedgerCommits
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import (
    ParticipantStatus,
    participant_status_rm_state,
)
from vultron.core.participants.role_predicate import has_role
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError, VultronWiringError


class CommitParticipantStatusEntriesNode(
    ReceivedRequestInputMixin, ComposesLedgerCommits, StateWriteCapable
):
    """Commit one ledger entry per status the writer before it wrote.

    The writer (``CreateParticipantStatusNode`` with ``written_ids``, or a
    closure advance node) writes each status to the CASE_MANAGER's *own*
    store and appends its id to *status_ids*.  This node commits one
    ``add_participant_status_to_participant`` entry for each, in order, and
    fans it out.  The entry's snapshot is the factory-built
    ``Add(ParticipantStatus)`` sealed blob (VM-08-003): its ``actor`` is the
    receiving CASE_MANAGER, its ``published`` the CASE_MANAGER's clock, and the
    status it carries is the subject's (``attributedTo``) exactly as stored.
    The entries are the node's work list: the commit subtree runs once per
    entry, in the act's own tree (:class:`ComposesLedgerCommits`, BT-25-001).

    **A status with no committed entry is not kept** (CLP-07-013).  The
    writer writes each status before this node commits it, and both run in
    the received act's ``ActTransaction``, so a commit that fails takes the
    status back with the rest of the act (CLP-07-015): the first refused
    commit stops the entries there and returns FAILURE naming its step, a
    missing trigger-activity port raises
    :class:`~vultron.errors.VultronWiringError`, and an internal error in
    any commit raises out of the act's tree.

    No-op SUCCESS when the writer wrote nothing (the subject already held the
    state, RSH-08-002).  Idempotent by construction: ``CreateLogEntryNode``
    skips an entry that already exists for the same object (the status id).

    Authority: the receiver must hold ``CVDRole.CASE_MANAGER`` on the case at
    invocation time (CLP-09-001, BT-17-005); otherwise the node fails.

    Each entry names the act it follows in its thread in ``inReplyTo``
    (RF-08-005, CM-24-023).

    Per CLP-07-013, CM-23-016, ADR-0124.
    """

    #: Whether each commit runs ``CheckLedgerFreshnessNode``.  Only the
    #: case-closure commits turn it off (CM-23-002, SYNC-10-001/002).
    check_freshness: bool = True

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, SENDER_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        # The received-request reader's ``/activity`` always; a subclass
        # that reads other keys overrides :meth:`_subject_key_remappings`.
        return {
            **super()._domain_port_remappings(),
            **cls._subject_key_remappings(),
        }

    @classmethod
    def _subject_key_remappings(cls) -> dict[str, str]:
        """The act keys naming the subject and the case."""
        return act_key_remappings(CASE_ID, SENDER_ID)

    def __init__(
        self,
        status_ids: list[str],
        name: str | None = None,
    ) -> None:
        """Create the node.

        The subject, the actor whose statuses are recorded, is the sender
        on ``/sender_id`` (RSH-08-001); the case is the one on ``/case_id``,
        or, with none there, the case the first written status names as its
        ``context`` (the writer resolved it from ``/case_id``).  Both are read
        when the node ticks (BTND-01-008).

        Args:
            status_ids: The list the paired writer fills with the id of each
                status it wrote, in order.
            name: Node name.
        """
        super().__init__(name=name or self.__class__.__name__)
        # Set when the node ticks: the subject in ``initialise``, the case in
        # ``update``.  ``None`` until then, never a blank placeholder, so a
        # read before then is a wiring fault (BT-HELPER-01, #3889).
        self._latched_subject: str | None = None
        self._given_case_id: str | None = None
        self._latched_case: str | None = None
        self._status_ids = status_ids
        self._steps: dict[str, str] = {}

    @property
    def _subject_actor_id(self) -> str:
        """The subject latched in ``initialise``.

        Raises:
            VultronWiringError: Read before ``initialise``.
        """
        return require_latched(self.name, self._latched_subject, "the subject")

    @property
    def _case_id(self) -> str:
        """The case latched in ``update``.

        Raises:
            VultronWiringError: Read before ``update`` resolved it.
        """
        return require_latched(self.name, self._latched_case, "the case")

    def initialise(self) -> None:
        super().initialise()
        self._latched_subject = self._subject()
        self._given_case_id = self._given_case()

    def _subject(self) -> str:
        """The actor whose statuses are recorded: the sender."""
        return act_value(self, SENDER_ID, str)

    def _given_case(self) -> str | None:
        """The case the statuses are recorded on, when the tree names one."""
        return optional_act_value(self, CASE_ID, str)

    def _refuse(self, reason: str) -> Status:
        """Fail with *reason*; the act's transaction takes the statuses back."""
        return fail_with_reason(self, f"{self.name}: {reason}", prefix="")

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None

        if not self._status_ids:
            self.logger.debug(
                "%s: no status written for actor '%s' — no-op",
                self.name,
                self._subject_actor_id,
            )
            return Status.SUCCESS

        self._latched_case = self._given_case_id or self._written_case_id()
        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1: case must exist (ADR-0087)

        participant_id = case.actor_participant_index.get(
            self._subject_actor_id
        )
        participant = (
            self.datalayer.read(participant_id) if participant_id else None
        )
        if participant_id is None or not isinstance(
            participant, CaseParticipant
        ):
            # The writer found this record to write the statuses on, so it
            # vanishing in between is a fault, not a refusal.
            raise VultronBTInternalError(
                f"{self.name}: participant record of '{self._subject_actor_id}'"
                f" on case '{self._case_id}' is gone; its"
                f" {len(self._status_ids)} status(es) cannot be recorded"
            )

        if self.trigger_activity_factory is None:
            # The entry's snapshot is the factory-built activity's sealed blob
            # (VM-08-003), so without the port there is nothing to commit.  A
            # composition fault, not a refusal (ARCH-15-001).
            raise VultronWiringError(
                f"{self.name}: {TRIGGER_FACTORY_UNAVAILABLE} to build the"
                f" Add(ParticipantStatus) activities of"
                f" '{self._subject_actor_id}' on case '{self._case_id}'"
            )

        if not self._receiver_is_case_manager():
            # Authority gate (CLP-09-001, BT-17-005/006): a role-based check
            # at invocation time.  ``DeclineForeignLedgerCommitNode`` inside
            # the commit tree is a store-consistency check, not an authority
            # one (ARCH-24-005).  An actor that cannot record a status does
            # not keep it (CLP-07-013).
            return self._refuse(
                f"receiving actor '{self.actor_id}' is not the CASE_MANAGER"
                f" for case '{self._case_id}', so it cannot author the status"
                f" entries of '{self._subject_actor_id}'"
            )
        return self._record(participant)

    def _record(self, participant: CaseParticipant) -> Status:
        """Publish one entry per status, in order, for the commit loop."""
        assert self.datalayer is not None
        entries: list[LedgerEntryToCommit] = []
        self._steps = {}
        for status_id in self._status_ids:
            status = self.datalayer.read(status_id)
            if not isinstance(status, ParticipantStatus):
                # A status this act stored cannot be read back: a store
                # fault, which keeps its WARNING (SL-03-001).
                return fail_with_fault(
                    self,
                    f"{self.name}: status '{status_id}' of"
                    f" '{self._subject_actor_id}' not found or wrong type",
                    prefix="",
                )
            entries.append(self._status_entry(status, participant))
            self._steps[status.id_] = participant_status_rm_state(status).name
        self._publish_entries(entries)
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        self.logger.info(
            "%s: recorded actor '%s' status(es) (%s) as canonical ledger"
            " entries for case '%s' (CLP-07-013)",
            self.name,
            self._subject_actor_id,
            " -> ".join(self._steps.values()),
            self._case_id,
        )
        return Status.SUCCESS

    def _on_commit_refused(self, reason: str) -> Status:
        """FAILURE naming the step whose entry the ledger refused.

        Raises:
            VultronWiringError: the loop stopped at no entry of this node, so
                there is no step to name (a composition fault).
        """
        refused = self._refused_entry()
        step = self._steps.get(refused.object_id) if refused else None
        if step is None:
            raise VultronWiringError(
                f"{self.name}: a refused commit stopped at no status entry of"
                f" '{self._subject_actor_id}' for case '{self._case_id}':"
                f" {reason}"
            )
        return self._refuse(
            f"could not commit the RM.{step} entry of"
            f" '{self._subject_actor_id}' for case '{self._case_id}':"
            f" {reason}"
        )

    def _written_case_id(self) -> str:
        """The case the first written status records itself in."""
        assert self.datalayer is not None
        status = self.datalayer.read(self._status_ids[0])
        context = getattr(status, "context", None)
        if not isinstance(status, ParticipantStatus) or not context:
            raise VultronBTInternalError(
                f"{self.name}: status '{self._status_ids[0]}' of"
                f" '{self._subject_actor_id}' names no case"
            )
        return str(context)

    def _receiver_is_case_manager(self) -> bool:
        """Whether the receiving actor is the case's authority now.

        The named reason for the gate below; the answer itself comes from
        :func:`~vultron.core.participants.role_predicate.has_role`, the one
        source of that boolean (ARCH-24-008).  Reading the roster here
        instead answered ``True`` for *any* holder of the role, while the
        single resolver names the first in roster order, so on a roster that
        records the role twice — the window a role delegation opens (CM-33) —
        this gate and the tree's path stage could disagree and the handler
        would report ``APPLIED`` with its gated commit skipped (HP-01-005,
        #5921).
        """
        assert self.datalayer is not None
        assert self.actor_id is not None
        return has_role(
            self.actor_id,
            self._case_id,
            CVDRole.CASE_MANAGER,
            self.datalayer,
        )

    def _status_entry(
        self, status: ParticipantStatus, participant: CaseParticipant
    ) -> LedgerEntryToCommit:
        """The ``Add(ParticipantStatus)`` entry recording *status*."""
        assert self.actor_id is not None
        assert self.trigger_activity_factory is not None
        return participant_status_added_entry(
            actor_id=self.actor_id,
            case_id=self._case_id,
            participant=participant,
            status=status,
            trigger_activity=self.trigger_activity_factory,
            in_reply_to=self._followed_act_id(),
            at=self._require_act_instant(),
            check_freshness=self.check_freshness,
        )
