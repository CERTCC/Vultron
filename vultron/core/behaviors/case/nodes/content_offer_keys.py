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

"""The per-act keys every content-offer decision node reads (BTND-01-008).

:class:`_OfferKeysMixin` is shared by the decision nodes in
:mod:`~vultron.core.behaviors.case.nodes.content_offer` and the guards in
:mod:`~vultron.core.behaviors.case.nodes.content_offer_guards`.
"""

from typing import Any

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, OFFER_ID
from vultron.core.behaviors.helpers.latched_ids import LatchedId
from vultron.core.services.case_content_offer import (
    RecordedContentOffer,
    own_recorded_content_offer,
)
from vultron.errors import VultronWiringError

#: The per-act keys every decision node reads.
_OFFER_KEYS = (CASE_ID, OFFER_ID)


class _OfferKeysMixin:
    """Read ``/case_id`` and ``/offer_id`` (BTND-01-008).

    Mix it in, with :class:`ReceivedRequestInputMixin`, before the node's
    ports base.  It adds one optional port per
    key, bound to the key's path, to whatever ``INPUT_PORTS`` the class ends
    up with.  Both are read in ``initialise()`` and kept, since a seeding
    scope may end before ``update()`` of a later node reads them; an unseeded
    ``/case_id`` is a wiring error (BT-25-008).  The offer is ``/offer_id``
    where a trigger names it, and otherwise the offer the run received, read
    off ``/activity``: in the received tree the offer is the act itself.
    """

    # Annotation only, as in ``ReceivedRequestInputMixin``.
    INPUT_PORTS: dict[str, Any]
    name: str
    #: The case and the offer, latched in ``initialise()``; each raises
    #: when read before then.
    case_id: LatchedId = LatchedId()
    offer_id: LatchedId = LatchedId()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        cls.INPUT_PORTS = {**cls.INPUT_PORTS, **act_key_ports(*_OFFER_KEYS)}
        super().__init_subclass__(**kwargs)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        remappings = dict(super()._domain_port_remappings())  # type: ignore[misc]
        remappings.update(act_key_remappings(*_OFFER_KEYS))
        return remappings

    def initialise(self) -> None:
        super().initialise()  # type: ignore[misc]
        self.case_id = act_value(self, CASE_ID, str)  # type: ignore[arg-type]
        offer_id = (
            optional_act_value(self, OFFER_ID, str)  # type: ignore[arg-type]
            or self._received_request_id()  # type: ignore[attr-defined]
        )
        if offer_id is None:
            raise VultronWiringError(
                f"{type(self).__name__}: the run names no offer: nothing"
                " seeded /offer_id and it received no activity (BT-25-008)"
            )
        self.offer_id = offer_id

    def _recorded_offer(self) -> RecordedContentOffer:
        """The offer this node decides, as the case ledger records it."""
        datalayer = getattr(self, "datalayer", None)
        if datalayer is None:
            raise VultronWiringError(
                f"{type(self).__name__}: no datalayer to read offer"
                f" '{self.offer_id}' from"
            )
        offer_id = self.offer_id
        return own_recorded_content_offer(datalayer, self.case_id, offer_id)
