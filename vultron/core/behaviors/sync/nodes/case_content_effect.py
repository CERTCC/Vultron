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
"""

from typing import ClassVar, Literal, cast

from py_trees.common import Status
from pydantic import ValidationError

from vultron.core.behaviors.sync.nodes._event_condition_base import (
    _SingleSemanticTypeNode,
)
from vultron.core.behaviors.sync.nodes._helpers import _LedgerEffectNode
from vultron.core.models._helpers import project_wire_snapshot_to_core
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.services.case_content import (
    attach_case_content,
    replace_listed_item,
)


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


def _carried_record(
    record_class: type[VulnerabilityItem | CaseReference], data: object
) -> VulnerabilityItem | CaseReference:
    """The *record_class* record *data*, an entry's ``object``, states inline.

    Raises:
        TypeError: *data* is not an inline object.
        ValidationError: *data* is not a valid record.
    """
    if not isinstance(data, dict):
        raise TypeError("the entry's object is not inline")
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

    RECORD: ClassVar[type[VulnerabilityItem | CaseReference]]
    FIELD: ClassVar[Literal["vulnerability_items", "case_references"]]

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        entry = self._get_entry()
        try:
            record = _carried_record(
                self.RECORD, entry.payload_snapshot.get("object")
            )
        except (TypeError, ValidationError) as exc:
            self.feedback_message = (
                f"'{entry.semantic_type}' entry '{entry.id_}' carries no"
                f" valid {self.RECORD.__name__} inline: {exc}"
            )
            self.logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        case = self._resolve_case_replica(entry.context)
        if case is None:
            return Status.SUCCESS  # Regime 2 (ADR-0087): partial replica
        self._apply(case, record)
        return Status.SUCCESS

    def _apply(
        self,
        case: VulnerabilityCase,
        record: VulnerabilityItem | CaseReference,
    ) -> None:
        """Store *record* and list it on *case*, unless it is listed."""
        assert self.datalayer is not None
        if not attach_case_content(self.datalayer, case, self.FIELD, record):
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
        record: VulnerabilityItem | CaseReference,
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


__all__ = [
    "ApplyCaseReferenceFromLedgerNode",
    "ApplyVulnerabilityItemFromLedgerNode",
    "ApplyVulnerabilityItemUpdateFromLedgerNode",
    "IsAddCaseReferenceEventNode",
    "IsAddVulnerabilityItemEventNode",
    "IsUpdateVulnerabilityItemEventNode",
]
