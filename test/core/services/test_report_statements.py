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
"""What a report states about an invitee, matched to the case's items.

A status is about a vulnerability item, so ``invitee_report_statements``
pairs each of the report's vulnerabilities with the case item that carries
one of its tracking IDs; a vulnerability the case holds no item for keeps
its statuses in the report (ADR-0220).
"""

from datetime import UTC, datetime

import pytest

from test.support.objects import make
from test.wire.csaf.test_reader_products import _claims, _nested
from vultron.core.models.report_statements import ReportStatements
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.core.services.report_statements import invitee_report_statements

AT = datetime(2026, 11, 1, 12, tzinfo=UTC)
CASE = "https://example.org/cases/1"
REPORTER = "https://finder.example.org/actors/finder"


def _item(cve: str) -> VulnerabilityItem:
    return make(
        VulnerabilityItem,
        context=CASE,
        ids=[VulnerabilityItemId(system_name="CVE", identifier=cve)],
    )


def _three_vulnerabilities() -> dict:
    """The first vulnerability has an item; one has another CVE; one has
    no tracking ID, so it makes no item.  Each states OTHER's gadget."""
    data = _nested()
    first = data["vulnerabilities"][0]
    other = dict(first, cve="CVE-2026-0002", ids=[])
    nameless = {
        key: value for key, value in first.items() if key not in ("cve", "ids")
    }
    data["vulnerabilities"] = [first, other, nameless]
    return data


def _statements(
    items: list[VulnerabilityItem], names: list[str]
) -> ReportStatements | None:
    return invitee_report_statements(
        _claims(_three_vulnerabilities()),
        names,
        items=items,
        reporter_id=REPORTER,
        case_id=CASE,
        at=AT,
    )


@pytest.mark.spec("CSAF-02-010")
def test_a_status_goes_to_the_item_sharing_a_tracking_id() -> None:
    item = _item("CVE-2026-0001")

    statements = _statements([item], ["Other Co"])

    assert statements is not None
    [product] = statements.invitee_products
    [status] = statements.reporter_statuses
    assert status.product == product.id_
    assert status.vulnerability_item == item.id_
    assert status.attributed_to == REPORTER


def test_statuses_of_vulnerabilities_with_no_case_item_stay_in_the_report() -> (
    None
):
    """No item shares the other CVE, and the nameless entry makes none."""
    statements = _statements([_item("CVE-2026-0009")], ["Other Co"])

    assert statements is not None
    assert len(statements.invitee_products) == 1
    assert statements.reporter_statuses == []


def test_names_the_report_lacks_give_no_statements() -> None:
    assert _statements([_item("CVE-2026-0001")], ["Nobody Inc"]) is None
