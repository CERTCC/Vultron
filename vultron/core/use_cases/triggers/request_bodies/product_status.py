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

"""Request body for an author's product status (CM-37).

TRIG-03-001: the body names its case (``case_id``).
TRIG-03-002: unknown fields are silently ignored (``extra="ignore"``).
"""

from pydantic import Field

from vultron.core.models.base import NonEmptyString
from vultron.core.models.csaf import Flag, Remediation
from vultron.core.models.product_status import ProductStatusList
from vultron.core.use_cases.triggers.request_bodies._base import (
    CaseTriggerRequest,
)


class AddProductStatusRequest(CaseTriggerRequest):
    """Request body for the add-product-status trigger.

    ``participant_id`` names the vendor's participant record, ``product_id``
    a product it holds and ``vulnerability_item_id`` one of the case's
    vulnerability items.  The rest is the status in CSAF's own record
    format (CM-37-004): the CSAF product status lists the product is in, by
    their field names, and CSAF remediations and flags with no
    ``product_ids`` or ``group_ids``.  The trigger builds the status, so a
    body that breaks a rule of it, such as contradicting lists, is refused
    there (CM-37-005).
    """

    participant_id: NonEmptyString
    product_id: NonEmptyString
    vulnerability_item_id: NonEmptyString
    product_status: list[ProductStatusList] = Field(default_factory=list)
    remediations: list[Remediation] = Field(default_factory=list)
    flags: list[Flag] = Field(default_factory=list)


__all__ = ["AddProductStatusRequest"]
