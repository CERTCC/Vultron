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
"""An admitted product update replaces and merges (CM-36-007)."""

import pytest

from test.support.objects import make
from test.support.products import (
    HELD_PURL,
    NEW_PURL,
    PRODUCT_ID,
    helpers,
    product,
)
from vultron.core.models.product import Product
from vultron.core.services.product_update import (
    product_update_changes,
    revised_product,
)


def _update(**fields: object) -> Product:
    """An update of the held product, supplying only *fields* and its name."""
    return make(
        Product,
        id_=PRODUCT_ID,
        name=fields.pop("name", "Widget 2.1"),
        **fields,
    )


def _purls(p: Product) -> list[str]:
    helper = p.product_identification_helper
    assert helper is not None
    assert helper.purls is not None
    return [str(purl.root) for purl in helper.purls]


@pytest.mark.spec("CM-36-007")
def test_a_name_and_a_package_url_are_replaced_and_merged() -> None:
    held = product()
    update = _update(
        name="Widget 2.1.0",
        product_identification_helper=helpers(purls=[NEW_PURL]),
    )

    revised = revised_product(held, update)

    assert revised.name == "Widget 2.1.0"
    assert _purls(revised) == [HELD_PURL, NEW_PURL]
    assert revised.branches == held.branches


@pytest.mark.spec("CM-36-007")
def test_a_supplied_cpe_replaces_and_the_held_lists_stay() -> None:
    cpe = "cpe:2.3:a:vendor:widget:2.1:*:*:*:*:*:*:*"
    revised = revised_product(
        product(),
        _update(product_identification_helper=helpers(cpe=cpe)),
    )

    helper = revised.product_identification_helper
    assert helper is not None
    assert helper.cpe == cpe
    assert _purls(revised) == [HELD_PURL]


@pytest.mark.spec("CM-36-007")
def test_a_held_package_url_is_not_added_twice() -> None:
    update = _update(
        product_identification_helper=helpers(purls=[HELD_PURL, NEW_PURL])
    )

    assert _purls(revised_product(product(), update)) == [
        HELD_PURL,
        NEW_PURL,
    ]


@pytest.mark.spec("CM-36-007")
def test_a_branch_path_is_replaced_whole() -> None:
    revised = revised_product(
        product(),
        _update(branches=[{"category": "product_name", "name": "Widget"}]),
    )

    assert [b.name for b in revised.branches] == ["Widget"]


def test_an_update_the_product_reflects_changes_nothing() -> None:
    update = _update(product_identification_helper=helpers(purls=[HELD_PURL]))

    assert product_update_changes(product(), update) == {}


def test_a_product_with_no_helpers_takes_the_supplied_ones() -> None:
    held = product(product_identification_helper=None)
    update = _update(product_identification_helper=helpers(purls=[NEW_PURL]))

    assert _purls(revised_product(held, update)) == [NEW_PURL]
