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

"""The report's offer provenance rides on the CaseProposal (CP-01-007, #2548).

The chain this pins, end to end:

1. the actor that received ``Offer(VulnerabilityReport)`` holds the only
   ``VultronOfferRecord`` for it, in its own store;
2. it names that offer in the ``inReplyTo`` of the ``as_CaseProposal`` it
   sends the CaseActor (inline when it holds the Offer, else by id), because
   the CaseActor cannot read a sibling's store (ADR-0073, PCR-01-005);
3. the CaseActor names it in the ``inReplyTo`` of the canonical
   ``add_report_to_case`` ledger entry;
4. the entry keeps that provenance for the case's participants; an invited actor
   rebuilds no ``VultronOfferRecord`` from it, as it was never sent the Offer
   (CM-11-020).

Step 2 was missing. Nothing complained at any link: the CaseActor's
``offer_for_report_or`` scanned its own (correct, empty) store,
the entry omits the Offer when not given one, so
the ledger lost the report's Offer provenance without a sound (#2548, rcvcv).
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make, with_times
from test.support.received import received_event
from test.support.report_proposal import propose_report_case
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.offer_provenance import (
    find_offer_for_report,
    offer_id_from_proposal,
)
from vultron.core.models.activity import VultronOffer
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.case_proposal import CaseProposal
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.report import VulnerabilityReport
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal

_CASE_ACTOR_SERVICE_URL = "http://case-actor:7999/api/v2"

#: A co-located CaseActor: same authority as the vendor, distinct final segment.
#: Stores are keyed on that segment; if they were shared, the CaseActor would see
#: the vendor's ``OfferRecord`` and every assertion here would pass vacuously.
#: ADR-0081 prevents this: each actor has its own store and no cross-store reads.
_CASE_ACTOR_URI = "https://example.org/actors/case-actor"
_VENDOR_URI = "https://example.org/actors/vendor"
_REPORTER_URI = "https://example.org/actors/reporter"
_REPORT_URI = "https://example.org/reports/r-001"
_OFFER_URI = "urn:uuid:8c744079-25d2-4411-8600-cbd270e94ef7"
_PROPOSAL_URI = "https://example.org/proposals/p-001"


@pytest.fixture(autouse=True)
def configure_case_actor_url(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    """Configure ``VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL`` for all tests."""
    monkeypatch.setenv(
        "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL", _CASE_ACTOR_SERVICE_URL
    )
    from vultron.config.app import reload_config

    reload_config()
    yield
    # Undo the env patch BEFORE reloading, or this URL is re-cached into the
    # module-level config for the rest of the session (#2086).
    monkeypatch.undo()
    reload_config()


def _offer_record(report_id: str = _REPORT_URI) -> VultronOfferRecord:
    return VultronOfferRecord(
        offer_id=_OFFER_URI,
        report_id=report_id,
        offer_actor_id=_REPORTER_URI,
        offer_to=[_VENDOR_URI],
    )


@pytest.mark.spec("CP-01-007")
class TestFindOfferForReport:
    """The one lookup both sides of the round-trip use."""

    def test_the_record_for_this_report_is_found(
        self, datalayer: SqliteDataLayer
    ) -> None:
        datalayer.save(_offer_record())
        assert find_offer_for_report(datalayer, _REPORT_URI) == _OFFER_URI

    def test_a_store_with_no_record_answers_none(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """The normal answer for a co-located CaseActor, not an error."""
        assert find_offer_for_report(datalayer, _REPORT_URI) is None

    def test_a_record_for_a_different_report_is_not_returned(
        self, datalayer: SqliteDataLayer
    ) -> None:
        datalayer.save(_offer_record("https://example.org/reports/other"))
        assert find_offer_for_report(datalayer, _REPORT_URI) is None

    @pytest.mark.parametrize("report_id", [None, ""])
    def test_no_report_id_is_answered_without_a_scan(
        self, datalayer: SqliteDataLayer, report_id: str | None
    ) -> None:
        """A missing report is a caller's normal state (``report_id: str | None``).

        Scanning for it would match the first record whose ``report_id`` happens
        to be falsy — there are none today, and this keeps it that way.
        """
        datalayer.save(_offer_record())
        assert find_offer_for_report(datalayer, report_id) is None


@pytest.mark.spec("CP-01-019")
class TestOfferIdFromProposal:
    """The CaseActor reads the Offer's id from the proposal's ``inReplyTo``."""

    @pytest.mark.parametrize(
        "proposal",
        [
            {"inReplyTo": _OFFER_URI},
            {"inReplyTo": {"id": _OFFER_URI, "type": "Offer"}},
            {"in_reply_to": {"id_": _OFFER_URI}},
            {"in_reply_to": _OFFER_URI},
        ],
        ids=["wire-id", "wire-inline", "python-inline", "python-id"],
    )
    def test_the_offer_id_is_read_inline_or_by_id(
        self, proposal: dict[str, dict[str, str]] | dict[str, str]
    ) -> None:
        assert offer_id_from_proposal(proposal) == _OFFER_URI

    @pytest.mark.parametrize(
        "proposal",
        [
            None,
            {},
            {"inReplyTo": ""},
            {"inReplyTo": {"type": "Offer"}},
            {"offerId": _OFFER_URI},
        ],
        ids=["no-dump", "no-key", "blank", "inline-without-id", "old-key"],
    )
    def test_no_named_offer_reads_as_none(
        self, proposal: dict[str, dict[str, str]] | dict[str, str] | None
    ) -> None:
        """Absent, never guessed: the retired ``offerId`` key names nothing
        (#6419), and an inline object without an id names no Offer."""
        assert offer_id_from_proposal(proposal) is None


@pytest.mark.spec("CP-01-007")
class TestProposalCarriesTheProvenance:
    """Vendor side: the store that has the ``OfferRecord`` puts it on the wire."""

    def _propose(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        actor_id: str,
        report_id: str,
    ) -> CaseProposal:
        return propose_report_case(bridge, datalayer, actor_id, report_id)

    def test_the_offer_is_named_in_reply_to(
        self,
        datalayer: SqliteDataLayer,
        actor: VultronService,
        report: VulnerabilityReport,
        bridge: BTBridge,
    ) -> None:
        """A record whose Offer this store does not hold names it by id."""
        datalayer.save(_offer_record(report.id_))
        proposal = self._propose(bridge, datalayer, actor.id_, report.id_)
        assert proposal.in_reply_to == _OFFER_URI

    def test_it_serialises_as_in_reply_to_only(
        self,
        datalayer: SqliteDataLayer,
        actor: VultronService,
        report: VulnerabilityReport,
        bridge: BTBridge,
    ) -> None:
        """The CaseActor reads it out of a ``by_alias=True`` dump (#6419)."""
        datalayer.save(_offer_record(report.id_))
        proposal = self._propose(bridge, datalayer, actor.id_, report.id_)
        dumped = proposal.model_dump(by_alias=True, serialize_as_any=True)
        assert dumped["inReplyTo"] == _OFFER_URI
        assert not {"offerId", "offerActorId"} & set(dumped)

    def test_it_survives_a_wire_round_trip(self) -> None:
        """The receiving side validates the dump back into a model."""
        original = make(
            as_CaseProposal,
            id_=_PROPOSAL_URI,
            attributed_to=_VENDOR_URI,
            object_=_REPORT_URI,
            target=_CASE_ACTOR_URI,
            in_reply_to=_OFFER_URI,
        )
        restored = as_CaseProposal.model_validate(
            with_times(
                as_CaseProposal,
                original.model_dump(by_alias=True, serialize_as_any=True),
            )
        )
        assert restored.in_reply_to == _OFFER_URI

    def test_a_report_with_no_offer_record_still_proposes(
        self,
        datalayer: SqliteDataLayer,
        actor: VultronService,
        report: VulnerabilityReport,
        bridge: BTBridge,
    ) -> None:
        """Provenance is best-effort at the source: a report can arrive by a
        path that mints no ``OfferRecord``, and that must not stop the case."""
        proposal = self._propose(bridge, datalayer, actor.id_, report.id_)
        assert proposal.in_reply_to is None


def _case_actor_store() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)


def _run_received_bt(
    dl: SqliteDataLayer,
    *,
    in_reply_to: str | dict[str, Any] | None,
) -> None:
    """Deliver ``Create(CaseProposal)`` to the CaseActor and run its tree."""
    from vultron.core.models.events.case_proposal import (
        CreateCaseProposalReceivedEvent,
    )
    from vultron.core.use_cases.received.case_proposal import (
        CreateCaseProposalReceivedUseCase,
    )
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    dl.save(
        make(VulnerabilityReport, id_=_REPORT_URI, attributed_to=_REPORTER_URI)
    )
    proposal = make(
        as_CaseProposal,
        id_=_PROPOSAL_URI,
        attributed_to=_VENDOR_URI,
        object_=make(
            as_VulnerabilityReport,
            id_=_REPORT_URI,
            attributed_to=_REPORTER_URI,
        ),
        target=_CASE_ACTOR_URI,
        in_reply_to=in_reply_to,
    )
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=_VENDOR_URI),
        object_=proposal,
        to=[_CASE_ACTOR_URI],
    )
    event = received_event(activity, at=dl).model_copy(
        update={"receiving_actor_id": _CASE_ACTOR_URI}
    )
    # The registry types its return as the VultronEvent base; narrow it so the
    # use case's declared parameter type is what actually gets checked here.
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    run_in_act(
        CreateCaseProposalReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        )
    )


def _add_report_snapshot(dl: SqliteDataLayer) -> dict[str, Any]:
    entries = [
        e
        for e in dl.list_objects("CaseLedgerEntry")
        if getattr(e, "semantic_type", None) == "add_report_to_case"
    ]
    assert len(entries) == 1, "one canonical add_report_to_case entry (AC-4)"
    snapshot = getattr(entries[0], "payload_snapshot", None)
    assert isinstance(snapshot, dict)
    return snapshot


@pytest.mark.spec("CP-01-019")
@pytest.mark.spec("PCR-01-003")
class TestCaseActorCommitsTheProvenance:
    """CaseActor side: what the proposal carried reaches the ledger entry.

    This is the CP-01-019 use of the CP-01-007 provenance, in another container.
    """

    @pytest.mark.spec("AKM-02-007")
    def test_the_snapshot_names_the_offer_the_proposal_carried(self) -> None:
        dl = _case_actor_store()
        _run_received_bt(dl, in_reply_to=_OFFER_URI)
        snapshot = _add_report_snapshot(dl)
        assert snapshot["inReplyTo"] == _OFFER_URI
        assert not {"offerId", "offerActorId"} & set(snapshot)

    @pytest.mark.spec("AKM-02-007")
    def test_the_snapshot_names_an_inline_offer_by_its_id(self) -> None:
        """An inline Offer reaches the entry as its id only: the entry fans
        out to every participant, and the Offer is the Reporter's message to
        its receiver (#6419).  The Offer's sender is the report's
        ``attributedTo``, which the entry carries."""
        from vultron.wire.as2.factories import rm_submit_report_activity
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        offer = rm_submit_report_activity(
            make(
                as_VulnerabilityReport,
                id_=_REPORT_URI,
                attributed_to=_REPORTER_URI,
            ),
            to=_VENDOR_URI,
            actor=_REPORTER_URI,
            at=authored_at(),
        )
        dl = _case_actor_store()
        _run_received_bt(
            dl,
            in_reply_to=offer.model_dump(
                by_alias=True, mode="json", serialize_as_any=True
            ),
        )
        snapshot = _add_report_snapshot(dl)
        assert snapshot["inReplyTo"] == offer.id_
        assert snapshot["object"]["attributedTo"] == _REPORTER_URI

    def test_its_own_store_is_consulted_first(self) -> None:
        """A CaseActor that received the Offer itself trusts its own record.

        The proposal is a claim by a peer; a record in this store is this
        actor's own extraction of the Offer it handled (ADR-0035 DL-06-002).
        """
        dl = _case_actor_store()
        dl.save(_offer_record())
        _run_received_bt(
            dl, in_reply_to="urn:uuid:00000000-0000-4000-8000-000000000000"
        )
        snapshot = _add_report_snapshot(dl)
        assert snapshot["inReplyTo"] == _OFFER_URI

    def test_no_provenance_anywhere_leaves_the_key_absent(self) -> None:
        """The pre-fix state, kept explicit: absent, never invented.

        A missing ``inReplyTo`` reads as "no known Offer". A placeholder would
        instead name an offer nobody ever sent.
        """
        dl = _case_actor_store()
        _run_received_bt(dl, in_reply_to=None)
        snapshot = _add_report_snapshot(dl)
        assert "inReplyTo" not in snapshot


class TestProposalCarriesTheOfferItself:
    """CP-01-008: the store that holds the Offer puts it on the wire whole.

    The Offer's id is the bare-reference form (CP-01-007); when the vendor
    still has the ``Offer(VulnerabilityReport)`` it received, the proposal
    carries it inline under ``inReplyTo`` instead — a sender inlines what it
    introduces (ADR-0107) — and with it the Reporter's proposed embargo terms
    (EP-04-004, #3392).
    """

    _END = datetime(2099, 6, 1, tzinfo=UTC)

    def _stored_offer(
        self,
        datalayer: SqliteDataLayer,
        report: VulnerabilityReport,
        *,
        with_terms: bool,
    ) -> str:
        """Keep the Reporter's Offer as intake archives it, and its record.

        Nothing holds the Offer under the id its sender chose (DL-06-006).
        """
        from test.support.received import archive_received
        from vultron.wire.as2.factories import rm_submit_report_activity
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        wire_report = as_VulnerabilityReport.model_validate(
            with_times(
                as_VulnerabilityReport, report.model_dump(by_alias=True)
            )
        )
        terms = (
            make(EmbargoEvent, context=report.id_, end_time=self._END)
            if with_terms
            else None
        )
        offer = rm_submit_report_activity(
            wire_report,
            to=_VENDOR_URI,
            actor=_REPORTER_URI,
            proposed_embargo=terms,
            at=authored_at(),
        )
        archive_received(datalayer, offer)
        assert datalayer.read(offer.id_) is None
        datalayer.save(
            VultronOfferRecord(
                offer_id=offer.id_,
                report_id=report.id_,
                offer_actor_id=_REPORTER_URI,
                offer_to=[_VENDOR_URI],
            )
        )
        return offer.id_

    def _propose(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        actor_id: str,
        report_id: str,
    ) -> CaseProposal:
        return propose_report_case(bridge, datalayer, actor_id, report_id)

    @pytest.mark.spec("CP-01-008")
    @pytest.mark.spec("EP-04-004")
    @pytest.mark.spec("DL-06-006")
    def test_the_offer_and_its_proposed_terms_are_carried_inline(
        self,
        datalayer: SqliteDataLayer,
        actor: VultronService,
        report: VulnerabilityReport,
        bridge: BTBridge,
    ) -> None:
        offer_id = self._stored_offer(datalayer, report, with_terms=True)
        proposal = self._propose(bridge, datalayer, actor.id_, report.id_)

        offer = proposal.in_reply_to
        assert isinstance(offer, VultronOffer)
        assert offer.id_ == offer_id
        terms = offer.proposed_embargo
        assert isinstance(terms, EmbargoEvent)
        assert terms.context == report.id_
        assert terms.end_time == self._END

    @pytest.mark.spec("CP-01-008")
    def test_the_inline_offer_survives_the_wire_dump(
        self,
        datalayer: SqliteDataLayer,
        actor: VultronService,
        report: VulnerabilityReport,
        bridge: BTBridge,
    ) -> None:
        offer_id = self._stored_offer(datalayer, report, with_terms=True)
        proposal = self._propose(bridge, datalayer, actor.id_, report.id_)
        dumped = proposal.model_dump(by_alias=True, serialize_as_any=True)
        assert dumped["inReplyTo"]["type"] == "Offer"
        assert dumped["inReplyTo"]["id"] == offer_id
        assert dumped["inReplyTo"]["proposedEmbargo"]["context"] == report.id_

    def test_a_record_without_its_offer_names_it_by_id_only(
        self,
        datalayer: SqliteDataLayer,
        actor: VultronService,
        report: VulnerabilityReport,
        bridge: BTBridge,
    ) -> None:
        """The Offer can be absent (a record replicated from a ledger entry)."""
        datalayer.save(_offer_record(report.id_))
        proposal = self._propose(bridge, datalayer, actor.id_, report.id_)
        assert proposal.in_reply_to == _OFFER_URI
