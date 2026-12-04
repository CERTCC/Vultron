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
"""The lookup a report trigger tree runs first: the Offer and its report.

A report trigger names the ``Offer(VulnerabilityReport)`` it answers, never
the report, and only this store's ``VultronOfferRecord`` knows which report
the Offer carried (ADR-0035, DL-06-001).  So the report is a per-act value a
lookup node finds (BT-25-009): :class:`FindOfferedReportNode` reads the
record by ``/offer_id``, refuses an actor the Offer was not sent to
(CM-11-020), and publishes ``/report_id`` for every report node after it
(BTND-01-008).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import OFFER_ID, REPORT_ID
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.report import VulnerabilityReport
from vultron.core.predicates.addressing import is_addressed_to
from vultron.errors import (
    VultronError,
    VultronNotFoundError,
    VultronValidationError,
)

__all__ = ["FindOfferedReportNode"]


class FindOfferedReportNode(TriggerLookupNode):
    """Find the report the named Offer carried, and publish ``/report_id``.

    Reads ``/offer_id``, seeded from the request, and refuses with the
    trigger's not-found or validation result, in this order, when this store
    holds no ``VultronOfferRecord`` for the Offer (``VultronNotFoundError(
    "Offer", …)``) or something else under the record's id, holds no report
    under the id the record names (``VultronNotFoundError(
    "VulnerabilityReport", …)``) or something other than a report there, or
    the executing actor is not one the Offer was sent to.  The report is read
    from the core record, never by re-reading the stored wire Offer
    (ADR-0035, DL-06-001).

    Only a ``to`` recipient of the ``Offer(VulnerabilityReport)`` answers it
    (HP-09-001).  A participant that joined through an Invite never received
    that Offer, so the record's ``offer_to`` does not name it; it judges the
    case by replying to the full-case Invite (CM-11-020, CM-11-011,
    ADR-0121), and is refused with ``VultronValidationError`` (HTTP 422).

    Args:
        trigger: The trigger's verb, for the addressee refusal's message.
        result_out: As :class:`TriggerLookupNode`.
        name: As :class:`TriggerLookupNode`.
    """

    READS = SEEDED = (OFFER_ID,)
    PUBLISHED = (REPORT_ID,)

    def __init__(
        self,
        trigger: str,
        result_out: dict[str, object],
        name: str | None = None,
    ) -> None:
        super().__init__(result_out, name=name)
        self._trigger = trigger

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        offer_id = act_value(self, OFFER_ID, str)
        try:
            record = self._offer_record(offer_id)
            report_id = self._offered_report_id(record)
            self._require_addressee(record)
        except (VultronNotFoundError, VultronValidationError) as exc:
            return self._refuse(exc)
        self._set_output(REPORT_ID.name, report_id)
        self.logger.debug(
            "%s: offer '%s' carried report '%s'",
            self.name,
            offer_id,
            report_id,
        )
        return Status.SUCCESS

    def _read(self, object_id: str) -> object | None:
        assert self.datalayer is not None
        return self.datalayer.read(object_id)

    def _offer_record(self, offer_id: str) -> VultronOfferRecord:
        record = self._read(VultronOfferRecord.build_id(offer_id))
        if record is None:
            raise VultronNotFoundError("Offer", offer_id)
        if not isinstance(record, VultronOfferRecord):
            raise _wrong_type(
                f"VultronOfferRecord for offer '{offer_id}'", record
            )
        return record

    def _offered_report_id(self, record: VultronOfferRecord) -> str:
        report = self._read(record.report_id)
        if report is None:
            raise VultronNotFoundError("VulnerabilityReport", record.report_id)
        if not isinstance(report, VulnerabilityReport):
            raise _wrong_type(
                f"VulnerabilityReport '{record.report_id}'", report
            )
        return report.id_

    def _require_addressee(self, record: VultronOfferRecord) -> None:
        assert self.actor_id is not None
        if is_addressed_to(self.actor_id, record.offer_to):
            return
        raise VultronValidationError(
            f"{self._trigger} refused: actor '{self.actor_id}' was not"
            f" sent offer '{record.offer_id}'. A participant that joined"
            " the case through an Invite judges the case by replying to"
            " the full-case Invite, not by answering the original report"
            " Offer (CM-11-020)."
        )


def _wrong_type(expected: str, found: object) -> VultronError:
    """The refusal for a stored record of another type than *expected*."""
    return VultronValidationError(
        f"Expected {expected}, "
        f"got type '{getattr(found, 'type_', 'unknown')}'."
    )
