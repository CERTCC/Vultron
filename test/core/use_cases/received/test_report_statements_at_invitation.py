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
"""A report's statements about a vendor invited later reach its record.

The Case Owner's trigger reads the original report again for the vendor
names the operator gives (CSAF-02-008), carries the invitee's products and
the reporter's statuses of them on its Invite (CM-17-007), and the
CASE_MANAGER checks them and puts them on the record its stub Invite seats
(CM-11-006), reading no document itself (ADR-0220, #6783).
"""

import logging
from collections.abc import Iterator
from typing import Any

import pytest

from test.core.use_cases.received._csaf_receipt import (
    FINDER,
    RECEIVED_AT,
    VENDOR,
    CaseManager,
    Receipt,
    csaf,
)
from test.core.use_cases.received.test_report_statements_at_case_creation import (
    OTHER_NAME,
    OWNER_NAME,
    two_vendor_document,
)
from test.support.act_clock import clock_at
from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.received import received_event
from test.support.trigger_results import activity_of
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models._helpers import authored_times
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.actor import InviteActorToCaseReceivedEvent
from vultron.core.models.events.case import CreateCaseReceivedEvent
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.report_statements import ReportStatements
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.services.case_content import listed_item
from vultron.core.services.report_statements import invitee_report_statements
from vultron.core.use_cases.received.actor.invite import (
    InviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.case.create import (
    CreateCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.actor import SvcInviteActorToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

INVITEE = "https://other.example.org/actors/other"


@pytest.fixture(autouse=True)
def _info_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)


@pytest.fixture(autouse=True)
def vendor_roles(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The report receiver holds VENDOR; a CaseActor service is configured."""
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


class Invitation:
    """A case from a two-vendor report, then the owner inviting Other Co."""

    def __init__(self) -> None:
        self.receipt = Receipt(
            csaf(two_vendor_document()), receiver_name=OWNER_NAME
        )
        self.receipt.handle()
        self.manager = CaseManager()
        result = self.manager.receive(self.receipt.proposal_body())
        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        self.case_id = self.manager.case().id_
        self._seed_owner_replica()
        # An invitation preview shows a summary (MV-10-001, CM-17-020).
        for dl in (self.receipt.dl, self.manager.dl):
            case = dl.read(self.case_id)
            assert isinstance(case, VulnerabilityCase)
            case.stub_summary = "A widget overflow"
            dl.save(case)
        invitee = make(VultronOrganization, id_=INVITEE, name=OTHER_NAME)
        self.receipt.dl.save(invitee)
        self.manager.dl.save(invitee)

    def _seed_owner_replica(self) -> None:
        """The owner's replica of the case, from the CASE_MANAGER's Create."""
        event = received_event(
            parse_activity(self.manager.case_create_body()),
            receiving_actor_id=VENDOR,
        )
        assert isinstance(event, CreateCaseReceivedEvent)
        with clock_at(RECEIVED_AT):
            result = run_in_act(
                CreateCaseReceivedUseCase(
                    self.receipt.dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(self.receipt.dl),
                    **use_case_ports(self.receipt.dl),
                ),
                at=RECEIVED_AT,
            )
        assert result.disposition is HandlerDisposition.APPLIED, result.reason

    def trigger(
        self,
        names: list[str],
        roles: list[CVDRole] | None = None,
        *,
        by_case_manager: bool = False,
    ) -> dict[str, Any]:
        """Run the owner's (or the CASE_MANAGER's) invite trigger; return
        the Invite it sent."""
        dl = self.manager.dl if by_case_manager else self.receipt.dl
        request = InviteActorToCaseTriggerRequest(
            actor_id=self.manager.actor_id if by_case_manager else VENDOR,
            case_id=self.case_id,
            invitee_id=INVITEE,
            roles=roles if roles is not None else [CVDRole.VENDOR],
            csaf_vendor_names=names,
            claims_readings=self.receipt.readings() if names else [],
        )
        result = run_in_act(
            SvcInviteActorToCaseUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )
        return activity_of(result)

    def deliver(self, activity_id: str) -> HandlerResult:
        """Handle the owner's Invite *activity_id* on the CASE_MANAGER."""
        invite = self.receipt.dl.read(activity_id)
        assert isinstance(invite, as_Activity)
        event = received_event(
            invite,
            at=self.manager.dl,
            receiving_actor_id=self.manager.actor_id,
        )
        assert isinstance(event, InviteActorToCaseReceivedEvent)
        dl = self.manager.dl
        return run_in_act(
            InviteActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

    def case(self) -> VulnerabilityCase:
        case = self.manager.dl.read(self.case_id)
        assert isinstance(case, VulnerabilityCase)
        return case

    def invitee_record(self) -> CaseParticipant:
        record = self.manager.dl.read(
            self.case().actor_participant_index[INVITEE]
        )
        assert isinstance(record, CaseParticipant)
        return record


@pytest.mark.spec("CSAF-02-008")
@pytest.mark.spec("CSAF-02-010")
@pytest.mark.spec("CSAF-02-011")
@pytest.mark.spec("CSAF-02-013")
def test_a_vendor_invited_later_gets_the_reporter_statuses() -> None:
    """The second vendor of a two-vendor report, invited after the case is
    created, holds its product and the reporter's status of it."""
    invitation = Invitation()

    sent = invitation.trigger([OTHER_NAME])
    statements = sent["reportStatements"]
    assert [p["name"] for p in statements["inviteeProducts"]] == [
        "Other Co Other Gadget"
    ]
    result = invitation.deliver(sent["id"])

    assert result.disposition.value == "applied", result
    record = invitation.invitee_record()
    [product] = record.products
    assert product.name == "Other Co Other Gadget"
    [status] = record.product_statuses
    assert status.attributed_to == FINDER
    assert status.product == product.id_
    assert status.context == invitation.case_id
    assert [str(s) for s in status.product_status] == ["known_affected"]
    assert status.remediations == []


@pytest.mark.spec("CSAF-02-012")
def test_an_invite_naming_no_vendor_gives_the_invitee_no_products() -> None:
    """An Invite that carries no statements gives the invitee none; the
    CASE_MANAGER does not read the report for it (#6783)."""
    invitation = Invitation()

    sent = invitation.trigger([])
    assert "reportStatements" not in sent
    result = invitation.deliver(sent["id"])

    assert result.disposition.value == "applied", result
    record = invitation.invitee_record()
    assert record.products == []
    assert record.product_statuses == []


@pytest.mark.spec("CSAF-02-010")
def test_the_trigger_refuses_a_vendor_name_the_report_lacks() -> None:
    invitation = Invitation()

    with pytest.raises(VultronValidationError, match="names no product"):
        invitation.trigger(["Nobody Inc"])


@pytest.mark.spec("CSAF-02-011")
def test_the_trigger_refuses_statements_for_an_invitee_not_a_vendor() -> None:
    """Only a vendor's record holds products (CM-36-002)."""
    invitation = Invitation()

    with pytest.raises(VultronValidationError, match="CM-36-002"):
        invitation.trigger([OTHER_NAME], roles=[CVDRole.DEPLOYER])


def _forged(
    invitation: Invitation,
    products: list[Product] | None = None,
    roles: list[str] | None = None,
    **status_changes: Any,
) -> str:
    """An owner's Invite whose statements the trigger would refuse.

    Built from what the report states about Other Co, then altered, and
    sent with the factory: the CASE_MANAGER judges what arrives, not what
    the trigger allows.
    """
    case = invitation.case()
    items = [
        item
        for ref in case.vulnerability_items
        if (
            item := listed_item(
                invitation.manager.dl,
                case,
                ref if isinstance(ref, str) else ref.id_,
            )
        )
        is not None
    ]
    statements = invitee_report_statements(
        invitation.receipt.reading().claims,
        [OTHER_NAME],
        items=items,
        reporter_id=FINDER,
        case_id=invitation.case_id,
        at=RECEIVED_AT,
    )
    assert statements is not None
    [status] = statements.reporter_statuses
    forged = ReportStatements(
        invitee_products=products or statements.invitee_products,
        reporter_statuses=[
            ProductStatus.model_validate(
                status.model_dump(by_alias=True)
                | {"product": (products or statements.invitee_products)[0].id_}
                | status_changes
            )
        ],
    )
    dl = invitation.receipt.dl
    activity_id, _ = TriggerActivityAdapter(dl).invite_actor_to_case(
        invitee_id=INVITEE,
        case_id=invitation.case_id,
        actor=VENDOR,
        to=[invitation.manager.actor_id],
        roles=roles or ["vendor"],
        report_statements=forged,
        at=RECEIVED_AT,
    )
    return activity_id


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_a_status_not_authored_by_the_reporter() -> (
    None
):
    """The statements are the reporter's, so a status naming another
    author is refused, whole, and the invitee gets no record (RSH-09)."""
    invitation = Invitation()
    activity_id = _forged(invitation, attributedTo=VENDOR)

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "original report" in str(result.reason)
    assert VENDOR in str(result.reason)
    assert INVITEE not in invitation.case().actor_participant_index


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_a_status_of_an_item_it_lacks() -> None:
    invitation = Invitation()
    activity_id = _forged(
        invitation, vulnerabilityItem="https://example.org/items/none"
    )

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "holds no vulnerability item" in str(result.reason)


@pytest.mark.spec("CSAF-02-010")
def test_the_trigger_refuses_vendor_names_with_no_csaf_reading() -> None:
    """A vendor name needs the original report's CSAF document to read."""
    invitation = Invitation()
    dl = invitation.receipt.dl
    request = InviteActorToCaseTriggerRequest(
        actor_id=VENDOR,
        case_id=invitation.case_id,
        invitee_id=INVITEE,
        roles=[CVDRole.VENDOR],
        csaf_vendor_names=[OTHER_NAME],
        claims_readings=[],
    )

    with pytest.raises(VultronValidationError, match="carries no CSAF"):
        run_in_act(
            SvcInviteActorToCaseUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_a_product_the_case_already_holds() -> None:
    """A carried product is new: one with a held product's id is refused."""
    invitation = Invitation()
    owner = invitation.manager.dl.read(
        invitation.case().actor_participant_index[VENDOR]
    )
    assert isinstance(owner, CaseParticipant)
    activity_id = _forged(invitation, products=list(owner.products))

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "already holds a product" in str(result.reason)


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_a_combination_of_products_not_carried() -> (
    None
):
    """A combined product names only products carried with it (CM-36-006)."""
    invitation = Invitation()
    combined = Product.model_validate(
        {
            "name": "Gadget on someone's platform",
            "beginning_product_reference": "https://example.org/products/a",
            "subpaths": [
                {
                    "category": "installed_on",
                    "next_product_reference": "https://example.org/products/b",
                }
            ],
            **authored_times(RECEIVED_AT),
        }
    )
    activity_id = _forged(invitation, products=[combined])

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "CM-36-006" in str(result.reason)


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_statements_for_an_invitee_not_a_vendor() -> (
    None
):
    """Only a vendor's record holds products (CM-36-002); the refusal names
    every other failed check too (RSH-09-011)."""
    invitation = Invitation()
    activity_id = _forged(invitation, roles=["deployer"], attributedTo=VENDOR)

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "CM-36-002" in str(result.reason)
    assert "original report" in str(result.reason)
    assert INVITEE not in invitation.case().actor_participant_index


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_a_status_of_another_case() -> None:
    invitation = Invitation()
    activity_id = _forged(
        invitation, context="https://example.org/cases/other"
    )

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "names case 'https://example.org/cases/other'" in str(result.reason)


@pytest.mark.spec("CSAF-02-011")
def test_the_case_manager_refuses_products_that_combine_each_other() -> None:
    """A combined product never reaches itself through its parts
    (CM-36-004), among the products an Invite carries as among held ones."""
    invitation = Invitation()

    def combined(id_: str, beginning: str) -> Product:
        return Product.model_validate(
            {
                "id": id_,
                "name": f"Combination {id_}",
                "beginning_product_reference": beginning,
                "subpaths": [
                    {
                        "category": "installed_on",
                        "next_product_reference": "https://example.org/p/c",
                    }
                ],
                **authored_times(RECEIVED_AT),
            }
        )

    plain = make(Product, id_="https://example.org/p/c", name="Platform")
    first = combined("https://example.org/p/a", "https://example.org/p/b")
    second = combined("https://example.org/p/b", "https://example.org/p/a")
    activity_id = _forged(invitation, products=[plain, first, second])

    result = invitation.deliver(activity_id)

    assert result.disposition.value == "refused", result
    assert "reaches itself" in str(result.reason)


@pytest.mark.spec("CSAF-02-013")
def test_a_re_invite_keeps_the_record_it_seated() -> None:
    """A re-invite sends a new stub Invite on the record as it is
    (CM-11-015), so the statements it carries add nothing."""
    invitation = Invitation()
    first = invitation.trigger([OTHER_NAME])
    assert invitation.deliver(first["id"]).disposition.value == "applied"
    seated = invitation.invitee_record()

    again = invitation.trigger([OTHER_NAME])
    result = invitation.deliver(again["id"])

    assert result.disposition.value == "applied", result
    record = invitation.invitee_record()
    assert record.products == seated.products
    assert record.product_statuses == seated.product_statuses


@pytest.mark.spec("CSAF-02-013")
def test_a_case_manager_invite_seats_the_invitee_with_its_statements() -> None:
    """An Owner that is the CASE_MANAGER seats the invitee itself, with
    what the original report states about it (CM-11-006)."""
    invitation = Invitation()
    dl = invitation.manager.dl
    manager_record = dl.read(
        invitation.case().actor_participant_index[invitation.manager.actor_id]
    )
    assert isinstance(manager_record, CaseParticipant)
    manager_record.case_roles = [CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER]
    dl.save(manager_record)

    invitation.trigger([OTHER_NAME], by_case_manager=True)

    record = invitation.invitee_record()
    [product] = record.products
    assert product.name == "Other Co Other Gadget"
    [status] = record.product_statuses
    assert status.attributed_to == FINDER
    assert status.product == product.id_


@pytest.mark.spec("CSAF-02-010")
def test_the_trigger_refuses_vendor_names_when_the_report_names_no_sender() -> (
    None
):
    """The statuses are the reporter's, so a report that names no sender
    gives the Invite none to carry, and the trigger refuses the names."""
    from vultron.core.models.report import VulnerabilityReport
    from vultron.core.services.report_statements import original_report

    invitation = Invitation()
    dl = invitation.receipt.dl
    case = dl.read(invitation.case_id)
    assert isinstance(case, VulnerabilityCase)
    report = original_report(dl, case)
    assert isinstance(report, VulnerabilityReport)
    dl.save(report.model_copy(update={"attributed_to": None}))

    with pytest.raises(VultronValidationError, match="names no sender"):
        invitation.trigger([OTHER_NAME])
