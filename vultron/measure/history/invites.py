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
"""What a case or embargo ``Invite`` names, read from its wire shape."""

from collections.abc import Mapping

from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.measure.ledger import actor_uri, first_present


def case_invitee(invite: object) -> str | None:
    """The actor a case ``Invite`` invites: its ``target`` (ADR-0205)."""
    return (
        actor_uri(invite.get("target")) if isinstance(invite, dict) else None
    )


def in_force_embargo_of(preview: Mapping[str, object]) -> str | None:
    """The id of the embargo a stub Invite's *preview* shows in force.

    The embargo of its ``embargoRegister`` whose status is ``ACTIVE``
    (CM-17-002, ADR-0202); ``None`` when it shows none, or withholds the
    register.
    """
    register = first_present(preview, "embargoRegister", "embargo_register")
    if not isinstance(register, list):
        return None
    for entry in register:
        if (
            isinstance(entry, dict)
            and entry.get("status") == EmbargoRegisterStatus.ACTIVE.value
        ):
            return actor_uri(entry)
    return None


def invited_embargo(invite: object) -> str | None:
    """The id of what an embargo ``Invite`` invites to: its ``object``."""
    return (
        actor_uri(invite.get("object")) if isinstance(invite, dict) else None
    )


def requester_of(
    activity: Mapping[str, object], actor: str | None
) -> str | None:
    """The actor an *activity* sent by *actor* was done for.

    Its ``attributedTo`` when the CASE_MANAGER sent it for another actor,
    as it relays a proposal for its proposer, else *actor*, which did it
    for itself and so names no ``attributedTo`` (CM-24-002, CM-24-021).
    """
    attributed = first_present(activity, "attributedTo", "attributed_to")
    return actor_uri(attributed) or actor


def proposal_position(activity: Mapping[str, object]) -> LedgerPosition | None:
    """The ``ledgerPosition`` *activity* carries, the proposer's view of the
    case (SYNC-18-006), or ``None`` when it carries none.

    Raises:
        ValueError: When the position it carries does not parse.
    """
    raw = first_present(activity, "ledgerPosition", "ledger_position")
    return None if raw is None else LedgerPosition.model_validate(raw)
