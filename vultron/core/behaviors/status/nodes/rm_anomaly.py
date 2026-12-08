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

"""RM transition anomaly notification node.

Extracted from ``lifecycle.py`` to keep that module under the 500-line
BTND-07-004 limit.  Re-exported from ``nodes/__init__.py`` so existing import
paths continue to work.

Per specs/received-status-handling.yaml RSH-06-004, RSH-06-005.
"""

import logging

import py_trees
from py_trees.ports import NoDataAvailable

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, SENDER_ID
from vultron.core.behaviors.helpers import PortInformation
from vultron.core.behaviors.helpers.latched_ids import LatchedId
from vultron.core.behaviors.note.case_manager_note import (
    CaseManagerNote,
    _CommitCaseManagerNoteBase,
)
from vultron.core.behaviors.status.nodes.rm_rule import BB_RM_ANOMALY

logger = logging.getLogger(__name__)


class EmitRMGapNoteNode(_CommitCaseManagerNoteBase):
    """Record the RSH-06-004 note when an RM transition anomaly is detected.

    Reads the ``rm_transition_anomaly`` blackboard key written by
    :class:`~vultron.core.behaviors.status.nodes.participant_status_acceptance.CheckParticipantStatusAcceptableNode`
    (a gap or a regression) or
    :class:`~vultron.core.behaviors.status.nodes.rm_validation.ValidateRMTransitionNode`
    (backward regression on the standalone path).  When the key is ``None``
    (no anomaly), or the tree has no case context (no ``/case_id``,
    BTND-01-008), returns SUCCESS without doing anything.  The sender the
    note names is read from ``/sender_id``.

    When an anomaly is present, the CASE_MANAGER records a note asking the
    sender to clarify the anomaly as its own ``add_note_to_case`` entry and
    attaches it to the case; the sender learns of it from the ledger
    fan-out, as every active participant does
    (:class:`~vultron.core.behaviors.note.case_manager_note._CommitCaseManagerNoteBase`,
    #4829).  The note is SHOULD-level (RSH-06-004), so a missing
    trigger-activity port or a refused commit is logged and the node
    succeeds; an internal error propagates.

    Per specs/received-status-handling.yaml RSH-06-004, RSH-06-005.
    """

    _BEST_EFFORT = True
    _NOTE_KIND = "rm-anomaly"

    sender_actor_id: LatchedId = LatchedId()
    """The sender, latched from ``/sender_id`` in ``initialise()``."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **_CommitCaseManagerNoteBase.INPUT_PORTS,
        BB_RM_ANOMALY: PortInformation(data_type=object, required=False),
        **act_key_ports(SENDER_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            BB_RM_ANOMALY: f"/{BB_RM_ANOMALY}",
            **act_key_remappings(SENDER_ID),
        }

    def initialise(self) -> None:
        super().initialise()
        try:
            self.rm_anomaly = self.get_input(BB_RM_ANOMALY)
        except NoDataAvailable, NotImplementedError:
            self.rm_anomaly = None
        self.sender_actor_id = act_value(self, SENDER_ID, str)

    def _compose(self) -> CaseManagerNote | None:
        anomaly = self.rm_anomaly
        # No case context is a no-op, never a commit.
        if not self._case_id or anomaly is None:
            return None

        anomaly_type = anomaly.get("anomaly_type", "unknown")
        from_rm = anomaly.get("from_rm", "?")
        to_rm = anomaly.get("to_rm", "?")

        if anomaly_type == "gap":
            return CaseManagerNote(
                name=f"RM state gap reported by {self.sender_actor_id}",
                content=(
                    f"Actor '{self.sender_actor_id}' reported a non-adjacent"
                    f" forward RM state jump from {from_rm} to {to_rm}."
                    f" Intermediate transitions were not reported."
                    f" Please clarify the path taken between these states"
                    f" (RSH-06-001)."
                ),
            )
        return CaseManagerNote(
            name=f"RM state regression reported by {self.sender_actor_id}",
            content=(
                f"Actor '{self.sender_actor_id}' reported a backward RM"
                f" state transition from {from_rm} to {to_rm}."
                f" RM is monotonic; this transition was refused (RSH-06-002)."
                f" Please clarify or resync your RM state."
            ),
        )


def rm_gap_note(
    sender_actor_id: str, case_id: str | None
) -> py_trees.behaviour.Behaviour:
    """Return the RSH-06-004 note emitter for the sender's RM declaration.

    The one construction every received RM path uses, whether the note
    follows an accepted gap (an effect) or a refused regression (a refusal
    effect, CLP-10-022).
    """
    # The node reads the sender and the case from their keys, seeded here
    # with the values the factory holds (BTND-01-008); a case of ``None``
    # leaves ``/case_id`` to the tree's lookup.
    return with_act_keys(
        EmitRMGapNoteNode(name="EmitRMGapNote"),
        {SENDER_ID: sender_actor_id, CASE_ID: case_id},
    )
