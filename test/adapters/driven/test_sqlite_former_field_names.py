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

"""A record stored under a renamed field's old key is refused, never converted.

Each row is inserted as a verbatim ``Record`` (no model serialization), so
this exercises the read path a database written before the rename takes.
Before 1.0 Vultron supports one storage version (ADR-0175): the old key is an
unknown key, so ``extra="forbid"`` refuses the row (MV-11-004, ARCH-12-003),
the row reads back absent, and the logged reason names the key rather than
leaving a bare "not found".
"""

from typing import Any

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.db_record import Record
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_proposal_admission import (
    CaseProposalAdmissionRecord,
)
from vultron.core.models.case_proposal_decline import CaseProposalDeclineRecord
from vultron.core.models.report_case_link import VultronReportCaseLink

PROPOSAL_ID = "https://example.org/proposals/p-legacy"
REPORT_ID = "https://example.org/reports/r-legacy"
CASE_ACTOR_ID = "https://example.org/actors/vendor/case-actor"
OWNER_ID = "https://example.org/actors/vendor"

_RenamedRecord = (
    type[CaseProposalAdmissionRecord]
    | type[CaseProposalDeclineRecord]
    | type[VultronReportCaseLink]
)

_PROPOSAL_FIELDS: dict[str, Any] = {
    "proposal_id": PROPOSAL_ID,
    "case_actor_id": CASE_ACTOR_ID,
}
_LINK_FIELDS: dict[str, Any] = {"report_id": REPORT_ID, "rm_state": "RECEIVED"}

# (record class, build_id key, other stored fields, retired key, new key)
_CASES: list[tuple[_RenamedRecord, str, dict[str, Any], str, str]] = [
    (
        CaseProposalAdmissionRecord,
        PROPOSAL_ID,
        _PROPOSAL_FIELDS,
        "vendor_uri",
        "proposer_uri",
    ),
    (
        CaseProposalDeclineRecord,
        PROPOSAL_ID,
        _PROPOSAL_FIELDS,
        "vendor_uri",
        "proposer_uri",
    ),
    (
        VultronReportCaseLink,
        REPORT_ID,
        _LINK_FIELDS,
        "trusted_case_creator_id",
        "case_creator_id",
    ),
    (
        VultronReportCaseLink,
        REPORT_ID,
        _LINK_FIELDS,
        "trusted_case_actor_id",
        "case_manager_id",
    ),
]
_IDS = [f"{case[0].__name__}.{case[3]}" for case in _CASES]


def _row(
    cls: _RenamedRecord, key: str, fields: dict[str, Any], uri_key: str
) -> Record:
    type_name = cls.model_fields["type_"].default
    record_id = cls.build_id(key)
    return Record(
        id_=record_id,
        type_=type_name,
        data_={
            "id": record_id,
            "type": type_name,
            **fields,
            uri_key: OWNER_ID,
        },
    )


@pytest.mark.spec("ARCH-12-003", "MV-11-004")
@pytest.mark.parametrize(
    ("cls", "key", "fields", "old", "new"), _CASES, ids=_IDS
)
def test_a_pre_rename_row_reads_absent_naming_the_unknown_key(
    dl: SqliteDataLayer,
    caplog: pytest.LogCaptureFixture,
    cls: _RenamedRecord,
    key: str,
    fields: dict[str, str],
    old: str,
    new: str,
) -> None:
    assert new in cls.model_fields
    assert old not in cls.model_fields
    row = _row(cls, key, fields, old)
    dl.create(row)

    with caplog.at_level("WARNING"):
        assert dl.read(row.id_) is None

    assert old in caplog.text
    assert "Extra inputs are not permitted" in caplog.text


@pytest.mark.spec("ARCH-12-003")
@pytest.mark.parametrize(
    ("cls", "key", "fields", "old", "new"), _CASES, ids=_IDS
)
def test_a_row_under_the_new_name_reads_back(
    dl: SqliteDataLayer,
    cls: _RenamedRecord,
    key: str,
    fields: dict[str, str],
    old: str,
    new: str,
) -> None:
    row = _row(cls, key, fields, new)
    dl.create(row)

    record = dl.read(row.id_)

    assert isinstance(record, cls)
    assert getattr(record, new) == OWNER_ID


CASE_ID = "https://example.org/cases/c-legacy"


@pytest.mark.spec("CLP-07-014", "MV-11-004")
def test_a_case_row_carrying_the_moved_recommender_index_reads_absent(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """A case stored before #4448 still holds the recommender index.

    The index is now the CASE_MANAGER's own ``ActorRecommendationRecord``;
    the old case row is not converted, and reading it names the unknown key
    rather than reporting a bare "not found".
    """
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ID,
        name="Legacy case",
    )
    data = case.model_dump(mode="json", by_alias=True)
    data["recommendationRecommenderIndex"] = {
        "https://example.org/activities/o-legacy": OWNER_ID
    }
    dl.create(Record(id_=CASE_ID, type_="VulnerabilityCase", data_=data))

    with caplog.at_level("WARNING"):
        assert dl.read(CASE_ID) is None

    assert "recommendationRecommenderIndex" in caplog.text
    assert "Extra inputs are not permitted" in caplog.text


@pytest.mark.spec("CLP-07-014")
def test_a_case_row_without_the_index_reads_back(dl: SqliteDataLayer) -> None:
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ID,
        name="Current case",
    )
    dl.create(case)

    assert dl.read(CASE_ID) == case
