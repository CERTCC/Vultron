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
"""The one mapping from a document's claims to the case inputs (CSAF-03)."""

from datetime import UTC, datetime, timedelta

import pytest

from vultron.core.models.case_proposal import (
    ProposedCaseInputs,
    ProposedVulnerabilityItem,
)
from vultron.core.models.case_reference import (
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.report_claims import (
    CaseSplitDifference,
    ClaimedNote,
    ClaimedReference,
    ClaimedVulnerabilityId,
    ClaimOutcome,
    ReportClaims,
    VulnerabilityClaims,
)
from vultron.core.models.vulnerability_item import NoteCategory
from vultron.core.services.report_case_inputs import (
    StatedReportFields,
    case_inputs_from_claims,
    case_inputs_from_proposal,
    case_reference_from_claim,
    case_reference_from_link,
    claims_signals,
    proposed_case_inputs_from_claims,
    proposed_claim_outcomes,
    proposed_item_from_claims,
    vulnerability_item_from_claims,
    vulnerability_item_from_proposed,
)

_NOW = datetime(2026, 11, 1, 12, tzinfo=UTC)
_LATER = _NOW + timedelta(days=30)
_SOONER = _NOW + timedelta(days=10)
_EARLIER = _NOW - timedelta(days=3)


def _claims(
    *vuls: VulnerabilityClaims,
    category: str = "csaf_vulnerability_report",
    name: str | None = "Overflow in the parser",
    summary: str | None = "A crafted file overflows the parser.",
    vendors: tuple[str, ...] = (),
) -> ReportClaims:
    return ReportClaims(
        document_category=category,
        name=name,
        summary=summary,
        vulnerabilities=list(vuls),
        known_affected_vendors=list(vendors),
    )


def test_unstated_name_and_summary_come_from_the_document() -> None:
    inputs = case_inputs_from_claims(_claims(), reference_time=_NOW)
    assert (inputs.name, inputs.summary) == (
        "Overflow in the parser",
        "A crafted file overflows the parser.",
    )
    assert inputs.outcomes == {
        "name": ClaimOutcome.APPLIED,
        "summary": ClaimOutcome.APPLIED,
    }


def test_stated_values_beat_the_document_and_mark_it_overridden() -> None:
    claims = _claims(VulnerabilityClaims(disclosure_date=_LATER))
    stated = StatedReportFields(
        name="Report name",
        summary="Report summary",
        proposed_embargo_end=_SOONER,
    )
    inputs = case_inputs_from_claims(
        claims, reference_time=_NOW, stated=stated
    )
    assert (inputs.name, inputs.summary, inputs.proposed_embargo_end) == (
        "Report name",
        "Report summary",
        _SOONER,
    )
    assert inputs.outcomes == {
        "name": ClaimOutcome.OVERRIDDEN,
        "summary": ClaimOutcome.OVERRIDDEN,
        "vulnerabilities[0].disclosure_date": ClaimOutcome.OVERRIDDEN,
    }


def test_the_earliest_future_disclosure_date_is_the_embargo_end() -> None:
    claims = _claims(
        VulnerabilityClaims(disclosure_date=_LATER),
        VulnerabilityClaims(disclosure_date=_SOONER),
    )
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert inputs.proposed_embargo_end == _SOONER
    assert inputs.embargo_eligible
    assert (
        inputs.outcomes["vulnerabilities[1].disclosure_date"]
        is ClaimOutcome.APPLIED
    )
    assert "vulnerabilities[0].disclosure_date" not in inputs.outcomes


@pytest.mark.parametrize("when", [_EARLIER, _NOW], ids=["before", "at"])
def test_a_disclosure_date_no_later_than_the_reference_time_sets_p(
    when: datetime,
) -> None:
    claims = _claims(VulnerabilityClaims(disclosure_date=when))
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert inputs.public
    assert inputs.proposed_embargo_end is None
    assert not inputs.embargo_eligible


def test_a_past_date_sets_p_even_beside_a_stated_embargo() -> None:
    claims = _claims(VulnerabilityClaims(disclosure_date=_EARLIER))
    inputs = case_inputs_from_claims(
        claims,
        reference_time=_NOW,
        stated=StatedReportFields(proposed_embargo_end=_LATER),
    )
    assert inputs.public
    assert (
        inputs.outcomes["vulnerabilities[0].disclosure_date"]
        is ClaimOutcome.APPLIED
    )


@pytest.mark.parametrize(
    ("key", "x", "a"),
    [("P", True, False), ("A", False, True), ("N", False, False)],
    ids=["poc", "active", "none"],
)
def test_ssvc_exploitation_sets_x_or_a(key: str, x: bool, a: bool) -> None:
    claims = _claims(VulnerabilityClaims(exploitation=key))
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert (inputs.public, inputs.exploit_public, inputs.attacks_observed) == (
        False,
        x,
        a,
    )
    applied = "vulnerabilities[0].exploitation" in inputs.outcomes
    assert applied is (x or a)


def test_an_exploitation_date_sets_a() -> None:
    claims = _claims(
        VulnerabilityClaims(first_known_exploitation_dates=[_EARLIER])
    )
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert inputs.attacks_observed
    assert inputs.outcomes[
        "vulnerabilities[0].first_known_exploitation_dates[0]"
    ] is (ClaimOutcome.APPLIED)


def test_another_category_fills_nothing() -> None:
    claims = _claims(
        VulnerabilityClaims(disclosure_date=_EARLIER, exploitation="A"),
        category="csaf_security_advisory",
    )
    stated = StatedReportFields(name="Report name")
    inputs = case_inputs_from_claims(
        claims, reference_time=_NOW, stated=stated
    )
    assert not inputs.filled_from_document
    assert inputs.name == "Report name"
    assert inputs.summary is None
    assert inputs.embargo_eligible
    assert inputs.outcomes == {}


@pytest.mark.spec("CSAF-02-002")
def test_another_category_makes_no_items_or_references() -> None:
    claims = ReportClaims(
        document_category="csaf_security_advisory",
        references=[ClaimedReference(url="https://example.org/a")],
        vulnerabilities=[VulnerabilityClaims(cve="CVE-2026-0001")],
    )
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert (inputs.proposed_items, inputs.reference_links) == ([], [])
    assert inputs.outcomes == {}


@pytest.mark.spec("CSAF-03-008", "CSAF-03-009")
def test_named_vulnerabilities_and_document_references_are_kept() -> None:
    named = VulnerabilityClaims(
        ids=[ClaimedVulnerabilityId(system_name="GHSA", text="GHSA-x")]
    )
    unnamed = VulnerabilityClaims(title="No identifier")
    reference = ClaimedReference(url="https://example.org/a")
    claims = ReportClaims(
        document_category="csaf_vulnerability_report",
        references=[reference],
        vulnerabilities=[unnamed, named],
    )
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert inputs.proposed_items == [proposed_item_from_claims(named)]
    assert inputs.reference_links == [
        CaseReferenceLink(href="https://example.org/a")
    ]
    assert inputs.outcomes == {
        "references[0]": ClaimOutcome.APPLIED,
        "vulnerabilities[1].ids[0]": ClaimOutcome.APPLIED,
    }


@pytest.mark.spec("CSAF-03-008", "CM-05-008")
def test_a_vulnerability_item_copies_the_identity_fields() -> None:
    vul = VulnerabilityClaims(
        cve="CVE-2026-0001",
        ids=[ClaimedVulnerabilityId(system_name="VU#", text="VU#1")],
        title="Overflow",
        notes=[
            ClaimedNote(
                category=NoteCategory.SUMMARY,
                text="It overflows.",
                audience="all",
            )
        ],
        references=[
            ClaimedReference(url="https://example.org/b", summary="Bulletin")
        ],
    )
    item = vulnerability_item_from_claims(vul, published=_NOW)
    assert item.name == "Overflow"
    assert [(i.system_name, i.identifier) for i in item.ids] == [
        ("CVE", "CVE-2026-0001"),
        ("VU#", "VU#1"),
    ]
    [note] = item.vul_notes
    assert (
        note.category,
        note.content,
        note.name,
        note.intended_audience,
    ) == (
        NoteCategory.SUMMARY,
        "It overflows.",
        None,
        "all",
    )
    [ref] = item.references
    assert not isinstance(ref, str)
    assert (ref.url.href, ref.name) == ("https://example.org/b", "Bulletin")
    assert item.published == ref.published == _NOW


@pytest.mark.spec("CSAF-03-008")
def test_a_vulnerability_with_no_identifier_makes_no_item() -> None:
    with pytest.raises(ValueError, match="no cve and no ids"):
        vulnerability_item_from_claims(
            VulnerabilityClaims(title="Unnamed"), published=_NOW
        )


@pytest.mark.spec("CSAF-03-009")
def test_a_case_reference_takes_the_url_and_summary() -> None:
    ref = case_reference_from_claim(
        ClaimedReference(
            url="https://example.org/c", summary="Write-up", category="self"
        ),
        published=_NOW,
    )
    assert (ref.url.href, ref.url.rel, ref.name) == (
        "https://example.org/c",
        [],
        "Write-up",
    )
    assert (
        case_reference_from_claim(
            ClaimedReference(url="https://example.org/d"), published=_NOW
        ).name
        is None
    )


def test_a_naive_reference_time_is_refused() -> None:
    with pytest.raises(ValueError, match="time zone"):
        case_inputs_from_claims(
            _claims(), reference_time=_NOW.replace(tzinfo=None)
        )


def test_disagreeing_vulnerabilities_name_each_difference() -> None:
    claims = _claims(
        VulnerabilityClaims(disclosure_date=_EARLIER, exploitation="P"),
        VulnerabilityClaims(disclosure_date=_LATER),
    )
    split, _ = claims_signals(claims, reference_time=_NOW, receiver_name=None)
    assert split is not None
    assert split.differs_in == [
        CaseSplitDifference.PUBLIC_STATUS,
        CaseSplitDifference.EXPLOIT_PUBLIC,
        CaseSplitDifference.FUTURE_DISCLOSURE_DATE,
    ]


def test_agreeing_vulnerabilities_raise_no_split_signal() -> None:
    claims = _claims(
        VulnerabilityClaims(disclosure_date=_LATER, exploitation="A"),
        VulnerabilityClaims(
            disclosure_date=_LATER, first_known_exploitation_dates=[_EARLIER]
        ),
    )
    split, _ = claims_signals(claims, reference_time=_NOW, receiver_name=None)
    assert split is None


@pytest.mark.parametrize(
    ("vendors", "receiver", "expected"),
    [
        (("Vendor Inc",), "vendor inc ", None),
        (("Vendor Inc",), "Coordinator", ["Vendor Inc"]),
        (("Vendor Inc", "Other Co"), "Vendor Inc", ["Other Co"]),
        (("Vendor Inc", "Other Co"), None, ["Vendor Inc", "Other Co"]),
        ((), "Vendor Inc", None),
    ],
    ids=["only-self", "one-other", "several", "unnamed-receiver", "none"],
)
def test_candidate_parties_are_the_vendors_other_than_the_receiver(
    vendors: tuple[str, ...], receiver: str | None, expected: list[str] | None
) -> None:
    claims = _claims(vendors=vendors)
    _, parties = claims_signals(
        claims, reference_time=_NOW, receiver_name=receiver
    )
    assert (parties.vendors if parties else None) == expected


def test_no_future_date_is_applied_when_the_document_sets_x() -> None:
    claims = _claims(
        VulnerabilityClaims(disclosure_date=_LATER, exploitation="P")
    )
    inputs = case_inputs_from_claims(claims, reference_time=_NOW)
    assert inputs.proposed_embargo_end is None
    assert not inputs.embargo_eligible
    assert "vulnerabilities[0].disclosure_date" not in inputs.outcomes


def test_a_stated_end_is_not_taken_when_the_document_sets_x() -> None:
    """With X set the case takes no embargo, the stated one included, so the
    document's future date is neither applied nor overridden (EP-04-020)."""
    claims = _claims(
        VulnerabilityClaims(disclosure_date=_LATER, exploitation="P")
    )
    inputs = case_inputs_from_claims(
        claims,
        reference_time=_NOW,
        stated=StatedReportFields(proposed_embargo_end=_LATER),
    )
    assert inputs.proposed_embargo_end is None
    assert not inputs.embargo_eligible
    assert "vulnerabilities[0].disclosure_date" not in inputs.outcomes


@pytest.mark.spec("CSAF-03-008")
def test_a_csaf_entrys_title_arrives_as_the_items_name() -> None:
    vul = VulnerabilityClaims(cve="CVE-2026-0001", title="Overflow")
    item = vulnerability_item_from_claims(vul, published=_NOW)
    assert item.name == "Overflow"
    assert "title" not in item.model_dump(by_alias=True)


@pytest.mark.spec("CSAF-03-008")
def test_a_csaf_entry_with_no_title_makes_an_unnamed_item() -> None:
    vul = VulnerabilityClaims(cve="CVE-2026-0001")
    assert vulnerability_item_from_claims(vul, published=_NOW).name is None


# --- The date-free half and the date step (CP-01-023, CP-01-024) ---


@pytest.mark.spec("CP-01-023")
def test_the_date_free_half_keeps_the_earliest_date_as_stated() -> None:
    """A past date stays a date: the half that judges no date states no P."""
    claims = _claims(
        VulnerabilityClaims(cve="CVE-2026-0001", disclosure_date=_LATER),
        VulnerabilityClaims(cve="CVE-2026-0002", disclosure_date=_EARLIER),
    )
    proposed = proposed_case_inputs_from_claims(claims)
    assert proposed.disclosure_date == _EARLIER
    assert "public" not in ProposedCaseInputs.model_fields
    assert [i.ids[0].identifier for i in proposed.proposed_items] == [
        "CVE-2026-0001",
        "CVE-2026-0002",
    ]


@pytest.mark.spec("CP-01-023", "CSAF-02-003")
def test_the_date_free_half_takes_stated_name_and_x_a() -> None:
    claims = _claims(
        VulnerabilityClaims(cve="CVE-2026-0001", exploitation="P"),
        VulnerabilityClaims(
            cve="CVE-2026-0002", first_known_exploitation_dates=[_EARLIER]
        ),
    )
    proposed = proposed_case_inputs_from_claims(
        claims, stated=StatedReportFields(name="Stated")
    )
    assert proposed.name == "Stated"
    assert proposed.summary == "A crafted file overflows the parser."
    assert (proposed.exploit_public, proposed.attacks_observed) == (
        True,
        True,
    )


@pytest.mark.spec("CSAF-02-002")
def test_the_date_free_half_of_another_category_is_the_stated_values() -> None:
    claims = _claims(
        VulnerabilityClaims(cve="CVE-2026-0001", disclosure_date=_LATER),
        category="csaf_security_advisory",
    )
    proposed = proposed_case_inputs_from_claims(
        claims, stated=StatedReportFields(name="Stated")
    )
    assert proposed == ProposedCaseInputs(name="Stated")


@pytest.mark.spec("CSAF-04-012", "CP-01-023")
def test_the_date_free_half_marks_what_it_used() -> None:
    """The receiver's outcomes: the earliest date is applied, as carried,
    though it has passed; a later one, and a stated name's rival, are not."""
    claims = _claims(
        VulnerabilityClaims(
            cve="CVE-2026-0001", disclosure_date=_LATER, exploitation="P"
        ),
        VulnerabilityClaims(
            title="Unnamed",
            disclosure_date=_EARLIER,
            first_known_exploitation_dates=[_EARLIER],
        ),
    )

    outcomes = proposed_claim_outcomes(
        claims, stated=StatedReportFields(name="Stated")
    )

    assert outcomes == {
        "name": ClaimOutcome.OVERRIDDEN,
        "summary": ClaimOutcome.APPLIED,
        "vulnerabilities[0].cve": ClaimOutcome.APPLIED,
        "vulnerabilities[0].exploitation": ClaimOutcome.APPLIED,
        "vulnerabilities[1].disclosure_date": ClaimOutcome.APPLIED,
        "vulnerabilities[1].first_known_exploitation_dates[0]": (
            ClaimOutcome.APPLIED
        ),
    }


@pytest.mark.spec("CSAF-02-002")
def test_the_date_free_half_of_another_category_marks_nothing() -> None:
    claims = _claims(
        VulnerabilityClaims(cve="CVE-2026-0001", disclosure_date=_LATER),
        category="csaf_security_advisory",
    )
    assert proposed_claim_outcomes(claims) == {}


@pytest.mark.spec("CSAF-03-001", "CP-01-024")
def test_the_date_step_takes_a_future_date_as_the_end() -> None:
    inputs = case_inputs_from_proposal(
        ProposedCaseInputs(disclosure_date=_LATER), reference_time=_NOW
    )
    assert (inputs.public, inputs.proposed_embargo_end) == (False, _LATER)
    assert not inputs.filled_from_document
    assert inputs.outcomes == {}


@pytest.mark.spec("CSAF-03-003", "EP-04-020")
def test_the_date_step_reads_a_date_at_the_instant_as_public() -> None:
    inputs = case_inputs_from_proposal(
        ProposedCaseInputs(disclosure_date=_NOW),
        reference_time=_NOW,
        proposed_embargo_end=_LATER,
    )
    assert inputs.public
    assert inputs.proposed_embargo_end is None


@pytest.mark.spec("CSAF-02-003", "CSAF-03-001")
@pytest.mark.parametrize(
    ("date", "offer_end"), [(_LATER, _SOONER), (_SOONER, _LATER)]
)
def test_the_date_step_lets_the_offer_end_beat_the_date(
    date: datetime, offer_end: datetime
) -> None:
    """The Offer's end wins whether it is earlier or later than the date."""
    inputs = case_inputs_from_proposal(
        ProposedCaseInputs(disclosure_date=date),
        reference_time=_NOW,
        proposed_embargo_end=offer_end,
    )
    assert inputs.proposed_embargo_end == offer_end


@pytest.mark.spec("EP-04-020")
def test_the_date_step_gives_no_end_when_x_or_a_is_stated() -> None:
    for proposed in (
        ProposedCaseInputs(disclosure_date=_LATER, exploit_public=True),
        ProposedCaseInputs(disclosure_date=_LATER, attacks_observed=True),
    ):
        inputs = case_inputs_from_proposal(
            proposed, reference_time=_NOW, proposed_embargo_end=_SOONER
        )
        assert inputs.proposed_embargo_end is None
        assert not inputs.public


def test_the_date_step_refuses_a_naive_reference_time() -> None:
    with pytest.raises(ValueError, match="time zone"):
        case_inputs_from_proposal(
            ProposedCaseInputs(), reference_time=_NOW.replace(tzinfo=None)
        )


@pytest.mark.spec("CSAF-03-009")
def test_a_stated_link_becomes_a_reference_named_by_it() -> None:
    link = CaseReferenceLink(
        href="https://example.org/a", name="Advisory", rel=["related"]
    )
    ref = case_reference_from_link(link, published=_NOW)
    assert ref.name == "Advisory"
    assert ref.url == CaseReferenceLink(
        href="https://example.org/a", rel=["related"]
    )


@pytest.mark.spec("CM-05-029")
def test_a_reference_built_from_a_stated_link_is_private() -> None:
    """A report or proposal states a Link, not whether its resource is
    published, so the reference built from it is private."""
    claimed = case_reference_from_claim(
        ClaimedReference(url="https://example.org/c"), published=_NOW
    )
    stated = case_reference_from_link(
        CaseReferenceLink(href="https://example.org/a"), published=_NOW
    )
    for ref in (claimed, stated):
        assert ref.visibility is CaseReferenceVisibility.PRIVATE


@pytest.mark.spec("CSAF-03-008")
def test_a_stated_item_becomes_an_item_with_its_own_id() -> None:
    item = ProposedVulnerabilityItem(
        name="Overflow",
        reference_links=[CaseReferenceLink(href="https://example.org/a")],
    )
    built = vulnerability_item_from_proposed(item, published=_NOW)
    again = vulnerability_item_from_proposed(item, published=_NOW)
    assert built.name == "Overflow"
    assert built.published == _NOW
    assert built.id_ != again.id_
    assert [
        r.url.href for r in built.references if not isinstance(r, str)
    ] == ["https://example.org/a"]
