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

"""Tests for the lifecycle-staged VulnerabilityCase types.

Covers AC-1 through AC-6 from issue #1452 and spec requirements
LST-02-001 through LST-05-003.
"""

import pytest
from pydantic import ValidationError

from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import activate, propose, terminate
from test.support.objects import make, with_times
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import (
    CaseParticipant,
    ReporterParticipant,
    VendorParticipant,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import EmDimension
from vultron.core.models.registry import CORE_VOCABULARY
from vultron.core.models.staged_case import Case, EmbargoedCase, IncomingReport
from vultron.core.states.em import EM

_ACTOR = "https://example.org/actor"
_REPORT_ID = "urn:uuid:report-1"
_EMBARGO_ID = "urn:uuid:embargo-1"
_REVISION_ID = "urn:uuid:embargo-2"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _minimal_case_participants() -> list[str | CaseParticipant]:
    """Return two participant IDs representing reporter + receiver."""
    reporter = make(
        ReporterParticipant,
        id_="urn:uuid:participant-reporter",
        attributed_to="https://example.org/reporter",
    )
    receiver = make(
        VendorParticipant,
        id_="urn:uuid:participant-receiver",
        attributed_to="https://example.org/receiver",
    )
    return [reporter.id_, receiver.id_]


def _minimal_case() -> VulnerabilityCase:
    """Minimal VulnerabilityCase that satisfies Case invariants."""
    vc = make(VulnerabilityCase, attributed_to=_ACTOR)
    vc.vulnerability_reports.append(_REPORT_ID)
    object.__setattr__(vc, "case_participants", _minimal_case_participants())
    # case_statuses is seeded by _init_case_statuses when attributed_to is set
    return vc


def _embargoed_case_data() -> VulnerabilityCase:
    """VulnerabilityCase that satisfies EmbargoedCase invariants."""
    vc = _minimal_case()
    # EM is derived from the register (ADR-0122): activating is what makes it
    # ACTIVE.
    activate(vc, _EMBARGO_ID)
    return vc


# ---------------------------------------------------------------------------
# IncomingReport
# ---------------------------------------------------------------------------


class TestIncomingReport:
    """Tests for IncomingReport staged type (LST-02-001)."""

    def test_is_subclass_of_vulnerability_case(self) -> None:
        assert issubclass(IncomingReport, VulnerabilityCase)

    def test_type_literal_unchanged(self) -> None:
        """IncomingReport shares type_='VulnerabilityCase' (LST-05-003)."""
        ir = make(
            IncomingReport,
            attributed_to=CASE_OWNER_ID,
            vulnerability_reports=[_REPORT_ID],
        )
        assert ir.type_ == "VulnerabilityCase"

    def test_not_registered_separately_in_core_vocabulary(self) -> None:
        """Staged subtypes must not add extra CORE_VOCABULARY entries."""
        assert "IncomingReport" not in CORE_VOCABULARY

    def test_valid_with_one_report_no_participants(self) -> None:
        ir = make(
            IncomingReport,
            attributed_to=CASE_OWNER_ID,
            vulnerability_reports=[_REPORT_ID],
        )
        assert ir.vulnerability_reports == [_REPORT_ID]
        assert ir.case_participants == []

    def test_raises_when_no_reports(self) -> None:
        with pytest.raises(ValidationError, match="IncomingReport"):
            make(IncomingReport, attributed_to=CASE_OWNER_ID)

    def test_raises_when_participants_present(self) -> None:
        p = make(CaseParticipant, id_="urn:uuid:p1")
        with pytest.raises(ValidationError, match="participants"):
            make(
                IncomingReport,
                attributed_to=CASE_OWNER_ID,
                vulnerability_reports=[_REPORT_ID],
                case_participants=[p.id_],
            )

    def test_model_validate_from_vulnerability_case(self) -> None:
        """model_validate promotes a plain VulnerabilityCase (LST-05-001)."""
        vc = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        vc.vulnerability_reports.append(_REPORT_ID)
        # No participants yet: satisfies IncomingReport constraint
        ir = IncomingReport.model_validate(with_times(IncomingReport, vc))
        assert isinstance(ir, IncomingReport)

    def test_model_validate_raises_on_missing_report(self) -> None:
        vc = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        with pytest.raises(ValidationError):
            IncomingReport.model_validate(with_times(IncomingReport, vc))

    def test_model_validate_raises_when_participants_present(self) -> None:
        vc = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        vc.vulnerability_reports.append(_REPORT_ID)
        object.__setattr__(
            vc, "case_participants", _minimal_case_participants()
        )
        with pytest.raises(ValidationError):
            IncomingReport.model_validate(with_times(IncomingReport, vc))


# ---------------------------------------------------------------------------
# Case
# ---------------------------------------------------------------------------


class TestCase:
    """Tests for Case staged type (LST-02-001, LST-02-002)."""

    def test_is_subclass_of_vulnerability_case(self) -> None:
        assert issubclass(Case, VulnerabilityCase)

    def test_type_literal_unchanged(self) -> None:
        """Case shares type_='VulnerabilityCase' (LST-05-003)."""
        c = Case.model_validate(with_times(Case, _minimal_case()))
        assert c.type_ == "VulnerabilityCase"

    def test_not_registered_separately_in_core_vocabulary(self) -> None:
        assert "Case" not in CORE_VOCABULARY

    def test_valid_with_minimum_participants(self) -> None:
        c = Case.model_validate(with_times(Case, _minimal_case()))
        assert len(c.case_participants) >= 2
        assert c.vulnerability_reports
        assert c.case_statuses

    def test_raises_when_no_reports(self) -> None:
        vc = make(VulnerabilityCase, attributed_to=_ACTOR)
        object.__setattr__(
            vc, "case_participants", _minimal_case_participants()
        )
        with pytest.raises(ValidationError, match="report"):
            Case.model_validate(with_times(Case, vc))

    def test_raises_when_fewer_than_two_participants(self) -> None:
        vc = make(VulnerabilityCase, attributed_to=_ACTOR)
        vc.vulnerability_reports.append(_REPORT_ID)
        one: list[str | CaseParticipant] = ["urn:uuid:p1"]
        object.__setattr__(vc, "case_participants", one)
        with pytest.raises(ValidationError, match="reporter and receiver"):
            Case.model_validate(with_times(Case, vc))

    def test_raises_when_no_participants(self) -> None:
        vc = make(VulnerabilityCase, attributed_to=_ACTOR)
        vc.vulnerability_reports.append(_REPORT_ID)
        none: list[str | CaseParticipant] = []
        object.__setattr__(vc, "case_participants", none)
        with pytest.raises(ValidationError):
            Case.model_validate(with_times(Case, vc))

    def test_raises_when_no_case_statuses(self) -> None:
        vc = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        vc.vulnerability_reports.append(_REPORT_ID)
        object.__setattr__(
            vc, "case_participants", _minimal_case_participants()
        )
        # Drop the status the owner seeded at construction.
        object.__setattr__(vc, "case_statuses", [])
        with pytest.raises(ValidationError, match="materialized CaseStatus"):
            Case.model_validate(with_times(Case, vc))

    def test_raises_when_case_statuses_contains_only_string_ids(self) -> None:
        """String-only case_statuses must not pass the Case invariant (LST-02-002)."""
        vc = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        vc.vulnerability_reports.append(_REPORT_ID)
        object.__setattr__(
            vc, "case_participants", _minimal_case_participants()
        )
        vc.case_statuses = ["urn:uuid:status-string-id"]
        with pytest.raises(ValidationError, match="materialized CaseStatus"):
            Case.model_validate(with_times(Case, vc))

    def test_model_validate_promotes_vulnerability_case(self) -> None:
        """model_validate promotes a qualifying VulnerabilityCase (LST-05-001)."""
        vc = _minimal_case()
        c = Case.model_validate(with_times(Case, vc))
        assert isinstance(c, Case)

    def test_pre_embargo_case_is_valid_case(self) -> None:
        """A Case without an active embargo is still a valid Case."""
        vc = _minimal_case()
        assert vc.active_embargo is None
        c = Case.model_validate(with_times(Case, vc))
        assert c.active_embargo is None


# ---------------------------------------------------------------------------
# EmbargoedCase
# ---------------------------------------------------------------------------


class TestEmbargoedCase:
    """Tests for EmbargoedCase staged type (LST-02-001, LST-02-003)."""

    def test_is_subclass_of_case(self) -> None:
        assert issubclass(EmbargoedCase, Case)

    def test_is_subclass_of_vulnerability_case(self) -> None:
        assert issubclass(EmbargoedCase, VulnerabilityCase)

    def test_type_literal_unchanged(self) -> None:
        """EmbargoedCase shares type_='VulnerabilityCase' (LST-05-003)."""
        ec = EmbargoedCase.model_validate(
            with_times(EmbargoedCase, _embargoed_case_data())
        )
        assert ec.type_ == "VulnerabilityCase"

    def test_not_registered_separately_in_core_vocabulary(self) -> None:
        assert "EmbargoedCase" not in CORE_VOCABULARY

    def test_valid_with_active_embargo_and_active_em_state(self) -> None:
        ec = EmbargoedCase.model_validate(
            with_times(EmbargoedCase, _embargoed_case_data())
        )
        assert ec.active_embargo_id == _EMBARGO_ID
        assert ec.current_status.em.state == EM.ACTIVE

    def test_valid_with_revise_em_state(self) -> None:
        vc = _embargoed_case_data()
        propose(vc, _REVISION_ID)
        ec = EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))
        assert ec.em_state == EM.REVISE
        assert ec.current_status.em.state == EM.REVISE

    def test_raises_when_active_embargo_is_none(self) -> None:
        vc = _minimal_case()
        assert vc.active_embargo is None
        with pytest.raises(ValidationError, match="active_embargo"):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))

    def test_raises_when_em_state_is_no_embargo(self) -> None:
        vc = _minimal_case()
        assert vc.em_state == EM.NONE
        with pytest.raises(ValidationError, match="active_embargo"):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))

    def test_raises_when_em_state_is_proposed(self) -> None:
        """An open proposal alone is not an embargo in force."""
        vc = _minimal_case()
        propose(vc, _EMBARGO_ID)
        assert vc.em_state == EM.PROPOSED
        with pytest.raises(ValidationError, match="active_embargo"):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))

    def test_raises_when_em_state_is_exited(self) -> None:
        vc = _embargoed_case_data()
        terminate(vc)
        assert vc.em_state == EM.EXITED
        with pytest.raises(ValidationError, match="active_embargo"):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))

    def test_a_status_em_copy_does_not_make_a_case_embargoed(self) -> None:
        """EM is the register's; a status claiming ACTIVE is overruled."""
        vc = _minimal_case()
        claimed = VulnerabilityCase.model_validate(
            with_times(
                VulnerabilityCase,
                {
                    **vc.model_dump(by_alias=True),
                    "caseStatuses": [
                        make(
                            CaseStatus,
                            context=vc.id_,
                            attributed_to=_ACTOR,
                            em=EmDimension(state=EM.ACTIVE),
                        ).model_dump(by_alias=True)
                    ],
                },
            )
        )
        assert claimed.em_state == EM.NONE
        assert claimed.current_status.em.state == EM.NONE
        with pytest.raises(ValidationError, match="active_embargo"):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, claimed))

    def test_inherits_case_invariants(self) -> None:
        """EmbargoedCase is a Case: it also enforces Case invariants."""
        vc = make(VulnerabilityCase, attributed_to=_ACTOR)
        activate(vc, _EMBARGO_ID)
        # No reports: should fail the Case check first
        with pytest.raises(ValidationError):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))

    def test_model_validate_promotes_qualified_vulnerability_case(
        self,
    ) -> None:
        """model_validate promotes a qualifying VulnerabilityCase (LST-05-001)."""
        vc = _embargoed_case_data()
        ec = EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))
        assert isinstance(ec, EmbargoedCase)

    def test_pre_embargo_case_fails_embargoed_validate(self) -> None:
        """A pre-embargo Case fails EmbargoedCase.model_validate (LST-05-003)."""
        vc = _minimal_case()
        with pytest.raises(ValidationError):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))


# ---------------------------------------------------------------------------
# DataLayer round-trip (AC-4, LST-05-003)
# ---------------------------------------------------------------------------


class TestDataLayerRoundTrip:
    """Persisted staged objects rehydrate to base type and re-validate."""

    def test_embargoed_case_round_trips_via_model_dump(self) -> None:
        """Dump EmbargoedCase → reload as VulnerabilityCase → re-validate (LST-05-003)."""
        ec = EmbargoedCase.model_validate(
            with_times(EmbargoedCase, _embargoed_case_data())
        )
        dumped = ec.model_dump(by_alias=True)

        # Rehydration always yields the base type
        vc = VulnerabilityCase.model_validate(
            with_times(VulnerabilityCase, dumped)
        )
        assert isinstance(vc, VulnerabilityCase)
        assert vc.type_ == "VulnerabilityCase"
        assert vc.active_embargo_id == _EMBARGO_ID

        # Re-narrowing succeeds
        ec2 = EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))
        assert isinstance(ec2, EmbargoedCase)

    def test_case_round_trips_via_model_dump(self) -> None:
        """Dump Case → reload as VulnerabilityCase → re-validate (LST-05-003)."""
        c = Case.model_validate(with_times(Case, _minimal_case()))
        dumped = c.model_dump(by_alias=True)

        vc = VulnerabilityCase.model_validate(
            with_times(VulnerabilityCase, dumped)
        )
        assert isinstance(vc, VulnerabilityCase)

        c2 = Case.model_validate(with_times(Case, vc))
        assert isinstance(c2, Case)

    def test_pre_embargo_case_fails_embargoed_revalidation(self) -> None:
        """A persisted pre-embargo Case fails EmbargoedCase re-validation (AC-4)."""
        c = Case.model_validate(with_times(Case, _minimal_case()))
        dumped = c.model_dump(by_alias=True)
        vc = VulnerabilityCase.model_validate(
            with_times(VulnerabilityCase, dumped)
        )
        with pytest.raises(ValidationError):
            EmbargoedCase.model_validate(with_times(EmbargoedCase, vc))

    def test_promotion_works_on_a_real_datalayer_read(self) -> None:
        """``dl.read()`` output narrows via ``model_validate`` (LST-05-001).

        The sibling tests above round-trip through ``model_dump`` in-process,
        which leaves the actual read boundary — the one LST-05-001 is *about* —
        uncovered.  Root ``AGENTS.md`` consequently carried a contradicting rule
        for some time ("staged-type ``model_validate`` only works on
        core-constructed objects; don't use on ``dl.read()`` results"), and
        nothing in the suite could adjudicate it.  It does not hold: a real
        SQLite round-trip rehydrates ``case_statuses`` as materialized
        ``CaseStatus`` objects, so promotion succeeds.  This test pins that so
        the claim cannot resurface unverified.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer(actor_id=_ACTOR)
        vc = _embargoed_case_data()
        dl.create(vc)

        stored = dl.read(vc.id_)
        assert isinstance(stored, VulnerabilityCase)
        assert type(stored).__name__ == "VulnerabilityCase", (
            "the DataLayer must rehydrate the base type, not a staged subtype "
            "(LST-05-003)"
        )
        assert all(isinstance(s, CaseStatus) for s in stored.case_statuses)

        promoted = EmbargoedCase.model_validate(
            with_times(EmbargoedCase, stored)
        )
        assert isinstance(promoted, EmbargoedCase)
        assert promoted.active_embargo_id == _EMBARGO_ID


# ---------------------------------------------------------------------------
# Spec compliance: no RM staged type (AC-5, LST-02-004)
# ---------------------------------------------------------------------------


class TestNoRMStagedTypes:
    """Per-participant RM state MUST NOT be a VulnerabilityCase staged type (AC-5)."""

    def test_no_valid_case_type_exists(self) -> None:
        """There must be no 'ValidCase' or 'TriagedCase' in staged_case __all__."""
        from vultron.core.models.staged_case import __all__ as exports

        for name in exports:
            assert "Valid" not in name, (
                f"Found unexpected RM-typed class {name!r} in staged_case.__all__"
            )
            assert "Triage" not in name, (
                f"Found unexpected RM-typed class {name!r} in staged_case.__all__"
            )

    def test_staged_case_exports(self) -> None:
        from vultron.core.models.staged_case import __all__

        assert set(__all__) == {"IncomingReport", "Case", "EmbargoedCase"}
