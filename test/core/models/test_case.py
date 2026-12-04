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

"""Tests for the core VulnerabilityCase domain model (step 6 of issue #699)."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from test.support.act_clock import no_clock
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import activate, terminate
from test.support.objects import make, with_times
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import (
    CaseParticipant,
    ReporterParticipant,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.registry import CORE_VOCABULARY
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.errors import VultronValidationError
from vultron.primitives import NonEmptyString

_ACTOR = "https://example.org/actor"
_CASE_ID = "urn:uuid:case-test"


@pytest.fixture
def case() -> VulnerabilityCase:
    return make(
        VulnerabilityCase,
        id_=_CASE_ID,
        attributed_to=_ACTOR,
    )


class TestVulnerabilityCaseBasics:
    """VulnerabilityCase is a CoreObject with the canonical type."""

    def test_inherits_core_object(self) -> None:
        assert issubclass(VulnerabilityCase, CoreObject)

    def test_type_literal(self, case: VulnerabilityCase) -> None:
        assert case.type_ == "VulnerabilityCase"

    def test_id_preserved(self, case: VulnerabilityCase) -> None:
        assert case.id_ == _CASE_ID

    def test_id_auto_generated_when_not_given(self) -> None:
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        assert c.id_.startswith("urn:uuid:")

    def test_attributed_to_stored(self, case: VulnerabilityCase) -> None:
        assert case.attributed_to == _ACTOR

    def test_default_fields_empty(self, case: VulnerabilityCase) -> None:
        assert case.case_participants == []
        assert case.vulnerability_reports == []
        assert case.notes == []
        assert case.parent_cases == []
        assert case.child_cases == []
        assert case.sibling_cases == []


class TestVulnerabilityCaseInitialStatus:
    """An initial CaseStatus is seeded when attributed_to is set."""

    def test_case_statuses_seeded_with_attributed_to(
        self, case: VulnerabilityCase
    ) -> None:
        assert len(case.case_statuses) == 1
        assert isinstance(case.case_statuses[0], CaseStatus)

    def test_initial_status_context_is_case_id(
        self, case: VulnerabilityCase
    ) -> None:
        status = case.case_statuses[0]
        assert isinstance(status, CaseStatus)
        assert status.context == _CASE_ID

    def test_initial_status_attributed_to_is_actor(
        self, case: VulnerabilityCase
    ) -> None:
        status = case.case_statuses[0]
        assert isinstance(status, CaseStatus)
        assert status.attributed_to == _ACTOR


class TestVulnerabilityCaseRequiresOwner:
    """Every case has an owner: construction and loading refuse one without.

    The genesis hash, and so the whole ledger chain, is computed from the
    owner (CLP-08-002/003), so an ownerless case is refused (ARCH-10-001).
    """

    def test_construction_without_attributed_to_raises(self) -> None:
        with pytest.raises(ValidationError, match="attributedTo"):
            make(VulnerabilityCase, id_=_CASE_ID)

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_construction_with_blank_attributed_to_raises(
        self, blank: str
    ) -> None:
        with pytest.raises(ValidationError, match=r"attributed_?[tT]o"):
            make(VulnerabilityCase, id_=_CASE_ID, attributed_to=blank)

    def test_loading_stored_case_without_owner_raises(
        self, case: VulnerabilityCase
    ) -> None:
        stored = case.model_dump(mode="json")
        del stored["attributed_to"]
        with pytest.raises(ValidationError, match="attributedTo"):
            VulnerabilityCase.model_validate(
                with_times(VulnerabilityCase, stored)
            )

    def test_assigning_none_owner_raises(
        self, case: VulnerabilityCase
    ) -> None:
        with pytest.raises(ValidationError):
            case.attributed_to = None  # type: ignore[assignment]

    def test_genesis_hash_always_computed(
        self, case: VulnerabilityCase
    ) -> None:
        assert case.genesis_hash

    def test_blank_carried_genesis_hash_is_recomputed(self) -> None:
        c = make(
            VulnerabilityCase,
            id_=_CASE_ID,
            attributed_to=CASE_OWNER_ID,
            genesis_hash="",
        )
        assert c.genesis_hash

    @pytest.mark.parametrize("by_alias", [True, False])
    def test_schema_shows_no_stand_in_default(self, by_alias: bool) -> None:
        """The refused stand-in defaults stay out of the published schema."""
        properties = VulnerabilityCase.model_json_schema(by_alias=by_alias)[
            "properties"
        ]
        for name in (
            ("genesisHash", "ledgerPosition")
            if by_alias
            else (
                "genesis_hash",
                "ledger_position",
            )
        ):
            assert "default" not in properties[name]


class TestVulnerabilityCaseRegistration:
    """VulnerabilityCase auto-registers in CORE_VOCABULARY — ADR-0017."""

    def test_registered_in_core_vocabulary(self) -> None:
        assert "VulnerabilityCase" in CORE_VOCABULARY
        assert CORE_VOCABULARY["VulnerabilityCase"] is VulnerabilityCase


class TestVulnerabilityCaseCurrentStatus:
    """current_status returns the most recent materialized CaseStatus."""

    def test_current_status_returns_case_status(
        self, case: VulnerabilityCase
    ) -> None:
        assert isinstance(case.current_status, CaseStatus)

    def test_case_status_property_alias(self, case: VulnerabilityCase) -> None:
        assert case.case_status is case.current_status

    def test_current_status_raises_when_no_materialized(self) -> None:
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = ["urn:uuid:some-id"]  # only str refs
        with pytest.raises(ValueError, match="no materialized CaseStatus"):
            _ = c.current_status

    def test_current_status_raises_when_empty(self) -> None:
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = []
        with pytest.raises(
            ValueError,
            match="VulnerabilityCase has no materialized CaseStatus",
        ):
            _ = c.current_status

    @pytest.mark.parametrize("statuses", [[], ["urn:uuid:some-id"]])
    def test_current_status_or_none_is_none_before_the_first(
        self, statuses: list[NonEmptyString | CaseStatus]
    ) -> None:
        """No materialized status reads as ``None``, never a raise."""
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = statuses
        assert c.current_status_or_none is None

    def test_current_status_or_none_is_the_current_status(
        self, case: VulnerabilityCase
    ) -> None:
        assert case.current_status_or_none is case.current_status

    @pytest.mark.spec("CM-29-001")
    def test_current_status_is_the_last_appended(self) -> None:
        """The last appended status is current even when an earlier one is later.

        Append order, not time, decides (CM-29-001): a clock that stepped
        back, or a CASE_MANAGER on another clock, must not make the older
        status current.  The ``id_`` schemes differ so that an ``id_``
        tiebreak would also pick the wrong one (a urn:uuid sorts above an
        https ID).
        """
        earlier_appended = make(
            CaseStatus,
            id_="urn:uuid:00000000-0000-0000-0000-000000000001",
            context=_CASE_ID,
            published=datetime(2026, 1, 1, tzinfo=UTC),
        )
        last_appended = make(
            CaseStatus,
            id_="https://coord.example/status/1",
            context=_CASE_ID,
            published=datetime(2020, 1, 1, tzinfo=UTC),
        )
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = [earlier_appended, last_appended]
        assert c.current_status is last_appended

    @pytest.mark.spec("CM-29-001")
    def test_current_status_skips_a_trailing_reference(self) -> None:
        """A bare id after the last materialized status is not a status."""
        status = make(CaseStatus, context=_CASE_ID)
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = [status, "urn:uuid:some-id"]
        assert c.current_status is status

    @pytest.mark.spec("CM-29-001")
    def test_em_stamp_with_no_materialized_status_changes_nothing(
        self,
    ) -> None:
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = ["urn:uuid:some-id"]
        assert c._em_stamped_statuses() is None

    def test_em_stamp_lands_on_the_last_appended_status(self) -> None:
        """The register's EM is stamped on the status ``current_status`` picks.

        The last appended status disagrees with the (empty) register, and the
        earlier one carries the later time, so a timestamp rule would see the
        earlier one agree and stamp nothing (ADR-0122).
        """
        earlier_appended = make(
            CaseStatus,
            context=_CASE_ID,
            published=datetime(2026, 1, 1, tzinfo=UTC),
        )
        last_appended = make(
            CaseStatus,
            context=_CASE_ID,
            published=datetime(2020, 1, 1, tzinfo=UTC),
        ).with_em(EM.ACTIVE)
        c = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID)
        c.case_statuses = [earlier_appended, last_appended]
        c._stamp_em()
        first, last = c.case_statuses
        assert first is earlier_appended
        assert isinstance(last, CaseStatus)
        assert last.id_ == last_appended.id_
        assert last.em.state == c.em_state == EM.NONE


class TestVulnerabilityCaseAddReport:
    """add_report appends a report ID to vulnerability_reports."""

    def test_add_report_appends_id(self, case: VulnerabilityCase) -> None:
        report_id = "urn:uuid:report-1"
        case.add_report(report_id)
        assert report_id in case.vulnerability_reports

    def test_add_multiple_reports(self, case: VulnerabilityCase) -> None:
        case.add_report("urn:uuid:report-1")
        case.add_report("urn:uuid:report-2")
        assert len(case.vulnerability_reports) == 2


class TestVulnerabilityCaseAddParticipant:
    """add_participant updates case_participants and actor_participant_index."""

    def test_add_participant_appends(self, case: VulnerabilityCase) -> None:
        p = make(
            ReporterParticipant,
            id_="urn:uuid:part-1",
            attributed_to="https://example.org/finder",
        )
        case.add_participant(p)
        assert p.id_ in case.case_participants

    def test_add_participant_updates_index(
        self, case: VulnerabilityCase
    ) -> None:
        p = make(
            ReporterParticipant,
            id_="urn:uuid:part-1",
            attributed_to="https://example.org/finder",
        )
        case.add_participant(p)
        assert (
            case.actor_participant_index.get("https://example.org/finder")
            == "urn:uuid:part-1"
        )

    def test_add_participant_without_attributed_to_no_index(
        self, case: VulnerabilityCase
    ) -> None:
        p = make(ReporterParticipant, id_="urn:uuid:part-2")
        case.add_participant(p)
        assert "urn:uuid:part-2" not in case.actor_participant_index

    def test_add_participant_raises_on_actor_index_divergence(
        self, case: VulnerabilityCase
    ) -> None:
        actor_id = "https://example.org/finder"
        case.actor_participant_index[actor_id] = "urn:uuid:part-existing"
        participant = make(
            ReporterParticipant,
            id_="urn:uuid:part-new",
            attributed_to=actor_id,
        )
        with pytest.raises(VultronValidationError, match="divergence"):
            case.add_participant(participant)


class TestVulnerabilityCaseActiveEmbargoView:
    """active_embargo is a view of the register's ACTIVE entry (ADR-0122)."""

    def test_activation_makes_the_embargo_active(
        self, case: VulnerabilityCase
    ) -> None:
        activate(case, "urn:uuid:embargo-1")
        assert case.active_embargo is not None
        assert case.active_embargo_id == "urn:uuid:embargo-1"
        assert case.em_state == EM.ACTIVE

    def test_termination_leaves_no_active_embargo(
        self, case: VulnerabilityCase
    ) -> None:
        activate(case, "urn:uuid:embargo-1")
        terminate(case)
        assert case.active_embargo is None
        assert case.em_state == EM.EXITED


class TestVulnerabilityCaseAddCaseStatus:
    """add_case_status validates shape and appends to case_statuses (CM-27-003)."""

    def test_add_case_status_appends(self, case: VulnerabilityCase) -> None:
        initial_len = len(case.case_statuses)
        status = make(CaseStatus, context=_CASE_ID, attributed_to=_ACTOR)
        case.add_case_status(status)
        assert len(case.case_statuses) == initial_len + 1
        assert case.case_statuses[-1] is status

    def test_add_case_status_rejects_wire_shaped(
        self, case: VulnerabilityCase
    ) -> None:
        from vultron.wire.as2.vocab.objects.case_status import (
            as_CaseStatus,
        )

        # ``as_CaseStatus`` *is* ``CaseStatus`` (ARCH-25-003, ADR-0099), so there is no
        # wire-shaped status left to reject — the object is exactly what the slot
        # wants and is appended.  The guard against a genuinely wrong type is still
        # covered by ``test_add_case_status_rejects_non_case_status`` below.
        wire_status = make(as_CaseStatus, context=_CASE_ID)
        case.add_case_status(wire_status)
        assert case.case_statuses[-1] is wire_status

    def test_add_case_status_rejects_non_case_status(
        self, case: VulnerabilityCase
    ) -> None:
        with pytest.raises(VultronValidationError):
            case.add_case_status("not-a-status")  # type: ignore[arg-type]


class TestWireVulnerabilityCaseFieldParity:
    """Wire VulnerabilityCase must not have fields absent from core VulnerabilityCase.

    Enforces ARCH-14-001 / ARCH-09-001: core domain models MUST be as rich as
    or richer than wire counterparts (core >= wire).  Wire-only fields are a
    violation; extra core-only fields are permitted and expected.
    """

    def test_wire_vulnerability_case_field_names_match_core(self) -> None:
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase as WireVC,
        )

        core_fields = set(VulnerabilityCase.model_fields.keys())
        wire_fields = set(WireVC.model_fields.keys())

        wire_only = wire_fields - core_fields
        assert not wire_only, (
            f"Wire VulnerabilityCase has fields not in core VulnerabilityCase "
            f"(ARCH-09-001 violation): {sorted(wire_only)}"
        )


class TestVulnerabilityCaseWireRoundTrip:
    """as_VulnerabilityCase IS VulnerabilityCase (ARCH-25-003, ADR-0099, issue #3487)."""

    def test_to_core_produces_vulnerability_case(self) -> None:
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase as WireVC,
        )

        assert WireVC is VulnerabilityCase
        wire_case = make(
            WireVC,
            id_="urn:uuid:vc-roundtrip",
            attributed_to="https://example.org/actor",
        )
        assert isinstance(wire_case, VulnerabilityCase)
        assert wire_case.id_ == "urn:uuid:vc-roundtrip"

    def test_from_core_preserves_id(self) -> None:
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase as WireVC,
        )

        assert WireVC is VulnerabilityCase
        core_case = make(
            VulnerabilityCase,
            id_="urn:uuid:vc-fromcore",
            attributed_to="https://example.org/actor",
        )
        assert core_case.id_ == "urn:uuid:vc-fromcore"

    def test_round_trip_preserves_active_embargo(self) -> None:
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase as WireVC,
        )

        assert WireVC is VulnerabilityCase
        core_case = make(
            VulnerabilityCase,
            id_="urn:uuid:vc-rt",
            attributed_to="https://example.org/actor",
        )
        activate(core_case, "urn:uuid:embargo-1")
        assert core_case.active_embargo_id == "urn:uuid:embargo-1"
        restored = VulnerabilityCase.model_validate(
            with_times(VulnerabilityCase, core_case.model_dump(by_alias=True))
        )
        assert restored.active_embargo_id == "urn:uuid:embargo-1"
        assert restored.em_state == EM.ACTIVE


# ---------------------------------------------------------------------------
# Every participant holds a row for every register entry (ADR-0122)
# ---------------------------------------------------------------------------

_E1 = "https://example.org/embargoes/e1"
_E2 = "https://example.org/embargoes/e2"


def _case_with_register() -> VulnerabilityCase:
    from test.support.embargo_register import propose

    case = make(
        VulnerabilityCase, attributed_to="https://example.org/actors/owner"
    )
    activate(case, _E1)
    propose(case, _E2)
    return case


@pytest.mark.spec("CM-18-001")
@pytest.mark.spec("CM-18-020")
def test_add_participant_writes_an_uninvited_row_per_register_entry() -> None:
    from vultron.core.states.participant_embargo_consent import (
        EmbargoConsentState,
    )

    case = _case_with_register()
    participant = make(
        CaseParticipant,
        attributed_to="https://example.org/actors/joiner",
        context=case.id_,
    )
    assert case.add_participant(participant) is True
    assert [(r.embargo_id, r.state) for r in participant.embargo_consents] == [
        (_E1, EmbargoConsentState.UNINVITED),
        (_E2, EmbargoConsentState.UNINVITED),
    ]
    # Adding again is idempotent: one row per entry, never two, and it
    # reports that nothing was written.
    assert case.add_participant(participant) is False
    assert [r.embargo_id for r in participant.embargo_consents] == [_E1, _E2]
    assert case.case_participants == [participant.id_]


def test_add_participant_returns_false_on_an_empty_register() -> None:
    case = make(
        VulnerabilityCase, attributed_to="https://example.org/actors/owner"
    )
    participant = make(
        CaseParticipant,
        attributed_to="https://example.org/actors/joiner",
        context=case.id_,
    )
    # No register entry, so no row to write: the participant is still added
    # and indexed, but the return value says its record gained nothing.
    assert case.add_participant(participant) is False
    assert participant.embargo_consents == []
    assert case.case_participants == [participant.id_]
    assert case.actor_participant_index == {
        "https://example.org/actors/joiner": participant.id_
    }


def test_add_participant_reports_a_row_for_a_later_register_entry() -> None:
    from test.support.embargo_register import propose

    case = make(
        VulnerabilityCase, attributed_to="https://example.org/actors/owner"
    )
    activate(case, _E1)
    participant = make(
        CaseParticipant,
        attributed_to="https://example.org/actors/joiner",
        context=case.id_,
    )
    assert case.add_participant(participant) is True
    propose(case, _E2)
    # Re-adding writes only the row for the new entry and reports it.
    assert case.add_participant(participant) is True
    assert [r.embargo_id for r in participant.embargo_consents] == [_E1, _E2]
    assert case.case_participants == [participant.id_]


def test_embargo_register_status_raises_for_an_unregistered_embargo() -> None:
    from vultron.core.states.embargo_register import EmbargoRegisterStatus
    from vultron.errors import VultronNotFoundError

    case = _case_with_register()
    assert case.embargo_register_status(_E1) is EmbargoRegisterStatus.ACTIVE
    with pytest.raises(VultronNotFoundError):
        case.embargo_register_status("https://example.org/embargoes/none")


@pytest.mark.spec("CM-18-001")
@pytest.mark.spec("CM-18-021")
def test_a_case_refuses_an_inline_participant_missing_a_row() -> None:
    from pydantic import ValidationError

    from test.support.embargo_register import register

    rowless = make(
        CaseParticipant,
        attributed_to="https://example.org/actors/p",
        context="urn:case",
    )
    with pytest.raises(ValidationError, match="no consent row"):
        make(
            VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="urn:case",
            embargo_register=register(active=_E1),
            case_participants=[rowless],
        )
    rowless.write_uninvited_rows([_E1])
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="urn:case",
        embargo_register=register(active=_E1),
        case_participants=[rowless],
    )
    assert case.active_participants == []


def _status_at(case: VulnerabilityCase, index: int) -> CaseStatus:
    status = case.case_statuses[index]
    assert isinstance(status, CaseStatus)
    return status


class TestVulnerabilityCaseAppendCaseStatusAtTheActInstant:
    """append_case_status stamps from the act's instant, ordered (CM-29-005).

    Each test holds :func:`no_clock`, so a stamp that read the clock fails
    rather than passing on a clock that happens to agree (ADR-0176).
    """

    _AT = datetime(2026, 5, 4, 12, 0, 0, 123456, tzinfo=UTC)

    @pytest.mark.spec("CS-13-002")
    def test_append_case_status_takes_its_time_from_the_act_instant(
        self,
    ) -> None:
        case = make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_ACTOR)
        case.current_status.published = self._AT - timedelta(hours=1)
        with no_clock():
            case.append_case_status(self._AT, pxa=CS_pxa.Pxa)
        appended = _status_at(case, -1)
        assert appended.published == self._AT
        assert appended.updated is None

    @pytest.mark.spec("CM-29-005")
    def test_two_appends_in_one_act_sort_in_append_order(self) -> None:
        case = make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_ACTOR)
        case.current_status.published = self._AT - timedelta(hours=1)
        with no_clock():
            case.append_case_status(self._AT, pxa=CS_pxa.Pxa)
            case.append_case_status(self._AT, pxa=CS_pxa.PXa)
        first, second = _status_at(case, -2), _status_at(case, -1)
        assert first.published == self._AT
        assert second.published == self._AT + timedelta(microseconds=1)
        assert case.current_status is second

    @pytest.mark.spec("CM-29-005")
    def test_bump_from_a_latest_ahead_of_the_instant_sorts_after_it(
        self,
    ) -> None:
        case = make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_ACTOR)
        latest = self._AT + timedelta(microseconds=500)
        case.current_status.published = latest
        with no_clock():
            case.append_case_status(self._AT, pxa=CS_pxa.Pxa)
        stamp = _status_at(case, -1).published
        assert stamp == latest + timedelta(microseconds=1)

    @pytest.mark.spec("CS-13-001")
    def test_a_naive_instant_is_refused_and_appends_nothing(self) -> None:
        case = make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_ACTOR)
        before = list(case.case_statuses)
        with pytest.raises(ValueError, match="timezone-aware"):
            case.append_case_status(
                self._AT.replace(tzinfo=None), pxa=CS_pxa.Pxa
            )
        assert case.case_statuses == before
