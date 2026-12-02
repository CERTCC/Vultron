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

"""BT guards for a content offer the CASE_MANAGER receives (CM-34).

- :class:`OfferIsNotAnsweredNode` — the CASE_MANAGER has not answered the
  offer yet; a run that meets an answered one is ``SKIPPED``.
- :class:`OfferIsNotARepeatNode` — the offer is not its sender's repeat of
  a record the case lists; a repeat is ``SKIPPED``.
- :class:`OfferedRecordIsListedNode` — the case lists the offered record,
  so another sender's offer of it is declined, not held.
- :class:`OfferedItemIsNotHeldNode` — the case does not hold the item an
  update offer changes, so the offer is declined (CM-34-008).
- :class:`OfferedUpdateChangesNothingNode` — the item already holds every
  value an update offer supplies, so the offer is declined (CM-34-007).
- :class:`OfferFailsProductCheckNode` — one of a product offer's checks
  refuses it, so the offer is declined with that check's reason (CM-36-006).
- :class:`OfferIsAdmissibleNode` — the offer may be admitted, so an
  automatic admission goes ahead rather than failing the run (CM-34-010).

Each reads the case from ``/case_id`` (BTND-01-008); the decision nodes
they gate are in :mod:`vultron.core.behaviors.case.nodes.content_offer`.
"""

from typing import cast

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case.nodes.content_offer import _OfferKeysMixin
from vultron.core.behaviors.case.nodes.reference_list import (
    CaseReferenceEditPendingNode,
    ReferenceField,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.idempotency import SilentIdempotencyGuardMixin
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import CaseContentOfferKind
from vultron.core.models.product import Product
from vultron.core.services.case_content import case_lists
from vultron.core.services.case_content_offer import (
    ProductOfferCheck,
    has_offered_record,
    holds_updated_record,
    offer_is_answered,
    require_admissible,
    require_held_record,
    require_offered_record,
    update_changes,
)
from vultron.core.services.case_products import held_product
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronWiringError,
)


class OfferIsNotAnsweredNode(
    SilentIdempotencyGuardMixin,
    _OfferKeysMixin,
    ReceivedRequestInputMixin,
    DataLayerConditionWithPorts,
):
    """Guard: the CASE_MANAGER has not answered the received offer yet.

    The tree reads the exchange's state before any branch that answers
    (ASK-02-001): an offer is decided once (ASK-02-002), so a run of an
    offer its ledger shows answered, such as one re-run from holding, fails
    as a repeat and the handler reports ``SKIPPED``, with nothing committed
    and no second answer (CLP-13-001).  A fresh offer, which the ledger does
    not hold yet, and a held one pass.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        if offer_is_answered(self.datalayer, self.case_id, self.offer_id):
            return self._idempotent_failure(
                self.logger,
                "%s: offer '%s' in case '%s' is already answered — skipping"
                " (CLP-13-001)",
                self.name,
                self.offer_id,
                self.case_id,
            )
        return Status.SUCCESS


class OfferIsNotARepeatNode(
    ReceivedRequestInputMixin, CaseReferenceEditPendingNode
):
    """Guard: the offer is not its sender's repeat of a listed record.

    An offer of a record the case already lists, from a sender whose earlier
    offer of it the ledger holds, repeats a change already in place and
    already answered: it fails with ``is_duplicate`` set and the handler
    reports ``SKIPPED``, with nothing committed.  Another sender's offer of
    a listed record passes, to be recorded and declined
    (:class:`OfferedRecordIsListedNode`), so that sender is answered
    (CM-34-004).  The case is read from ``/case_id``, and the record and the
    sender from the received offer.
    """

    INPUT_PORTS = {
        **CaseReferenceEditPendingNode.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID),
        }

    def __init__(
        self, kind: CaseContentOfferKind, name: str | None = None
    ) -> None:
        # The case and the record are the act's, read in ``initialise()``
        # (BTND-01-008).
        # A product sits on a participant record, not on a list of the
        # case's own, so ``_present`` reads it there (CM-36-001); its field
        # is never read.
        super().__init__(
            ref_id="",
            case_id="",
            field=cast(ReferenceField, kind.list_field),
            attach=True,
            name=name,
        )
        self.kind = kind

    def _present(self, case: VulnerabilityCase) -> bool:
        if not self.kind.on_participant:
            return super()._present(case)
        assert self.datalayer is not None  # the base checked it
        return held_product(self.datalayer, case, self.ref_id) is not None

    def initialise(self) -> None:
        super().initialise()
        # Set only by the base's update(), on a repeat (FlaggedRepeatGuardMixin).
        self.is_duplicate = False
        self.case_id = act_value(self, CASE_ID, str)
        record_id = getattr(self._received, "record_id", None)
        if not isinstance(record_id, str) or not record_id:
            raise VultronWiringError(
                f"{self.name}: the run carries no offered record to check"
            )
        self.ref_id = record_id

    def update(self) -> Status:
        status = super().update()
        if status is not Status.FAILURE or not self.is_duplicate:
            return status
        sender_id = self._received_sender_id()
        if sender_id is None:
            raise VultronWiringError(
                f"{self.name}: the run carries no sender to check"
            )
        assert self.datalayer is not None  # the base read the case
        if has_offered_record(
            self.datalayer, self.case_id, sender_id, self.ref_id
        ):
            return status
        # Listed, but not this sender's to repeat: recorded and declined.
        self.is_duplicate = False
        self.logger.debug(
            "%s: '%s' offers '%s', which case '%s' lists from another"
            " source; it is recorded and declined",
            self.name,
            sender_id,
            self.ref_id,
            self.case_id,
        )
        return Status.SUCCESS


class OfferedRecordIsListedNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerConditionWithPorts
):
    """Condition: the case already lists the record the offer proposes.

    Read after the offer is committed, from its ledger entry, so the branch
    it opens declines the offer rather than holding it for a decision that
    could only refuse it.  A plain condition, never a repeat flag: one tree
    asks the repeat question once (:class:`OfferIsNotARepeatNode`).
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        offer = self._recorded_offer()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if not case_lists(case, offer.kind.list_field, offer.record_id):
            return Status.FAILURE
        self.logger.debug(
            "%s: case '%s' already lists %s '%s' that offer '%s' proposes",
            self.name,
            self.case_id,
            offer.kind.label,
            offer.record_id,
            self.offer_id,
        )
        return Status.SUCCESS


class OfferedItemIsNotHeldNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerConditionWithPorts
):
    """Condition: the case does not hold the item an update offer changes.

    Read after the offer is committed, from its ledger entry, so the branch
    it opens declines the offer (CM-34-008): admitting it would create the
    item by a path meant only for changes.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        offer = self._recorded_offer()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if holds_updated_record(self.datalayer, case, offer):
            return Status.FAILURE
        self.logger.debug(
            "%s: case '%s' holds no vulnerability item '%s' for update"
            " offer '%s' to change",
            self.name,
            self.case_id,
            offer.record_id,
            self.offer_id,
        )
        return Status.SUCCESS


class OfferedUpdateChangesNothingNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerActionWithPorts
):
    """Condition: the item already holds every value an update supplies.

    An admitted update changes only the fields it supplies, replacing a
    single-valued field and merging a list (CM-34-007, CM-34-011).  When
    that would change nothing, admitting the offer would commit an entry
    that changes nothing, so the branch it opens declines the offer.  It
    reads the offered item from the offer as received, through the trigger
    port, so it takes the action base that carries that port.  Asked only
    once :class:`OfferedItemIsNotHeldNode` has failed, so the case holds the
    item.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        offer = self._recorded_offer()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        record = require_offered_record(
            offer,
            self._require_trigger_activity_port().held_offered_content(
                self.offer_id
            ),
        )
        held = require_held_record(self.datalayer, case, offer)
        if update_changes(held, record):
            return Status.FAILURE
        self.logger.debug(
            "%s: vulnerability item '%s' already holds every value update"
            " offer '%s' supplies",
            self.name,
            offer.record_id,
            self.offer_id,
        )
        return Status.SUCCESS


class OfferFailsProductCheckNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerActionWithPorts
):
    """Condition: *check* refuses the product offer (CM-36-006).

    Read after the offer is committed, from its ledger entry and the
    product as received, so the branch it opens declines the offer, with
    the check's reason, rather than holding it for a decision that could
    only refuse it (CM-34-004).  It reads the offered product through the
    trigger port, so it takes the action base that carries that port.
    """

    def __init__(
        self, check: ProductOfferCheck, name: str | None = None
    ) -> None:
        super().__init__(name=name or f"OfferFails{check.name}Check")
        self.check = check

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        offer = self._recorded_offer()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        product = cast(
            Product,
            require_offered_record(
                offer,
                self._require_trigger_activity_port().held_offered_content(
                    self.offer_id
                ),
            ),
        )
        if not self.check.refuses(self.datalayer, case, offer, product):
            return Status.FAILURE
        self.logger.debug(
            "%s: offer '%s' in case '%s' is declined: %s",
            self.name,
            self.offer_id,
            self.case_id,
            self.check.reason,
        )
        return Status.SUCCESS


class OfferIsAdmissibleNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerActionWithPorts
):
    """Condition: the offer may be admitted (``require_admissible``).

    Asked before an automatic admission (CM-34-010).  The admit step asks
    the same question and raises on a refusal, which fails the whole run;
    asked here first, an offer that may not be admitted fails this branch
    instead, and the offer is held for the CASE_MANAGER, who can decline
    it.  The declines ahead of it already answer every refusal but one: an
    offered record whose id names an object this store holds.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        offer = self._recorded_offer()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        record = self._require_trigger_activity_port().held_offered_content(
            self.offer_id
        )
        try:
            require_admissible(self.datalayer, case, offer, record)
        except VultronInvalidStateTransitionError as exc:
            self.logger.info(
                "%s: offer '%s' in case '%s' is not admitted at once, so it"
                " is held: %s",
                self.name,
                self.offer_id,
                self.case_id,
                exc,
            )
            return Status.FAILURE
        return Status.SUCCESS


__all__ = [
    "OfferFailsProductCheckNode",
    "OfferIsAdmissibleNode",
    "OfferIsNotAnsweredNode",
    "OfferIsNotARepeatNode",
    "OfferedItemIsNotHeldNode",
    "OfferedRecordIsListedNode",
    "OfferedUpdateChangesNothingNode",
]
