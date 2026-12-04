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

"""A Reporter's proposed embargo rides on the report Offer and the CaseProposal.

EP-04-004: the Offer(VulnerabilityReport) carries a proposed ``EmbargoEvent``
whose ``context`` is the report (EP-04-009).  CP-01-008: the CaseProposal
carries that Offer whole under ``inReplyTo``, so the case-actor — which never
saw the Offer — receives the Reporter's terms as the Reporter stated them.
Extraction surfaces the terms on both received events (ADR-0035).  #3392.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

import pytest

from test.support.objects import authored_at, make
from test.support.signing import resigned, signed_body
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.events.report import SubmitReportReceivedEvent
from vultron.semantic_registry import extract_event
from vultron.wire.as2.factories import (
    VultronActivityConstructionError,
    rm_submit_report_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Create,
    as_Offer,
)
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_FINDER = "https://example.org/actors/finder"
_VENDOR = "https://example.org/actors/vendor"
_CASE_ACTOR = "https://example.org/case-actors/alpha"
_CASE = "https://example.org/cases/1"
_END = datetime(2099, 6, 1, tzinfo=UTC)


def _report() -> as_VulnerabilityReport:
    return make(
        as_VulnerabilityReport,
        id_="https://example.org/reports/r-001",
        attributed_to=_FINDER,
        content="An overflow in the widget parser.",
    )


def _proposal_for(report: as_VulnerabilityReport) -> EmbargoEvent:
    return make(
        EmbargoEvent,
        id_=f"{report.id_}/embargo_proposals/1",
        context=report.id_,
        end_time=_END,
    )


def _offer(report: as_VulnerabilityReport | None = None) -> as_Offer:
    report = report or _report()
    return rm_submit_report_activity(
        report,
        to=_VENDOR,
        actor=_FINDER,
        proposed_embargo=_proposal_for(report),
        at=authored_at(),
    )


def _wire(activity: as_Offer | as_Create) -> dict[str, Any]:
    """The body *activity*'s sender delivers: dumped, then signed by its author.

    Every activity an actor sends carries its author's proof (SIG-01-001); a
    test that changes the body rebuilds it with ``resigned``.
    """
    body: dict[str, Any] = json.loads(
        activity.model_dump_json(by_alias=True, serialize_as_any=True)
    )
    return signed_body(body)


# ---------------------------------------------------------------------------
# The Offer
# ---------------------------------------------------------------------------


@pytest.mark.spec("EP-04-004")
def test_factory_carries_the_proposal_under_its_wire_name() -> None:
    offer = _offer()
    body = _wire(offer)
    assert body["proposedEmbargo"]["type"] == ["EmbargoEvent", "Event"]
    assert body["proposedEmbargo"]["context"] == _report().id_
    assert (
        body["proposedEmbargo"]["endTime"]
        == "2099-06-01T00:00:00.000000+00:00"
    )


@pytest.mark.spec("EP-04-009")
def test_factory_refuses_a_proposal_about_something_else() -> None:
    """Before a case exists the subject is the report; a stray context is a bug."""
    report = _report()
    other = make(EmbargoEvent, context=_CASE, end_time=_END)
    with pytest.raises(VultronActivityConstructionError, match="EP-04-009"):
        rm_submit_report_activity(
            report,
            to=_VENDOR,
            actor=_FINDER,
            proposed_embargo=other,
            at=authored_at(),
        )


@pytest.mark.spec("VM-03-006")
def test_a_stored_proposal_with_a_type_list_reads_back_typed() -> None:
    """The field's own expansion reads a ``type`` list as the parser does."""
    offer = _offer()
    data = offer.model_dump(by_alias=True, mode="json")
    data["proposedEmbargo"]["type"] = ["Foo", "EmbargoEvent"]

    rebuilt = as_Offer.model_validate(data)

    assert isinstance(rebuilt.proposed_embargo, EmbargoEvent)
    assert rebuilt.proposed_embargo.end_time == _END


@pytest.mark.spec("EP-04-009")
def test_embargo_event_with_a_report_context_validates() -> None:
    event = _proposal_for(_report())
    assert event.context == _report().id_


@pytest.mark.spec("EP-04-004")
def test_offer_with_a_proposal_survives_the_inbound_parse() -> None:
    """The nested EmbargoEvent comes back as the core class, terms intact."""
    parsed = parse_activity(_wire(_offer()))
    assert isinstance(parsed, as_Offer)
    proposal = parsed.proposed_embargo
    assert isinstance(proposal, EmbargoEvent)
    assert proposal.context == _report().id_
    assert proposal.end_time == _END


@pytest.mark.spec("EP-04-004")
def test_extraction_surfaces_the_proposal_on_the_submit_report_event() -> None:
    event = extract_event(parse_activity(_wire(_offer())))
    assert isinstance(event, SubmitReportReceivedEvent)
    assert event.semantic_type is MessageSemantics.SUBMIT_REPORT
    assert isinstance(event.proposed_embargo, EmbargoEvent)
    assert event.proposed_embargo.end_time == _END


@pytest.mark.spec("EP-04-004")
@pytest.mark.spec("CLP-10-017")
def test_the_archived_offer_keeps_its_proposal() -> None:
    """The activity intake archives carries the terms the Offer carried.

    A received Offer is held only as its archive (DL-06-006), and the
    receiver inlines that copy in its case proposal (CP-01-008), so the
    snapshot keeps ``proposedEmbargo``.
    """
    event = extract_event(parse_activity(_wire(_offer())))
    assert isinstance(event, SubmitReportReceivedEvent)
    assert event.activity is not None
    terms = event.activity.proposed_embargo
    assert isinstance(terms, EmbargoEvent)
    assert terms == event.proposed_embargo


def test_an_offer_without_a_proposal_extracts_none() -> None:
    offer = rm_submit_report_activity(
        _report(), to=_VENDOR, actor=_FINDER, at=authored_at()
    )
    event = extract_event(parse_activity(_wire(offer)))
    assert isinstance(event, SubmitReportReceivedEvent)
    assert event.proposed_embargo is None
    assert event.activity is not None
    assert event.activity.proposed_embargo is None


def test_a_proposal_named_by_reference_is_read_as_absent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A sender inlines what it introduces (ADR-0107); a bare id is not terms."""
    body = resigned(
        _wire(_offer()),
        proposedEmbargo="https://example.org/embargoes/somewhere-else",
    )
    with caplog.at_level(logging.WARNING):
        event = extract_event(parse_activity(body))
    assert isinstance(event, SubmitReportReceivedEvent)
    assert event.proposed_embargo is None
    assert any("by reference" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# The CaseProposal carrying the Offer
# ---------------------------------------------------------------------------


def _case_proposal(offer: as_Offer | None = None) -> as_CaseProposal:
    report = _report()
    offer = offer if offer is not None else _offer(report)
    return make(
        as_CaseProposal,
        id_="https://example.org/proposals/p-001",
        attributed_to=_VENDOR,
        object_=report,
        target=_CASE_ACTOR,
        in_reply_to=offer,
    )


@pytest.mark.spec("CP-01-008")
def test_case_proposal_embeds_the_offer_and_round_trips_through_the_parser() -> (
    None
):
    """An activity nested inside an object: the first such shape in the vocab."""
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=_VENDOR),
        object_=_case_proposal(),
        to=[_CASE_ACTOR],
    )
    body = _wire(activity)
    assert body["object"]["inReplyTo"]["type"] == "Offer"
    assert body["object"]["inReplyTo"]["proposedEmbargo"]["type"] == [
        "EmbargoEvent",
        "Event",
    ]

    parsed = parse_activity(body)
    proposal = getattr(parsed, "object_", None)
    assert isinstance(proposal, as_CaseProposal)
    assert isinstance(proposal.in_reply_to, as_Offer)
    assert proposal.in_reply_to.id_ == body["object"]["inReplyTo"]["id"]
    nested = proposal.in_reply_to.proposed_embargo
    assert isinstance(nested, EmbargoEvent)
    assert nested.context == _report().id_


@pytest.mark.spec("CP-01-007")
def test_case_proposal_names_an_offer_it_does_not_hold_by_id() -> None:
    """A proposer that knows the Offer but no longer holds it names it by id
    in ``inReplyTo``, and the parser keeps the id (#6419)."""
    offer_id = _offer().id_
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=_VENDOR),
        object_=make(
            as_CaseProposal,
            id_="https://example.org/proposals/p-002",
            attributed_to=_VENDOR,
            object_=_report(),
            target=_CASE_ACTOR,
            in_reply_to=offer_id,
        ),
        to=[_CASE_ACTOR],
    )
    body = _wire(activity)
    assert body["object"]["inReplyTo"] == offer_id

    proposal = getattr(parse_activity(body), "object_", None)
    assert isinstance(proposal, as_CaseProposal)
    assert proposal.in_reply_to == offer_id


@pytest.mark.spec("CP-01-007")
def test_case_proposal_has_no_offer_reference_besides_in_reply_to() -> None:
    """``inReplyTo`` is the one name for the Offer: no Vultron ``offerId`` or
    ``offerActorId`` field is declared or serialized beside it (#6419)."""
    assert not {"offer_id", "offer_actor_id"} & set(
        as_CaseProposal.model_fields
    )
    offer = _offer(_report())
    body = json.loads(_case_proposal(offer).model_dump_json(by_alias=True))
    assert body["inReplyTo"]["id"] == offer.id_
    assert not {"offerId", "offerActorId"} & set(body)


@pytest.mark.spec("CP-01-008")
def test_case_proposal_without_the_offer_still_validates() -> None:
    proposal = make(
        as_CaseProposal,
        attributed_to=_VENDOR,
        object_=_report(),
        target=_CASE_ACTOR,
    )
    assert proposal.in_reply_to is None


@pytest.mark.spec("EP-04-004")
def test_extraction_surfaces_the_proposal_on_the_case_proposal_event() -> None:
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=_VENDOR),
        object_=_case_proposal(),
        to=[_CASE_ACTOR],
    )
    event = extract_event(parse_activity(_wire(activity)))
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    assert isinstance(event.proposed_embargo, EmbargoEvent)
    assert event.proposed_embargo.context == _report().id_
    assert event.proposed_embargo.end_time == _END


def test_case_proposal_without_terms_extracts_none() -> None:
    offer = rm_submit_report_activity(
        _report(), to=_VENDOR, actor=_FINDER, at=authored_at()
    )
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=_VENDOR),
        object_=_case_proposal(offer),
        to=[_CASE_ACTOR],
    )
    event = extract_event(parse_activity(_wire(activity)))
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    assert event.proposed_embargo is None


@pytest.mark.spec("EP-04-004")
def test_a_plain_event_proposal_is_read_as_no_proposal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A proposal typed as a plain AS2 ``Event`` is no embargo (ADR-0201): it
    is logged and read as no proposal, as a reference is."""
    report = _report()
    body = resigned(
        _wire(_offer(report)),
        proposedEmbargo={
            "type": "Event",
            "published": "2026-01-01T00:00:00+00:00",
            "id": f"{report.id_}/embargo_proposals/generic",
            "context": report.id_,
            "endTime": _END.isoformat(),
        },
    )
    with caplog.at_level(logging.WARNING):
        event = extract_event(parse_activity(body))
    assert isinstance(event, SubmitReportReceivedEvent)
    assert event.proposed_embargo is None
    assert any("not an EmbargoEvent" in r.getMessage() for r in caplog.records)


@pytest.mark.spec("CP-01-008")
@pytest.mark.spec("EP-04-009")
def test_case_proposal_refuses_an_offer_for_a_different_report() -> None:
    """The inline Offer must be the one that brought *this* report; otherwise
    the case-actor would read another report's proposed terms."""
    other = make(
        as_VulnerabilityReport,
        id_="https://example.org/reports/r-999",
        attributed_to=_FINDER,
        content="A different report.",
    )
    offer = _offer(other)
    with pytest.raises(ValueError, match="not the report"):
        make(
            as_CaseProposal,
            attributed_to=_VENDOR,
            object_=_report(),
            target=_CASE_ACTOR,
            in_reply_to=offer,
        )
