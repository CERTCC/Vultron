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

"""Relay of an adjudicated embargo proposal to the case's participants.

The CASE_MANAGER receives every embargo proposal (PCR-08-001), moves the
canonical case through ``EmbargoLifecycle`` and commits it, then relays one
``Invite(EmbargoEvent)`` per participant except the proposer, as the AS2
``actor`` with the proposer in ``attributedTo`` and the proposal in
``inReplyTo`` (EP-09-002, CM-24), committing
each emission in this tree once it is queued (ADR-0109, ADR-0119).  After
each commit the invitee's PEC ``INVITE`` on its row for the embargo, where
CM-18-003 allows it (EP-09-004), is committed as the CASE_MANAGER's own
``Update(EmbargoConsent)`` entry and written by copying it (ADR-0124).

The precondition guards (``relay_guards.py``) and the collect node
(``relay_recipients.py``), both re-exported here, and three leaf nodes, in
the shape of the ledger fan-out (``sync/nodes/fanout.py``).  The collect node
is a read-only routing guard the tree places *before* the EM write
(BT-19-001), the relay node after it:

    precondition_guards
    ├─ EmbargoProposalNotYetRecordedNode    # idempotency: same Invite again
    ├─ EmbargoInviteNotYetAnsweredNode      # participant path: answered once
    └─ case_manager_admits_proposal_guard   # EM admits PROPOSE and the terms
                                            # are new (EP-09-032; manager only)
    AdjudicateEmbargoProposal (CASE_MANAGER-gated Sequence)
    ├─ PublishEmbargoProposerNode           # the proposer (CM-24-002)
    ├─ CollectEmbargoInviteRecipientsNode   # routing guard; writes recipients
    ├─ ProposeEmbargoLifecycleNode          # EM write (EmbargoLifecycle)
    └─ RelayEmbargoInviteToEachNode         # factory → outbox → commit → row

``actor`` and ``attributed_to`` come from the shared CM-24-005 helper
(``delegated_authorship``): the relay runs only under the CASE_MANAGER gate, so
the doing actor is the role holder, and the asking actor is the adjudicated
proposer.
"""

from collections.abc import Iterator
from datetime import datetime
from typing import TYPE_CHECKING, ClassVar, cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.delegated_authorship import delegated_authorship
from vultron.core.behaviors.embargo.decided_entries import (
    ComposesEmbargoDecisionCommits,
    EmbargoDecision,
    decide_embargo_act,
)
from vultron.core.behaviors.embargo.nodes.proposer_port import (
    EMBARGO_PROPOSER_INPUT,
    EMBARGO_PROPOSER_REMAPPING,
    read_embargo_proposer,
)
from vultron.core.behaviors.embargo.nodes.relay_guards import (
    EmbargoInviteNotYetAnsweredNode,
    EmbargoProposalNotYetRecordedNode,
    EmStateAdmitsProposalNode,
    case_manager_admits_proposal_guard,
    invitee_not_yet_answered_guard,
)
from vultron.core.behaviors.embargo.nodes.relay_recipients import (
    RECIPIENTS_KEY,
    CollectEmbargoInviteRecipientsNode,
    LatchesProposer,
)
from vultron.core.behaviors.embargo.rsvp_stamp import (
    stamp_invite_rsvp_deadline,
)
from vultron.core.behaviors.embargo_entry_commits import PlannedEmbargoEntry
from vultron.core.behaviors.emit_capable import EmitCapable
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
    reject_blank_id,
    require_latched,
)
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models._helpers.ids import new_object_id
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.events.base import MessageSemantics
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.errors import (
    VultronNotFoundError,
)

if TYPE_CHECKING:
    from vultron.config.actor import ActorConfig

#: Ledger ``semantic_type`` of a relayed ``Invite(EmbargoEvent)`` emission — the
#: same value the guarded commit derives for the received proposal, so the
#: replica apply node (EP-09-007, #3915) dispatches on one semantic type.
EMBARGO_INVITE_SEMANTIC_TYPE = MessageSemantics.INVITE_TO_EMBARGO_ON_CASE.value


class RelayEmbargoInviteToEachNode(
    LatchesProposer,
    ReceivedRequestInputMixin,
    ComposesEmbargoDecisionCommits,
    EmitCapable,
):
    """Emit, commit and record one relayed ``Invite(EmbargoEvent)`` per recipient.

    For each recipient the collect node named: build the Invite through the
    trigger-activity factory as the executing CASE_MANAGER with the proposer
    in ``attributedTo`` and the request it answers in ``inReplyTo``
    (CM-24-001, CM-24-002, CM-24-020) and the manager's RSVP
    deadline as its ``endTime`` (CM-28-012, from ``actor_config``'s windows),
    queue it, commit the sealed blob as the canonical entry (VM-08-003) once
    it is queued (ADR-0119), then commit PEC ``INVITE`` on the invitee's row
    for the embargo, where legal and with the deadline the Invite carries
    (CM-18-003, EP-09-004, CM-28-013), as the CASE_MANAGER's own
    ``Update(EmbargoConsent)`` entry, and only then write the row by copying
    it (ADR-0124, CLP-07-013).  The row change is decided before the Invite
    is sent, so a missing invitee record fails with nothing sent.

    *answers* names the request the relay answers — the proposer's Invite on
    the received path, the manager's own proposal on the trigger path.
    Given, each Invite's id is derived from it, the embargo and the
    recipient, so the same request always relays under the same ids: the
    outbox does not queue one twice (OX-06-002) and the commit records each
    once (ID-04-004).

    A step failing mid-relay is not a protocol refusal — the proposal passed
    every guard and was decided — so this node catches nothing:
    the exception escapes to ``BTBridge``, which reports the tree as FAILURE
    with ``internal_error`` set, and the handler raises rather than reporting
    REFUSED (BT-14-001 without the masking the pitfalls table warns of).
    Every invitee's row is decided in the step; the node's work-list loop
    then builds, queues and commits each Invite in turn, followed by its
    invitee's row, in the act's own tree (BT-25-002) and in one
    transaction, so each Invite states the ledger tail after the previous
    recipient's entries (SYNC-18-002).  The tree runs this node in
    the same ``ActTransaction`` as the proposal it relays (CLP-07-015,
    ADR-0146): a fault for any recipient keeps no Invite for any of them,
    no row change and not the proposal's own entries either, so no
    participant is sent an Invite the ledger does not record (CLP-07-013)
    and nothing is left for a later run.  The idempotency latch
    (``pending_embargo_proposal_index``) is written only after the whole
    tree succeeded (ID-04-005).  A received proposal's own entry commits in
    the same transaction, so it is not kept either (ADR-0151).
    """

    def __init__(
        self,
        case_id: str | None,
        embargo_id: str | None,
        name: str | None = None,
        actor_config: ActorConfig | None = None,
        *,
        answers: str | None = None,
    ) -> None:
        """Build the relay.

        Args:
            case_id: The case the relay is on.  ``None`` when a subclass
                learns it at tick time and latches it before the relay runs.
                Never blank.
            embargo_id: The embargo the Invites carry.  ``None`` when a
                subclass resolves it at tick time.  Never blank.
            name: Optional node name.
            actor_config: Source of the RSVP windows (CM-28-012).
            answers: The request the relay answers; given, each Invite's id
                derives from it (ID-04-004, OX-06-002).

        Raises:
            VultronWiringError: *case_id* or *embargo_id* is blank.
        """
        _name = name or self.__class__.__name__
        super().__init__(name=_name)
        self._latched_case_id = reject_blank_id(_name, case_id, "case_id")
        self._latched_embargo_id = reject_blank_id(
            _name, embargo_id, "embargo_id"
        )
        # Latched when the node ticks: ``_load_relay_inputs`` here, or a
        # subclass's own read of the proposal.
        self._latched_proposer_id: str | None = None
        self._actor_config = actor_config
        self._answers = answers
        self._proposal_request: str | None = None
        self._recipients: list[str] = []
        self._relayed: list[tuple[str, str, str | None]] = []

    @property
    def _case_id(self) -> str:
        """The case the relay is on.

        Raises:
            VultronWiringError: Read before the node latched it.
        """
        return require_latched(self.name, self._latched_case_id, "case_id")

    @_case_id.setter
    def _case_id(self, value: str) -> None:
        self._latched_case_id = reject_blank_id(self.name, value, "case_id")

    @property
    def _embargo_id(self) -> str:
        """The embargo the relayed Invites carry.

        Raises:
            VultronWiringError: Read before the node latched it.
        """
        return require_latched(
            self.name, self._latched_embargo_id, "embargo_id"
        )

    @_embargo_id.setter
    def _embargo_id(self, value: str) -> None:
        self._latched_embargo_id = reject_blank_id(
            self.name, value, "embargo_id"
        )

    # Set by a subclass whose *answers* is not the proposal it carries out
    # (CM-24-020): see :meth:`_carried_out_request`.
    _NAMES_PROPOSAL: ClassVar[bool] = False

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        RECIPIENTS_KEY: PortInformation(data_type=list, required=True),
        **EMBARGO_PROPOSER_INPUT,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        # ``/activity`` always; a subclass overrides the relay inputs only.
        return {
            **super()._domain_port_remappings(),
            **cls._relay_input_remappings(),
        }

    @classmethod
    def _relay_input_remappings(cls) -> dict[str, str]:
        """The relay inputs' remappings; a subclass with others overrides it."""
        return {
            RECIPIENTS_KEY: f"/{RECIPIENTS_KEY}",
            **EMBARGO_PROPOSER_REMAPPING,
        }

    def initialise(self) -> None:
        super().initialise()
        self._relayed = []
        self._load_relay_inputs()

    def _load_relay_inputs(self) -> None:
        """Read what to relay: the recipients the collect node resolved and
        the proposer an earlier node published (CM-24-002).

        A subclass that learns its case, embargo and proposer only at tick
        time overrides this rather than the emit path (EP-04-011).
        """
        self._recipients = cast(list[str], self.get_input(RECIPIENTS_KEY))
        self._proposer_id = read_embargo_proposer(self)

    def _carried_out_request(self) -> str | None:
        """The proposer's request this relay carries out (CM-24-020).

        On the received path that is the proposer's Invite, which the relay
        also *answers*.  A subclass whose *answers* is another activity — a
        join, an ``Accept``, a reinstatement — sets ``_NAMES_PROPOSAL`` and
        stores the proposal it read from the ledger in ``_proposal_request``,
        which this names instead.
        """
        if self._NAMES_PROPOSAL:
            return self._proposal_request
        return self._answers

    def _activity_id_for(self, recipient_id: str) -> str:
        """The id the Invite to *recipient_id* takes.

        Derived from the request the relay answers, the embargo and the
        recipient when *answers* was given (ID-04-004, OX-06-002); minted
        otherwise (OID-01-004), now, since the rows planned after the Invite
        name it before the loop builds it.
        """
        if self._answers is None:
            return new_object_id()
        assert self.actor_id is not None
        return derived_activity_id(
            self._SEMANTIC_TYPE,
            self.actor_id,
            self._case_id,
            self._answers,
            self._embargo_id,
            recipient_id,
        )

    #: Ledger ``semantic_type`` the emission is committed under.
    _SEMANTIC_TYPE = EMBARGO_INVITE_SEMANTIC_TYPE

    def _attributed_to(self) -> str | None:
        """Whose terms the Invite carries; ``None`` when it is the manager's own ask."""
        return self._proposer_id

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        if (f := self._require_factory()) is not None:
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return f
        self._plan_relays(
            [e for r in self._recipients for e in self._relay_to(r)],
            f"Relayed embargo '{self._embargo_id}' on case '{self._case_id}'"
            f" to {len(self._recipients)} participant(s)",
        )
        return Status.SUCCESS

    def _plan_relays(
        self, entries: list[PlannedEmbargoEntry], report: str
    ) -> None:
        """Plan every Invite and row entry for the loop; *report* once kept.

        Each Invite is built (which stores it) and its row decided now; the
        loop then queues each Invite just before its entry commits, then
        commits its row's, in the node's one transaction (ADR-0146).
        """
        self._plan_embargo_entries(self._case_id, entries)
        self._report_once_committed(report)

    def _relay_to(self, recipient_id: str) -> list[PlannedEmbargoEntry]:
        """Decide *recipient_id*'s row; the entries that send its Invite.

        The Invite is built (which stores and stamps it) when the loop
        reaches its entry, after the previous recipient's entries committed,
        so it states the ledger tail the manager holds then (SYNC-18-002).
        """
        factory = self.trigger_activity_factory
        assert factory is not None
        assert self.actor_id is not None
        # The loop builds after the step: fix every input now, since a
        # subclass moves ``_embargo_id`` and the proposer per relay.
        case_id, embargo_id = self._case_id, self._embargo_id
        at = self._require_act_instant()
        # The manager stamps the deadline it alone will evaluate (CM-28-012).
        # Regime 1 (ADR-0087): the embargo is one the manager itself holds,
        # so a missing record is its own store's fault, never the sender's:
        # the helper raises VultronOwnRecordMissingError, an internal error
        # (ADR-0095, #6922).
        stamp = stamp_invite_rsvp_deadline(
            cast(CaseOutboxPersistence, self.datalayer),
            embargo_id,
            at,
            self._actor_config,
        )
        # The manager's own ask (no proposer) is self-asked: the helper
        # sets neither delegation field (CM-24-021).
        authorship = delegated_authorship(
            doing_actor_id=self.actor_id,
            requesting_actor_id=self._attributed_to() or self.actor_id,
            request_id=self._carried_out_request(),
        )
        activity_id = self._activity_id_for(recipient_id)
        # The row takes the deadline the Invite's ``endTime`` carries: the
        # factory sets the stamp's as given, and a time serializes whole
        # (CS-13-007), so a replica reading the body gets the same.
        decision = self._decide_invite(recipient_id, stamp.rsvp_deadline)
        self._relayed.append((embargo_id, recipient_id, self._attributed_to()))

        def _send() -> LedgerEntryToCommit:
            built_id, blob = factory.propose_embargo(
                embargo_id=embargo_id,
                case_id=case_id,
                actor=authorship.actor,
                to=[recipient_id],
                attributed_to=authorship.attributed_to,
                in_reply_to=authorship.in_reply_to,
                activity_id=activity_id,
                rsvp_deadline=stamp.rsvp_deadline,
                min_rsvp_window=stamp.min_rsvp_window,
                at=at,
            )
            self._queue(built_id)
            return self._sent_activity_entry(
                case_id=case_id,
                activity_id=built_id,
                activity_blob=blob,
                semantic_type=self._SEMANTIC_TYPE,
            )

        # Sent, then recorded: the entry records a completed act (ADR-0119);
        # the row's Update follows, then the row is copied in (ADR-0124).
        return self._sent_then_rows(decision, activity_id, _send)

    def _commit_then_finish(self) -> Iterator[py_trees.behaviour.Behaviour]:
        # The loop builds each Invite and commits the entries in the
        # manager's own store, so a missing record there is an internal
        # error, never the sender's fault (REFUSED), as in the decision.
        try:
            yield from super()._commit_then_finish()
        except VultronNotFoundError as exc:
            raise RuntimeError(
                f"{self.name}: a record the relay's commits read is missing"
                f" from the CASE_MANAGER's store: {exc}"
            ) from exc

    def _decide_invite(
        self, recipient_id: str, rsvp_deadline: datetime | None
    ) -> EmbargoDecision:
        """PEC ``INVITE`` on *recipient_id*'s row where legal, decided on a
        staged store, with the Invite's deadline (CM-18-003, CM-28-013).

        Where INVITE does not apply, the decision changes no row, and no
        row entry follows the Invite.
        """
        # Regime 1 (ADR-0087): the relay follows the manager's own EM write on
        # this case, so a missing case or invitee is an anomaly, not a lenient
        # skip.  ``record_embargo_invite`` raises a ``VultronNotFoundError``,
        # which would read as the sender's fault (REFUSED, ADR-0095), so it is
        # re-raised as the internal error it is in the manager's own store.
        try:
            decision = decide_embargo_act(
                cast(CaseOutboxPersistence, self.datalayer),
                self._case_id,
                lambda staged: EmbargoLifecycle(
                    persistence=staged
                ).record_embargo_invite(
                    case_id=self._case_id,
                    invitee_id=recipient_id,
                    embargo_id=self._embargo_id,
                    rsvp_deadline=rsvp_deadline,
                ),
            )
        except VultronNotFoundError as exc:
            raise RuntimeError(
                f"{self.name}: the CASE_MANAGER's roster names '{recipient_id}'"
                f" but its store has no record for it: {exc}"
            ) from exc
        if not decision.rows:
            self.logger.info(
                "%s: INVITE does not apply to '%s' (EP-09-004)",
                self.name,
                recipient_id,
            )
        return decision

    def _queue(self, activity_id: str) -> None:
        """Queue *activity_id* in the outbox.

        An id already pending is an earlier attempt's send and is not queued
        again (OX-06-002).
        """
        if not cast(CaseOutboxPersistence, self.datalayer).outbox_append(
            activity_id
        ):
            self.logger.info(
                "%s: Invite '%s' is already pending — not queued again"
                " (OX-06-002)",
                self.name,
                activity_id,
            )

    def _after_embargo_entries(self) -> Status:
        for embargo_id, recipient_id, asker in self._relayed:
            self.logger.info(
                "CASE_MANAGER '%s' relayed embargo '%s' to '%s' for '%s'"
                " (EP-09-002)",
                self.actor_id,
                embargo_id,
                recipient_id,
                asker or self.actor_id,
            )
        return Status.SUCCESS


__all__ = [
    "EMBARGO_INVITE_SEMANTIC_TYPE",
    "CollectEmbargoInviteRecipientsNode",
    "EmStateAdmitsProposalNode",
    "EmbargoInviteNotYetAnsweredNode",
    "EmbargoProposalNotYetRecordedNode",
    "case_manager_admits_proposal_guard",
    "invitee_not_yet_answered_guard",
    "RelayEmbargoInviteToEachNode",
]
