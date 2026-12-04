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

"""What a case's original report states about one invited vendor (ADR-0220).

A case holds no product statement about a vendor that is not a participant
(CM-37-006), so the original report's statements about a vendor the case
invites later wait in the report.  When the Case Owner invites that vendor,
its trigger reads the report again (CSAF-02-008) and carries what it states
about the invitee on its ``Invite(<case preview>)[target=<invitee>]``
(CM-17-007) as :class:`ReportStatements`: the invitee's products, and the
reporter's statuses of them.  When the stub Invite creates the invitee's
record (CM-11-006), the CASE_MANAGER checks them and puts them on it; it
reads no document itself.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from vultron.core.models.base import (
    PropertyValueKind,
    ValidatedAssignmentMixin,
    vultron_property,
)
from vultron.core.models.product import Product
from vultron.core.models.product_status import (
    REPORTER_STATUSES_PROPERTY,
    ProductStatus,
)

#: The one declaration of ``reportStatements``, shared by the core and wire
#: Invite, so the wire name means one thing (VM-10-012).
REPORT_STATEMENTS_PROPERTY = vultron_property(
    (
        "What a case's original report states about the actor an Invite "
        "invites: its products and the reporter's statuses of them"
    ),
    PropertyValueKind.PLAIN,
)


class ReportStatements(ValidatedAssignmentMixin, BaseModel):
    """The invitee's products and the reporter's statuses of them.

    Fields:
        invitee_products: The products the original report names for the
            invitee, each a whole product with its id (CM-36-003); at least
            one, since a statement with no product says nothing.
        reporter_statuses: The report's sender's statuses of those
            products, each naming that sender as its author (CM-37-001) and
            one of ``invitee_products`` as its product (CM-37-006).
    """

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid"
    )

    invitee_products: list[Product] = Field(
        min_length=1,
        json_schema_extra=vultron_property(
            (
                "The products a case's original report names for the actor "
                "an Invite invites, for its participant record"
            ),
            PropertyValueKind.LIST,
        ),
    )
    reporter_statuses: list[ProductStatus] = Field(
        default_factory=list, json_schema_extra=REPORTER_STATUSES_PROPERTY
    )

    @model_validator(mode="after")
    def _statuses_of_carried_products(self) -> Self:
        """Refuse a repeated id, and a status of a product not carried.

        A product and a status are each one object (CM-36-001, CM-37-002),
        and a status here is about one of the products carried with it,
        which the invitee's record will hold (CM-37-006).
        """
        for kind, ids in (
            ("product", [p.id_ for p in self.invitee_products]),
            ("product status", [s.id_ for s in self.reporter_statuses]),
        ):
            if len(set(ids)) != len(ids):
                raise ValueError(
                    f"report statements name a {kind} id more than once: {ids}"
                )
        carried = {p.id_ for p in self.invitee_products}
        unknown = sorted({s.product for s in self.reporter_statuses} - carried)
        if unknown:
            raise ValueError(
                "report statements hold statuses of products they do not"
                f" carry: {unknown} (CM-37-006)"
            )
        return self


__all__ = ["REPORT_STATEMENTS_PROPERTY", "ReportStatements"]
