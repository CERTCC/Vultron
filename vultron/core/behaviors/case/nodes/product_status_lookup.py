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
"""The lookup an author's product-status trigger runs first (CM-37-007).

:class:`RequireAdmissibleProductStatusNode` refuses, before anything is
built or sent, a status the CASE_MANAGER would refuse, on the same checks it
asks of the status it receives (RSH-09-001, RSH-09-011).  The checks read the
store, so they are a lookup node at the front of the trigger's tree
(BT-25-009).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    PARTICIPANT_ID,
    STATED_PRODUCT_STATUS,
)
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models.product_status import ProductStatus
from vultron.core.services.case_product_statuses import (
    product_status_refusals,
)
from vultron.errors import VultronValidationError

__all__ = ["RequireAdmissibleProductStatusNode"]


class RequireAdmissibleProductStatusNode(TriggerLookupNode):
    """Refuse a product status the CASE_MANAGER would refuse (CM-37-003).

    Reads the status from ``/stated_product_status`` and ``/case_id``, both
    seeded by the trigger for the node's tick, and the vendor's record from
    ``/participant_id``, seeded from the request.  A status any check
    refuses is refused with ``VultronValidationError`` (HTTP 422) naming
    every failed check at once (RSH-09-011, EH-07-001).
    """

    READS = (CASE_ID, PARTICIPANT_ID, STATED_PRODUCT_STATUS)
    SEEDED = (PARTICIPANT_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        status = act_value(self, STATED_PRODUCT_STATUS, ProductStatus)
        refusals = product_status_refusals(
            self.datalayer,
            case,
            status,
            act_value(self, PARTICIPANT_ID, str),
            self.actor_id,
        )
        if not refusals:
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"the CASE_MANAGER of case '{case.id_}' would refuse"
                f" product status '{status.id_}': " + "; ".join(refusals)
            )
        )
