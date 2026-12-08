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

"""Render the vendors' products a preview shows as a CSAF product tree.

A vendor's products sit on its participant record (ADR-0220).  This module
reads the vendor records the preview shows and gives a projection its
``product_tree`` (CSAF-06-015):

- **One ``vendor`` branch per vendor record**, named by the record's
  ``name``, with its products below by their branch paths; steps the
  products share are one branch.  A product with no path is a
  ``product_name`` branch of its own name.
- **A combined product is a ``product_paths`` entry**, its parts named by
  their tokens.  One whose part the document does not define is left out,
  and so is one whose combination is withheld.
- **The document assigns each product its ``product_id``**, a token that
  names it inside this document only (CM-36-003): ``CSAFPID-1``, ``-2``, …
  in the order the preview shows the records and their products.
- **A product the document cannot define conformantly is left out**: one
  whose path is withheld, holds a reporter's version range kept unparsed
  (CSAF-02-016), or fails a mandatory test on branch paths or names
  (:func:`~vultron.wire.csaf.conformance.path_faults`,
  :func:`~vultron.wire.csaf.conformance.branch_name_faults`).  A helper
  field that fails a mandatory test
  (:func:`~vultron.wire.csaf.conformance.helper_faults`) is left out of
  its full product name, and the product stays.

This module imports only core models (ARCH-22-001).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import JsonValue

from vultron.core.models.case_preview import CasePreview
from vultron.core.models.csaf import (
    BranchesTItem,
    Category6,
    ProductIdentificationHelper,
    SubpathT,
)
from vultron.core.models.redacted import Redacted
from vultron.wire.csaf._shown import (
    csaf_value,
    shown_entry,
    shown_items,
    shown_text,
)
from vultron.wire.csaf.conformance import (
    branch_name_faults,
    helper_faults,
    path_faults,
)

#: The prefix of every ``product_id`` token a projection assigns.
PRODUCT_ID_PREFIX = "CSAFPID-"


@dataclass(frozen=True)
class DefinedProduct:
    """A product the document defines: its Vultron id, its token, its name,
    the actor of the vendor whose record holds it, and its CSAF full
    product name."""

    product_id: str
    token: str
    name: str
    vendor: str | None
    full_product_name: dict[str, JsonValue]


@dataclass
class VendorRecord:
    """A vendor record the preview shows that holds products."""

    actor: str | None
    name: str
    record: object
    products: list[object] = field(default_factory=list)


@dataclass(frozen=True)
class ProductTree:
    """What :func:`product_tree` gives a projection.

    Attributes:
        tree: The document's ``product_tree``; ``None`` when it defines no
            product.
        defined: Each product the tree defines, by its Vultron id.
        vendors: The vendor records the preview shows that hold products.
    """

    tree: dict[str, JsonValue] | None
    defined: Mapping[str, DefinedProduct]
    vendors: Sequence[VendorRecord]


def _object_id(obj: object) -> str | None:
    """*obj*'s id, or ``None`` when the preview withholds or omits it."""
    return shown_text(getattr(obj, "id_", None))


def vendor_records(preview: CasePreview) -> list[VendorRecord]:
    """Each vendor record the preview shows that holds products, in order.
    A record that shows neither a name nor an actor names no vendor."""
    vendors: list[VendorRecord] = []
    for record in shown_items(preview.case_participants):
        products = shown_items(getattr(record, "products", None))
        if not products:
            continue
        actor = shown_text(getattr(record, "attributed_to", None))
        name = shown_text(getattr(record, "name", None)) or actor
        if name is None:
            continue
        vendors.append(VendorRecord(actor, name, record, products))
    return vendors


def _full_product_name(product: object, token: str) -> dict[str, JsonValue]:
    """The CSAF full product name of *product*, under *token*."""
    rendered: dict[str, JsonValue] = {
        "name": shown_text(getattr(product, "name", None)) or token,
        "product_id": token,
    }
    helper = csaf_value(
        getattr(product, "product_identification_helper", None),
        ProductIdentificationHelper,
    )
    if helper:
        for faulty in helper_faults(helper):
            del helper[faulty]  # a field CSAF's tests refuse is left out
    if helper:
        rendered["product_identification_helper"] = helper
    return rendered


def _tokens(vendors: Iterable[VendorRecord]) -> dict[str, DefinedProduct]:
    """Each shown product with an id, under its token, in order; a second
    record holding the same id gives it no second token."""
    products: dict[str, DefinedProduct] = {}
    for vendor in vendors:
        for product in vendor.products:
            product_id = _object_id(product)
            if product_id is None or product_id in products:
                continue
            token = f"{PRODUCT_ID_PREFIX}{len(products) + 1}"
            products[product_id] = DefinedProduct(
                product_id=product_id,
                token=token,
                name=shown_text(getattr(product, "name", None)) or token,
                vendor=vendor.actor,
                full_product_name=_full_product_name(product, token),
            )
    return products


def _path(product: object) -> list[dict[str, JsonValue]] | None:
    """*product*'s branch path below its vendor, each step a CSAF branch's
    ``category`` and ``name``; ``None`` when a step, or the path, is
    withheld, or the path with its vendor branch fails a mandatory test."""
    held = getattr(product, "branches", None)
    if held is None:
        held = []
    if not isinstance(held, list):
        return None  # the whole path is withheld
    steps: list[dict[str, JsonValue]] = []
    for step in held:
        rendered = _branch(step)
        if rendered is None:
            return None
        steps.append(rendered)
    leaf = [str(s["category"]) for s in steps] or [
        Category6.product_name.value
    ]
    if path_faults([Category6.vendor.value, *leaf]) or any(
        branch_name_faults(str(s["category"]), str(s["name"])) for s in steps
    ):
        return None
    return steps


def _branch(step: object) -> dict[str, JsonValue] | None:
    """The CSAF branch of a path *step*; ``None`` when it is withheld, or
    is a reporter's range kept unparsed, which no CSAF branch can name
    (CSAF-02-016).  A reporter's range rewritten into canonical form is
    the branch of its canonical ``name`` (CSAF-02-015)."""
    parsed = getattr(step, "parsed", None)
    if parsed is False:
        return None
    if parsed is True:
        name = shown_text(getattr(step, "name", None))
        if name is None:
            return None  # the name is withheld
        return {
            "category": Category6.product_version_range.value,
            "name": name,
        }
    return csaf_value(step, BranchesTItem)


def _is_combined(product: object) -> bool:
    """Whether *product* is a combination, shown or withheld: it states a
    beginning product or a path of parts, or withholds either."""
    beginning = getattr(product, "beginning_product_reference", None)
    subpaths = getattr(product, "subpaths", None)
    return (
        isinstance(beginning, Redacted)
        or isinstance(subpaths, Redacted)
        or shown_text(beginning) is not None
        or bool(shown_items(subpaths))
    )


def _children_of(
    siblings: list[JsonValue], step: Mapping[str, JsonValue]
) -> list[JsonValue]:
    """The ``branches`` of the branch among *siblings* that *step* names
    and that holds no product, the branch made when there is none.  A made
    branch always takes a child: the next step or the product."""
    for sibling in siblings:
        if (
            isinstance(sibling, dict)
            and "product" not in sibling
            and sibling.get("category") == step["category"]
            and sibling.get("name") == step["name"]
            and isinstance(children := sibling.get("branches"), list)
        ):
            return children
    made: list[JsonValue] = []
    siblings.append({**step, "branches": made})
    return made


def _place(
    vendor_branches: list[JsonValue],
    path: Sequence[Mapping[str, JsonValue]],
    full_product_name: dict[str, JsonValue],
) -> None:
    """Put a product at the end of *path* below its vendor.  The steps
    before the last are shared with the vendor's other products; the last
    is the product's own branch."""
    siblings = vendor_branches
    for step in path[:-1]:
        siblings = _children_of(siblings, step)
    leaf = (
        dict(path[-1])
        if path
        else {
            "category": Category6.product_name.value,
            "name": full_product_name["name"],
        }
    )
    siblings.append({**leaf, "product": full_product_name})


def _product_path(
    product: object, defined: Mapping[str, DefinedProduct]
) -> dict[str, JsonValue] | None:
    """A combined product's CSAF ``product_paths`` entry, its parts by
    their tokens; ``None`` when a part is not defined or a step is
    withheld."""
    own = shown_entry(defined, getattr(product, "id_", None))
    beginning = shown_entry(
        defined, getattr(product, "beginning_product_reference", None)
    )
    held = getattr(product, "subpaths", None)
    if own is None or beginning is None or not isinstance(held, list):
        return None
    subpaths: list[JsonValue] = []
    for step in held:
        rendered = csaf_value(step, SubpathT)
        if rendered is None:
            return None
        part = defined.get(str(rendered["next_product_reference"]))
        if part is None:
            return None
        subpaths.append({**rendered, "next_product_reference": part.token})
    if not subpaths:
        return None
    return {
        "beginning_product_reference": beginning.token,
        "full_product_name": own.full_product_name,
        "subpaths": subpaths,
    }


def _combined_paths(
    combined: Sequence[DefinedProduct],
    by_id: Mapping[str, object],
    defined: dict[str, DefinedProduct],
) -> list[JsonValue]:
    """The ``product_paths`` of the combined products whose parts the
    document defines.  A part may itself be combined, so a product waits
    until its parts are defined; one whose parts never are is left out.
    The model refuses a product that reaches itself (CM-36-004)."""
    pending = list(combined)
    paths: list[JsonValue] = []
    progressed = True
    while pending and progressed:
        progressed = False
        for held in list(pending):
            path = _product_path(
                by_id[held.product_id], {**defined, held.product_id: held}
            )
            if path is None:
                continue
            defined[held.product_id] = held
            paths.append(path)
            pending.remove(held)
            progressed = True
    return paths


def product_tree(preview: CasePreview) -> ProductTree:
    """The CSAF product tree of the vendor records *preview* shows."""
    vendors = vendor_records(preview)
    tokens = _tokens(vendors)
    defined: dict[str, DefinedProduct] = {}
    combined: dict[str, DefinedProduct] = {}
    by_id: dict[str, object] = {}
    branches: list[JsonValue] = []
    for vendor in vendors:
        vendor_branches: list[JsonValue] = []
        for product in vendor.products:
            held = shown_entry(tokens, getattr(product, "id_", None))
            if held is None or held.product_id in by_id:
                continue  # no id, or a second record holds the same one
            by_id[held.product_id] = product
            if _is_combined(product):
                combined[held.product_id] = held
                continue
            path = _path(product)
            if path is None:
                continue
            _place(vendor_branches, path, held.full_product_name)
            defined[held.product_id] = held
        if vendor_branches:
            branches.append(
                {
                    "category": Category6.vendor.value,
                    "name": vendor.name,
                    "branches": vendor_branches,
                }
            )
    paths = _combined_paths(list(combined.values()), by_id, defined)
    tree: dict[str, JsonValue] = {}
    if branches:
        tree["branches"] = branches
    if paths:
        tree["product_paths"] = paths
    return ProductTree(tree or None, defined, vendors)


__all__ = [
    "PRODUCT_ID_PREFIX",
    "DefinedProduct",
    "ProductTree",
    "VendorRecord",
    "product_tree",
    "vendor_records",
]
