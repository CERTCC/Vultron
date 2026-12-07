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

"""Unit tests for TriggerActivityAdapter case-proposal methods (CP-01-010)."""

import json
from datetime import timedelta

import pytest

from test.support.objects import authored_at, make
from test.support.received import (
    archive_delivered,
    archive_received,
    case_stub,
)
from test.support.signing import signed_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.actor import CoreActor, VultronOrganization
from vultron.core.models.case_proposal import CaseProposal, ProposedCaseInputs
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.semantic_registry import extract_event
from vultron.wire.as2.factories import (
    rm_invite_to_case_activity,
    rm_submit_report_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_VENDOR = "https://example.org/actors/vendor"
#: The actor whose store the adapter writes to (SIG-05-004).
STORE_OWNER = _VENDOR
_CASE_ACTOR = "https://example.org/actors/case-actor"


def _vendor_profile(duration: timedelta) -> VultronOrganization:
    """The sender's own profile, with a published policy of *duration*."""
    return make(
        VultronOrganization,
        id_=_VENDOR,
        embargo_policy=make(
            EmbargoPolicy,
            attributed_to=_VENDOR,
            preferred_duration=duration,
        ),
    )


def _make_report(dl: SqliteDataLayer) -> as_VulnerabilityReport:
    report = make(
        as_VulnerabilityReport, name="CVE-2025-001", content="PoC details"
    )
    dl.create(report)
    return report


def _proposal(
    report: as_VulnerabilityReport, offer_id: str | None = None
) -> CaseProposal:
    """The Vendor's core proposal of *report*, as its conversion builds it."""
    return make(
        CaseProposal,
        attributed_to=_VENDOR,
        object_=report,
        target=_CASE_ACTOR,
        in_reply_to=offer_id,
    )


class TestCreateCaseProposal:
    @pytest.mark.spec("CP-01-010")
    def test_the_create_carries_the_senders_stored_profile_inline(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The sender's own profile, policy included, is the Create's actor."""
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))

        _, blob = adapter.create_case_proposal(
            _proposal(report), at=authored_at()
        )

        actor = json.loads(blob)["actor"]
        assert isinstance(actor, dict)
        assert actor["id"] == _VENDOR
        assert actor["embargoPolicy"]["attributedTo"] == _VENDOR
        assert actor["embargoPolicy"]["preferredDuration"] == "P30D"
        assert len(list(dl.list_objects("CaseProposal"))) == 1

    @pytest.mark.spec("CP-01-010")
    def test_a_sender_with_no_stored_profile_is_refused_and_persists_nothing(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Without a profile the CASE_MANAGER would refuse the proposal, so it
        is not built — and no orphan proposal is left in the store."""
        report = _make_report(dl)

        with pytest.raises(ValueError, match="CP-01-010"):
            adapter.create_case_proposal(_proposal(report), at=authored_at())

        assert list(dl.list_objects("CaseProposal")) == []

    @pytest.mark.spec("CP-01-010")
    def test_a_sender_whose_record_is_not_an_actor_is_refused(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A record under the sender's id that is not an actor profile is a
        fault, not a profile to send, and nothing is persisted."""
        report = _make_report(dl)
        dl.create(
            make(as_VulnerabilityReport, id_=_VENDOR, content="not an actor")
        )

        with pytest.raises(TypeError, match="CP-01-010"):
            adapter.create_case_proposal(_proposal(report), at=authored_at())

        assert list(dl.list_objects("CaseProposal")) == []

    @pytest.mark.spec("CP-01-010")
    def test_the_sealed_create_parses_and_extracts_the_senders_policy(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """What the sender seals is what the CASE_MANAGER's parse edge
        accepts and hands to core: the profile and its policy survive."""
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))

        _, blob = adapter.create_case_proposal(
            _proposal(report), at=authored_at()
        )
        event = extract_event(parse_activity(json.loads(blob)))

        profile = getattr(event, "proposer_profile", None)
        assert isinstance(profile, CoreActor)
        assert profile.id_ == _VENDOR
        assert profile.embargo_policy is not None
        assert profile.embargo_policy.preferred_duration == timedelta(days=30)


class TestCreateCaseProposalCarriesTheHeldOffer:
    """CP-01-008: the Offer travels inline when this store holds it."""

    _FINDER = "https://example.org/actors/finder"

    @pytest.mark.spec("CP-01-008")
    @pytest.mark.spec("DL-06-006")
    def test_a_received_offer_is_carried_from_its_archive(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:

        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))
        offer = rm_submit_report_activity(
            report, to=_VENDOR, actor=self._FINDER, at=authored_at()
        )
        archive_received(dl, offer)
        assert dl.read(offer.id_) is None

        _, blob = adapter.create_case_proposal(
            _proposal(report, offer_id=offer.id_), at=authored_at()
        )

        carried = json.loads(blob)["object"]["inReplyTo"]
        assert carried["id"] == offer.id_
        assert carried["object"]["id"] == report.id_

    @pytest.mark.spec("CP-01-008")
    @pytest.mark.spec("DL-06-004")
    def test_the_carried_offer_is_the_body_the_reporter_sent(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The inline Offer is the archived body verbatim, so a ``cc``, an
        ``endTime`` and a key no vocabulary names reach the case-actor as
        the Reporter sent them (ADR-0149)."""
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))
        offer = rm_submit_report_activity(
            report, to=_VENDOR, actor=self._FINDER, at=authored_at()
        )
        body = signed_body(
            {
                **offer.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                    serialize_as_any=True,
                ),
                "cc": ["https://example.org/actors/watcher"],
                "endTime": "2031-01-01T00:00:00+00:00",
                "x-reporterNote": "please hurry",
            }
        )
        archive_delivered(dl, body)

        _, blob = adapter.create_case_proposal(
            _proposal(report, offer_id=offer.id_), at=authored_at()
        )

        assert json.loads(blob)["object"]["inReplyTo"] == body

    @pytest.mark.spec("CP-01-007")
    def test_a_held_activity_that_is_not_a_report_offer_is_named_by_id(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Only the Offer's id travels when the held activity under that id
        is some other kind of activity."""

        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))
        other = rm_invite_to_case_activity(
            _VENDOR,
            case=case_stub("https://example.org/cases/other"),
            actor=self._FINDER,
            at=authored_at(),
        )
        archive_received(dl, other)

        with caplog.at_level("WARNING"):
            _, blob = adapter.create_case_proposal(
                _proposal(report, offer_id=other.id_), at=authored_at()
            )

        proposal = json.loads(blob)["object"]
        assert proposal["inReplyTo"] == other.id_
        assert not {"offerId", "offerActorId"} & set(proposal)
        assert "by id only" in caplog.text
        # The archive was found and refused as a report Offer, not missed.
        assert "invalid offer data" in caplog.text
        assert dl.read(other.id_) is None

    @pytest.mark.spec("CP-01-007")
    def test_an_offer_this_store_does_not_hold_is_named_by_id(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))
        offer_id = "https://example.org/activities/offer-not-held"

        with caplog.at_level("WARNING"):
            _, blob = adapter.create_case_proposal(
                _proposal(report, offer_id=offer_id), at=authored_at()
            )

        proposal = json.loads(blob)["object"]
        assert proposal["inReplyTo"] == offer_id
        assert not {"offerId", "offerActorId"} & set(proposal)
        assert "by id only" in caplog.text
        assert "invalid offer data" not in caplog.text


class TestCreateCaseProposalRendersTheCoreProposal:
    """CP-01-026: the adapter sends the receiver's proposal as given."""

    _FINDER = "https://example.org/actors/finder"

    @pytest.mark.spec("CP-01-026")
    def test_the_case_inputs_travel_as_given(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))
        proposal = _proposal(report).model_copy(
            update={
                "case_inputs": ProposedCaseInputs(
                    name="Owner's name", exploit_public=True
                )
            }
        )

        _, blob = adapter.create_case_proposal(proposal, at=authored_at())

        sent = json.loads(blob)["object"]["caseInputs"]
        assert sent["name"] == "Owner's name"
        assert sent["exploitPublic"] is True

    @pytest.mark.spec("CP-01-008")
    def test_carrying_the_offer_leaves_the_callers_proposal_unchanged(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))
        offer = rm_submit_report_activity(
            report, to=_VENDOR, actor=self._FINDER, at=authored_at()
        )
        archive_received(dl, offer)
        proposal = _proposal(report, offer_id=offer.id_)

        _, blob = adapter.create_case_proposal(proposal, at=authored_at())

        assert json.loads(blob)["object"]["inReplyTo"]["id"] == offer.id_
        assert proposal.in_reply_to == offer.id_

    @pytest.mark.spec("CP-04-001")
    def test_it_is_addressed_to_the_proposals_target(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)
        dl.save(_vendor_profile(timedelta(days=30)))

        _, blob = adapter.create_case_proposal(
            _proposal(report), at=authored_at()
        )

        assert json.loads(blob)["to"] == [_CASE_ACTOR]
