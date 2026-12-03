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

"""Render the vendors' products and product statuses a preview shows as CSAF.

A vendor's products and every author's statuses about them sit on its
participant record (ADR-0220); the profile has already chosen whose statuses
the preview shows.  This module reads the vendor records the preview shows
and gives a projection its ``product_tree`` and each vulnerability's product
fields:

- **One ``vendor`` branch per vendor record**, named by the record's
  ``name``, with its products below by their branch paths.  A product with no
  path is a ``product_name`` branch of its own name.  A combined product is a
  ``product_paths`` entry, its parts named by their tokens; one whose part
  the document does not define is left out.
- **The document assigns each product its ``product_id``**, a token that
  names it inside this document only (CM-36-003): ``CSAFPID-1``, ``-2``, …
  in the order the preview shows the records and their products.
- **One status per product per vulnerability**: the vendor's own current
  statement, else the projecting actor's, else the most recent one shown.
  Its CSAF ``product_status`` lists, ``remediations`` and ``flags`` render as
  held, each given the product's token; no status value is translated.
- **Every other shown statement is a note** of category ``other`` naming its
  author and its status, so a product is in one status group per
  vulnerability (CSAF mandatory test 6.1.6).  A shown statement is an
  author's current one, its last for the product and the vulnerability: an
  author supersedes its own status with a later one (CM-37-002).

This module imports only core models (ARCH-22-001).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import (
    AwareDatetime,
    BaseModel,
    JsonValue,
    TypeAdapter,
    ValidationError,
)

from vultron.core.models.case_preview import CasePreview
from vultron.core.models.csaf import (
    BranchesTItem,
    Category6,
    Flag,
    ProductIdentificationHelper,
    Remediation,
    SubpathT,
)
from vultron.core.models.product_status import CSAF_STATUS_LISTS
from vultron.primitives import same_actor_id
from vultron.wire.csaf._shown import (
    shown as _shown,
    shown_items as _shown_list,
    shown_text as _shown_text,
)

#: The prefix of every ``product_id`` token a projection assigns.
PRODUCT_ID_PREFIX = "CSAFPID-"

#: The category of the note an unchosen statement becomes.
STATEMENT_NOTE_CATEGORY = "other"

_AWARE: TypeAdapter[datetime] = TypeAdapter(AwareDatetime)
#: The time of a statement that shows none: older than any shown.
_OLDEST = datetime.min.replace(tzinfo=UTC)


def csaf_value[M: BaseModel](
    value: object, model: type[M]
) -> dict[str, JsonValue] | None:
    """*value*, a loose form of the generated CSAF *model*, as the CSAF
    JSON it holds; ``None`` when it is withheld or is no valid *model*, a
    marker in one of its members included."""
    if not isinstance(value, BaseModel):
        return None
    try:
        parsed = model.model_validate(
            value.model_dump(mode="json", exclude_none=True)
        )
    except ValidationError:
        return None
    dumped: dict[str, JsonValue] = parsed.model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    return dumped


@dataclass(frozen=True)
class _Product:
    """A product the document defines: its Vultron id, its token, its
    vendor, and its full product name."""

    product_id: str
    token: str
    name: str
    full_product_name: dict[str, JsonValue]


@dataclass
class _Vendor:
    """A vendor record the preview shows, with the products it holds."""

    actor: str | None
    name: str
    record: object
    products: list[object] = field(default_factory=list)


def _vendors(preview: CasePreview) -> list[_Vendor]:
    """Each vendor record the preview shows that holds products, in order."""
    vendors: list[_Vendor] = []
    for record in _shown_list(preview.case_participants):
        products = _shown_list(getattr(record, "products", None))
        if not products:
            continue
        actor = _shown_text(getattr(record, "attributed_to", None))
        name = _shown_text(getattr(record, "name", None)) or actor
        if name is None:
            continue
        vendors.append(_Vendor(actor, name, record, products))
    return vendors


def _full_product_name(product: object, token: str) -> dict[str, JsonValue]:
    """The CSAF full product name of *product*, under *token*."""
    rendered: dict[str, JsonValue] = {
        "name": _shown_text(getattr(product, "name", None)) or token,
        "product_id": token,
    }
    helper = csaf_value(
        getattr(product, "product_identification_helper", None),
        ProductIdentificationHelper,
    )
    if helper:
        rendered["product_identification_helper"] = helper
    return rendered


def _path(product: object) -> list[dict[str, JsonValue]] | None:
    """*product*'s branch path below its vendor, each step a CSAF branch's
    ``category`` and ``name``; ``None`` when a step is not shown whole."""
    held = getattr(product, "branches", None)
    if held is None:
        return []
    if not isinstance(held, list):
        return None  # the whole path is withheld
    steps: list[dict[str, JsonValue]] = []
    for step in held:
        rendered = csaf_value(step, BranchesTItem)
        if rendered is None:
            return None
        steps.append(rendered)
    return steps


def _is_combined(product: object) -> bool:
    return _shown_text(
        getattr(product, "beginning_product_reference", None)
    ) is not None or bool(_shown_list(getattr(product, "subpaths", None)))


def _branch_for(
    siblings: list[JsonValue], step: Mapping[str, JsonValue]
) -> dict[str, JsonValue]:
    """The branch among *siblings* that *step* names and that holds no
    product, made when there is none.  A made branch always takes a child:
    the next step or the product."""
    for sibling in siblings:
        if (
            isinstance(sibling, dict)
            and "product" not in sibling
            and sibling.get("category") == step["category"]
            and sibling.get("name") == step["name"]
        ):
            return sibling
    branch: dict[str, JsonValue] = {**step, "branches": []}
    siblings.append(branch)
    return branch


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
        branch = _branch_for(siblings, step)
        children = branch["branches"]
        assert isinstance(children, list)
        siblings = children
    leaf = (
        dict(path[-1])
        if path
        else {
            "category": Category6.product_name.value,
            "name": full_product_name["name"],
        }
    )
    siblings.append({**leaf, "product": full_product_name})


@dataclass(frozen=True)
class _Statement:
    """One author's current status of one product for one vulnerability."""

    author: str
    product: _Product
    published: datetime
    order: int
    lists: tuple[str, ...]
    remediations: tuple[dict[str, JsonValue], ...]
    flags: tuple[dict[str, JsonValue], ...]


def _read_statement(
    status: object, product: _Product, order: int
) -> _Statement | None:
    """*status* as a statement, or ``None`` when it shows no author or no
    CSAF content."""
    author = _shown_text(getattr(status, "attributed_to", None))
    if author is None:
        return None
    lists = tuple(
        name
        for name in (
            _shown_text(value)
            for value in _shown_list_of_text(
                getattr(status, "product_status", None)
            )
        )
        if name in CSAF_STATUS_LISTS
    )
    remediations = tuple(
        entry
        for entry in (
            csaf_value(value, Remediation)
            for value in _shown_list(getattr(status, "remediations", None))
        )
        if entry is not None
    )
    flags = tuple(
        entry
        for entry in (
            csaf_value(value, Flag)
            for value in _shown_list(getattr(status, "flags", None))
        )
        if entry is not None
    )
    if not (lists or remediations or flags):
        return None
    try:
        published = _AWARE.validate_python(
            _shown(getattr(status, "published", None))
        )
    except ValidationError:
        published = _OLDEST
    return _Statement(
        author, product, published, order, lists, remediations, flags
    )


def _shown_list_of_text(value: object) -> list[object]:
    value = _shown(value)
    return list(value) if isinstance(value, list) else []


@dataclass(frozen=True)
class ProductRendering:
    """The products and statuses a preview shows, as CSAF.

    Built by :func:`render_products`.

    Attributes:
        product_tree: The document's ``product_tree``; ``None`` when the
            preview shows no product.
        statements: Each product's shown statements, by vulnerability item
            id, each author's current one, in the order the record holds
            them.
        vendors: Each vendor's actor id, by its products' tokens.
        projector: The projecting actor's id.
        author_names: The name of each author the preview or the
            projecting actor names.
    """

    product_tree: dict[str, JsonValue] | None
    statements: Mapping[str, Sequence[_Statement]]
    vendors: Mapping[str, str | None]
    projector: str
    author_names: Mapping[str, str]

    def vulnerability_fields(
        self, item_id: str | None
    ) -> dict[str, JsonValue]:
        """The ``product_status``, ``remediations``, ``flags`` and statement
        notes of the vulnerability of *item_id*; empty when the preview
        shows no statement about it."""
        if item_id is None:
            return {}
        by_product: dict[str, list[_Statement]] = {}
        for statement in self.statements.get(item_id, ()):
            by_product.setdefault(statement.product.token, []).append(
                statement
            )
        status: dict[str, list[JsonValue]] = {}
        remediations: list[JsonValue] = []
        flags: list[JsonValue] = []
        notes: list[JsonValue] = []
        for token, statements in by_product.items():
            chosen = self._chosen(token, statements)
            for name in chosen.lists:
                status.setdefault(name, []).append(token)
            remediations.extend(
                {**entry, "product_ids": [token]}
                for entry in chosen.remediations
            )
            flags.extend(
                {**entry, "product_ids": [token]} for entry in chosen.flags
            )
            notes.extend(
                self._note(statement)
                for statement in statements
                if statement is not chosen
            )
        fields: dict[str, JsonValue] = {}
        if status:
            fields["product_status"] = {
                name: status[name] for name in sorted(status)
            }
        if remediations:
            fields["remediations"] = remediations
        if flags:
            fields["flags"] = flags
        if notes:
            fields["notes"] = notes
        return fields

    def _chosen(
        self, token: str, statements: Sequence[_Statement]
    ) -> _Statement:
        """The vendor's own statement, else the projecting actor's, else
        the most recent shown."""
        vendor = self.vendors.get(token)
        for author in (vendor, self.projector):
            if author is None:
                continue
            for statement in statements:
                if same_actor_id(statement.author, author):
                    return statement
        return max(statements, key=lambda s: (s.published, s.order))

    def _note(self, statement: _Statement) -> dict[str, JsonValue]:
        """*statement* as a note naming its author and its status."""
        author = self.author_names.get(statement.author, statement.author)
        parts: list[str] = []
        if statement.lists:
            parts.append(f"product status {', '.join(statement.lists)}")
        parts.extend(
            f"remediation {entry['category']}: {entry['details']}"
            for entry in statement.remediations
        )
        parts.extend(f"flag {entry['label']}" for entry in statement.flags)
        return {
            "category": STATEMENT_NOTE_CATEGORY,
            "title": f"Product status stated by {author}",
            "text": (
                f"{author} states for {statement.product.name}: "
                f"{'; '.join(parts)}."
            ),
        }


def _products_by_id(vendors: Iterable[_Vendor]) -> dict[str, _Product]:
    """Each shown product with an id, under its token, in order."""
    products: dict[str, _Product] = {}
    for vendor in vendors:
        for product in vendor.products:
            product_id = _shown_text(getattr(product, "id_", None))
            if product_id is None or product_id in products:
                continue
            token = f"{PRODUCT_ID_PREFIX}{len(products) + 1}"
            products[product_id] = _Product(
                product_id=product_id,
                token=token,
                name=_shown_text(getattr(product, "name", None)) or token,
                full_product_name=_full_product_name(product, token),
            )
    return products


def _product_path(
    product: object, defined: Mapping[str, _Product]
) -> dict[str, JsonValue] | None:
    """A combined product's CSAF ``product_paths`` entry, its parts by
    their tokens; ``None`` when a part is not defined."""
    own = defined.get(_shown_text(getattr(product, "id_", None)) or "")
    beginning = defined.get(
        _shown_text(getattr(product, "beginning_product_reference", None))
        or ""
    )
    if own is None or beginning is None:
        return None
    held = getattr(product, "subpaths", None)
    if not isinstance(held, list):
        return None  # a combination with no path, or one withheld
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


def _tree(
    vendors: Sequence[_Vendor], products: Mapping[str, _Product]
) -> tuple[dict[str, JsonValue] | None, dict[str, _Product]]:
    """The product tree, and the products it defines by their ids."""
    defined: dict[str, _Product] = {}
    branches: list[JsonValue] = []
    combined: list[object] = []
    for vendor in vendors:
        vendor_branches: list[JsonValue] = []
        for product in vendor.products:
            held = products.get(
                _shown_text(getattr(product, "id_", None)) or ""
            )
            if held is None or held.product_id in defined:
                continue
            if _is_combined(product):
                combined.append(product)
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
    paths = _combined_paths(combined, products, defined)
    tree: dict[str, JsonValue] = {}
    if branches:
        tree["branches"] = branches
    if paths:
        tree["product_paths"] = paths
    return (tree or None), defined


def _combined_paths(
    combined: Sequence[object],
    products: Mapping[str, _Product],
    defined: dict[str, _Product],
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
        for product in list(pending):
            held = products[_shown_text(getattr(product, "id_", None)) or ""]
            path = _product_path(product, {**defined, held.product_id: held})
            if path is None:
                continue
            defined[held.product_id] = held
            paths.append(path)
            pending.remove(product)
            progressed = True
    return paths


def _statements(
    vendors: Sequence[_Vendor], defined: Mapping[str, _Product]
) -> dict[str, list[_Statement]]:
    """Each author's current statement of each defined product, by
    vulnerability item id."""
    current: dict[tuple[str, str, str], _Statement] = {}
    order = 0
    for vendor in vendors:
        for status in _shown_list(
            getattr(vendor.record, "product_statuses", None)
        ):
            product = defined.get(
                _shown_text(getattr(status, "product", None)) or ""
            )
            item = _shown_text(getattr(status, "vulnerability_item", None))
            if product is None or item is None:
                continue
            statement = _read_statement(status, product, order)
            order += 1
            if statement is None:
                continue
            key = (item, product.product_id, statement.author)
            current.pop(key, None)  # a later status supersedes the author's
            current[key] = statement
    by_item: dict[str, list[_Statement]] = {}
    for (item, _product, _author), statement in sorted(
        current.items(), key=lambda pair: pair[1].order
    ):
        by_item.setdefault(item, []).append(statement)
    return by_item


def _author_names(
    preview: CasePreview, projector: str, projector_name: str
) -> dict[str, str]:
    names = {projector: projector_name}
    for record in _shown_list(preview.case_participants):
        actor = _shown_text(getattr(record, "attributed_to", None))
        name = _shown_text(getattr(record, "name", None))
        if actor is not None and name is not None:
            names.setdefault(actor, name)
    return names


def render_products(
    preview: CasePreview, projector: str, projector_name: str
) -> ProductRendering:
    """The products and statuses *preview* shows, as CSAF, for the
    projecting actor *projector*, named *projector_name*."""
    vendors = _vendors(preview)
    products = _products_by_id(vendors)
    tree, defined = _tree(vendors, products)
    vendor_of: dict[str, str | None] = {}
    for vendor in vendors:
        for product in vendor.products:
            held = defined.get(
                _shown_text(getattr(product, "id_", None)) or ""
            )
            if held is not None:
                vendor_of.setdefault(held.token, vendor.actor)
    return ProductRendering(
        product_tree=tree,
        statements=_statements(vendors, defined),
        vendors=vendor_of,
        projector=projector,
        author_names=_author_names(preview, projector, projector_name),
    )


__all__ = [
    "PRODUCT_ID_PREFIX",
    "STATEMENT_NOTE_CATEGORY",
    "ProductRendering",
    "csaf_value",
    "render_products",
]
