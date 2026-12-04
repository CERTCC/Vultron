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
"""The lookup a full-case Invite reply runs first: the replier's position.

A reply to the full-case Invite carries the replier's own ledger position
(CM-11-034), the tail of its copy of the case's ledger, and only this
store holds that copy.  So the position is a per-act value a lookup node
finds (BT-25-009): :class:`FindReplyLedgerPositionNode` refuses the reply
until the copy is contiguous from genesis and has reached the Invite's
floor (SYNC-10-004, CM-11-012), and publishes ``/replier_ledger_position`` for the
emit node (BTND-01-008).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    INVITE_FLOOR,
    REPLIER_LEDGER_POSITION,
)
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.sync_helpers import (
    is_ledger_fresh_for_case,
    ledger_tail_position,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)

__all__ = ["FindReplyLedgerPositionNode"]


class FindReplyLedgerPositionNode(TriggerLookupNode):
    """Publish the replier's ledger position, once it has reached the floor.

    Reads ``/case_id`` (the case the Invite names) and ``/invite_floor``
    (the position it names), which the trigger seeds for this node's tick
    from the Invite it holds.  Refuses with
    ``VultronInvalidStateTransitionError`` (HTTP 409), asking the client to
    retry once replication catches up, while this store's copy of the
    case's ledger is not contiguous from genesis or its tail is behind the
    floor (SYNC-10-004); the reply's position is that tail, so it can never
    be behind the floor.
    """

    READS = (CASE_ID, INVITE_FLOOR)
    PUBLISHED = (REPLIER_LEDGER_POSITION,)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        case_id = act_value(self, CASE_ID, str)
        floor = act_value(self, INVITE_FLOOR, LedgerPosition)
        try:
            position = self._caught_up_position(case_id, floor)
        except VultronInvalidStateTransitionError as exc:
            return self._refuse(exc)
        self._set_output(REPLIER_LEDGER_POSITION.name, position)
        return Status.SUCCESS

    def _caught_up_position(
        self, case_id: str, floor: LedgerPosition
    ) -> LedgerPosition:
        """This store's tail for *case_id*, once it has reached *floor*.

        Raises:
            VultronInvalidStateTransitionError: The copy is not contiguous
                from genesis, or its tail is behind *floor*.
        """
        assert self.datalayer is not None
        fresh, reason = is_ledger_fresh_for_case(case_id, self.datalayer)
        if not fresh:
            raise self._not_caught_up(case_id, floor, reason)
        try:
            position = ledger_tail_position(case_id, self.datalayer)
        except VultronValidationError as exc:
            raise self._not_caught_up(case_id, floor, str(exc)) from exc
        if position.log_index < floor.log_index:
            raise self._not_caught_up(
                case_id, floor, f"holds {position.log_index}"
            )
        return position

    @staticmethod
    def _not_caught_up(
        case_id: str, floor: LedgerPosition, why: str
    ) -> VultronInvalidStateTransitionError:
        return VultronInvalidStateTransitionError(
            f"ledger of case '{case_id}' has not caught up to the Invite's"
            f" position {floor.log_index} ({why}); retry once replication"
            " catches up (SYNC-10-004)"
        )
