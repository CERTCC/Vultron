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
"""
Factory functions for outbound Vultron report-management activities.

These are the sole public construction API for activities involving
``as_VulnerabilityReport`` objects.  Internal activity subclasses are
imported here and MUST NOT be imported by callers.

Spec: ``specs/activity-factories.yaml`` AF-01-001, AF-02-001, AF-03-001.
"""

from datetime import datetime
from typing import Any

from pydantic import ValidationError

from vultron.core.models._helpers.inbound import nested_without_proofs
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._held import (
    embedded_as_received,
    validated_as,
)
from vultron.wire.as2.factories.errors import VultronActivityConstructionError
from vultron.wire.as2.vocab.activities.report import (
    _RmCloseReportActivity,
    _RmCreateReportActivity,
    _RmInvalidateReportActivity,
    _RmReadReportActivity,
    _RmSubmitReportActivity,
    _RmValidateReportActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Create,
    as_Offer,
    as_Read,
    as_Reject,
    as_TentativeReject,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)


def rm_create_report_activity(
    report: as_VulnerabilityReport,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Create:
    """Build a Create(VulnerabilityReport) — the reporter creates a report.

    Args:
        report: The ``as_VulnerabilityReport`` to create.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Create`` whose ``object_`` is the given report.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "rm_create_report_activity",
        _RmCreateReportActivity,
        at,
        lambda: {"object_": report, **kwargs},
    )


def rm_submit_report_activity(
    report: as_VulnerabilityReport,
    to: as_Actor | str,
    proposed_embargo: as_EmbargoEvent | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Offer:
    """Build an Offer(VulnerabilityReport) — the RS message when no case exists.

    Args:
        report: The ``as_VulnerabilityReport`` to submit.
        to: The recipient actor object or actor ID URI string.  The factory
            always normalizes this to a single-element ``to`` list.
        proposed_embargo: The Reporter's proposed embargo terms for this
            report (EP-04-004).  Its ``context`` MUST be the report's id
            (EP-04-009): the case does not exist yet, and the CASE_MANAGER
            rewrites the context to the case at creation.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``context``).

    Returns:
        An ``as_Offer`` whose ``object_`` is the given report and whose
        ``to`` list contains the given recipient.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails, or if
            *proposed_embargo* names a subject other than *report*.
    """
    if proposed_embargo is not None and proposed_embargo.context != report.id_:
        raise VultronActivityConstructionError(
            "rm_submit_report_activity: proposed_embargo.context"
            f" {proposed_embargo.context!r} must be the report id"
            f" {report.id_!r} (EP-04-009)"
        )
    return build_activity(
        "rm_submit_report_activity",
        _RmSubmitReportActivity,
        at,
        lambda: {
            "object_": report,
            "to": [to],
            "proposed_embargo": proposed_embargo,
            **kwargs,
        },
    )


def _as_submit_offer(offer: as_Offer) -> _RmSubmitReportActivity:
    """*offer* as the submit-report class a report reply embeds.

    A plain ``as_Offer`` is coerced from its AS2 dump.  An Offer the receiver
    parsed from its archived body is embedded as the Reporter sent it, every
    field included (:func:`embedded_as_received`, DL-06-004).

    Raises:
        pydantic.ValidationError: When *offer* is not a submit-report Offer.
    """
    coerced = (
        offer
        if isinstance(offer, _RmSubmitReportActivity)
        else validated_as(_RmSubmitReportActivity, offer)
    )
    return embedded_as_received(coerced, offer)


def rm_read_report_activity(
    offer: as_Offer,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Read:
    """Build a Read(Offer(VulnerabilityReport)) — the RK message when no case exists.

    Wire form is ``Read(Offer(VulnerabilityReport))`` per MSM-01-008 and
    VAM-02-003.  The ``offer`` argument may be an ``_RmSubmitReportActivity``
    (the typed subclass returned by :func:`rm_submit_report_activity`) or a
    plain ``as_Offer`` recovered from the datalayer.  Plain offers are coerced
    to ``_RmSubmitReportActivity`` at runtime; offers whose ``object_`` is
    not a valid ``as_VulnerabilityReport`` will still fail validation.

    Args:
        offer: The ``_RmSubmitReportActivity`` offer being acknowledged.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Read`` whose ``object_`` is the given offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "rm_read_report_activity",
        _RmReadReportActivity,
        at,
        lambda: {"object_": _as_submit_offer(offer), **kwargs},
    )


def rm_validate_report_activity(
    offer: as_Offer,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Accept:
    """Build an Accept(Offer) — the RV message when no case exists.

    Signals that the submission offer was reviewed and the report is valid.
    The ``offer`` argument may be an ``_RmSubmitReportActivity`` (the typed
    subclass returned by :func:`rm_submit_report_activity`) or a plain
    ``as_Offer`` recovered from the datalayer.  Plain offers are coerced
    to ``_RmSubmitReportActivity`` at runtime; offers whose ``object_`` is
    not a valid ``as_VulnerabilityReport`` will still fail validation.

    Args:
        offer: The ``_RmSubmitReportActivity`` offer being accepted.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Accept`` whose ``object_`` is the given offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "rm_validate_report_activity",
        _RmValidateReportActivity,
        at,
        lambda: {"object_": _as_submit_offer(offer), **kwargs},
    )


def rm_invalidate_report_activity(
    offer: as_Offer,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_TentativeReject:
    """Build a TentativeReject(Offer) — the RI message when no case exists.

    Signals that the submission offer was reviewed and the report is invalid.
    The ``offer`` argument may be an ``_RmSubmitReportActivity`` (the typed
    subclass returned by :func:`rm_submit_report_activity`) or a plain
    ``as_Offer`` recovered from the datalayer.  Plain offers are coerced
    to ``_RmSubmitReportActivity`` at runtime; offers whose ``object_`` is
    not a valid ``as_VulnerabilityReport`` will still fail validation.

    Args:
        offer: The ``_RmSubmitReportActivity`` offer being tentatively rejected.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_TentativeReject`` whose ``object_`` is the given offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "rm_invalidate_report_activity",
        _RmInvalidateReportActivity,
        at,
        lambda: {"object_": _as_submit_offer(offer), **kwargs},
    )


def rm_close_report_activity(
    offer: as_Offer,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Reject:
    """Build a Reject(Offer) — the RC message when no case exists.

    Closes the report permanently.  Can only be emitted when the report is
    in the ``RM.INVALID`` state; anything past that will have an associated
    ``VulnerabilityCase`` and closure falls to ``rm_close_case_activity``.
    The ``offer`` argument may be an ``_RmSubmitReportActivity`` (the typed
    subclass returned by :func:`rm_submit_report_activity`) or a plain
    ``as_Offer`` recovered from the datalayer.  Plain offers are coerced
    to ``_RmSubmitReportActivity`` at runtime; offers whose ``object_`` is
    not a valid ``as_VulnerabilityReport`` will still fail validation.

    Args:
        offer: The ``_RmSubmitReportActivity`` offer being closed.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Reject`` whose ``object_`` is the given offer.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "rm_close_report_activity",
        _RmCloseReportActivity,
        at,
        lambda: {"object_": _as_submit_offer(offer), **kwargs},
    )


def parse_submit_report_offer(
    offer_data: dict | as_Offer,
) -> tuple[as_VulnerabilityReport, as_Offer]:
    """Parse a submit-report offer from wire data into its component parts.

    Accepts either a raw dict (e.g. from a trigger endpoint JSON response)
    or an ``as_Offer`` instance and coerces it to ``_RmSubmitReportActivity``
    so the embedded ``as_VulnerabilityReport`` — including its stable ID — is
    preserved.  This is the correct way for the demo and adapter layers to
    extract the report from a trigger response without importing internal
    activity subclasses directly.

    Args:
        offer_data: A dict representation of the submit-report offer, or an
            existing ``as_Offer`` instance.

    Returns:
        A ``(report, offer)`` tuple where *report* is the
        ``as_VulnerabilityReport`` embedded in the offer and *offer* is the
        coerced ``_RmSubmitReportActivity`` suitable for inbox delivery.

    Raises:
        VultronActivityConstructionError: If the data cannot be validated as
            a submit-report offer containing a ``as_VulnerabilityReport``.
    """
    try:
        if isinstance(offer_data, dict):
            # The report carries its reporter's proof (SIG-01-005), which no
            # parsed object holds.
            coerced = _RmSubmitReportActivity.model_validate(
                nested_without_proofs(offer_data)
            )
        elif isinstance(offer_data, _RmSubmitReportActivity):
            coerced = offer_data
        else:
            coerced = _RmSubmitReportActivity.model_validate(
                offer_data.model_dump(by_alias=True, serialize_as_any=True)
            )
        return coerced.object_, coerced
    except (ValidationError, AttributeError) as exc:
        raise VultronActivityConstructionError(
            "parse_submit_report_offer: invalid offer data"
        ) from exc
