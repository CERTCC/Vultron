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
"""The lookups a full-case Invite reply runs first: the Invite, then the
replier's position.

A reply answers the full-case Invite this actor holds, and only this actor's
store holds it: :class:`FindHeldFullCaseInviteNode` loads it through the
trigger port and publishes the case it names and the ledger position it
sets as the floor (CM-11-031), so the trigger reads nothing before its tree
runs (BT-25-009).

The reply carries the replier's own ledger position (CM-11-034), the tail
of its copy of the case's ledger, and only this store holds that copy.  So
the position is a per-act value a lookup node finds (BT-25-009):
:class:`FindReplyLedgerPositionNode` refuses the reply until the copy is
contiguous from genesis and has reached the Invite's floor (SYNC-10-004,
CM-11-012), and publishes ``/replier_ledger_position`` for the emit node
(BTND-01-008).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    INVITE_FLOOR,
    INVITE_ID,
    REPLIER_LEDGER_POSITION,
)
from vultron.core.behaviors.case.nodes.full_case_invite import (
    stored_invite_floor,
)
from vultron.core.behaviors.trigger_lookups import (
    ReceivedActivityLookupNode,
    TriggerLookupNode,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.services.received_activity import read_received_activity
from vultron.core.sync_helpers import (
    is_ledger_fresh_for_case,
    stated_ledger_position,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)

__all__ = ["FindHeldFullCaseInviteNode", "FindReplyLedgerPositionNode"]

#: The resource a full-case Invite this actor does not hold is not found as.
_INVITE_RESOURCE = "full-case Invite"


class FindHeldFullCaseInviteNode(ReceivedActivityLookupNode):
    """Publish the case and the floor of the full-case Invite this actor holds.

    The reply answers the Invite as this actor received it, loaded through
    the trigger port from the body intake recorded (CLP-10-017, ADR-0149).
    Reads ``/invite_id``, seeded from the request, and publishes the case
    the Invite names (``/case_id``) and the ledger position it sets as the
    floor (``/invite_floor``, CM-11-031) for
    :class:`FindReplyLedgerPositionNode`.  Refuses with
    ``VultronNotFoundError`` (HTTP 404) when this actor holds no activity
    under that id, and with ``VultronValidationError`` (HTTP 422) when what
    it holds names no case or sets no floor, so is no full-case Invite: a
    stub Invite names its case through a preview and sets none
    (:func:`stored_invite_floor`).
    """

    READS = SEEDED = (INVITE_ID,)
    PUBLISHED = (CASE_ID, INVITE_FLOOR)

    def update(self) -> Status:
        invite_id = act_value(self, INVITE_ID, str)
        try:
            held = read_received_activity(
                self._received_activities(), invite_id, _INVITE_RESOURCE
            )
        except VultronNotFoundError as exc:
            return self._refuse(exc)
        floor = stored_invite_floor(held)
        if floor is None:
            return self._refuse(
                self._not_a_full_case_invite("sets no ledger floor")
            )
        case_id = _as_id(getattr(held, "object_", None))
        if case_id is None:
            return self._refuse(self._not_a_full_case_invite("names no case"))
        self._set_output(CASE_ID.name, case_id)
        self._set_output(INVITE_FLOOR.name, floor)
        return Status.SUCCESS

    def _not_a_full_case_invite(self, lacks: str) -> VultronValidationError:
        """The 422 for a held activity that *lacks* what a full-case Invite
        has."""
        return VultronValidationError(
            f"'{act_value(self, INVITE_ID, str)}' is not a full-case Invite:"
            f" it {lacks} (CM-11-031)"
        )


class FindReplyLedgerPositionNode(TriggerLookupNode):
    """Publish the replier's ledger position, once it has reached the floor.

    Reads ``/case_id`` (the case the Invite names) and ``/invite_floor``
    (the position it names), which :class:`FindHeldFullCaseInviteNode`
    publishes ahead of it from the Invite this actor holds.  Refuses with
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
        """This store's position for *case_id*, once it has reached *floor*.

        The position every statement of it states, the last entry its case
        has incorporated (SYNC-18-001).

        Raises:
            VultronInvalidStateTransitionError: The copy is not contiguous
                from genesis, or its tail is behind *floor*.
        """
        assert self.datalayer is not None
        fresh, reason = is_ledger_fresh_for_case(case_id, self.datalayer)
        if not fresh:
            raise self._not_caught_up(case_id, floor, reason)
        try:
            position = stated_ledger_position(case_id, self.datalayer)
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
