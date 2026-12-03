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
"""Examples of an author's product status of a vendor's product (CM-37).

A product status is one author's statement of the status of a product a
vendor's participant record holds, for one of the case's vulnerability
items, in CSAF's own product status lists, remediations and flags
(CM-37-004).  The author sends it to the CASE_MANAGER, which admits it whole
or refuses it whole (CM-37-003).
"""

from vultron.core.models.csaf import Remediation
from vultron.wire.as2.factories import (
    add_product_status_to_participant_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.examples._base import (
    EXAMPLE_TIMESTAMP,
    _example_stamp,
    case,
    case_actor,
    vendor,
    vulnerability_item,
)
from vultron.wire.as2.vocab.examples.participant import vendor_participant
from vultron.wire.as2.vocab.examples.product import product
from vultron.wire.as2.vocab.objects.product_status import as_ProductStatus


def product_status() -> as_ProductStatus:
    """The vendor's own status of its product for the case's vulnerability.

    The product is known to be affected, and a fix is planned: one CSAF
    status list and one CSAF remediation, with no product ids of their own,
    since the status names its product (CM-37-004).
    """
    _product = product()
    return as_ProductStatus(
        id_=f"{_product.id_}/statuses/1",
        attributed_to=vendor().id_,
        context=case().id_,
        product=_product.id_,
        vulnerability_item=vulnerability_item().id_,
        product_status=["known_affected"],
        remediations=[
            Remediation.model_validate(
                {
                    "category": "fix_planned",
                    "details": "A fix is planned for release 2.4.2.",
                }
            )
        ],
        **_example_stamp(),
    )


def add_product_status_to_participant() -> as_Add:
    """A vendor states the status of its product (CM-37-003).

    The ``Add`` carries the status in full, with the vendor's participant
    record as its target and the case as its ``context``, and goes to the
    CASE_MANAGER alone, which admits it whole or refuses it whole.
    """
    status = product_status()
    return add_product_status_to_participant_activity(
        status,
        vendor_participant().id_,
        case().id_,
        id_=f"{status.id_}/add",
        actor=vendor().id_,
        to=[case_actor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


__all__ = [
    "add_product_status_to_participant",
    "product_status",
]
