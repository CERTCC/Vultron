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

"""Render the authored product statuses a preview shows as CSAF.

A vendor's record holds every author's statuses of its products; the
profile has already chosen whose the preview shows (CSAF-06-014).  This
module gives each vulnerability its product fields:

- **One status per product per vulnerability** (CSAF-06-016): the vendor's
  own current statement, else the projecting actor's, else the most recent
  one shown.  Its CSAF ``product_status`` lists, ``remediations`` and
  ``flags`` render as held, each given the product's token; no status value
  is translated (CSAF-06-018).
- **Every other shown statement is a note** of category ``other`` naming
  its author and its status, so a product is in one status group per
  vulnerability (CSAF mandatory test 6.1.6).  So is a statement CSAF cannot
  hold as a product's status, one that fails a mandatory test on flags or
  remediations (:func:`~vultron.wire.csaf.conformance.statement_faults`):
  it is never the chosen one.
- **A shown statement is an author's current one**, its last for the
  product and the vulnerability: an author supersedes its own status with
  a later one (CM-37-002), even one the preview withholds the content of.
  Authors are compared by their canonical id (OID-01-006).

This module imports only core models (ARCH-22-001).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import JsonValue

from vultron.core.models.case_preview import CasePreview
from vultron.core.models.csaf import Flag, Remediation
from vultron.core.models.product_status import CSAF_STATUS_LISTS
from vultron.primitives import normalise_actor_id
from vultron.wire.csaf._shown import (
    csaf_value,
    shown,
    shown_items,
    shown_text,
    shown_time,
    shown_values,
)
from vultron.wire.csaf.conformance import statement_faults
from vultron.wire.csaf.projection_products import (
    DefinedProduct,
    VendorRecord,
    product_tree,
)

#: The category of the note an unchosen statement becomes.
STATEMENT_NOTE_CATEGORY = "other"

#: The time of a statement that shows none: older than any shown.
_OLDEST = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Statement:
    """One author's current status of one product for one vulnerability.

    ``author`` is the author's canonical id.  ``renderable`` is whether CSAF
    can hold it as the product's status: it fails no mandatory test on
    flags or remediations.
    """

    author: str
    product: DefinedProduct
    published: datetime
    order: int
    lists: tuple[str, ...]
    remediations: tuple[dict[str, JsonValue], ...]
    flags: tuple[dict[str, JsonValue], ...]

    @property
    def renderable(self) -> bool:
        return not statement_faults(
            self.lists,
            (str(entry["category"]) for entry in self.remediations),
            (str(entry["label"]) for entry in self.flags),
        )


def _csaf_entries[M: Remediation | Flag](
    value: object, model: type[M]
) -> tuple[dict[str, JsonValue], ...]:
    """The shown entries of *value* that are valid *model* entries."""
    entries = (csaf_value(entry, model) for entry in shown_items(value))
    return tuple(entry for entry in entries if entry is not None)


def _read_statement(
    status: object, author: str, product: DefinedProduct, order: int
) -> Statement | None:
    """*status* by *author* as a statement, or ``None`` when it shows no
    CSAF content."""
    lists = tuple(
        name
        for name in (
            shown_text(value)
            for value in shown_values(getattr(status, "product_status", None))
        )
        if name in CSAF_STATUS_LISTS
    )
    remediations = _csaf_entries(
        getattr(status, "remediations", None), Remediation
    )
    flags = _csaf_entries(getattr(status, "flags", None), Flag)
    if not (lists or remediations or flags):
        return None
    published = shown_time(shown(getattr(status, "published", None)))
    return Statement(
        author,
        product,
        published or _OLDEST,
        order,
        lists,
        remediations,
        flags,
    )


def _statements(
    vendors: Sequence[VendorRecord], products: Mapping[str, DefinedProduct]
) -> dict[str, list[Statement]]:
    """Each author's current statement of each defined product, by
    vulnerability item id, in the order the records hold them."""
    current: dict[tuple[str, str, str], Statement | None] = {}
    order = 0
    for vendor in vendors:
        for status in shown_items(
            getattr(vendor.record, "product_statuses", None)
        ):
            product = products.get(
                shown_text(getattr(status, "product", None)) or ""
            )
            item = shown_text(getattr(status, "vulnerability_item", None))
            author = shown_text(getattr(status, "attributed_to", None))
            if product is None or item is None or author is None:
                continue
            author = normalise_actor_id(author)
            key = (item, product.product_id, author)
            # A later status supersedes the author's, shown or not.
            current.pop(key, None)
            current[key] = _read_statement(status, author, product, order)
            order += 1
    by_item: dict[str, list[Statement]] = {}
    for (item, _product, _author), statement in current.items():
        if statement is not None:
            by_item.setdefault(item, []).append(statement)
    for statements in by_item.values():
        statements.sort(key=lambda s: s.order)
    return by_item


def _author_names(
    preview: CasePreview, projector: str, projector_name: str
) -> dict[str, str]:
    """The name of each author the preview's records or the projecting
    actor name, by canonical id."""
    names = {normalise_actor_id(projector): projector_name}
    for record in shown_items(preview.case_participants):
        actor = shown_text(getattr(record, "attributed_to", None))
        name = shown_text(getattr(record, "name", None))
        if actor is not None and name is not None:
            names.setdefault(normalise_actor_id(actor), name)
    return names


@dataclass(frozen=True)
class ProductRendering:
    """The products and statuses a preview shows, as CSAF.

    Built by :func:`render_products`.

    Attributes:
        product_tree: The document's ``product_tree``; ``None`` when the
            preview shows no product.
        statements: The shown statements, by vulnerability item id.
        projector: The projecting actor's canonical id.
        author_names: The name of each author the preview or the
            projecting actor names, by canonical id.
    """

    product_tree: dict[str, JsonValue] | None
    statements: Mapping[str, Sequence[Statement]]
    projector: str
    author_names: Mapping[str, str]

    def vulnerability_fields(
        self, item_id: str | None
    ) -> dict[str, JsonValue]:
        """The ``product_status``, ``remediations``, ``flags`` and statement
        notes of the vulnerability of *item_id*; empty when the preview
        shows no statement about it, or shows the item with no id."""
        if item_id is None:
            return {}
        by_product: dict[str, list[Statement]] = {}
        for statement in self.statements.get(item_id, ()):
            by_product.setdefault(statement.product.token, []).append(
                statement
            )
        status: dict[str, list[JsonValue]] = {}
        remediations: list[JsonValue] = []
        flags: list[JsonValue] = []
        notes: list[JsonValue] = []
        for token, statements in by_product.items():
            chosen = self._chosen(statements)
            if chosen is not None:
                for name in chosen.lists:
                    status.setdefault(name, []).append(token)
                remediations.extend(
                    {**entry, "product_ids": [token]}
                    for entry in chosen.remediations
                )
                flags.extend(
                    {**entry, "product_ids": [token]} for entry in chosen.flags
                )
            notes.extend(self._note(s) for s in statements if s is not chosen)
        fields: dict[str, JsonValue] = {}
        if status:
            fields["product_status"] = {
                name: status[name] for name in sorted(status)
            }
        fields.update(
            {
                key: value
                for key, value in (
                    ("remediations", remediations),
                    ("flags", flags),
                    ("notes", notes),
                )
                if value
            }
        )
        return fields

    def _chosen(self, statements: Sequence[Statement]) -> Statement | None:
        """The vendor's own renderable statement, else the projecting
        actor's, else the most recent renderable one shown; ``None`` when
        none is renderable."""
        renderable = [s for s in statements if s.renderable]
        if not renderable:
            return None
        vendor = renderable[0].product.vendor
        for author in (vendor, self.projector):
            if author is None:
                continue
            for statement in renderable:
                if statement.author == normalise_actor_id(author):
                    return statement
        return max(renderable, key=lambda s: (s.published, s.order))

    def _note(self, statement: Statement) -> dict[str, JsonValue]:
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


def render_products(
    preview: CasePreview, projector: str, projector_name: str
) -> ProductRendering:
    """The products and statuses *preview* shows, as CSAF, for the
    projecting actor *projector*, named *projector_name*."""
    tree = product_tree(preview)
    return ProductRendering(
        product_tree=tree.tree,
        statements=_statements(tree.vendors, tree.defined),
        projector=normalise_actor_id(projector),
        author_names=_author_names(preview, projector, projector_name),
    )


__all__ = [
    "STATEMENT_NOTE_CATEGORY",
    "ProductRendering",
    "Statement",
    "render_products",
]
