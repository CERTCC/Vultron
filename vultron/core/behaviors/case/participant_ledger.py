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

"""The ledger entries for the CASE_MANAGER's own changes to a participant record.

Every state change the CASE_MANAGER makes emits a message (ADR-0114,
ADR-0124): the CASE_MANAGER changes its own copy, then commits an entry that
carries the change, and the ledger replicates it.  A replica stores what the
entry carries, as received, and derives nothing.  Each function here builds
the entry for one change, from the very object the CASE_MANAGER holds, so the
ids and times in the entry are the ones in its store.  The entry's snapshot is
the activity the trigger-activity port builds for that change and seals,
verbatim (VM-08-003).

- :func:`case_participant_added_entry` -- ``add_case_participant_to_case``
- :func:`participant_status_added_entry` -- the existing
  ``add_participant_status_to_participant``

Each takes *in_reply_to*, the act the change follows in its thread, which the
activity names in ``inReplyTo``; ``None`` only when the change starts the
thread (RF-08-005, ADR-0204).

The caller is a node that composes the commit subtree
(:class:`~vultron.core.behaviors.sync.commit_tree.ComposesLedgerCommit` or
:class:`~vultron.core.behaviors.sync.commit_entries.ComposesLedgerCommits`)
and publishes the entry, so the commit runs in the act's own tree
(BT-25-001); it runs inside a CASE_MANAGER-gated tree (BT-17-005).
"""

import json
from datetime import datetime
from typing import TYPE_CHECKING, cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.node_logger import fail_with_reason
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.participant_semantic_types import (
    ADD_CASE_PARTICIPANT_TO_CASE_SEMANTIC_TYPE,
)
from vultron.core.models.participant_status import ParticipantStatus

if TYPE_CHECKING:
    from vultron.core.ports.trigger_activity import TriggerActivityPort


class FailsOnRefusedCommit:
    """Mixin: the ledger refusing the node's entry is the node's ``FAILURE``.

    For a node composing the commit subtree whose refused entry is a refusal
    of the act, never a raise (BT-14-001 applies only to a node that has
    sent its activity).  The tick's writes are already rolled back.
    """

    name: str

    def _on_commit_refused(self, reason: str) -> Status:
        # A reason the handler may report as a refusal: DEBUG (SL-03-003).
        return fail_with_reason(
            cast(py_trees.behaviour.Behaviour, self),
            f"{self.name}: {reason}",
            prefix="",
        )


#: ``semantic_type`` of the entry recording one participant status.
ADD_PARTICIPANT_STATUS_SEMANTIC_TYPE = (
    MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT.value
)


def case_participant_added_entry(
    *,
    actor_id: str,
    case_id: str,
    participant: CaseParticipant,
    trigger_activity: TriggerActivityPort,
    in_reply_to: str | None,
    at: datetime,
) -> LedgerEntryToCommit:
    """The ``Add(CaseParticipant, target=<case>)`` entry for the record just seated."""
    _, blob = trigger_activity.record_case_participant_added(
        participant=participant,
        case_id=case_id,
        actor=actor_id,
        in_reply_to=in_reply_to,
        at=at,
    )
    return LedgerEntryToCommit(
        case_id=case_id,
        object_id=participant.id_,
        semantic_type=ADD_CASE_PARTICIPANT_TO_CASE_SEMANTIC_TYPE,
        payload_snapshot=json.loads(blob),
    )


def participant_status_added_entry(
    *,
    actor_id: str,
    case_id: str,
    participant: CaseParticipant,
    status: ParticipantStatus,
    trigger_activity: TriggerActivityPort,
    in_reply_to: str | None,
    at: datetime,
    check_freshness: bool = True,
) -> LedgerEntryToCommit:
    """The ``Add(ParticipantStatus)`` entry for the status just appended.

    *check_freshness* is the entry's (:class:`LedgerEntryToCommit`); only
    the case-closure commits waive it (CM-23-002).
    """
    _, blob = trigger_activity.record_participant_status_added(
        status=status,
        participant=participant,
        case_id=case_id,
        actor=actor_id,
        in_reply_to=in_reply_to,
        at=at,
    )
    return LedgerEntryToCommit(
        case_id=case_id,
        object_id=status.id_,
        semantic_type=ADD_PARTICIPANT_STATUS_SEMANTIC_TYPE,
        payload_snapshot=json.loads(blob),
        check_freshness=check_freshness,
    )
