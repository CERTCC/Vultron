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

- :class:`OfferIsNotARepeatNode` — the offer is not its sender's repeat of
  a record the case lists; a repeat is ``SKIPPED``.
- :class:`OfferedRecordIsListedNode` — the case lists the offered record,
  so another sender's offer of it is declined, not held.

Both read the case from ``/case_id`` (BTND-01-008); the decision nodes they
gate are in :mod:`vultron.core.behaviors.case.nodes.content_offer`.
"""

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
)
from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.case_content_offer import CaseContentOfferKind
from vultron.core.services.case_content import case_lists
from vultron.core.services.case_content_offer import has_offered_record
from vultron.errors import VultronWiringError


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


__all__ = ["OfferIsNotARepeatNode", "OfferedRecordIsListedNode"]
