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

"""What the ownership-transfer triggers read from the Offer a request names.

The transferee answers the CASE_MANAGER's ``Offer(VulnerabilityCase)`` it
received, and the Case Owner withdraws its own (ADR-0199).  Each reply goes
to the CASE_MANAGER of the case that Offer names, so the trigger's lookup
reads the case from it (BT-25-009):

- :func:`received_offer_case_id` — the case a received Offer names.
- :func:`own_offer_case_id` — the case the owner's own Offer names, once it
  is shown to be one.
- :func:`unofferable_transferee` — the refusal of an Offer whose transferee
  the CASE_MANAGER cannot be offered to (CM-21-026).
"""

from vultron.core.models._helpers import _as_id
from vultron.core.models.type_terms import type_terms
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.primitives import same_actor_id

__all__ = [
    "own_offer_case_id",
    "received_offer_case_id",
    "unofferable_transferee",
]


def unofferable_transferee(
    transferee_id: str, why: str
) -> VultronValidationError:
    """The refusal of an ownership Offer whose transferee is *why*.

    The CASE_MANAGER refuses an Offer to itself or to the offering owner
    (CM-21-026), so the trigger does not send one.
    """
    return VultronValidationError(
        f"transferee_id '{transferee_id}' is {why}; ownership can be offered"
        " only to another actor (CM-21-026)"
    )


def received_offer_case_id(offer: object, offer_id: str) -> str:
    """The case the received ownership Offer *offer* names, its ``object``.

    Raises:
        VultronNotFoundError: The Offer names no case.
    """
    case_id = _as_id(getattr(offer, "object_", None))
    if not case_id:
        raise VultronNotFoundError(
            "VulnerabilityCase (in Offer case reference)", offer_id
        )
    return case_id


def own_offer_case_id(held: object, actor_id: str, offer_id: str) -> str:
    """The case the owner's own ownership Offer *held* names, its ``object``.

    The owner withdraws its own Offer, never the CASE_MANAGER's Offer made
    from it (ADR-0199), so anything else *held* under *offer_id* is a
    caller error.

    Raises:
        VultronNotFoundError: *held* is not an ``Offer(VulnerabilityCase)``
            *actor_id* sent, or names no case.
    """
    # A wire ``type_`` is a StrEnum and a core one a plain str; both
    # compare equal to "Offer".
    sender_id = _as_id(getattr(held, "actor", None))
    offered = getattr(held, "object_", None)
    case_id = _as_id(offered)
    if (
        "Offer" not in type_terms(getattr(held, "type_", None))
        or "VulnerabilityCase"
        not in type_terms(getattr(offered, "type_", None))
        or not case_id
        or not sender_id
        or not same_actor_id(sender_id, actor_id)
    ):
        raise VultronNotFoundError(
            "ownership-transfer Offer(VulnerabilityCase) this actor sent"
            " (offer_id must name the Offer the offer trigger returned)",
            offer_id,
        )
    return case_id
