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

"""Commit the CASE_MANAGER's own changes to a participant record to the ledger.

Every state change the CASE_MANAGER makes emits a message (ADR-0114,
ADR-0124): the CASE_MANAGER changes its own copy, then commits an entry that
carries the change, and the ledger replicates it.  A replica stores what the
entry carries, as received, and derives nothing.  Each function here commits
one entry for one change, from the very object the CASE_MANAGER holds, so the
ids and times in the entry are the ones in its store.  The entry's snapshot is
the activity the trigger-activity port builds for that change and seals,
verbatim (VM-08-003).

- :func:`commit_case_participant_added` -- ``add_case_participant_to_case``
- :func:`commit_participant_status_added` -- the existing
  ``add_participant_status_to_participant``

Each takes *in_reply_to*, the act the change follows in its thread, which the
activity names in ``inReplyTo``; ``None`` only when the change starts the
thread (RF-08-005, ADR-0204).

The caller runs inside a CASE_MANAGER-gated tree (BT-17-005); each function
raises ``VultronLedgerCommitRefusedError`` when the ledger refuses the commit,
so the node fails rather than leaving a change no replica can learn of.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from vultron.core.behaviors.sync.commit_tree import commit_emitted_activity
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.participant_semantic_types import (
    ADD_CASE_PARTICIPANT_TO_CASE_SEMANTIC_TYPE,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.ports.case_outbox import CaseOutboxPersistence

if TYPE_CHECKING:
    from vultron.core.ports.trigger_activity import TriggerActivityPort


def commit_case_participant_added(
    *,
    datalayer: CaseOutboxPersistence,
    actor_id: str,
    case_id: str,
    participant: CaseParticipant,
    trigger_activity: TriggerActivityPort,
    in_reply_to: str | None,
    at: datetime,
) -> None:
    """Commit ``Add(CaseParticipant, target=<case>)`` for the record just seated."""
    _, blob = trigger_activity.record_case_participant_added(
        participant=participant,
        case_id=case_id,
        actor=actor_id,
        in_reply_to=in_reply_to,
        at=at,
    )
    commit_emitted_activity(
        datalayer=datalayer,
        actor_id=actor_id,
        case_id=case_id,
        activity_id=participant.id_,
        activity_blob=blob,
        semantic_type=ADD_CASE_PARTICIPANT_TO_CASE_SEMANTIC_TYPE,
    )


def commit_participant_status_added(
    *,
    datalayer: CaseOutboxPersistence,
    actor_id: str,
    case_id: str,
    participant: CaseParticipant,
    status: ParticipantStatus,
    trigger_activity: TriggerActivityPort,
    in_reply_to: str | None,
    at: datetime,
) -> None:
    """Commit ``Add(ParticipantStatus)`` for the status just appended."""
    _, blob = trigger_activity.record_participant_status_added(
        status=status,
        participant=participant,
        case_id=case_id,
        actor=actor_id,
        in_reply_to=in_reply_to,
        at=at,
    )
    commit_emitted_activity(
        datalayer=datalayer,
        actor_id=actor_id,
        case_id=case_id,
        activity_id=status.id_,
        activity_blob=blob,
        semantic_type=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT.value,
    )
