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
"""Merge an admitted update into a product (CM-36-007, CM-34-011).

An offered ``Update(Product)`` changes only the fields it supplies.  Its
name, branch path and, for a combined product, its beginning product and
subpaths are single-valued, so each one supplied replaces the held one: a
path is one statement, never a set of steps to merge.  Its identification
helpers merge: a single-valued helper, such as ``cpe``, is replaced, and a
helper list, such as ``purls``, keeps every entry it holds and gains each
supplied one it lacks, so a sender that knows only some of a product's
package URLs cannot erase the rest.
"""

from typing import Any

from vultron.core.models.csaf import ProductIdentificationHelper
from vultron.core.models.product import Product
from vultron.core.services.record_update import (
    UpdatePolicy,
    merged_list,
    revised_record,
    states_a_value,
    update_changes,
)

#: The single-valued product fields an update replaces (CM-36-007).
REPLACED = ("name", "branches", "beginning_product_reference", "subpaths")


def merged_helper(
    held: ProductIdentificationHelper | None,
    supplied: ProductIdentificationHelper,
) -> ProductIdentificationHelper:
    """*held*'s helpers with *supplied*'s admitted (CM-36-007).

    A supplied single value replaces the held one; a supplied list keeps
    each held entry, in order, and gains each entry it lacks.  A helper the
    update leaves out, or states as nothing, stays as held.
    """
    if held is None:
        return supplied
    data: dict[str, Any] = held.model_dump(exclude_none=True)
    for name in supplied.model_fields_set:
        value = getattr(supplied, name)
        if not states_a_value(value):
            continue
        current = getattr(held, name)
        data[name] = (
            merged_list(current, value) if isinstance(value, list) else value
        )
    return ProductIdentificationHelper.model_validate(data)


#: The product's update policy.
PRODUCT_UPDATE_POLICY = UpdatePolicy(
    replaced=REPLACED,
    combined={"product_identification_helper": merged_helper},
)


def product_update_changes(held: Product, update: Product) -> dict[str, Any]:
    """The values admitting *update* would give *held*, by field name.

    An update that *held* already reflects gives an empty mapping.
    """
    return update_changes(held, update, PRODUCT_UPDATE_POLICY)


def revised_product(held: Product, update: Product) -> Product:
    """*held* with *update* admitted, validated anew (CM-27-001)."""
    return revised_record(held, update, PRODUCT_UPDATE_POLICY)


__all__ = [
    "PRODUCT_UPDATE_POLICY",
    "REPLACED",
    "merged_helper",
    "product_update_changes",
    "revised_product",
]
