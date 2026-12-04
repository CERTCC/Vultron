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
"""A received report's CSAF attachment is checked, read and logged, never refused.

Receive-path tests for CSAF-01-003, CSAF-02-005, CSAF-02-006, CSAF-04-001 to
CSAF-04-003, CSAF-04-011 and CSAF-04-014: an ``Offer(VulnerabilityReport)`` is
built with the factory, delivered through the parser and extractor as the
inbox delivers it, and handled by ``SubmitReportReceivedUseCase`` in the
receiver's own store.  Nothing stores what a document claimed, so a test reads
the receipt's INFO log, or reads the stored report's attachment again.
"""

import json
import logging

import pytest
from pydantic import JsonValue

from test.core.use_cases.received._csaf_receipt import (
    CSAF_ID,
    FINDER,
    OTHER_ID,
    REPORT_ID,
    Receipt,
    csaf,
    document,
    logged,
    schema_invalid,
)
from test.support.objects import make
from test.wire.csaf._documents import (
    minimal_csaf_document,
    vulnerability_report_document,
)
from vultron.adapters.driven.datalayer_sqlite import fresh_memory_url
from vultron.config.actor import ActorConfig
from vultron.core.models.attached_document import (
    AttachedDocument,
    AttachedImage,
)
from vultron.core.models.report_claims import SchemaVerdict, claim_text
from vultron.core.models.use_case_result import (
    HandlerDisposition,
)

pytestmark = pytest.mark.usefixtures("case_actor_service_url")

_NODE = "LogReportClaimsNode"


def _verdict_logs(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The one summary line receipt logs for each document it read."""
    return [
        m for m in logged(caplog, _NODE, "(CSAF-04-011)") if " read the " in m
    ]


@pytest.mark.spec("CSAF-01-003")
def test_only_the_csaf_attachment_is_recognized_as_csaf(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt(
        document(json.dumps({"title": "not CSAF"}), OTHER_ID),
        csaf(vulnerability_report_document()),
    )

    with caplog.at_level(logging.INFO):
        receipt.handle()

    [summary] = _verdict_logs(caplog)
    assert f"CSAF 2.1 document '{CSAF_ID}'" in summary
    assert OTHER_ID not in "\n".join(logged(caplog, _NODE, ""))


def test_a_report_without_csaf_logs_no_claims(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt()

    with caplog.at_level(logging.INFO):
        receipt.handle()

    assert logged(caplog, _NODE, "") == []


@pytest.mark.spec("CSAF-04-001", "CSAF-04-011")
@pytest.mark.parametrize(
    ("data", "verdict", "errors"),
    [
        (vulnerability_report_document(), SchemaVerdict.SCHEMA_VALID, []),
        (
            schema_invalid(),
            SchemaVerdict.SCHEMA_INVALID,
            ["$.document.tracking.status"],
        ),
    ],
    ids=["schema-valid", "schema-invalid"],
)
def test_receipt_logs_the_schema_verdict_and_its_errors(
    caplog: pytest.LogCaptureFixture,
    data: dict[str, JsonValue],
    verdict: SchemaVerdict,
    errors: list[str],
) -> None:
    receipt = Receipt(csaf(data))

    with caplog.at_level(logging.INFO):
        receipt.handle()

    [summary] = _verdict_logs(caplog)
    assert f": {verdict.value} with {len(errors)} schema error(s)" in summary
    error_logs = [m for m in logged(caplog, _NODE, "schema error at")]
    assert [m.split("'")[1] for m in error_logs] == errors
    for message in [summary, *error_logs]:
        assert receipt.event.activity_id in message
        assert FINDER in message


@pytest.mark.spec("CSAF-04-011")
def test_receipt_logs_each_value_read(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A receiver that proposes no case still logs every value it read."""
    receipt = Receipt(csaf(vulnerability_report_document()))

    with caplog.at_level(logging.INFO):
        receipt.handle(actor_config=ActorConfig(auto_create_case=False))

    values = receipt.reading().claims.stated_values()
    assert "name" in values
    assert "vulnerabilities[0].disclosure_date" in values
    value_logs = [
        m for m in logged(caplog, _NODE, "(CSAF-04-011)") if ": read '" in m
    ]
    assert len(value_logs) == len(values)
    for (path, value), message in zip(values.items(), value_logs, strict=True):
        assert f"read '{path}' = {claim_text(value)}" in message
        assert receipt.event.activity_id in message
        assert FINDER in message


@pytest.mark.spec("CSAF-04-002")
def test_the_logged_verdict_is_only_ever_schema_valid_or_schema_invalid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    for index, data in enumerate(
        (vulnerability_report_document(), schema_invalid())
    ):
        # One store per actor, so each receipt is of a report of its own.
        with caplog.at_level(logging.INFO):
            Receipt(csaf(data), report_id=f"{REPORT_ID}-{index}").handle()

    verdicts = {
        m.split(": ")[2].split(" with ")[0] for m in _verdict_logs(caplog)
    }
    assert verdicts == {"schema-valid", "schema-invalid"}
    assert not any(" valid CSAF" in m for m in logged(caplog, _NODE, ""))


@pytest.mark.spec("CSAF-02-006")
@pytest.mark.parametrize(
    "attachment",
    [
        csaf(schema_invalid()),
        document('{"$schema": "https://docs.oasis-open.org/csaf/csaf/v2.1/'),
        csaf({**minimal_csaf_document(), "document": "not an object"}),
    ],
    ids=["schema-invalid", "not-json", "unreadable-document"],
)
def test_a_broken_csaf_attachment_never_refuses_the_report(
    attachment: AttachedDocument,
) -> None:
    receipt = Receipt(attachment)

    result = receipt.handle()

    assert result.disposition is HandlerDisposition.APPLIED
    assert receipt.stored_report().attachment == [attachment]
    assert receipt.sent_bodies(), "the receiver still proposes the case"


@pytest.mark.spec("CSAF-04-003")
def test_a_schema_invalid_document_is_read_field_by_field_and_logs_each_skip(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = vulnerability_report_document()
    data["vulnerabilities"][0]["disclosure_date"] = "next Tuesday"
    receipt = Receipt(csaf(data))

    with caplog.at_level(logging.INFO):
        result = receipt.handle()

    assert result.disposition is HandlerDisposition.APPLIED
    reading = receipt.reading()
    assert reading.schema_verdict is SchemaVerdict.SCHEMA_INVALID
    [claimed] = reading.claims.vulnerabilities
    assert claimed.disclosure_date is None
    assert claimed.exploitation == "P"
    [skip] = [
        m
        for m in logged(caplog, _NODE, "(CSAF-04-003)")
        if "'$.vulnerabilities[0].disclosure_date'" in m
    ]
    assert receipt.event.activity_id in skip
    assert FINDER in skip
    assert logged(
        caplog, _NODE, "read 'vulnerabilities[0].exploitation' = \"P\""
    )


@pytest.mark.spec("CSAF-02-005")
def test_an_omitted_field_with_a_schema_default_is_not_read(
    caplog: pytest.LogCaptureFixture,
) -> None:
    receipt = Receipt(csaf(vulnerability_report_document()))

    with caplog.at_level(logging.INFO):
        receipt.handle()

    [reference] = receipt.reading().claims.references
    assert reference.category is None
    [logged_reference] = logged(caplog, _NODE, "read 'references[0]'")
    assert '"category"' not in logged_reference
    assert "external" not in "\n".join(logged(caplog, _NODE, ""))


@pytest.mark.spec("CSAF-04-014")
def test_receipt_stores_nothing_beside_the_report() -> None:
    """A CSAF attachment adds no stored object to what its receipt keeps."""
    attachment = csaf(vulnerability_report_document())
    with_csaf = Receipt(attachment, store_url=fresh_memory_url("with-csaf"))
    without = Receipt(store_url=fresh_memory_url("without-csaf"))

    with_csaf.handle()
    without.handle()

    assert with_csaf.dl.count_all() == without.dl.count_all()
    assert with_csaf.stored_report().attachment == [attachment]


def test_a_resent_offer_logs_its_claims_again_and_stores_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Handled again, the Offer is read and logged again: a log keeps no
    state, so a resend can leave nothing behind to disagree with."""
    receipt = Receipt(csaf(vulnerability_report_document()))
    receipt.handle()
    stored = receipt.dl.count_all()
    # Under --log-level=INFO the first receipt's lines are captured too.
    caplog.clear()

    with caplog.at_level(logging.INFO):
        receipt.handle()

    assert receipt.dl.count_all() == stored
    assert len(_verdict_logs(caplog)) == 1


def test_two_documents_sharing_an_id_are_each_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    other = vulnerability_report_document()
    other["document"]["title"] = "A second advisory"
    receipt = Receipt(csaf(vulnerability_report_document()), csaf(other))

    with caplog.at_level(logging.INFO):
        receipt.handle()

    assert len(_verdict_logs(caplog)) == 2
    names = logged(caplog, _NODE, "read 'name'")
    assert len(names) == 2
    assert '"A second advisory"' in names[1]
    assert '"Buffer overflow in Example Widget"' in names[0]


def test_an_image_beside_the_csaf_document_is_kept_and_not_read() -> None:
    image = make(
        AttachedImage, id_=OTHER_ID, url="https://finder.example.org/shot.png"
    )
    receipt = Receipt(image, csaf(vulnerability_report_document()))

    result = receipt.handle()

    assert result.disposition is HandlerDisposition.APPLIED
    assert [r.document_id for r in receipt.readings()] == [CSAF_ID]
    stored = receipt.stored_report().attachment
    assert stored is not None
    assert type(stored[0]) is AttachedImage


@pytest.mark.spec("CSAF-02-006")
@pytest.mark.parametrize(
    "other",
    [
        {
            "type": "Note",
            "published": "2026-01-01T00:00:00+00:00",
            "id": OTHER_ID,
            "content": "Steps to reproduce.",
        },
        {"type": "Link", "href": "https://finder.example.org/advisory"},
        "https://finder.example.org/advisory",
    ],
    ids=["note", "link", "bare-uri"],
)
def test_an_attachment_that_is_no_file_never_refuses_the_report(
    other: dict[str, str] | str,
) -> None:
    receipt = Receipt(other, csaf(vulnerability_report_document()))

    result = receipt.handle()

    assert result.disposition is HandlerDisposition.APPLIED
    assert [r.document_id for r in receipt.readings()] == [CSAF_ID]
    stored = receipt.stored_report().attachment
    assert stored is not None
    assert len(stored) == 2
    assert type(stored[1]) is AttachedDocument
