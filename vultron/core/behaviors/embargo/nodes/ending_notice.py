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

"""The CASE_MANAGER's notice that an embargo ended or shortened (ADR-0203).

After the act that ends the embargo in force commits, the CASE_MANAGER sends
``Announce(<that act>)``: the termination ``Update(EmbargoEvent)`` as it was
ledgered, inline, to every active participant and to every signatory the
ledger fan-out no longer reaches — one removed (CM-31-001), or one that left
the case and is skipped at RM ``CLOSED`` (CM-23-004) — so everyone the
embargo may have bound learns that it ended (EMB-19-003, CM-31-009).  A
revision that ends no later than the embargo it replaces (ADR-0093
containment) binds the unreached signatories too, so they are sent
``Announce(<the act that activated it>)`` (CM-31-030):

==========================================  ==============================
Change                                      Notice
==========================================  ==============================
Termination, the end time and the case      ``Announce(<the Update>)`` to
going public included                       the active participants and
                                            the unreached signatories
Revision ending no later than the embargo   ``Announce(<the activation>)``
it replaces                                 to the unreached signatories
Revision ending later                       none
==========================================  ==============================

**The CASE_MANAGER side** is a linked pair of nodes that brackets the EM
write: :class:`CaptureActiveEmbargoNode` records the case's active embargo
before it, and :class:`AnnounceEmbargoChangeNode` compares it with the
active embargo after it and announces the act that changed it.  One pair
serves every path that ends or replaces an embargo — the Case Owner's
received termination or activating ``Update(EmbargoEvent)``, and the
CASE_MANAGER's own trigger, end-time and P/X/A cascade terminations — so no
path decides on its own what "ended" or "shorter" means.
:func:`embargo_ending_notice_nodes` builds the pair.  The notice is
delivery, not a record: it is queued on the outbox in the act's transaction
and never committed, and the announced act carries the embargo, its
termination and nothing else of the case (CM-31-031).  The ``Announce`` is
the shared emit of an admitted act
(:class:`~vultron.core.behaviors.case.nodes.announce_admitted_act.EmitAnnounceAdmittedActNode`),
so the act travels exactly as it was ledgered, its author's proof included
(SIG-01-004, ADR-0222), and the ``Announce``'s id is derived from the act.

**The receiving side** is in
:mod:`~vultron.core.behaviors.embargo.nodes.ending_notice_replica`.
"""

from enum import StrEnum
from typing import cast

import py_trees
from py_trees.common import Status
from pydantic import BaseModel, ConfigDict

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case.nodes.announce_admitted_act import (
    EmitAnnounceAdmittedActNode,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.participants.recipients import (
    embargo_end_recipients,
    embargo_ending_notice_recipients,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.embargo_ordering import (
    earliest_expiring_embargo_id,
)
from vultron.errors import VultronWiringError


class EmbargoEndingKind(StrEnum):
    """Which change of the embargo in force a notice announces."""

    #: The embargo in force was terminated: ``Announce(<the Update>)``.
    TERMINATED = "terminated"
    #: A revision ending no later replaced it: ``Announce(<the activation>)``.
    SHORTENED = "shortened"


class EmbargoEndingNotice(BaseModel):
    """The notice owed for one embargo change (CM-31-009, CM-31-030).

    *ended_embargo_id* is the embargo whose signatories are owed it — the one
    terminated or replaced.  *notice_embargo_id* is the embargo the
    announced act carries: the terminated one, or the revision now in force.
    """

    model_config = ConfigDict(frozen=True)

    kind: EmbargoEndingKind
    ended_embargo_id: str
    notice_embargo_id: str


def embargo_ending_notice(
    store: CasePersistence,
    *,
    before: str | None,
    after: str | None,
) -> EmbargoEndingNotice | None:
    """Decide the notice a change of active embargo owes (ADR-0203).

    *before* and *after* are the case's active embargo either side of one EM
    write.  A termination is always announced, the end time included
    (ADR-0203).  A revision is announced only when it ends no later than the
    embargo it replaces: its unreached signatories are then bound by it
    (CM-31-030).  A revision that ends at the same instant counts as no
    later: it is the EP-05-003 carry-over arm.  ``None`` means no notice is
    owed: nothing was in force, nothing changed, or the revision ends later
    (its unreached signatories never agreed to it).

    Raises:
        VultronNotFoundError: An embargo the case named is not in *store*.
        VultronNotAnEmbargoError: That record is not an ``EmbargoEvent``.
    """
    if before is None or before == after:
        return None
    if after is None:
        return EmbargoEndingNotice(
            kind=EmbargoEndingKind.TERMINATED,
            ended_embargo_id=before,
            notice_embargo_id=before,
        )
    # A tie keeps the first id, so equal end times read as "no later".
    if earliest_expiring_embargo_id(store, [after, before]) != after:
        return None
    return EmbargoEndingNotice(
        kind=EmbargoEndingKind.SHORTENED,
        ended_embargo_id=before,
        notice_embargo_id=after,
    )


def embargo_notice_recipients(
    case: VulnerabilityCase,
    store: CasePersistence,
    notice: EmbargoEndingNotice,
    *,
    excluding: set[str],
) -> list[str]:
    """The actors *notice* goes to, with *case* as the change left it.

    A termination goes to everyone the embargo may have bound: the active
    participants and the signatories the fan-out no longer reaches
    (EMB-19-003, CM-31-009).  A shorter revision goes to those signatories
    alone: an active participant learns of it from the ledger entry
    (CM-31-030).  Both selections are the shared ones (CM-10-007).
    """
    if notice.kind is EmbargoEndingKind.TERMINATED:
        return embargo_end_recipients(
            case, store, notice.ended_embargo_id, excluding=excluding
        )
    return embargo_ending_notice_recipients(
        case, store, notice.ended_embargo_id, excluding=excluding
    )


class ActiveEmbargoSnapshot:
    """The active embargo a case named before an EM write.

    Owned by one :class:`CaptureActiveEmbargoNode` and read by the
    :class:`AnnounceEmbargoChangeNode` paired with it, so neither reads a
    blackboard key a nested tree could overwrite.  It holds no value at
    build time: the capture fills it when it ticks.
    """

    def __init__(self) -> None:
        self.captured = False
        self.embargo_id: str | None = None


class CaptureActiveEmbargoNode(DataLayerActionWithPorts):
    """Record the case's active embargo ahead of an EM write.

    Read-only.  Fails like any Regime 1 read when the case is missing
    (ADR-0087).  The case is read from ``/case_id`` (BTND-01-008); the
    record goes to :attr:`snapshot`, which the paired
    :class:`AnnounceEmbargoChangeNode` reads.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._snapshot = ActiveEmbargoSnapshot()

    @property
    def snapshot(self) -> ActiveEmbargoSnapshot:
        """What this node recorded when it last ticked."""
        return self._snapshot

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID)

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure
        self._snapshot.embargo_id = case.active_embargo_id
        self._snapshot.captured = True
        self.feedback_message = (
            f"Case '{self.case_id}' active embargo before the EM write:"
            f" {self._snapshot.embargo_id!r}"
        )
        return Status.SUCCESS


class AnnounceEmbargoChangeNode(EmitAnnounceAdmittedActNode):
    """Announce the act that ended or shortened the embargo (ADR-0203).

    Runs after the EM write, as the CASE_MANAGER.  Compares the active
    embargo its :class:`CaptureActiveEmbargoNode` recorded with the one the
    case names now (:func:`embargo_ending_notice`) and, when a notice is
    owed, sends one ``Announce(<the act>)`` to each recipient
    :func:`embargo_notice_recipients` names, addressed to that recipient
    alone, never to the CASE_MANAGER (EMB-19-003, EMB-19-004).  The
    announced act is the one whose commit made the change: the act
    *act_of* committed, for the CASE_MANAGER's own
    termination or activation, else the received act the run admitted as
    the ledger entry (the Case Owner's ``Update``).  It travels inline as it
    was ledgered, and the ``Announce`` names it in ``inReplyTo``
    (:class:`EmitAnnounceAdmittedActNode`).

    The notice is not committed to the ledger.  No notice owed, or nobody to
    send it to, is ``SUCCESS`` with nothing sent (EMB-19-002).  A capture
    node that never ran, or a notice owed with no act to announce, is a
    wiring fault and raises.  A factory or outbox error is handled as in the
    shared emit: the EM write is already done, so the handler reports it as
    an internal fault, not a refusal.

    The case is read from ``/case_id`` (BTND-01-008); the embargo before the
    write from the snapshot of *capture*, the paired capture node.
    """

    def __init__(
        self,
        capture: CaptureActiveEmbargoNode,
        act_of: _CommitCaseManagerActivityBase | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._snapshot = capture.snapshot
        self._act_of = act_of
        self._to: list[str] = []

    def _admitted_act_id(self) -> str:
        """The act that made the change: *act_of*'s commit, else the received act.

        Raises:
            VultronWiringError: *act_of* committed nothing, or the run
                carries no received act.
        """
        if self._act_of is None:
            return super()._admitted_act_id()
        committed = self._act_of.committed_activity_ids
        if not committed:
            raise VultronWiringError(
                f"{self.name}: '{self._act_of.name}' committed no act to"
                " announce (ADR-0203)"
            )
        return committed[0]

    def _recipients(self) -> list[str]:
        return self._to

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        case_id = act_value(self, CASE_ID, str)
        if not self._snapshot.captured:
            raise VultronWiringError(
                f"{self.name}: no active-embargo snapshot; the paired"
                " CaptureActiveEmbargoNode must run first"
            )
        case, failure = self._require_case(case_id)
        if failure is not None:
            return failure
        datalayer = cast(CasePersistence, self.datalayer)
        before = self._snapshot.embargo_id
        # One capture serves one notice: a re-tick must capture again.
        self._snapshot.captured = False
        notice = embargo_ending_notice(
            datalayer, before=before, after=case.active_embargo_id
        )
        if notice is None:
            self.feedback_message = (
                f"No embargo notice owed on case '{case_id}'"
            )
            return Status.SUCCESS
        self._to = embargo_notice_recipients(
            case, datalayer, notice, excluding={cast(str, self.actor_id)}
        )
        if not self._to:
            self.feedback_message = (
                f"Embargo '{notice.ended_embargo_id}' {notice.kind} on case"
                f" '{case_id}'; nobody besides the CASE_MANAGER to tell"
                " (EMB-19-002)"
            )
            self.logger.debug("%s: %s", self.name, self.feedback_message)
            return Status.SUCCESS
        return super().update()

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        self.logger.info(
            "%s: announced act '%s' as '%s' (ADR-0203)",
            self.name,
            self._admitted_act_id(),
            activity_id,
        )


def embargo_ending_notice_nodes(
    case_id: str | None,
    act_of: _CommitCaseManagerActivityBase | None = None,
) -> tuple[py_trees.behaviour.Behaviour, py_trees.behaviour.Behaviour]:
    """Return the linked capture and notice nodes for one EM write.

    Place the capture node before the write and the notice node after it,
    behind the CASE_MANAGER gate.  *act_of* is the node that commits the
    CASE_MANAGER's own act making the change; ``None`` announces the received
    act the run admits as the entry.  Both nodes are seeded with *case_id*.
    """
    capture = CaptureActiveEmbargoNode()
    return (
        with_case_id(capture, case_id),
        with_case_id(
            AnnounceEmbargoChangeNode(capture=capture, act_of=act_of), case_id
        ),
    )


__all__ = [
    "ActiveEmbargoSnapshot",
    "AnnounceEmbargoChangeNode",
    "CaptureActiveEmbargoNode",
    "EmbargoEndingKind",
    "EmbargoEndingNotice",
    "embargo_ending_notice",
    "embargo_ending_notice_nodes",
    "embargo_notice_recipients",
]
