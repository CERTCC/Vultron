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
"""Products and vendor records shared by the product tests (CM-36)."""

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_owner_participant,
    seed_case_participant,
)
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    OFFERER_ID,
    OWNER_ID,
)
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.case_participant import (
    CaseParticipant,
    VendorParticipant,
)
from vultron.core.models.csaf import ProductIdentificationHelper
from vultron.core.models.product import Product
from vultron.core.services.case_products import attach_product
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: A held product's id, and a second vendor's product's id.
PRODUCT_ID = "https://vendor.example/products/widget-2.1"
OTHER_PRODUCT_ID = "https://other.example/products/os-11"

#: The held product's package URL, and one an update adds.
HELD_PURL = "pkg:pypi/widget@2.1"
NEW_PURL = "pkg:github/vendor/widget@2.1"


def helpers(**fields: object) -> ProductIdentificationHelper:
    """CSAF identification helpers from their JSON values."""
    return ProductIdentificationHelper.model_validate(fields)


def product(product_id: str = PRODUCT_ID, **fields: object) -> Product:
    """A product with a branch path and one package URL, unless overridden."""
    content: dict[str, object] = {
        "name": "Widget 2.1",
        "branches": [
            {"category": "product_name", "name": "Widget"},
            {"category": "product_version", "name": "2.1"},
        ],
        "product_identification_helper": helpers(purls=[HELD_PURL]),
    }
    content.update(fields)
    return make(Product, id_=product_id, **content)


def combined_product(
    beginning: str = PRODUCT_ID,
    next_product: str = OTHER_PRODUCT_ID,
    product_id: str = "https://vendor.example/products/widget-on-os",
) -> Product:
    """*beginning* installed on *next_product*, a CSAF product path."""
    return make(
        Product,
        id_=product_id,
        name="Widget 2.1 on OS 11",
        beginning_product_reference=beginning,
        subpaths=[
            {
                "category": "installed_on",
                "next_product_reference": next_product,
            }
        ],
    )


def vendor_record(
    actor_id: str, products: list[Product] | None = None
) -> CaseParticipant:
    """A vendor participant record for *actor_id*, holding *products*."""
    return make(
        VendorParticipant,
        attributed_to=actor_id,
        context="https://example.org/cases/c1",
        products=products or [],
    )


VENDOR_ID = "https://example.org/actors/widget-vendor"
OS_VENDOR_ID = "https://example.org/actors/os-vendor"
VENDOR_RECORD = f"{CASE_ID}/participants/widget-vendor"
OS_VENDOR_RECORD = f"{CASE_ID}/participants/os-vendor"
OFFERER_RECORD = f"{CASE_ID}/participants/finder"


def product_store(actor_id: str = CASE_MANAGER_ID) -> SqliteDataLayer:
    """A case with its CASE_MANAGER, its owner, a finder and two vendors."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Products",
        attributed_to=OWNER_ID,
    )
    seed_case_manager_participant(dl, case, CASE_MANAGER_ID)
    seed_case_owner_participant(dl, case, OWNER_ID)
    seed_case_participant(dl, case, OFFERER_ID)
    seed_case_participant(dl, case, VENDOR_ID, roles=[CVDRole.VENDOR])
    seed_case_participant(dl, case, OS_VENDOR_ID, roles=[CVDRole.VENDOR])
    dl.create(case)
    dl.create(make(VultronService, id_=CASE_MANAGER_ID, name="Case Actor"))
    dl.create(make(VultronOrganization, id_=OFFERER_ID, name="Finder"))
    return dl


def hold_product(dl: SqliteDataLayer, record_id: str, held: Product) -> None:
    case = dl.read_case(CASE_ID)
    assert case is not None
    assert attach_product(dl, case, record_id, held)


__all__ = [
    "OFFERER_RECORD",
    "OS_VENDOR_ID",
    "OS_VENDOR_RECORD",
    "VENDOR_ID",
    "VENDOR_RECORD",
    "hold_product",
    "product_store",
    "HELD_PURL",
    "NEW_PURL",
    "OTHER_PRODUCT_ID",
    "PRODUCT_ID",
    "combined_product",
    "helpers",
    "product",
    "vendor_record",
]
