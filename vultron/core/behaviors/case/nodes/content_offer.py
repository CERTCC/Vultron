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

"""BT nodes for the CASE_MANAGER's decision on a content offer (CM-34).

- The guards ahead of these nodes (a sender's repeat, a listed record) are
  in :mod:`vultron.core.behaviors.case.nodes.content_offer_guards`.
- :class:`EmitAcceptCaseContentOfferNode` and
  :class:`EmitRejectCaseContentOfferNode` — the CASE_MANAGER's answer, sent
  to the offerer and then committed (CM-34-004).
- :class:`ApplyAdmittedCaseContentNode` — the admitted change, committed as
  the CASE_MANAGER's own entry and applied to the case (CM-34-005).
- :class:`HoldCaseContentOfferNode` — the offer waits for the CASE_MANAGER's
  decision (CM-34-010: admission is the deployment's choice; the default
  asks).

Every node reads the case from ``/case_id`` and the decision nodes read the
offer from ``/offer_id`` (BTND-01-008), then read the offer itself from its
ledger entry
(:func:`~vultron.core.services.case_content_offer.recorded_content_offer`),
so the same nodes serve the received tree and the CASE_MANAGER's triggers.
"""

from typing import Any, ClassVar, cast

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, OFFER_ID
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.run_cause import declare_cause
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_tree import commit_emitted_activity
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import OfferedContent
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.services.case_content import (
    attach_case_content,
    replace_listed_item,
)
from vultron.core.services.case_content_offer import (
    RecordedContentOffer,
    recorded_content_offer,
    require_admissible,
    require_held_record,
    revised_record,
)
from vultron.core.services.case_products import (
    attach_product,
    replace_held_product,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronWiringError,
)

#: The per-act keys every decision node reads.
_OFFER_KEYS = (CASE_ID, OFFER_ID)


class _OfferKeysMixin:
    """Read ``/case_id`` and ``/offer_id`` (BTND-01-008).

    Mix it in, with :class:`ReceivedRequestInputMixin`, before the node's
    ports base.  It adds one optional port per
    key, bound to the key's path, to whatever ``INPUT_PORTS`` the class ends
    up with.  Both are read in ``initialise()`` and kept, since a seeding
    scope may end before ``update()`` of a later node reads them; an unseeded
    ``/case_id`` is a wiring error (BT-25-008).  The offer is ``/offer_id``
    where a trigger names it, and otherwise the offer the run received, read
    off ``/activity``: in the received tree the offer is the act itself.
    """

    # Annotation only, as in ``ReceivedRequestInputMixin``.
    INPUT_PORTS: dict[str, Any]
    #: The case and the offer, read in ``initialise()``.
    case_id: str = ""
    offer_id: str = ""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        cls.INPUT_PORTS = {**cls.INPUT_PORTS, **act_key_ports(*_OFFER_KEYS)}
        super().__init_subclass__(**kwargs)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        remappings = dict(super()._domain_port_remappings())  # type: ignore[misc]
        remappings.update(act_key_remappings(*_OFFER_KEYS))
        return remappings

    def initialise(self) -> None:
        super().initialise()  # type: ignore[misc]
        self.case_id = act_value(self, CASE_ID, str)  # type: ignore[arg-type]
        offer_id = (
            optional_act_value(self, OFFER_ID, str)  # type: ignore[arg-type]
            or self._received_request_id()  # type: ignore[attr-defined]
        )
        if offer_id is None:
            raise VultronWiringError(
                f"{type(self).__name__}: the run names no offer: nothing"
                " seeded /offer_id and it received no activity (BT-25-008)"
            )
        self.offer_id = offer_id

    def _recorded_offer(self) -> RecordedContentOffer:
        """The offer this node decides, as the case ledger records it."""
        datalayer = getattr(self, "datalayer", None)
        if datalayer is None:
            raise VultronWiringError(
                f"{type(self).__name__}: no datalayer to read offer"
                f" '{self.offer_id}' from"
            )
        return recorded_content_offer(datalayer, self.case_id, self.offer_id)


class _AnswerCaseContentOfferNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, _EmitSingleActivityBase
):
    """Queue the CASE_MANAGER's answer to a content offer, then commit it.

    The answer goes to the offerer the ledger records, embeds the offer as
    it arrived, and is committed once it is in the outbox: a ledger entry
    records a completed act (ADR-0119).  Its id derives from the offer, so a
    retry rebuilds the same answer, which the outbox queues once
    (OX-06-002).
    """

    #: Whether the answer admits (``True``) or declines the offer.
    _ACCEPTS: ClassVar[bool]

    def __init__(
        self, captured: dict | None = None, name: str | None = None
    ) -> None:
        super().__init__(captured=captured, name=name)
        self._recorded: RecordedContentOffer | None = None

    def initialise(self) -> None:
        super().initialise()
        self._recorded = None

    def _offer(self) -> RecordedContentOffer:
        """The offer this node answers, read from the ledger once a tick."""
        if self._recorded is None:
            self._recorded = self._recorded_offer()
        return self._recorded

    def _semantic_type(self) -> str:
        kind = self._offer().kind
        return (kind.accept if self._ACCEPTS else kind.reject).value

    def _answer_id(self) -> str:
        assert self.actor_id is not None
        return derived_activity_id(
            self._semantic_type(), self.actor_id, self.case_id, self.offer_id
        )

    def _emit(
        self, factory: TriggerActivityPort, offerer_id: str
    ) -> tuple[str, str]:
        """Build the answer through *factory*; each subclass picks it."""
        raise NotImplementedError

    def _call_factory(self) -> tuple[str, str]:
        assert self.trigger_activity_factory is not None
        return self._emit(
            self.trigger_activity_factory, self._offer().offerer_id
        )

    def _record_sent(self, activity_id: str, activity_blob: str) -> None:
        # Exact blob as snapshot (VM-08-003); the factory sets context.
        assert self.actor_id is not None
        commit_emitted_activity(
            datalayer=cast(CaseOutboxPersistence, self.datalayer),
            actor_id=self.actor_id,
            case_id=self.case_id,
            activity_id=activity_id,
            activity_blob=activity_blob,
            semantic_type=self._semantic_type(),
        )
        if self._ACCEPTS:
            # The admitted change follows the Accept, so it names it as its
            # immediate cause (RF-08-005).
            declare_cause(self.actor_id, activity_id)

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        offer = self._offer()
        self.logger.info(
            "%s: %s %s offer '%s' from '%s' in case '%s' (CM-34-004)",
            self.name,
            "admitted" if self._ACCEPTS else "declined",
            offer.kind.label,
            self.offer_id,
            offer.offerer_id,
            self.case_id,
        )


class EmitAcceptCaseContentOfferNode(_AnswerCaseContentOfferNode):
    """Send the offerer the CASE_MANAGER's ``Accept`` (CM-34-004)."""

    _ACCEPTS = True

    def _emit(
        self, factory: TriggerActivityPort, offerer_id: str
    ) -> tuple[str, str]:
        assert self.actor_id is not None
        return factory.emit_accept_case_content_offer(
            offer_id=self.offer_id,
            case_id=self.case_id,
            actor=self.actor_id,
            to=[offerer_id],
            id_=self._answer_id(),
            at=self._require_act_instant(),
        )


class EmitRejectCaseContentOfferNode(_AnswerCaseContentOfferNode):
    """Send the offerer the CASE_MANAGER's ``Reject``, with its reason (CM-34-004).

    The reason is the CASE_MANAGER's own wording of its decision, given to
    its trigger.
    """

    _ACCEPTS = False

    def __init__(
        self,
        reason: str,
        captured: dict | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(captured=captured, name=name)
        self.reason = reason

    def _emit(
        self, factory: TriggerActivityPort, offerer_id: str
    ) -> tuple[str, str]:
        assert self.actor_id is not None
        return factory.emit_reject_case_content_offer(
            offer_id=self.offer_id,
            case_id=self.case_id,
            actor=self.actor_id,
            to=[offerer_id],
            id_=self._answer_id(),
            summary=self.reason,
            at=self._require_act_instant(),
        )


class ApplyAdmittedCaseContentNode(
    _OfferKeysMixin,
    ReceivedRequestInputMixin,
    DataLayerActionWithPorts,
    StateWriteCapable,
):
    """Commit and apply the change an admitted offer makes (CM-34-005).

    The change is exactly what the offered act states, recorded as the
    CASE_MANAGER's own entry carrying the record in full (CLP-07-021),
    committed after the offer's entry.  The record is the one the offer
    carries, read from the offer as received (``held_offered_content``).

    - An ``Add`` is recorded as the CASE_MANAGER's own ``Add`` of the
      record, with the case as its target; the record is then stored and
      listed on the case, as a replica applies the same entry (CM-23-044).
    - An ``Add`` of a product is recorded as the CASE_MANAGER's own ``Add``
      of the product, with the vendor's participant record as its target;
      the product is then listed on that record (CM-36-001).
    - An ``Update`` is recorded as the CASE_MANAGER's own ``Update`` of the
      revised item or product: the held one with the fields the update
      supplies merged in (CM-34-007, CM-34-011, CM-36-007).  The revised
      record then replaces the held one, as a replica copies it.

    A failed commit raises, so the enclosing act rolls back and the case is
    left as it was.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None and self.actor_id is not None
        dl = cast(CaseOutboxPersistence, self.datalayer)
        offer = self._recorded_offer()
        port = self._require_trigger_activity_port()
        record = port.held_offered_content(self.offer_id)
        # Before any write: an offer that is not admissible is refused here
        # as in the trigger, so an automatic admission asks it too
        # (CM-34-010).
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        require_admissible(dl, case, offer, record)
        revised = (
            revised_record(require_held_record(dl, case, offer), record)
            if offer.kind.updates
            else None
        )
        activity_id, blob = self._record_change(port, offer, record, revised)
        commit_emitted_activity(
            datalayer=dl,
            actor_id=self.actor_id,
            case_id=self.case_id,
            activity_id=activity_id,
            activity_blob=blob,
            semantic_type=offer.kind.change.value,
        )
        # Read after the commit, which moved the case's ledger position, so
        # a save of the case keeps it (SYNC-16-005).
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if revised is not None:
            self._replace_record(dl, case, revised)
        elif isinstance(record, Product):
            self._attach_product(dl, case, offer, record)
        else:
            self._list_record(dl, case, offer, record)
        self.logger.info(
            "%s: %s %s '%s' on case '%s' from offer '%s' (CM-34-005)",
            self.name,
            "updated" if offer.kind.updates else "listed",
            offer.kind.label,
            record.id_,
            self.case_id,
            self.offer_id,
        )
        return Status.SUCCESS

    def _record_change(
        self,
        port: TriggerActivityPort,
        offer: RecordedContentOffer,
        record: OfferedContent,
        revised: VulnerabilityItem | Product | None,
    ) -> tuple[str, str]:
        """Build the CASE_MANAGER's own entry of the change (CLP-07-021)."""
        assert self.actor_id is not None
        at = self._require_act_instant()
        in_reply_to = self._followed_act_id()
        if isinstance(revised, Product):
            return port.record_product_updated(
                revised,
                self.case_id,
                self.actor_id,
                self.offer_id,
                in_reply_to=in_reply_to,
                at=at,
            )
        if revised is not None:
            return port.record_vulnerability_item_updated(
                revised,
                self.case_id,
                self.actor_id,
                self.offer_id,
                in_reply_to=in_reply_to,
                at=at,
            )
        if isinstance(record, Product):
            # require_admissible checked the target is a vendor's record.
            assert offer.target_id is not None
            return port.record_product_added(
                record,
                offer.target_id,
                self.case_id,
                self.actor_id,
                in_reply_to=in_reply_to,
                at=at,
            )
        if isinstance(record, CaseReference):
            return port.record_case_reference_added(
                record,
                self.case_id,
                self.actor_id,
                in_reply_to=in_reply_to,
                at=at,
            )
        return port.record_vulnerability_item_added(
            record,
            self.case_id,
            self.actor_id,
            in_reply_to=in_reply_to,
            at=at,
        )

    def _replace_record(
        self,
        dl: CaseOutboxPersistence,
        case: VulnerabilityCase,
        revised: VulnerabilityItem | Product,
    ) -> None:
        """Replace the held record with *revised*, once its ``Update`` commits.

        Inline or by id, as the case lists an item (CM-34-007); on its
        vendor's record, for a product (CM-36-007).  A case that no longer
        holds the record would keep a committed Update that changed
        nothing, so the act rolls back instead.

        Raises:
            VultronInvalidStateTransitionError: The case no longer holds it.
        """
        replaced = (
            replace_held_product(dl, case, revised)
            if isinstance(revised, Product)
            else replace_listed_item(dl, case, revised)
        )
        if not replaced:
            what = (
                "holds product"
                if isinstance(revised, Product)
                else "lists vulnerability item"
            )
            raise VultronInvalidStateTransitionError(
                f"case '{self.case_id}' no longer {what} '{revised.id_}'"
                f" that offer '{self.offer_id}' updates (CM-34-008,"
                " CM-36-006)"
            )

    def _attach_product(
        self,
        dl: CaseOutboxPersistence,
        case: VulnerabilityCase,
        offer: RecordedContentOffer,
        product: Product,
    ) -> None:
        """List *product* on its vendor's record, once its ``Add`` commits.

        Raises:
            VultronInvalidStateTransitionError: The record already holds it.
        """
        assert offer.target_id is not None
        if not attach_product(dl, case, offer.target_id, product):
            # The admissibility check makes this unreachable; raised, not
            # logged, so a committed Add that changed nothing rolls back.
            raise VultronInvalidStateTransitionError(
                f"participant record '{offer.target_id}' of case"
                f" '{self.case_id}' already holds product '{product.id_}'"
                f" that offer '{self.offer_id}' proposes"
            )

    def _list_record(
        self,
        dl: CaseOutboxPersistence,
        case: VulnerabilityCase,
        offer: RecordedContentOffer,
        record: VulnerabilityItem | CaseReference,
    ) -> None:
        """Store *record* and list it on *case*, once its ``Add`` commits.

        Raises:
            VultronInvalidStateTransitionError: The case already lists it.
        """
        if not attach_case_content(dl, case, offer.kind.list_field, record):
            # The admissibility check makes this unreachable; raised, not
            # logged, so a committed Add that changed nothing rolls back
            # with the act.
            raise VultronInvalidStateTransitionError(
                f"case '{self.case_id}' already lists {offer.kind.label}"
                f" '{record.id_}' that offer '{self.offer_id}' proposes"
            )


class HoldCaseContentOfferNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerConditionWithPorts
):
    """The offer waits, recorded, for the CASE_MANAGER's decision.

    Admitting an offer is the CASE_MANAGER's choice (CM-34-010); by default
    it asks, so a fresh offer from an active participant is held open in the
    ledger until the CASE_MANAGER answers it with ``accept-case-content-offer``
    or ``reject-case-content-offer``.  Nothing is written.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        self.logger.info(
            "%s: content offer '%s' in case '%s' awaits the CASE_MANAGER's"
            " decision (CM-34-010)",
            self.name,
            self.offer_id,
            self.case_id,
        )
        return Status.SUCCESS


__all__ = [
    "ApplyAdmittedCaseContentNode",
    "EmitAcceptCaseContentOfferNode",
    "EmitRejectCaseContentOfferNode",
    "HoldCaseContentOfferNode",
]
