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
"""A report's statements about the Case Owner's products, at case creation.

When the Case Owner holds VENDOR, the products the report's CSAF document
names under a vendor branch equal to its ``name`` reach its participant
record, with the reporter's statuses of them (ADR-0220, #6783): through the
``caseInputs`` the receiver converts, or the CASE_MANAGER's own reading when
the proposal states none.  Another vendor's products stay in the report.
"""

import json
import logging
from collections.abc import Iterator, Sequence
from typing import Any

import pytest

from test.core.use_cases.received._csaf_receipt import (
    FINDER,
    RECEIVED_AT,
    VENDOR,
    CaseManager,
    Receipt,
    conversion_outcomes,
    creation_outcomes,
    csaf,
)
from test.support.ledger import ledger_entries
from test.support.signing import resigned
from test.wire.csaf._documents import vulnerability_report_document
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.report_claims import ClaimOutcome
from vultron.core.models.reported_version_range import RewrittenVersionRange
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError

OWNER_NAME = "Example Vendor"
OTHER_NAME = "Other Co"


@pytest.fixture(autouse=True)
def _info_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)


@pytest.fixture
def vendor_roles(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The receiver holds VENDOR, and a CaseActor service is configured."""
    from vultron.config.app import reload_config

    monkeypatch.setenv(
        "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL",
        "http://case-actor:7999/api/v2",
    )
    monkeypatch.setenv("VULTRON_ACTOR__DEFAULT_CASE_ROLES", '["vendor"]')
    reload_config()
    yield
    monkeypatch.undo()
    reload_config()


@pytest.fixture
def coordinator_roles(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The receiver holds no VENDOR role, and a CaseActor is configured."""
    from vultron.config.app import reload_config

    monkeypatch.setenv(
        "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL",
        "http://case-actor:7999/api/v2",
    )
    monkeypatch.setenv("VULTRON_ACTOR__DEFAULT_CASE_ROLES", '["coordinator"]')
    reload_config()
    yield
    monkeypatch.undo()
    reload_config()


def two_vendor_document() -> dict[str, Any]:
    """A report naming the owner's WIDGET-1 and another vendor's OTHER-1.

    The reporter states both affected, and a vendor fix for WIDGET-1.
    """
    data = vulnerability_report_document()
    data["product_tree"]["branches"].append(
        {
            "category": "vendor",
            "name": OTHER_NAME,
            "branches": [
                {
                    "category": "product_name",
                    "name": "Other Gadget",
                    "product": {
                        "name": "Other Co Other Gadget",
                        "product_id": "OTHER-1",
                    },
                }
            ],
        }
    )
    vul = data["vulnerabilities"][0]
    vul["product_status"] = {"known_affected": ["WIDGET-1", "OTHER-1"]}
    vul["remediations"] = [
        {
            "category": "vendor_fix",
            "details": "Update to 2.0.",
            "product_ids": ["WIDGET-1"],
        }
    ]
    return data


def owner_record(
    case: VulnerabilityCase, manager: CaseManager
) -> CaseParticipant:
    record = manager.dl.read(case.actor_participant_index[VENDOR])
    assert isinstance(record, CaseParticipant)
    return record


def assert_owner_holds_widget(manager: CaseManager) -> None:
    case = manager.case()
    record = owner_record(case, manager)
    [product] = record.products
    assert product.name == "Example Vendor Example Widget"
    assert [b.name for b in product.branches] == ["Example Widget"]
    [status] = record.product_statuses
    assert status.attributed_to == FINDER
    assert status.context == case.id_
    assert status.product == product.id_
    assert status.vulnerability_item in [
        str(i if isinstance(i, str) else i.id_)
        for i in case.vulnerability_items
    ]
    assert [str(s) for s in status.product_status] == ["known_affected"]
    assert [r.category.value for r in status.remediations] == ["vendor_fix"]


@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_the_case_owner_record_holds_its_products_and_reporter_statuses() -> (
    None
):
    """The receiver's conversion carries the owner's products and the
    reporter's statuses on ``caseInputs``, and the CASE_MANAGER puts them on
    the owner's record; the other vendor's product stays in the report."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()
    inputs = receipt.proposal_body()["object"]["caseInputs"]
    assert [p["name"] for p in inputs["ownerProducts"]] == [
        "Example Vendor Example Widget"
    ]
    manager = CaseManager()
    result = manager.receive(receipt.proposal_body())

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert_owner_holds_widget(manager)
    case = manager.case()
    for participant_id in case.actor_participant_index.values():
        record = manager.dl.read(participant_id)
        assert isinstance(record, CaseParticipant)
        assert all(p.name != "Other Co Other Gadget" for p in record.products)


@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-014", "CSAF-02-015")
def test_an_invalid_report_identifier_is_left_out_of_the_owner_product() -> (
    None
):
    """A reporter's invalid PURL and non-canonical VERS refuse neither the
    report nor the case (CLP-15-007): the owner's product is built without
    the PURL, with its range rewritten into canonical form beside what the
    reporter wrote, and with the reporter's status."""
    data = two_vendor_document()
    widget_branch = data["product_tree"]["branches"][0]["branches"][0]
    product = widget_branch.pop("product")
    product["product_identification_helper"] = {
        "purls": ["pkg:maven/@1.3.4", "pkg:pypi/example-widget@1.0"]
    }
    widget_branch["branches"] = [
        {
            "category": "product_version_range",
            "name": "vers:pypi/<2.0|>=1.0",
            "product": product,
        }
    ]
    receipt = Receipt(csaf(data), receiver_name=OWNER_NAME)
    receipt.handle()
    manager = CaseManager()
    result = manager.receive(receipt.proposal_body())

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    record = owner_record(manager.case(), manager)
    [held] = record.products
    product_name, version_range = held.branches
    assert product_name.name == "Example Widget"
    assert version_range == RewrittenVersionRange(
        name="vers:pypi/>=1.0|<2.0", as_written="vers:pypi/<2.0|>=1.0"
    )
    helper = held.product_identification_helper
    assert helper is not None
    assert [str(p.root) for p in helper.purls or []] == [
        "pkg:pypi/example-widget@1.0"
    ]
    [status] = record.product_statuses
    assert status.product == held.id_


@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_the_owner_products_ride_on_its_participant_ledger_entry() -> None:
    """The record is born with its products, so the entry that adds it
    carries them, and a replica copies them as it copies the record."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()
    manager = CaseManager()
    manager.receive(receipt.proposal_body())
    record = owner_record(manager.case(), manager)

    [product] = record.products
    [status] = record.product_statuses
    carrying = [
        e
        for e in ledger_entries(manager.dl, manager.case().id_)
        if record.id_ in json.dumps(e.payload_snapshot)
        and product.id_ in json.dumps(e.payload_snapshot)
    ]
    assert carrying, "no ledger entry carries the owner's products"
    assert status.id_ in json.dumps(carrying[0].payload_snapshot)


@pytest.mark.usefixtures("vendor_roles")
def test_the_conversion_logs_the_owner_products_and_statuses_applied(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The owner's product and the reporter's status of it are used, and
    are logged as applied (CSAF-04-012); the other vendor's stays display
    only."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()

    outcomes = conversion_outcomes(caplog)

    assert outcomes["products[0]"] is ClaimOutcome.APPLIED
    assert "products[1]" not in outcomes
    assert outcomes["vulnerabilities[0].product_statuses[0]"] is (
        ClaimOutcome.APPLIED
    )


@pytest.mark.spec("CP-01-025")
@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_the_case_manager_fallback_reading_gives_the_owner_its_products(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A proposal with no ``caseInputs`` is filled from the carried Offer's
    document by the CASE_MANAGER, products and statuses included."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()
    manager = CaseManager()
    result = manager.receive(receipt.proposal_body_without_case_inputs())

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert_owner_holds_widget(manager)
    assert creation_outcomes(caplog) != {}


@pytest.mark.spec("CP-01-025")
@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_the_fallback_reading_gives_an_owner_with_no_profile_no_products() -> (
    None
):
    """A proposal whose ``actor`` is the proposer's id states no name, so
    the CASE_MANAGER's reading finds no vendor name to match."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()

    def id_only(body: dict[str, Any]) -> None:
        body["object"].pop("caseInputs", None)
        body["actor"] = body["actor"]["id"]

    manager = CaseManager()
    result = manager.receive(resigned(receipt.proposal_body(), alter=id_only))

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    record = owner_record(manager.case(), manager)
    assert record.products == []


@pytest.mark.spec("CP-01-024")
@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_case_inputs_without_products_give_the_owner_none() -> None:
    """``caseInputs`` is all or nothing: one that states no products gives
    the owner none, even though the carried document names some."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()

    def strip(body: dict[str, Any]) -> None:
        inputs = body["object"]["caseInputs"]
        inputs.pop("ownerProducts", None)
        for item in inputs.get("proposedItems", []):
            item.pop("reporterStatuses", None)

    manager = CaseManager()
    result = manager.receive(resigned(receipt.proposal_body(), alter=strip))

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    record = owner_record(manager.case(), manager)
    assert record.products == []
    assert record.product_statuses == []


@pytest.mark.parametrize(
    "receiver_name",
    [None, "Someone Else"],
    ids=["no-name", "another-name"],
)
@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_a_vendor_whose_name_the_document_lacks_gets_no_products(
    receiver_name: str | None,
) -> None:
    """Only the vendor branch equal to the owner's own ``name`` is its."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=receiver_name)
    receipt.handle()
    inputs = receipt.proposal_body()["object"]["caseInputs"]
    assert inputs.get("ownerProducts", []) == []

    manager = CaseManager()
    manager.receive(receipt.proposal_body())
    record = owner_record(manager.case(), manager)
    assert record.products == []
    assert record.product_statuses == []


@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_the_vendor_name_matches_without_case_or_edge_spaces() -> None:
    receipt = Receipt(
        csaf(two_vendor_document()), receiver_name="  example VENDOR "
    )
    receipt.handle()
    manager = CaseManager()
    manager.receive(receipt.proposal_body())
    assert_owner_holds_widget(manager)


@pytest.mark.usefixtures("coordinator_roles")
@pytest.mark.spec("CSAF-02-009")
def test_an_owner_without_vendor_gets_no_products() -> None:
    """Only a vendor's record holds products (CM-36-002)."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()
    inputs = receipt.proposal_body()["object"]["caseInputs"]
    assert inputs.get("ownerProducts", []) == []

    manager = CaseManager()
    result = manager.receive(receipt.proposal_body(), at=RECEIVED_AT)
    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert owner_record(manager.case(), manager).products == []


@pytest.mark.spec("CSAF-02-009")
@pytest.mark.usefixtures("vendor_roles")
def test_products_stated_for_an_owner_that_is_no_vendor_are_not_held() -> None:
    """A proposal that states owner products while saying its proposer holds
    no VENDOR role gives the record none: only a vendor's record holds
    products (CM-36-002)."""
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()

    def not_a_vendor(body: dict[str, Any]) -> None:
        body["object"]["proposerCaseRoles"] = ["coordinator"]

    manager = CaseManager()
    result = manager.receive(
        resigned(receipt.proposal_body(), alter=not_a_vendor)
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    record = owner_record(manager.case(), manager)
    assert record.products == []
    assert record.product_statuses == []


@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_an_unreadable_reporter_seats_the_owner_products_without_statuses(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The statuses are the reporter's: with no reporter to name, the
    record is seated with its products and none of the statuses, and the
    gap is logged (ADR-0220)."""
    from vultron.core.behaviors.case.nodes.proposal_participants import (
        AddOwnerParticipantNode,
    )
    from vultron.errors import VultronNotFoundError

    def no_report(self: AddOwnerParticipantNode) -> str | None:
        raise VultronNotFoundError("VulnerabilityReport", "missing")

    monkeypatch.setattr(AddOwnerParticipantNode, "_reporter_id", no_report)
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()
    manager = CaseManager()
    result = manager.receive(receipt.proposal_body())

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    record = owner_record(manager.case(), manager)
    assert [p.name for p in record.products] == [
        "Example Vendor Example Widget"
    ]
    assert record.product_statuses == []
    assert "no reporter for the Case Owner's report statuses" in caplog.text


@pytest.mark.usefixtures("vendor_roles")
@pytest.mark.spec("CSAF-02-009")
def test_a_case_whose_items_differ_from_its_inputs_raises(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Statuses pair with items by position, so a case listing other items
    than the inputs it was built from is an invariant break: the node does
    not pass it over as a missing reporter and seats no record."""
    from vultron.core.behaviors.case.nodes.proposal_participants import (
        AddOwnerParticipantNode,
    )

    original = AddOwnerParticipantNode._report_statements

    def with_an_itemless_case(
        self: AddOwnerParticipantNode,
        case: VulnerabilityCase,
        roles: Sequence[CVDRole],
        reporter: str | None,
    ) -> tuple[list[Product], list[ProductStatus]]:
        itemless = case.model_copy(update={"vulnerability_items": []})
        return original(self, itemless, roles, reporter)

    monkeypatch.setattr(
        AddOwnerParticipantNode, "_report_statements", with_an_itemless_case
    )
    receipt = Receipt(csaf(two_vendor_document()), receiver_name=OWNER_NAME)
    receipt.handle()
    # The case this run built is ours, so the break is internal (#6922).
    with pytest.raises(VultronBTInternalError) as excinfo:
        CaseManager().receive(receipt.proposal_body())

    assert "VultronOwnStateError" in str(excinfo.value)
    assert "lists 0 item(s)" in str(excinfo.value)
    assert "no reporter" not in caplog.text
