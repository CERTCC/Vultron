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
"""Another actor's object is embedded as the act that carried it had it.

The CASE_MANAGER's ``Add`` of a reporter's report, or of an offered item,
carries the object exactly as it sat in the signed ``Offer`` that carried it,
never the stored or parsed copy re-dumped (SIG-01-004, ADR-0222).  Each test
adds a key no vocabulary names to the carried object: the parser sets it
aside, so only the JSON as carried still holds it.
"""

import json
from typing import Any

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from test.support.signing import TEST_PROOF_CREATED
from vultron.adapters.carried_object_index import (
    CarriedObjectLocation,
    location_id,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.product import Product
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.core.services.received_outcome import write_receipt_stub
from vultron.errors import VultronValidationError
from vultron.wire.as2 import signing
from vultron.wire.as2.errors import VultronProofInvalidError
from vultron.wire.as2.factories import (
    object_version,
    offer_product_to_participant_activity,
    offer_vulnerability_item_to_case_activity,
    rm_submit_report_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

STORE_OWNER = "https://manager.example/actors/manager"
_PEER = "https://peer.example/actors/peer"
_CASE = "https://manager.example/cases/c1"
_FOREIGN_KEY = "https://peer.example/ns#note"


def _held_with_extension(
    dl: SqliteDataLayer, sent: as_Activity
) -> dict[str, Any]:
    """Hold *sent* as received, its object carrying an extension key.

    Returns the object as the held body carries it.
    """
    body = delivered_body(sent)
    body["object"][_FOREIGN_KEY] = "kept as its author wrote it"
    dl.create(
        ReceivedActivityRecord(
            activity_id=sent.id_,
            received_body=parse_activity(body).received_evidence_json,
            received_at=ACT_AT,
        )
    )
    return dict(body["object"])


def _object_of(built: tuple[str, str]) -> dict[str, Any]:
    _, sealed = built
    embedded: dict[str, Any] = json.loads(sealed)["object"]
    return embedded


@pytest.mark.spec("SIG-01-004")
def test_a_reporters_report_is_added_as_its_offer_carried_it(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    offer = rm_submit_report_activity(
        report, to=STORE_OWNER, actor=_PEER, at=authored_at()
    )
    carried = _held_with_extension(dl, offer)
    dl.create(report)

    built = adapter.record_report_added_to_case(
        report.id_, _CASE, STORE_OWNER, in_reply_to=offer.id_, at=authored_at()
    )

    assert _object_of(built) == carried


@pytest.mark.spec("SIG-01-004")
def test_without_its_offer_a_report_is_added_as_held(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    """No carrying act is named, so the held copy is all there is."""
    report = make(
        as_VulnerabilityReport, name="Own", attributed_to=STORE_OWNER
    )
    dl.create(report)

    built = adapter.record_report_added_to_case(
        report.id_, _CASE, STORE_OWNER, in_reply_to=None, at=authored_at()
    )

    assert _FOREIGN_KEY not in _object_of(built)


@pytest.mark.spec("SIG-01-004")
def test_an_offered_item_is_added_as_its_offer_carried_it(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    offer = offer_vulnerability_item_to_case_activity(
        make(
            VulnerabilityItem,
            name="Overflow",
            ids=[VulnerabilityItemId.cve("CVE-2026-0003")],
        ),
        target=_CASE,
        actor=_PEER,
        to=[STORE_OWNER],
        at=authored_at(),
    )
    body = delivered_body(offer)
    item = body["object"]["object"]
    item[_FOREIGN_KEY] = "kept as its author wrote it"
    dl.create(
        ReceivedActivityRecord(
            activity_id=offer.id_,
            received_body=parse_activity(body).received_evidence_json,
            received_at=ACT_AT,
        )
    )

    record = adapter.held_offered_content(offer.id_)
    assert isinstance(record, VulnerabilityItem)
    built = adapter.record_vulnerability_item_added(
        record, _CASE, STORE_OWNER, in_reply_to=None, at=authored_at()
    )

    assert _object_of(built) == item


@pytest.mark.spec("SIG-01-004")
def test_an_offered_product_is_added_as_its_offer_carried_it(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    record_id = f"{_CASE}/participants/vendor"
    offer = offer_product_to_participant_activity(
        make(Product, name="Widget 2.4.1"),
        record_id,
        target=_CASE,
        actor=_PEER,
        to=[STORE_OWNER],
        at=authored_at(),
    )
    body = delivered_body(offer)
    product = body["object"]["object"]
    product[_FOREIGN_KEY] = "kept as its author wrote it"
    dl.create(
        ReceivedActivityRecord(
            activity_id=offer.id_,
            received_body=parse_activity(body).received_evidence_json,
            received_at=ACT_AT,
        )
    )

    record = adapter.held_offered_content(offer.id_)
    assert isinstance(record, Product)
    built = adapter.record_product_added(
        record,
        record_id,
        _CASE,
        STORE_OWNER,
        in_reply_to=None,
        at=authored_at(),
    )

    assert _object_of(built) == product


@pytest.mark.spec("SIG-01-004")
def test_a_decoy_in_the_offer_is_never_added(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    """An extension key holding an object with the report's id, which the
    parser set aside, is never what the CASE_MANAGER signs and sends."""
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    offer = rm_submit_report_activity(
        report, to=STORE_OWNER, actor=_PEER, at=authored_at()
    )
    body = delivered_body(offer)
    decoy = {**body["object"], "content": "never validated", "actor": _PEER}
    body = {_FOREIGN_KEY: decoy, **body}
    dl.create(
        ReceivedActivityRecord(
            activity_id=offer.id_,
            received_body=parse_activity(body).received_evidence_json,
            received_at=ACT_AT,
        )
    )
    dl.create(report)

    built = adapter.record_report_added_to_case(
        report.id_, _CASE, STORE_OWNER, in_reply_to=offer.id_, at=authored_at()
    )

    assert _object_of(built) == body["object"]


@pytest.mark.spec("SIG-01-004")
@pytest.mark.spec("MV-11-003")
@pytest.mark.parametrize(
    "answer", ["accept_case_proposal", "reject_case_proposal"]
)
def test_a_proposal_with_an_extension_key_is_answered_as_carried(
    adapter: TriggerActivityAdapter, answer: str
) -> None:
    """The parser admitted the proposal's extension key, so the answer does
    too: it is set aside for validation and kept in the JSON embedded."""
    proposal = make(
        as_CaseProposal,
        attributed_to=_PEER,
        object_=make(as_VulnerabilityReport, attributed_to=_PEER),
        target=STORE_OWNER,
    )
    carried = proposal.model_dump(
        mode="json", by_alias=True, serialize_as_any=True, exclude_none=True
    )
    carried[_FOREIGN_KEY] = "kept as its author wrote it"

    built = getattr(adapter, answer)(
        STORE_OWNER,
        carried,
        to=[_PEER],
        in_reply_to=f"{_PEER}/creates/proposal",
        at=authored_at(),
    )

    assert _object_of(built) == carried


# ---------------------------------------------------------------------------
# The carried-object index (SIG-01-006): a stored copy of another author's
# object is embedded as the message that carried this version holds it.
# ---------------------------------------------------------------------------


def _reporters_key() -> str:
    return signing.seeded_signing_key(_PEER).public_key_multibase


def _held_offer_of(
    dl: SqliteDataLayer, report: as_VulnerabilityReport
) -> as_Activity:
    """The reporter's signed ``Offer`` of *report*, held as received."""
    offer = rm_submit_report_activity(
        report, to=STORE_OWNER, actor=_PEER, at=authored_at()
    )
    dl.create(
        ReceivedActivityRecord(
            activity_id=offer.id_,
            received_body=parse_activity(
                delivered_body(offer)
            ).received_evidence_json,
            received_at=ACT_AT,
            stage=ReceivedStage.HELD,
        )
    )
    return offer


def _announced_report(
    adapter: TriggerActivityAdapter,
    dl: SqliteDataLayer,
    report: as_VulnerabilityReport,
) -> dict[str, Any]:
    """The report the CASE_MANAGER's sealed case snapshot carries."""
    dl.create(report)
    dl.create(
        make(
            as_VulnerabilityCase,
            id_=_CASE,
            name="Case",
            attributed_to=STORE_OWNER,
            vulnerability_reports=[str(report.id_)],
        )
    )
    activity_id = adapter.announce_vulnerability_case(
        case_id=_CASE,
        actor=STORE_OWNER,
        context_id=_CASE,
        to=[_PEER],
        in_reply_to=None,
        at=authored_at(),
    )
    body = read_sealed_body_dict(dl, activity_id)
    assert body is not None
    [embedded] = body["object"]["vulnerabilityReports"]
    assert isinstance(embedded, dict)
    return embedded


def _row_of(
    dl: SqliteDataLayer, report: as_VulnerabilityReport
) -> CarriedObjectLocation:
    row = dl.read(location_id(report.id_, object_version(report)))
    assert isinstance(row, CarriedObjectLocation)
    return row


def _stub(dl: SqliteDataLayer, offer: as_Activity) -> None:
    write_receipt_stub(
        dl,
        offer.id_,
        sender_id=_PEER,
        reason="refused for the test",
        received_at=ACT_AT,
    )
    stub = dl.read(ReceivedActivityRecord.build_id(offer.id_))
    assert isinstance(stub, ReceivedActivityRecord)
    assert not stub.received_body


@pytest.mark.spec("SIG-01-006")
def test_a_received_signed_report_is_indexed_with_its_body(
    dl: SqliteDataLayer,
) -> None:
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    offer = _held_offer_of(dl, report)

    row = dl.read(location_id(report.id_, object_version(report)))

    assert isinstance(row, CarriedObjectLocation)
    assert (row.message_id, row.slot) == (offer.id_, ["object"])


@pytest.mark.spec("SIG-01-006")
@pytest.mark.spec("SIG-01-004")
def test_a_case_snapshot_embeds_the_report_as_its_reporter_signed_it(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    """The CASE_MANAGER's case names the report by id; the snapshot it sends
    carries the report exactly as the reporter signed it, and the reporter's
    key verifies it apart from the activity."""
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    _held_offer_of(dl, report)

    embedded = _announced_report(adapter, dl, report)

    assert embedded["proof"]["verificationMethod"] == signing.key_id_for(_PEER)
    signing.verify(embedded, _reporters_key())
    forged = {**embedded, "content": "not what the reporter wrote"}
    with pytest.raises(VultronProofInvalidError):
        signing.verify(forged, _reporters_key())


@pytest.mark.spec("SIG-01-006")
def test_the_first_live_carrier_keeps_its_row(dl: SqliteDataLayer) -> None:
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    first = _held_offer_of(dl, report)
    _held_offer_of(dl, report)

    assert _row_of(dl, report).message_id == first.id_


@pytest.mark.spec("SIG-01-006")
def test_a_row_naming_a_stub_is_replaced_by_the_next_carrier(
    dl: SqliteDataLayer,
) -> None:
    """A refused delivery keeps no body, so the next message that carries
    the same version names it."""
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    first = _held_offer_of(dl, report)
    _stub(dl, first)

    second = _held_offer_of(dl, report)

    assert _row_of(dl, report).message_id == second.id_


@pytest.mark.spec("SIG-01-006")
def test_an_unindexed_report_is_embedded_without_a_proof(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    """No held body carries the report as signed, so it goes out as stored,
    and a receiver refuses it (SIG-03-006)."""
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)

    assert "proof" not in _announced_report(adapter, dl, report)


@pytest.mark.spec("SIG-01-006")
def test_a_report_whose_carrier_is_a_stub_is_embedded_without_a_proof(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    _stub(dl, _held_offer_of(dl, report))

    assert "proof" not in _announced_report(adapter, dl, report)


@pytest.mark.spec("SIG-01-006")
def test_a_row_is_read_only_from_the_record_kind_it_names(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    """A row naming a sealed body is not answered by a received record
    with the same message id."""
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    _held_offer_of(dl, report)
    dl.save(_row_of(dl, report).model_copy(update={"source": "sealed"}))

    assert "proof" not in _announced_report(adapter, dl, report)


@pytest.mark.spec("SIG-01-004")
def test_a_slot_holding_another_version_is_refused_at_the_seal(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    _held_offer_of(dl, report)
    dl.save(_row_of(dl, report).model_copy(update={"slot": ["actor"]}))

    with pytest.raises(VultronValidationError, match="does not hold"):
        _announced_report(adapter, dl, report)


@pytest.mark.spec("SIG-01-004")
def test_a_copy_its_author_did_not_sign_is_refused_at_the_seal(
    adapter: TriggerActivityAdapter, dl: SqliteDataLayer
) -> None:
    """A row naming a copy of the report signed by another actor never puts
    that copy in an outbound body."""
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    offer = rm_submit_report_activity(
        report, to=STORE_OWNER, actor=_PEER, at=authored_at()
    )
    body = delivered_body(offer)
    unsigned = {k: v for k, v in body["object"].items() if k != "proof"}
    body["object"] = signing.sign(
        unsigned,
        signing.seeded_signing_key(STORE_OWNER),
        created=TEST_PROOF_CREATED,
    )
    dl.create(
        ReceivedActivityRecord(
            activity_id=offer.id_,
            received_body=json.dumps(body),
            received_at=ACT_AT,
        )
    )
    version = object_version(report)
    assert dl.read(location_id(report.id_, version)) is None
    dl.save(
        CarriedObjectLocation(
            id_=location_id(report.id_, version),
            object_id=report.id_,
            version=version,
            message_id=offer.id_,
            slot=["object"],
            source="received",
        )
    )

    with pytest.raises(VultronValidationError, match="not signed by"):
        _announced_report(adapter, dl, report)


@pytest.mark.spec("SIG-01-006")
def test_a_body_saved_with_others_is_indexed_in_that_save(
    dl: SqliteDataLayer,
) -> None:
    report = make(as_VulnerabilityReport, name="Report", attributed_to=_PEER)
    offer = rm_submit_report_activity(
        report, to=STORE_OWNER, actor=_PEER, at=authored_at()
    )
    record = ReceivedActivityRecord(
        activity_id=offer.id_,
        received_body=json.dumps(delivered_body(offer)),
        received_at=ACT_AT,
    )

    dl.save_many([report, record])

    assert _row_of(dl, report).message_id == offer.id_
