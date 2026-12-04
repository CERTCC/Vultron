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

"""Ledger effect slots for a case's vulnerability items and case references.

The CASE_MANAGER records each item or reference it brings into a case as one
``Add`` carrying the record in full, with the case as its target
(CLP-07-021), and each item update it admits as one ``Update`` carrying the
revised item in full (CM-34-005).  A replica copies the record and lists it
on its case, or replaces its copy of the item, as the entry states: it
decides nothing (CM-23-016, CM-23-044).  The merge an update states is the
CASE_MANAGER's to make (CM-34-011); the replica stores its result.

A product is recorded as an ``Add`` with its vendor's participant record as
the target, and its update as an ``Update`` carrying the revised product;
the replica lists or replaces it on that record (CM-36-001, CM-36-007).  An
admitted product status is the author's own ``Add`` with that record as the
target, committed as received; the replica appends it to that record
(CM-37-002).
"""

from typing import ClassVar, Literal, cast

from py_trees.common import Status
from pydantic import ValidationError

from vultron.core.behaviors.sync.nodes._event_condition_base import (
    _SingleSemanticTypeNode,
)
from vultron.core.behaviors.sync.nodes._helpers import _LedgerEffectNode
from vultron.core.models._helpers import _as_id, project_wire_snapshot_to_core
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.services.case_content import (
    attach_case_content,
    replace_listed_item,
)
from vultron.core.services.case_product_statuses import (
    attach_product_status,
    holds_product_status,
)
from vultron.core.services.case_products import (
    attach_product,
    product_holder,
    replace_held_product,
)
from vultron.errors import VultronValidationError


class IsAddVulnerabilityItemEventNode(_SingleSemanticTypeNode):
    """Precondition: SUCCESS when this entry adds a vulnerability item.

    Per BTND-08-001, SYNC-12-001, CLP-07-021.
    """

    matched_semantic_type = (
        MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE.value
    )


class IsAddCaseReferenceEventNode(_SingleSemanticTypeNode):
    """Precondition: SUCCESS when this entry adds a case reference.

    Per BTND-08-001, SYNC-12-001, CLP-07-021.
    """

    matched_semantic_type = MessageSemantics.ADD_CASE_REFERENCE_TO_CASE.value


class IsUpdateVulnerabilityItemEventNode(_SingleSemanticTypeNode):
    """Precondition: SUCCESS when this entry updates a vulnerability item.

    Per BTND-08-001, SYNC-12-001, CM-34-005.
    """

    matched_semantic_type = MessageSemantics.UPDATE_VULNERABILITY_ITEM.value


class IsAddProductEventNode(_SingleSemanticTypeNode):
    """Precondition: SUCCESS when this entry adds a product to a record.

    Per BTND-08-001, SYNC-12-001, CM-36-001.
    """

    matched_semantic_type = MessageSemantics.ADD_PRODUCT_TO_PARTICIPANT.value


class IsAddProductStatusEventNode(_SingleSemanticTypeNode):
    """Precondition: SUCCESS when this entry adds a product status to a record.

    Per BTND-08-001, SYNC-12-001, CM-37-002.
    """

    matched_semantic_type = (
        MessageSemantics.ADD_PRODUCT_STATUS_TO_PARTICIPANT.value
    )


class IsUpdateProductEventNode(_SingleSemanticTypeNode):
    """Precondition: SUCCESS when this entry updates a product.

    Per BTND-08-001, SYNC-12-001, CM-36-007.
    """

    matched_semantic_type = MessageSemantics.UPDATE_PRODUCT.value


type _CarriedRecord = (
    VulnerabilityItem | CaseReference | Product | ProductStatus
)


def _carried_record[R: _CarriedRecord](
    record_class: type[R], data: object
) -> R:
    """The *record_class* record *data*, an entry's ``object``, states inline.

    Raises:
        VultronValidationError: *data* is not an inline object.
        ValidationError: *data* is not a valid record.
    """
    if not isinstance(data, dict):
        raise VultronValidationError("the entry's object is not inline")
    return record_class.model_validate(
        project_wire_snapshot_to_core(record_class, data)
    )


class _ApplyCaseContentFromLedgerNode(_LedgerEffectNode):
    """Store the record an ``Add`` entry carries and list it on the case.

    Subclasses name the record class and the case list.  A record already
    held is kept, and one already listed is not listed twice, so a replayed
    entry changes nothing.  A replica that does not hold the case yet skips
    (Regime 2, ADR-0087); a snapshot whose ``object`` is not a valid record
    fails the node, so the entry is not persisted as applied (SYNC-12-004).
    """

    RECORD: ClassVar[type[_CarriedRecord]]
    FIELD: ClassVar[
        Literal[
            "vulnerability_items",
            "case_references",
            "products",
            "product_statuses",
        ]
    ]

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        entry = self._get_entry()
        try:
            record = _carried_record(
                self.RECORD, entry.payload_snapshot.get("object")
            )
        except (VultronValidationError, ValidationError) as exc:
            self.feedback_message = (
                f"'{entry.semantic_type}' entry '{entry.id_}' carries no"
                f" valid {self.RECORD.__name__} inline: {exc}"
            )
            self.logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        case = self._resolve_case_replica(entry.context)
        if case is None:
            return Status.SUCCESS  # Regime 2 (ADR-0087): partial replica
        self._apply(case, record, entry.payload_snapshot)
        return Status.SUCCESS

    def _apply(
        self,
        case: VulnerabilityCase,
        record: _CarriedRecord,
        snapshot: dict,
    ) -> None:
        """Store *record* and list it on *case*, unless it is listed."""
        assert self.datalayer is not None
        # The product and product status nodes override.
        assert not isinstance(record, Product | ProductStatus)
        field = self.FIELD
        assert field != "product_statuses"
        if not attach_case_content(self.datalayer, case, field, record):
            self.logger.debug(
                "%s: '%s' already in case '%s' %s — idempotent no-op",
                self.name,
                record.id_,
                case.id_,
                self.FIELD,
            )
            return
        self.logger.info(
            "%s: listed %s '%s' on case '%s' from the ledger (CLP-07-021)",
            self.name,
            self.RECORD.__name__,
            record.id_,
            case.id_,
        )


class ApplyVulnerabilityItemFromLedgerNode(_ApplyCaseContentFromLedgerNode):
    """Copy an ``add_vulnerability_item_to_case`` entry's item (CLP-07-021)."""

    RECORD = VulnerabilityItem
    FIELD = "vulnerability_items"


class ApplyCaseReferenceFromLedgerNode(_ApplyCaseContentFromLedgerNode):
    """Copy an ``add_case_reference_to_case`` entry's reference (CLP-07-021)."""

    RECORD = CaseReference
    FIELD = "case_references"


class ApplyVulnerabilityItemUpdateFromLedgerNode(
    _ApplyCaseContentFromLedgerNode
):
    """Store the revised item an ``update_vulnerability_item`` entry carries.

    The carried item replaces the replica's copy, inline in its case or a
    record of its own, as the CASE_MANAGER stored it (CM-23-016, CM-34-005);
    applying the entry again stores the same
    item, so a replay changes nothing.  Lenient on a replica that holds no
    copy of the case (Regime 2, ADR-0087), or whose case does not list the
    item, which it then learns from the item's own ``Add`` entry: both are
    SUCCESS with nothing written.  A snapshot whose ``object`` is not a
    valid item fails the node, so the entry is not persisted as applied
    (SYNC-12-004).
    """

    RECORD = VulnerabilityItem
    FIELD = "vulnerability_items"

    def _apply(
        self,
        case: VulnerabilityCase,
        record: _CarriedRecord,
        snapshot: dict,
    ) -> None:
        """Replace the replica's copy of the item *case* lists."""
        assert self.datalayer is not None
        # Inline, as an Announce seeded it, or by id (CM-23-016).
        if not replace_listed_item(
            self.datalayer, case, cast(VulnerabilityItem, record)
        ):
            self.logger.warning(
                "%s: case '%s' does not list vulnerability item '%s' —"
                " skipping the update (non-fatal)",
                self.name,
                case.id_,
                record.id_,
            )
            return
        self.logger.info(
            "%s: stored vulnerability item '%s' of case '%s' as the entry"
            " carries it (CM-34-005)",
            self.name,
            record.id_,
            case.id_,
        )


class ApplyProductFromLedgerNode(_ApplyCaseContentFromLedgerNode):
    """List an ``add_product_to_participant`` entry's product (CM-36-001).

    The product joins the participant record the ``Add`` targets.  A record
    that already holds it is left alone, so a replay changes nothing.  A
    replica whose case does not hold the target record learns of it from
    the record's own entry, so it skips with nothing written.
    """

    RECORD = Product
    FIELD = "products"

    def _apply(
        self,
        case: VulnerabilityCase,
        record: _CarriedRecord,
        snapshot: dict,
    ) -> None:
        """List *record* on the participant record the entry targets."""
        assert self.datalayer is not None
        participant_id = _as_id(snapshot.get("target"))
        holder = product_holder(self.datalayer, case, record.id_)
        if holder is not None and holder.id_ == participant_id:
            self.logger.debug(
                "%s: product '%s' already on participant record '%s' of"
                " case '%s' — idempotent no-op",
                self.name,
                record.id_,
                participant_id,
                case.id_,
            )
            return
        if not participant_id or not attach_product(
            self.datalayer, case, participant_id, cast(Product, record)
        ):
            self.logger.warning(
                "%s: product '%s' not listed on '%s' in case '%s' — this"
                " replica holds no VENDOR record of that id (non-fatal)",
                self.name,
                record.id_,
                participant_id,
                case.id_,
            )
            return
        self.logger.info(
            "%s: listed product '%s' on participant record '%s' of case"
            " '%s' from the ledger (CM-36-001)",
            self.name,
            record.id_,
            participant_id,
            case.id_,
        )


class ApplyProductUpdateFromLedgerNode(_ApplyCaseContentFromLedgerNode):
    """Store the revised product an ``update_product`` entry carries.

    The carried product replaces the replica's copy on the record that holds
    it (CM-23-016, CM-36-007); a replay stores the same product.  A replica
    whose case holds no copy of the product learns it from the product's
    own ``Add`` entry, so it skips with nothing written.
    """

    RECORD = Product
    FIELD = "products"

    def _apply(
        self,
        case: VulnerabilityCase,
        record: _CarriedRecord,
        snapshot: dict,
    ) -> None:
        """Replace the replica's copy of the product."""
        assert self.datalayer is not None
        if not replace_held_product(
            self.datalayer, case, cast(Product, record)
        ):
            self.logger.warning(
                "%s: case '%s' holds no product '%s' — skipping the update"
                " (non-fatal)",
                self.name,
                case.id_,
                record.id_,
            )
            return
        self.logger.info(
            "%s: stored product '%s' of case '%s' as the entry carries it"
            " (CM-36-007)",
            self.name,
            record.id_,
            case.id_,
        )


class ApplyProductStatusFromLedgerNode(_ApplyCaseContentFromLedgerNode):
    """Append an ``add_product_status_to_participant`` entry's status (CM-37-002).

    The status joins the participant record the ``Add`` targets, after the
    statuses it holds, as the CASE_MANAGER appended it; no other author's
    status changes.  A record that already holds it is left alone, so a
    replay changes nothing.  A replica whose case does not hold the target
    record, or whose copy of it holds no such product, learns of them from
    their own entries, so it skips with nothing written.
    """

    RECORD = ProductStatus
    FIELD = "product_statuses"

    def _apply(
        self,
        case: VulnerabilityCase,
        record: _CarriedRecord,
        snapshot: dict,
    ) -> None:
        """Append *record* to the participant record the entry targets."""
        assert self.datalayer is not None
        participant_id = _as_id(snapshot.get("target"))
        if participant_id and holds_product_status(
            self.datalayer, case, participant_id, record.id_
        ):
            self.logger.debug(
                "%s: product status '%s' already on participant record '%s'"
                " of case '%s' — idempotent no-op",
                self.name,
                record.id_,
                participant_id,
                case.id_,
            )
            return
        if not participant_id or not attach_product_status(
            self.datalayer, case, participant_id, cast(ProductStatus, record)
        ):
            self.logger.warning(
                "%s: product status '%s' not appended to '%s' in case '%s' —"
                " this replica holds no VENDOR record of that id holding its"
                " product (non-fatal)",
                self.name,
                record.id_,
                participant_id,
                case.id_,
            )
            return
        self.logger.info(
            "%s: appended product status '%s' to participant record '%s' of"
            " case '%s' from the ledger (CM-37-002)",
            self.name,
            record.id_,
            participant_id,
            case.id_,
        )


__all__ = [
    "ApplyProductStatusFromLedgerNode",
    "IsAddProductStatusEventNode",
    "ApplyProductFromLedgerNode",
    "ApplyProductUpdateFromLedgerNode",
    "IsAddProductEventNode",
    "IsUpdateProductEventNode",
    "ApplyCaseReferenceFromLedgerNode",
    "ApplyVulnerabilityItemFromLedgerNode",
    "ApplyVulnerabilityItemUpdateFromLedgerNode",
    "IsAddCaseReferenceEventNode",
    "IsAddVulnerabilityItemEventNode",
    "IsUpdateVulnerabilityItemEventNode",
]
