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

- :class:`OfferIsNotARepeatNode` — the offer is not its sender's repeat of
  a record the case lists; a repeat is ``SKIPPED``.
- :class:`OfferedRecordIsListedNode` — the case lists the offered record,
  so another sender's offer of it is declined, not held.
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
from vultron.core.behaviors.case.nodes.reference_list import (
    CaseReferenceEditPendingNode,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_tree import commit_emitted_activity
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.case_content_offer import CaseContentOfferKind
from vultron.core.models.case_reference import CaseReference
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.services.case_content import (
    attach_case_content,
    case_lists,
)
from vultron.core.services.case_content_offer import (
    RecordedContentOffer,
    has_offered_record,
    recorded_content_offer,
    require_admissible,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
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
        super().__init__(
            ref_id="",
            case_id="",
            field=kind.list_field,
            attach=True,
            name=name,
        )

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


def _require_offered_record(
    offer: RecordedContentOffer, record: object
) -> None:
    """Check the held record is the one *offer*'s ledger entry names.

    The kind and the record id come from the ledger entry (ASK-01-004); the
    record, in full, from the offer as received.  Both describe one offer,
    so a mismatch is a broken store, never a choice to make.

    Raises:
        VultronValidationError: The record is not of the offer's kind, or
            has another id.
    """
    if not isinstance(record, offer.kind.record_class):
        raise VultronValidationError(
            f"offer '{offer.offer_id}' is recorded as a {offer.kind.label}"
            f" offer, but the held offer carries a {type(record).__name__}"
        )
    if record.id_ != offer.record_id:
        raise VultronValidationError(
            f"offer '{offer.offer_id}' is recorded as offering"
            f" '{offer.record_id}', but the held offer carries '{record.id_}'"
        )


class ApplyAdmittedCaseContentNode(
    _OfferKeysMixin,
    ReceivedRequestInputMixin,
    DataLayerActionWithPorts,
    StateWriteCapable,
):
    """Commit and apply the change an admitted offer makes (CM-34-005).

    The change is exactly what the offered ``Add`` states, recorded as the
    CASE_MANAGER's own ``Add`` of the record, in full, with the case as its
    target (CLP-07-021), committed after the offer's entry.  The record is
    the one the offer carries, read from the offer as received
    (``held_offered_content``).  The record is
    then stored and listed on the case, as a replica applies the same entry
    (CM-23-044).  A failed commit raises, so the enclosing act rolls back and
    the case is left as it was.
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
        _require_offered_record(offer, record)
        # Before any write: a record that would not be new is refused here as
        # in the trigger, so an automatic admission asks it too (CM-34-010).
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        require_admissible(dl, case, offer)
        at = self._require_act_instant()
        if isinstance(record, CaseReference):
            built = port.record_case_reference_added(
                record, self.case_id, self.actor_id, at=at
            )
        else:
            built = port.record_vulnerability_item_added(
                record, self.case_id, self.actor_id, at=at
            )
        activity_id, blob = built
        commit_emitted_activity(
            datalayer=dl,
            actor_id=self.actor_id,
            case_id=self.case_id,
            activity_id=activity_id,
            activity_blob=blob,
            semantic_type=offer.kind.change.value,
        )
        # Read after the commit, which moved the case's ledger position, so
        # the save keeps it (SYNC-16-005).
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if not attach_case_content(dl, case, offer.kind.list_field, record):
            # The check above makes this unreachable; raised, not logged, so
            # a committed Add that changed nothing rolls back with the act.
            raise VultronInvalidStateTransitionError(
                f"case '{self.case_id}' already lists {offer.kind.label}"
                f" '{record.id_}' that offer '{self.offer_id}' proposes"
            )
        self.logger.info(
            "%s: listed %s '%s' on case '%s' from offer '%s' (CM-34-005)",
            self.name,
            offer.kind.label,
            record.id_,
            self.case_id,
            self.offer_id,
        )
        return Status.SUCCESS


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
    "OfferIsNotARepeatNode",
    "OfferedRecordIsListedNode",
]
