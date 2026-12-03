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

"""Tests for SqliteDataLayer nested-object dehydration, rehydration, and hydrate().

Covers: dehydration (object_ stored as ID string), rehydration via dl.read(),
TestRehydrateFields (_rehydrate_fields expansion), and hydrate() for list fields.
Fixtures (dl) come from conftest.
"""

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.wire.as2.factories import rm_submit_report_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Update,
)
from vultron.wire.as2.vocab.base.objects.base import as_Object

# ---------------------------------------------------------------------------
# Nested-object dehydration integration tests
# ---------------------------------------------------------------------------


def test_activity_with_nested_object_stores_id_reference_not_inline_copy(
    dl: SqliteDataLayer,
) -> None:
    """Storing an activity with a nested object writes only the nested ID."""
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Test CVE",
        content="A critical vulnerability",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    dl.create(report)
    dl.create(offer)

    raw = dl.get(offer.type_, offer.id_)
    assert isinstance(raw, dict)
    stored_object_field = raw["data_"]["object_"]
    assert isinstance(stored_object_field, str), (
        f"Expected object_ to be stored as ID string, got {type(stored_object_field)}"
    )
    assert stored_object_field == report.id_


def test_activity_nested_object_retrievable_separately_after_dehydration(
    dl: SqliteDataLayer,
) -> None:
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Test CVE 2",
        content="Another vulnerability",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    dl.create(report)
    dl.create(offer)

    retrieved_report = dl.read(report.id_)
    assert retrieved_report is not None
    assert retrieved_report.id_ == report.id_


def test_reading_activity_back_yields_expanded_nested_object(
    dl: SqliteDataLayer,
) -> None:
    """After DL-REHYDRATE, dl.read() expands dehydrated object_ fields.

    Previously ``dl.read()`` returned a string ID for the nested ``object_``
    field; after the rehydration pipeline the full typed object is returned.
    """
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Test CVE 3",
        content="Yet another vulnerability",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    dl.create(report)
    dl.create(offer)

    retrieved_offer = dl.read(offer.id_)
    assert retrieved_offer is not None
    assert isinstance(retrieved_offer.object_, as_VulnerabilityReport)  # type: ignore[union-attr]
    assert retrieved_offer.object_.id_ == report.id_  # type: ignore[union-attr]


def test_rehydration_restores_nested_object_from_datalayer(
    dl: SqliteDataLayer,
) -> None:
    from vultron.wire.as2.rehydration import rehydrate
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Test CVE 4",
        content="One more vulnerability",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    dl.create(report)
    dl.create(offer)

    stored_offer = dl.read(offer.id_)
    assert isinstance(stored_offer, as_Object)
    full_offer = rehydrate(stored_offer, dl=dl)
    assert full_offer.object_ is not None  # type: ignore[union-attr]
    assert full_offer.object_.id_ == report.id_  # type: ignore[union-attr]
    assert full_offer.object_.type_ == "VulnerabilityReport"  # type: ignore[union-attr]


def test_rehydration_does_not_mutate_stored_record(
    dl: SqliteDataLayer,
) -> None:
    from vultron.wire.as2.rehydration import rehydrate
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport,
        name="Test CVE 5",
        content="Final vulnerability",
        attributed_to="https://example.org/finder",
    )
    offer = rm_submit_report_activity(
        report,
        "https://example.org/finder",
        actor="https://example.org/finder",
        at=authored_at(),
    )

    dl.create(report)
    dl.create(offer)

    stored_offer = dl.read(offer.id_)
    assert isinstance(stored_offer, as_Object)
    rehydrate(stored_offer, dl=dl)

    raw = dl.get(offer.type_, offer.id_)
    assert isinstance(raw, dict)
    stored_object_field = raw["data_"]["object_"]
    assert isinstance(stored_object_field, str)
    assert stored_object_field == report.id_


# ---------------------------------------------------------------------------
# hydrate() tests (CBT-05-005)
# ---------------------------------------------------------------------------


def test_hydrate_expands_list_ref_field(dl: SqliteDataLayer) -> None:
    """hydrate() resolves case_participants string IDs to stored objects."""
    from vultron.enums.roles import CVDRole
    from vultron.wire.as2.vocab.objects.case_participant import (
        as_CaseParticipant,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case_actor_id = "https://example.org/actors/case-actor-hydrate"
    case = make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)

    participant = make(
        as_CaseParticipant,
        case_roles=[CVDRole.CASE_MANAGER],
        attributed_to=case_actor_id,
        context=case.id_,
        name="test-participant",
    )
    dl.save(participant)

    object.__setattr__(case, "case_participants", [participant.id_])
    dl.save(case)

    stored_case = dl.read(case.id_)
    assert isinstance(stored_case, VulnerabilityCase)
    assert isinstance(stored_case.case_participants[0], str)

    hydrated = dl.hydrate(stored_case)
    assert isinstance(hydrated, VulnerabilityCase)
    assert hydrated is not stored_case
    assert len(hydrated.case_participants) == 1
    assert isinstance(hydrated.case_participants[0], CaseParticipant)
    assert hydrated.case_participants[0].id_ == participant.id_


def test_hydrate_leaves_already_expanded_participants_unchanged(
    dl: SqliteDataLayer,
) -> None:
    """hydrate() leaves non-string participants unchanged."""
    from vultron.enums.roles import CVDRole
    from vultron.wire.as2.vocab.objects.case_participant import (
        as_CaseParticipant,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case_actor_id = "https://example.org/actors/case-actor-noop"
    case = make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
    participant = make(
        as_CaseParticipant,
        case_roles=[CVDRole.CASE_MANAGER],
        attributed_to=case_actor_id,
        context=case.id_,
        name="already-expanded",
    )
    dl.save(participant)
    object.__setattr__(case, "case_participants", [participant])
    dl.save(case)

    stored_case = dl.read(case.id_)
    assert stored_case is not None
    hydrated = dl.hydrate(stored_case)
    assert isinstance(hydrated, VulnerabilityCase)
    assert len(hydrated.case_participants) == 1


@pytest.mark.spec("VM-06-004")
def test_hydrate_keeps_unresolvable_string_ids(dl: SqliteDataLayer) -> None:
    """hydrate() keeps participant IDs that don't exist in the DataLayer."""
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    missing_id = "urn:uuid:00000000-0000-0000-0000-000000000000"
    case = make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
    object.__setattr__(case, "case_participants", [missing_id])
    dl.save(case)

    stored_case = dl.read(case.id_)
    assert stored_case is not None
    hydrated = dl.hydrate(stored_case)
    assert isinstance(hydrated, VulnerabilityCase)
    assert hydrated.case_participants[0] == missing_id


@pytest.mark.spec("VM-06-004")
def test_hydrate_warns_for_unresolvable_string_ids(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """hydrate() logs a WARNING when a list item ID cannot be resolved."""
    import logging

    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    missing_id = "urn:uuid:00000000-0000-0000-0000-000000000001"
    case = make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
    object.__setattr__(case, "case_participants", [missing_id])
    dl.save(case)

    stored_case = dl.read(case.id_)
    assert stored_case is not None
    with caplog.at_level(logging.WARNING):
        dl.hydrate(stored_case)

    assert any(
        missing_id in record.message
        for record in caplog.records
        if record.levelname == "WARNING"
    ), "Expected a WARNING log mentioning the unresolvable participant ID"


@pytest.mark.spec("VAM-05-010", "VAM-05-008", "VAM-05-009")
@pytest.mark.parametrize(
    "name", ["activate_embargo", "reject_embargo_proposal"]
)
def test_a_stored_owner_decision_reads_back_with_the_status_it_sets(
    dl: SqliteDataLayer, name: str
) -> None:
    """The Owner's ``Update`` keeps its embargo inline on store (ADR-0199).

    Collapsed to an id, it would read back as the held embargo, with no
    status set, and match no pattern; kept inline, it reads back as the
    decision it was.
    """
    from vultron.semantic_registry import find_matching_semantics
    from vultron.wire.as2.vocab.examples import embargo as examples

    decision = getattr(examples, name)()
    dl.create(examples.embargo_event())
    dl.create(decision)

    stored = dl.read(decision.id_)

    assert isinstance(stored, as_Update)
    assert find_matching_semantics(stored) == find_matching_semantics(decision)
    assert getattr(stored.object_, "status", None) == (decision.object_.status)
