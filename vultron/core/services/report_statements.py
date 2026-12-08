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

"""A report's statements about a vendor's products, for that vendor's record.

A case holds no product statement about a vendor that is not a participant
(CM-37-006, ADR-0220), so what a report's CSAF document states about a
vendor's products reaches the case when that vendor joins it:

- **At case creation**, the products it names under the Case Owner's own
  vendor name, when the Case Owner holds VENDOR, ride on the case inputs as
  ``ownerProducts``, with the reporter's statuses of them on each proposed
  item (:func:`~vultron.core.services.report_case_inputs.proposed_products`,
  :func:`~vultron.core.services.report_case_inputs.proposed_statuses`), and the
  CASE_MANAGER builds them on the Case Owner's record
  (:func:`statements_from_proposed`).
- **At invitation**, the Case Owner reads the original report again
  (CSAF-02-008) for the vendor names it says the invitee is, and carries the
  invitee's products and the reporter's statuses on its Invite
  (:func:`invitee_report_statements`); the CASE_MANAGER checks them
  (:func:`report_statement_refusals`) and puts them on the record it seats.

Both read the one conversion, keyed on the CSAF ``product_id`` that names a
product inside its document.  No vendor name is matched to an actor by
spelling alone: the name compared is one the actor states, its own ``name``
or the names its Case Owner gives (:func:`~vultron.core.models.report_claims.\
same_party_name`).  Every status built here is authored by the reporter, the
original report's sender (CM-37-001); none is the vendor's own.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime

from vultron.core.models._helpers import authored_times
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_proposal import (
    ProposedProduct,
    ProposedProductStatus,
)
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_claims import ReportClaims
from vultron.core.models.report_statements import ReportStatements
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_product_statuses import (
    status_placement_refusals,
)
from vultron.core.services.case_products import (
    combines_itself,
    held_product,
)
from vultron.core.services.report_case_inputs import (
    makes_vulnerability_item,
    proposed_item_from_claims,
    proposed_products,
    proposed_statuses,
)
from vultron.enums.roles import CVDRole
from vultron.primitives import normalise_actor_id


def statements_from_proposed(
    products: Sequence[ProposedProduct],
    statuses: Iterable[tuple[str, Sequence[ProposedProductStatus]]],
    *,
    reporter_id: str,
    case_id: str,
    at: datetime,
) -> tuple[list[Product], list[ProductStatus]]:
    """The products and statuses the proposed ones become, ids minted here.

    *statuses* pairs each vulnerability item's id with the proposed statuses
    about it.  Each status names its product by the id minted for the
    product its key names, its item by that id, *case_id* as its case and
    *reporter_id* as its author (CM-37-001).  Both are stamped *at*, the
    instant of the act that builds them (ADR-0176).
    """
    built = products_from_proposed(products, at=at)
    made = statuses_from_proposed(
        built, statuses, reporter_id=reporter_id, case_id=case_id, at=at
    )
    return list(built.values()), made


def products_from_proposed(
    products: Sequence[ProposedProduct], *, at: datetime
) -> dict[str, Product]:
    """The products the proposed ones become, by product key, ids minted here.

    Each is stamped *at*, the instant of the act that builds it (ADR-0176).
    """
    return {
        proposed.product_key: Product(
            name=proposed.name,
            branches=list(proposed.branches),
            product_identification_helper=proposed.product_identification_helper,
            **authored_times(at),
        )
        for proposed in products
    }


def statuses_from_proposed(
    built: Mapping[str, Product],
    statuses: Iterable[tuple[str, Sequence[ProposedProductStatus]]],
    *,
    reporter_id: str,
    case_id: str,
    at: datetime,
) -> list[ProductStatus]:
    """The statuses the proposed ones become, about the *built* products.

    A status names its product by the id *built* holds under its key, and
    one whose key *built* lacks is dropped; see
    :func:`statements_from_proposed` for the rest.
    """
    return [
        ProductStatus(
            attributed_to=reporter_id,
            context=case_id,
            product=built[status.product_key].id_,
            vulnerability_item=item_id,
            product_status=list(status.product_status),
            remediations=list(status.remediations),
            flags=list(status.flags),
            **authored_times(at),
        )
        for item_id, item_statuses in statuses
        for status in item_statuses
        if status.product_key in built
    ]


def _shares_an_id(
    ids: Sequence[VulnerabilityItemId], item: VulnerabilityItem
) -> bool:
    """Whether *item* carries one of *ids*, the same system and label."""
    held = {(i.system_name, i.identifier) for i in item.ids}
    return any((i.system_name, i.identifier) in held for i in ids)


def invitee_report_statements(
    claims: ReportClaims,
    vendor_names: Sequence[str],
    *,
    items: Sequence[VulnerabilityItem],
    reporter_id: str,
    case_id: str,
    at: datetime,
) -> ReportStatements | None:
    """What *claims* state about the vendor *vendor_names* name, for its Invite.

    The products the report names under any of *vendor_names*, and the
    reporter's statuses of them for each of the case's *items* that one of
    the report's vulnerabilities became: the first of *items* that carries
    one of the tracking IDs the vulnerability's item would carry
    (CSAF-03-008).  A status of a vulnerability the case holds no item for
    stays in the report.
    ``None`` when the report names no product under those names.
    """
    products = proposed_products(claims, vendor_names)
    if not products:
        return None
    keys = {product.product_key for product in products}
    statuses: list[tuple[str, list[ProposedProductStatus]]] = []
    for vul in claims.vulnerabilities:
        if not makes_vulnerability_item(vul):
            continue
        ids = proposed_item_from_claims(vul).ids
        item = next((i for i in items if _shares_an_id(ids, i)), None)
        if item is not None:
            statuses.append((item.id_, proposed_statuses(vul, keys)))
    built, made = statements_from_proposed(
        products,
        statuses,
        reporter_id=reporter_id,
        case_id=case_id,
        at=at,
    )
    return ReportStatements(invitee_products=built, reporter_statuses=made)


def original_report(
    dl: CasePersistence, case: VulnerabilityCase
) -> VulnerabilityReport | None:
    """The report *case* was created from: the first it holds.

    ``None`` when the case lists no report this store holds.  Its CSAF
    documents are read again when their statements become relevant
    (CSAF-02-008, CSAF-04-015).
    """
    if not case.vulnerability_reports:
        return None
    ref = case.vulnerability_reports[0]
    report = dl.read(ref if isinstance(ref, str) else ref.id_)
    return report if isinstance(report, VulnerabilityReport) else None


def original_reporter_id(
    dl: CasePersistence, case: VulnerabilityCase
) -> str | None:
    """The sender of *case*'s original report, whose statements it carries.

    A report's sender is its ``attributed_to`` (CP-01-004), in its canonical
    spelling (OID-01-006); ``None`` when this store holds no original report
    or it names no sender.
    """
    report = original_report(dl, case)
    return None if report is None else report_sender_id(report)


def report_sender_id(report: VulnerabilityReport) -> str | None:
    """The sender of *report*: its ``attributed_to`` (CP-01-004).

    In its canonical spelling (OID-01-006), so the sender is the same
    participant key as a proposer naming the same actor; ``None`` when the
    report names no sender.
    """
    author = report.attributed_to
    if not isinstance(author, str) or not author:
        return None
    return normalise_actor_id(author) or None


def report_statements_role_refusal(
    invitee_roles: Collection[CVDRole],
) -> str | None:
    """Why roles without VENDOR cannot take report statements, or ``None``.

    Only a vendor's record holds products (CM-36-002), so an Invite that
    carries the invitee's products offers it VENDOR.
    """
    if CVDRole.VENDOR in invitee_roles:
        return None
    return (
        "the Invite does not offer the invitee the VENDOR role, and only a"
        " vendor's record holds products (CM-36-002)"
    )


def _product_refusals(
    dl: CasePersistence,
    case: VulnerabilityCase,
    products: Sequence[Product],
) -> list[str]:
    """Why the case cannot take *products* onto one new record.

    Each is new to the case (CM-36-001), and a combined one names only
    products carried with it and never reaches itself through them
    (CM-36-004, CM-36-006), judged as the offer path judges a held one
    (:func:`~vultron.core.services.case_products.combines_itself`).
    """
    refusals: list[str] = []
    carried = {product.id_ for product in products}
    for product in products:
        if held_product(dl, case, product.id_) is not None:
            refusals.append(
                f"case '{case.id_}' already holds a product '{product.id_}';"
                " a new product needs a new id (CM-36-001)"
            )
        if unknown := [p for p in product.part_ids() if p not in carried]:
            refusals.append(
                f"combined product '{product.id_}' names products the Invite"
                f" does not carry: {unknown} (CM-36-006)"
            )
        elif combines_itself(dl, case, product, also=products):
            refusals.append(
                f"combined product '{product.id_}' reaches itself through"
                " the products it names (CM-36-004)"
            )
    return refusals


def report_statement_refusals(
    dl: CasePersistence,
    case: VulnerabilityCase,
    statements: ReportStatements,
    *,
    invitee_roles: Collection[CVDRole] | None = None,
) -> list[str]:
    """Every reason the CASE_MANAGER refuses the report statements of an Invite.

    Empty when it puts them on the invitee's record. The checks are those an
    offered product and status meet (CM-36-002, CM-36-006, CM-37-003), asked
    of a record that does not exist yet: the invitee is offered VENDOR, when
    *invitee_roles* is given (:func:`report_statements_role_refusal`, which
    the CASE_MANAGER asks with the roles it checks); each product is new to
    the case, and a combined one names only products carried with it and
    never itself; each status names its case and a vulnerability item the
    case holds (:func:`~vultron.core.services.case_product_statuses.\
status_placement_refusals`), and as its author the sender of the case's
    original report, since these are that reporter's statements
    (ADR-0220). Each is named, so a refusal tells the
    Case Owner everything wrong at once (RSH-09-011, EH-07-001). None judges
    whether a statement is true.
    """
    refusals: list[str] = []
    if invitee_roles is not None and (
        role_refusal := report_statements_role_refusal(invitee_roles)
    ):
        refusals.append(role_refusal)
    refusals.extend(_product_refusals(dl, case, statements.invitee_products))
    reporter = original_reporter_id(dl, case)
    for status in statements.reporter_statuses:
        if normalise_actor_id(status.attributed_to) != reporter:
            refusals.append(
                f"status '{status.id_}' names '{status.attributed_to}' as its"
                " author, not the sender of case"
                f" '{case.id_}''s original report (CM-37-001, ADR-0220)"
            )
        refusals.extend(
            f"status '{status.id_}': {reason}"
            for reason in status_placement_refusals(dl, case, status)
        )
    return refusals


__all__ = [
    "invitee_report_statements",
    "original_report",
    "original_reporter_id",
    "report_sender_id",
    "report_statement_refusals",
    "products_from_proposed",
    "report_statements_role_refusal",
    "statements_from_proposed",
    "statuses_from_proposed",
]
