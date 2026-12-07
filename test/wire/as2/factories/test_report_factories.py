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
Unit tests for vultron.wire.as2.factories.report.

Spec coverage:
- AF-01-002: Factory functions return plain AS2 base types.
- AF-03-001: Factory function names are snake_case equivalents of the class.
- AF-04-001: Factory functions wrap ValidationError in
  VultronActivityConstructionError.
- AF-04-002: All factory functions are re-exported from factories/__init__.py.
"""

from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.core.models.report import VulnerabilityReport
from vultron.wire.as2.extractor._instances import AckReportPattern
from vultron.wire.as2.factories import (
    VultronActivityConstructionError,
    parse_submit_report_offer,
    rm_close_report_activity,
    rm_create_report_activity,
    rm_invalidate_report_activity,
    rm_read_report_activity,
    rm_submit_report_activity,
    rm_validate_report_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.signing import DATA_INTEGRITY_CONTEXT
from vultron.wire.as2.vocab.base.base import (
    ACTIVITY_STREAMS_NS,
    VULTRON_CONTEXT_URI,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Create,
    as_Offer,
    as_Read,
    as_Reject,
    as_TentativeReject,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Person
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_ACTOR_URI = "https://example.org/actors/alice"
_RECIPIENT_URI = "https://example.org/actors/vendor"

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_report() -> as_VulnerabilityReport:
    return make(as_VulnerabilityReport, name="Test CVE report")


@pytest.fixture
def sample_actor() -> as_Person:
    return make(as_Person, name="Alice", id_=_ACTOR_URI)


@pytest.fixture
def sample_offer(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> as_Offer:
    """Offer produced by the factory — used as input to validate/invalidate/close."""
    return rm_submit_report_activity(
        report=sample_report,
        to=_RECIPIENT_URI,
        actor=sample_actor,
        at=authored_at(),
    )


# ---------------------------------------------------------------------------
# rm_create_report_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-001")
def test_rm_create_report_returns_create(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    result = rm_create_report_activity(
        report=sample_report, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_Create)


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-001")
def test_rm_create_report_object_is_report(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    result = rm_create_report_activity(
        report=sample_report, actor=sample_actor, at=authored_at()
    )
    assert result.object_ == sample_report


def test_rm_create_report_kwargs_actor_forwarded(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """``actor`` kwarg is passed through to the constructor."""
    result = rm_create_report_activity(
        report=sample_report, actor=sample_actor, at=authored_at()
    )
    assert result.actor == sample_actor


@pytest.mark.spec("AF-04-001")
def test_rm_create_report_invalid_report_raises(
    sample_actor: as_Person,
) -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        rm_create_report_activity(
            report="not-a-report",  # type: ignore[arg-type]
            actor=sample_actor,
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# rm_submit_report_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-002")
@pytest.mark.spec("MSM-01-001")
def test_rm_submit_report_returns_offer(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    result = rm_submit_report_activity(
        report=sample_report,
        to=_RECIPIENT_URI,
        actor=sample_actor,
        at=authored_at(),
    )
    assert isinstance(result, as_Offer)


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-002")
def test_rm_submit_report_object_is_report(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    result = rm_submit_report_activity(
        report=sample_report,
        to=_RECIPIENT_URI,
        actor=sample_actor,
        at=authored_at(),
    )
    assert result.object_ == sample_report


def test_rm_submit_report_to_is_normalized_list(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """The factory normalizes ``to`` to a single-element list."""
    result = rm_submit_report_activity(
        report=sample_report,
        to=_RECIPIENT_URI,
        actor=sample_actor,
        at=authored_at(),
    )
    assert result.to == [_RECIPIENT_URI]


def test_rm_submit_report_to_accepts_actor_object(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """``to`` can be an actor object as well as a string."""
    recipient = make(as_Person, name="Vendor", id_=_RECIPIENT_URI)
    result = rm_submit_report_activity(
        report=sample_report,
        to=recipient,
        actor=sample_actor,
        at=authored_at(),
    )
    assert result.to == [recipient]


@pytest.mark.spec("CBT-06-001")
@pytest.mark.spec("CBT-06-003")
def test_rm_submit_report_offers_to_two_recipients_are_distinct(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """Offering one report to two recipients yields two distinguishable Offers."""
    coordinator_uri = "https://example.org/actors/coordinator"
    first = rm_submit_report_activity(
        report=sample_report,
        to=_RECIPIENT_URI,
        actor=sample_actor,
        at=authored_at(),
    )
    second = rm_submit_report_activity(
        report=sample_report,
        to=coordinator_uri,
        actor=sample_actor,
        at=authored_at(),
    )
    assert first.to == [_RECIPIENT_URI]
    assert second.to == [coordinator_uri]
    assert first.id_ != second.id_


def test_rm_submit_report_kwargs_actor_forwarded(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    result = rm_submit_report_activity(
        report=sample_report,
        to=_RECIPIENT_URI,
        actor=sample_actor,
        at=authored_at(),
    )
    assert result.actor == sample_actor


@pytest.mark.spec("AF-04-001")
def test_rm_submit_report_invalid_report_raises(
    sample_actor: as_Person,
) -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        rm_submit_report_activity(
            report="not-a-report",  # type: ignore[arg-type]
            to=_RECIPIENT_URI,
            actor=sample_actor,
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# rm_read_report_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-003")
@pytest.mark.spec("MSM-01-008")
def test_rm_read_report_returns_read(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_read_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_Read)


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-003")
def test_rm_read_report_object_is_offer(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_read_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result.object_, as_Offer)


@pytest.mark.spec("VAM-02-003")
def test_rm_read_report_inner_object_is_report(
    sample_offer: as_Offer,
    sample_report: VulnerabilityReport,
    sample_actor: as_Person,
) -> None:
    result = rm_read_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    offer_obj = cast(as_Offer, result.object_)
    assert offer_obj.object_ == sample_report


def test_rm_read_report_kwargs_actor_forwarded(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_read_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.actor == sample_actor


@pytest.mark.spec("AF-04-001")
def test_rm_read_report_malformed_offer_raises(
    sample_actor: as_Person,
) -> None:
    """An offer whose object_ is not an as_VulnerabilityReport must still fail."""
    malformed_offer = make(
        as_Offer, actor=None, object_=make(as_Note, name="not a report")
    )
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        rm_read_report_activity(
            offer=malformed_offer, actor=sample_actor, at=authored_at()
        )
    assert exc_info.value.__cause__ is not None


@pytest.mark.spec("MSM-01-008")
@pytest.mark.spec("VAM-02-003")
def test_rm_read_report_dispatches_as_ack_report(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    """RK wire form Read(Offer(VulnerabilityReport)) must match AckReportPattern."""
    result = rm_read_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert AckReportPattern.match(result)


# ---------------------------------------------------------------------------
# rm_validate_report_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-004")
@pytest.mark.spec("MSM-01-003")
def test_rm_validate_report_returns_accept(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_validate_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_Accept)


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-004")
@pytest.mark.spec("RF-02-004")
def test_rm_validate_report_object_is_offer(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_validate_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.object_ == sample_offer


def test_rm_validate_report_kwargs_actor_forwarded(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_validate_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.actor == sample_actor


@pytest.mark.spec("AF-04-001")
def test_rm_validate_report_plain_offer_with_report_succeeds(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """A plain as_Offer carrying a as_VulnerabilityReport is coerced and accepted."""
    plain_offer = make(as_Offer, actor=None, object_=sample_report)
    result = rm_validate_report_activity(
        offer=plain_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_Accept)


@pytest.mark.spec("AF-04-001")
def test_rm_validate_report_malformed_offer_raises(
    sample_actor: as_Person,
) -> None:
    """An offer whose object_ is not a as_VulnerabilityReport must still fail."""
    malformed_offer = make(
        as_Offer, actor=None, object_=make(as_Note, name="not a report")
    )
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        rm_validate_report_activity(
            offer=malformed_offer, actor=sample_actor, at=authored_at()
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# rm_invalidate_report_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-005")
@pytest.mark.spec("MSM-01-002")
@pytest.mark.spec("RF-04-001")
def test_rm_invalidate_report_returns_tentative_reject(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_invalidate_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_TentativeReject)


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-005")
@pytest.mark.spec("RF-04-003")
def test_rm_invalidate_report_object_is_offer(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_invalidate_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.object_ == sample_offer


def test_rm_invalidate_report_kwargs_actor_forwarded(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_invalidate_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.actor == sample_actor


@pytest.mark.spec("AF-04-001")
def test_rm_invalidate_report_plain_offer_with_report_succeeds(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """A plain as_Offer carrying a as_VulnerabilityReport is coerced and accepted."""
    plain_offer = make(as_Offer, actor=None, object_=sample_report)
    result = rm_invalidate_report_activity(
        offer=plain_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_TentativeReject)


@pytest.mark.spec("AF-04-001")
def test_rm_invalidate_report_malformed_offer_raises(
    sample_actor: as_Person,
) -> None:
    """An offer whose object_ is not a as_VulnerabilityReport must still fail."""
    malformed_offer = make(
        as_Offer, actor=None, object_=make(as_Note, name="not a report")
    )
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        rm_invalidate_report_activity(
            offer=malformed_offer, actor=sample_actor, at=authored_at()
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# rm_close_report_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-006")
@pytest.mark.spec("MSM-01-006")
def test_rm_close_report_returns_reject(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_close_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_Reject)


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("VAM-02-006")
@pytest.mark.spec("RF-03-003")
def test_rm_close_report_object_is_offer(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_close_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.object_ == sample_offer


def test_rm_close_report_kwargs_actor_forwarded(
    sample_offer: as_Offer, sample_actor: as_Person
) -> None:
    result = rm_close_report_activity(
        offer=sample_offer, actor=sample_actor, at=authored_at()
    )
    assert result.actor == sample_actor


@pytest.mark.spec("AF-04-001")
def test_rm_close_report_plain_offer_with_report_succeeds(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """A plain as_Offer carrying a as_VulnerabilityReport is coerced and accepted."""
    plain_offer = make(as_Offer, actor=None, object_=sample_report)
    result = rm_close_report_activity(
        offer=plain_offer, actor=sample_actor, at=authored_at()
    )
    assert isinstance(result, as_Reject)


@pytest.mark.spec("AF-04-001")
def test_rm_close_report_malformed_offer_raises(
    sample_actor: as_Person,
) -> None:
    """An offer whose object_ is not a as_VulnerabilityReport must still fail."""
    malformed_offer = make(
        as_Offer, actor=None, object_=make(as_Note, name="not a report")
    )
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        rm_close_report_activity(
            offer=malformed_offer, actor=sample_actor, at=authored_at()
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# parse_submit_report_offer (AF-04-002, AF-04-001)
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-04-002")
def test_parse_submit_report_offer_from_dict(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """parse_submit_report_offer accepts a raw dict and returns (report, offer)."""
    offer = rm_submit_report_activity(
        report=sample_report,
        to=_ACTOR_URI,
        actor=sample_actor,
        at=authored_at(),
    )
    offer_dict = offer.model_dump(by_alias=True)
    report_out, _offer_out = parse_submit_report_offer(offer_dict)
    assert isinstance(report_out, as_VulnerabilityReport)
    assert report_out.id_ == sample_report.id_


@pytest.mark.spec("AF-04-002")
def test_parse_submit_report_offer_from_plain_offer(
    sample_report: VulnerabilityReport, sample_actor: as_Person
) -> None:
    """parse_submit_report_offer coerces a plain as_Offer correctly."""
    plain_offer = make(as_Offer, actor=None, object_=sample_report)
    report_out, _offer_out = parse_submit_report_offer(plain_offer)
    assert isinstance(report_out, as_VulnerabilityReport)
    assert report_out.id_ == sample_report.id_


@pytest.mark.spec("AF-04-001")
def test_parse_submit_report_offer_malformed_raises() -> None:
    """parse_submit_report_offer raises for an offer with no valid report."""
    bad_dict = {"type": "Offer", "object": {"type": "Note", "name": "bad"}}
    with pytest.raises(VultronActivityConstructionError):
        parse_submit_report_offer(bad_dict)


# ---------------------------------------------------------------------------
# __init__.py re-exports (AF-04-002)
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-04-002")
def test_all_report_factories_importable_from_package() -> None:
    """All report factory functions must be importable from the factories package."""
    from vultron.wire.as2.factories import (  # noqa: F401
        parse_submit_report_offer,
        rm_close_report_activity,
        rm_create_report_activity,
        rm_invalidate_report_activity,
        rm_read_report_activity,
        rm_submit_report_activity,
        rm_validate_report_activity,
    )


# ---------------------------------------------------------------------------
# Response activities conform to AS2 (RF-01-001)
# ---------------------------------------------------------------------------


@pytest.mark.spec("RF-01-001")
@pytest.mark.parametrize(
    ("factory", "wire_type", "cls"),
    [
        (rm_validate_report_activity, "Accept", as_Accept),
        (rm_close_report_activity, "Reject", as_Reject),
        (rm_invalidate_report_activity, "TentativeReject", as_TentativeReject),
    ],
)
def test_response_round_trips_through_the_as2_parser(
    factory: Callable[..., Any],
    wire_type: str,
    cls: type[as_Activity],
    sample_offer: as_Offer,
    sample_actor: as_Person,
) -> None:
    """A response's delivered body is AS2 that the inbound parser accepts."""
    body = delivered_body(
        factory(offer=sample_offer, actor=sample_actor, at=authored_at()),
    )

    # AS2 first, so a plain-JSON AS2 receiver recognizes it (VM-10-001); the
    # body is signed, so it also cites the Data Integrity context its proof
    # is defined in (SIG-01-002).
    assert body["@context"] == [
        ACTIVITY_STREAMS_NS,
        VULTRON_CONTEXT_URI,
        DATA_INTEGRITY_CONTEXT,
    ]
    assert body["type"] == wire_type
    assert isinstance(parse_activity(body), cls)
