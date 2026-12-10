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
- :class:`OfferFailsCheckNode` — one of the offer's checks refuses it, such
  as a record the case already lists, an update of one it does not hold or
  a product for a record that is not a vendor's, so the offer is declined
  with that check's reason (CM-34-004, CM-36-006).
- :class:`OfferIsAdmissibleNode` — the offer may be admitted, so an
  automatic admission goes ahead rather than failing the run (CM-34-010).
- :class:`OfferedReferenceIsConsistentNode` — a reference offer states
  one claim and implies no public state its sender's recorded status does
  not assert; any other is refused whole, before the commit (CM-34-017).

Each reads the case from ``/case_id`` (BTND-01-008); the decision nodes
they gate are in :mod:`vultron.core.behaviors.case.nodes.content_offer`.
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case.nodes.content_offer_keys import (
    _OfferKeysMixin,
)
from vultron.core.behaviors.case.nodes.reference_list import (
    CaseReferenceEditPendingNode,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.idempotency import (
    DeclaredRefusalMixin,
    SilentIdempotencyGuardMixin,
)
from vultron.core.behaviors.node_logger import fail_with_reason
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import CaseContentOfferKind
from vultron.core.models.case_reference import CaseReference
from vultron.core.participants.recipients import listed_participant_record
from vultron.core.services.case_content import case_lists
from vultron.core.services.case_content_offer import (
    has_offered_record,
    offer_is_answered,
    require_offered_record,
)
from vultron.core.services.case_products import held_product
from vultron.core.services.content_offer_admission import (
    OfferCheck,
    require_admissible,
)
from vultron.core.services.reference_public_state import (
    reference_refusal_reason,
)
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
    (:class:`OfferFailsCheckNode`), so that sender is answered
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
        # (BTND-01-008); presence is read by ``_present``, on the case's list
        # or, for a product, on its vendor's participant record (CM-36-001).
        super().__init__(
            ref_id=None, case_id=None, field=None, attach=True, name=name
        )
        self.kind = kind

    def _present(self, case: VulnerabilityCase) -> bool:
        assert self.datalayer is not None  # the base checked it
        if self.kind.on_participant:
            return held_product(self.datalayer, case, self.ref_id) is not None
        return case_lists(case, self.kind.list_field, self.ref_id)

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


class OfferFailsCheckNode(
    _OfferKeysMixin, ReceivedRequestInputMixin, DataLayerActionWithPorts
):
    """Condition: *check* refuses the offer (CM-34-004, CM-36-006).

    Read after the offer is committed, from its ledger entry and the record
    as received, so the branch it opens declines the offer, with the
    check's reason, rather than holding it for a decision that could only
    refuse it (CM-34-004).  A plain condition, never a repeat flag: one
    tree asks the repeat question once (:class:`OfferIsNotARepeatNode`).
    It reads the offered record through the trigger port, so it takes the
    action base that carries that port.
    """

    def __init__(self, check: OfferCheck, name: str | None = None) -> None:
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
        record = require_offered_record(
            offer,
            self._require_trigger_activity_port().held_offered_content(
                self.offer_id
            ),
        )
        if not self.check.refuses(self.datalayer, case, offer, record):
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


class OfferedReferenceIsConsistentNode(
    DeclaredRefusalMixin,
    _OfferKeysMixin,
    ReceivedRequestInputMixin,
    DataLayerActionWithPorts,
):
    """Guard: the offered reference states one claim and agrees with its
    sender's status (CM-34-017).

    A ``public_not_disclosing`` reference tagged ``exploit`` states no
    single claim, so it is refused, never interpreted (CM-34-015).  A
    reference that implies public awareness or a public exploit is valid
    only when its sender's recorded participant status already asserts that
    state (ADR-0228).  A precondition guard, so a refusal ends the tree
    before the commit: nothing is recorded, no ``Accept`` or ``Reject`` is
    sent, and the factory's refusal notice carries this guard's reason,
    naming what the sender must state or each missing state, to the sender
    (CLP-02-005, CLP-05-001).  The reference never changes the case's state
    either way: only an authorized status claim does (RSH-07-001).

    Reads the case from ``/case_id``, the reference from the offer as
    received, through the trigger port (intake has archived it), and the
    sender from the received offer; the sender's record is the one the
    case's roster lists for it.  A sender the case does not list was
    refused by the sender guard before this runs.  It reads only, so it
    takes the action base for the port it reads through.

    Returns:
        SUCCESS when the reference states one claim and implies no state
        its sender's status does not assert.

        FAILURE, a declared refusal, otherwise.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        sender_id = self._received_sender_id()
        if sender_id is None:
            raise VultronWiringError(
                f"{self.name}: the run carries no sender to check"
            )
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        reference = self._require_trigger_activity_port().held_offered_content(
            self.offer_id
        )
        if not isinstance(reference, CaseReference):
            raise VultronWiringError(
                f"{self.name}: offer '{self.offer_id}' carries a"
                f" {type(reference).__name__}, not a case reference"
            )
        reason = reference_refusal_reason(
            reference,
            listed_participant_record(case, self.datalayer, sender_id),
            sender_id,
        )
        if reason is None:
            return Status.SUCCESS
        # A fact at DEBUG; the received runner logs the refusal (SL-03-003).
        fail_with_reason(self, reason)
        return self._refuse(reason)


__all__ = [
    "OfferFailsCheckNode",
    "OfferIsAdmissibleNode",
    "OfferedReferenceIsConsistentNode",
    "OfferIsNotAnsweredNode",
    "OfferIsNotARepeatNode",
]
