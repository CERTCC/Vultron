"""Per-semantic inbound domain event types for vulnerability case activities."""

from typing import TYPE_CHECKING, ClassVar, Literal, cast

from vultron.core.models.activity import VultronActivity
from vultron.core.models.events.base import (
    LedgerPositionedEvent,
    MessageSemantics,
    VultronEvent,
)
from vultron.core.models.product_status import ProductStatus

if TYPE_CHECKING:
    from vultron.core.models.case import VulnerabilityCase
    from vultron.core.models.report import VulnerabilityReport
else:
    VulnerabilityCase = object
    VulnerabilityReport = object


class CreateCaseReceivedEvent(VultronEvent):
    """Actor created a VulnerabilityCase."""

    semantic_type: Literal[MessageSemantics.CREATE_CASE] = (
        MessageSemantics.CREATE_CASE
    )
    activity: VultronActivity  # pyright: ignore[reportGeneralTypeIssues]
    required_slots: ClassVar[tuple[str, ...]] = ("case", "case_id")

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.object_id)

    @property
    def case(self) -> VulnerabilityCase:
        """The case the sender created, inline in the ``Create``."""
        return self._required(
            "case", cast("VulnerabilityCase | None", self.object_)
        )


class EngageCaseReceivedEvent(LedgerPositionedEvent):
    """Actor joined (engaged) a VulnerabilityCase.

    The activity names the case by typed reference and carries no copy of
    it (ADR-0165), so the event offers only :attr:`case_id`: the receiver
    reads the case from its own store.
    """

    semantic_type: Literal[MessageSemantics.ENGAGE_CASE] = (
        MessageSemantics.ENGAGE_CASE
    )
    required_slots: ClassVar[tuple[str, ...]] = ("case_id",)

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.object_id)


class DeferCaseReceivedEvent(LedgerPositionedEvent):
    """Actor ignored (deferred) a VulnerabilityCase.

    The activity names the case by typed reference and carries no copy of
    it (ADR-0165), so the event offers only :attr:`case_id`: the receiver
    reads the case from its own store.
    """

    semantic_type: Literal[MessageSemantics.DEFER_CASE] = (
        MessageSemantics.DEFER_CASE
    )
    required_slots: ClassVar[tuple[str, ...]] = ("case_id",)

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.object_id)


class AddReportToCaseReceivedEvent(LedgerPositionedEvent):
    """Actor added a VulnerabilityReport to a VulnerabilityCase."""

    semantic_type: Literal[MessageSemantics.ADD_REPORT_TO_CASE] = (
        MessageSemantics.ADD_REPORT_TO_CASE
    )
    required_slots: ClassVar[tuple[str, ...]] = ("report_id", "case_id")

    @property
    def report_id(self) -> str:
        return self._required("report_id", self.object_id)

    @property
    def report(self) -> VulnerabilityReport | None:
        return cast("VulnerabilityReport | None", self.object_)

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.target_id)

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.target)


class AddVulnerabilityItemToCaseReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER added a vulnerability item to the case (CLP-07-021).

    ``Add(VulnerabilityItem)[target=VulnerabilityCase]``: the CASE_MANAGER's
    own record, carrying the item in full, of an item it brought into the
    case, such as one its creation filled from a CSAF report (CSAF-03-008).
    No received use case handles it: a participant takes the item from the
    committed entry (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE] = (
        MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE
    )

    @property
    def item_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.target_id


class AddCaseReferenceToCaseReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER added a case reference to the case (CLP-07-021).

    ``Add(CaseReference)[target=VulnerabilityCase]``: the CASE_MANAGER's own
    record, carrying the reference in full, of a reference it brought into
    the case, such as one its creation filled from a CSAF report
    (CSAF-03-009).  No received use case handles it (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.ADD_CASE_REFERENCE_TO_CASE] = (
        MessageSemantics.ADD_CASE_REFERENCE_TO_CASE
    )

    @property
    def reference_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.target_id


class UpdateVulnerabilityItemReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER changed one of the case's vulnerability items (CM-34-007).

    ``Update(VulnerabilityItem)``: the CASE_MANAGER's own record, carrying
    the revised item in full, of an item update it admitted (CM-34-005,
    CLP-07-021); ``context`` names the case.  No received use case handles
    it: a participant copies the item from the committed entry (ADR-0140
    item 5).
    """

    semantic_type: Literal[MessageSemantics.UPDATE_VULNERABILITY_ITEM] = (
        MessageSemantics.UPDATE_VULNERABILITY_ITEM
    )

    @property
    def item_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.context_id


class AddProductToParticipantReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER added a product to a vendor's record (CM-36-001).

    ``Add(Product)[target=CaseParticipant]``: the CASE_MANAGER's own record,
    carrying the product in full, of a product offer it admitted
    (CM-34-005, CLP-07-021); ``context`` names the case.  No received use
    case handles it: a participant copies the product from the committed
    entry (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.ADD_PRODUCT_TO_PARTICIPANT] = (
        MessageSemantics.ADD_PRODUCT_TO_PARTICIPANT
    )

    @property
    def product_id(self) -> str | None:
        return self.object_id

    @property
    def participant_id(self) -> str | None:
        return self.target_id

    @property
    def case_id(self) -> str | None:
        return self.context_id


class AddProductStatusToParticipantReceivedEvent(LedgerPositionedEvent):
    """An author added a product status to a vendor's record (CM-37-003).

    ``Add(ProductStatus)[target=CaseParticipant]``: the status in full, sent
    to the CASE_MANAGER, which admits it whole or refuses it whole;
    ``context`` names the case.
    """

    semantic_type: Literal[
        MessageSemantics.ADD_PRODUCT_STATUS_TO_PARTICIPANT
    ] = MessageSemantics.ADD_PRODUCT_STATUS_TO_PARTICIPANT

    @property
    def status_id(self) -> str | None:
        return self.object_id

    @property
    def status(self) -> ProductStatus | None:
        """The carried status, when the ``Add`` carries one inline."""
        obj = self.object_
        return obj if isinstance(obj, ProductStatus) else None

    @property
    def participant_id(self) -> str | None:
        return self.target_id

    @property
    def case_id(self) -> str | None:
        return self.context_id


class UpdateProductReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER changed a product a vendor's record holds (CM-36-007).

    ``Update(Product)``: the CASE_MANAGER's own record, carrying the revised
    product in full, of a product update it admitted (CM-34-005,
    CLP-07-021); ``context`` names the case.  No received use case handles
    it (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.UPDATE_PRODUCT] = (
        MessageSemantics.UPDATE_PRODUCT
    )

    @property
    def product_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.context_id


class CloseCaseReceivedEvent(LedgerPositionedEvent):
    """Actor left (closed) a VulnerabilityCase.

    The activity names the case by typed reference and carries no copy of
    it (ADR-0165), so the event offers only :attr:`case_id`: the receiver
    reads the case from its own store.
    """

    semantic_type: Literal[MessageSemantics.CLOSE_CASE] = (
        MessageSemantics.CLOSE_CASE
    )
    required_slots: ClassVar[tuple[str, ...]] = ("case_id",)

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.object_id)


class UpdateCaseOwnerReceivedEvent(VultronEvent):
    """The CASE_MANAGER named a new Case Owner on the case (CM-21-024).

    ``Update(VulnerabilityCase)``: the CASE_MANAGER's own act on an ownership
    transfer, carrying the case with its new ``attributed_to``, committed as
    its ``update_case_owner`` ledger entry.  No received use case handles it
    (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.UPDATE_CASE_OWNER] = (
        MessageSemantics.UPDATE_CASE_OWNER
    )

    @property
    def case_id(self) -> str | None:
        return self.object_id

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.object_)
