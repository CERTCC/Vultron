#!/usr/bin/env python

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

"""Which evidence of a status's bases is new to a case (CM-34-014), and
which claims of a status no evidence supports (RSH-07-010)."""

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import (
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import PxaDimension
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.note import VultronNote
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    PublicStateBasis,
)
from vultron.core.services.basis_evidence import (
    EvidenceLift,
    basis_evidence,
    evidence_lift,
    new_claims,
    received_new_claims,
    received_unsupported_signals,
    unsupported_signals,
)
from vultron.core.states.cs import CS_pxa
from vultron.errors import VultronOwnRecordMissingError

ACTOR_ID = "https://example.org/actors/case-actor"
CASE_ID = "https://example.org/cases/case-01"


def _reference(name: str, href: str | None = None) -> CaseReference:
    return make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=f"https://example.org/refs/{name}",
        url=CaseReferenceLink(href=href or f"https://news.example/{name}"),
    )


def _basis(
    *evidence: CaseReference, signal: ThreatSignal = ThreatSignal.P
) -> PublicStateBasis:
    return PublicStateBasis(
        signal=signal,
        made_public_by=(
            MadePublicBy.OUTSIDE if signal is not ThreatSignal.A else None
        ),
        evidence=list(evidence),
    )


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=ACTOR_ID)


@pytest.fixture
def case() -> VulnerabilityCase:
    return make(VulnerabilityCase, id_=CASE_ID, attributed_to=ACTOR_ID)


def test_basis_evidence_flattens_every_basis_in_order() -> None:
    a, b, c = _reference("a"), _reference("b"), _reference("c")

    assert basis_evidence(
        [_basis(a, b), _basis(signal=ThreatSignal.A), _basis(c, a)]
    ) == [a, b, c, a]


@pytest.mark.spec("CM-34-014")
def test_every_new_reference_is_lifted_once_in_order(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    """A repeat by id or by link, in another basis, counts once."""
    a, b = _reference("a"), _reference("b")
    same_link_as_a = _reference("a-again", href=a.url.href)

    lift = evidence_lift(
        dl, case, [_basis(a), _basis(b, a), _basis(same_link_as_a, b)]
    )

    assert lift == EvidenceLift(new=(a, b))


@pytest.mark.spec("CM-34-014")
@pytest.mark.parametrize("inline", [False, True], ids=["by-id", "inline"])
def test_a_reference_the_case_lists_is_not_new(
    dl: SqliteDataLayer, case: VulnerabilityCase, inline: bool
) -> None:
    """Held by id or by link, listed by id or inline."""
    held = _reference("held")
    if inline:
        case.case_references = [held]
    else:
        dl.create(held)
        case.case_references = [held.id_]
    same_link = _reference("same-link", href=held.url.href)
    same_id = make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=held.id_,
        url=CaseReferenceLink(href="https://news.example/moved"),
    )
    fresh = _reference("fresh")

    lift = evidence_lift(dl, case, [_basis(held, same_link, same_id, fresh)])

    assert lift == EvidenceLift(new=(fresh,))


@pytest.mark.spec("CM-34-014")
def test_an_id_naming_another_object_clashes(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    """A clash is reported once, and does not hold its link: another
    reference to the same link under a free id is new."""
    taken = _reference("taken")
    dl.create(make(VultronNote, id_=taken.id_, content="not a reference"))
    free = _reference("free", href=taken.url.href)

    lift = evidence_lift(dl, case, [_basis(taken, taken), _basis(free)])

    assert lift == EvidenceLift(new=(free,), clashing=(taken,))


def test_a_stored_copy_of_the_same_reference_is_new_not_a_clash(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    """Another case's lift leaves the reference stored; it is new here as
    the stored copy, so the entry carries what the store lists."""
    stored = _reference("shared")
    dl.create(stored)
    sent = make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=stored.id_,
        name="the sender's own title",
        url=CaseReferenceLink(href=stored.url.href),
    )

    lift = evidence_lift(dl, case, [_basis(sent)])

    assert lift == EvidenceLift(new=(stored,))
    assert lift.new[0].name is None


def test_a_listed_id_the_store_cannot_read_is_a_broken_store(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    case.case_references = ["https://example.org/refs/missing"]

    with pytest.raises(VultronOwnRecordMissingError):
        evidence_lift(dl, case, [_basis(_reference("a"))])


def test_bases_with_no_evidence_read_none_of_the_case_references(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    """A status with nothing to lift never depends on the case's listing,
    so one broken listed id cannot fail an unrelated status update."""
    case.case_references = ["https://example.org/refs/missing"]

    lift = evidence_lift(dl, case, [_basis(), _basis(signal=ThreatSignal.A)])

    assert lift == EvidenceLift()


@pytest.mark.spec("CM-34-014")
def test_a_later_reference_reusing_an_earlier_id_is_held(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> None:
    """Within one status, a reference whose id an earlier one took is the
    same reference by id, whatever its link, so it is not lifted again."""
    first = _reference("a")
    same_id = make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=first.id_,
        url=CaseReferenceLink(href="https://news.example/elsewhere"),
    )

    lift = evidence_lift(dl, case, [_basis(first), _basis(same_id)])

    assert lift == EvidenceLift(new=(first,))


def _status(pxa: CS_pxa, *bases: PublicStateBasis) -> CaseStatus:
    return make(
        CaseStatus,
        context=CASE_ID,
        pxa=PxaDimension(state=pxa),
        public_state_basis=list(bases),
    )


class TestUnsupportedSignals:
    """A claim is supported when a basis for it links evidence (RSH-07-010)."""

    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.parametrize(
        ("current", "reported", "bases", "expected"),
        [
            pytest.param(
                CS_pxa.pxa, CS_pxa.Pxa, (), [ThreatSignal.P], id="P-none"
            ),
            pytest.param(
                CS_pxa.pxa,
                CS_pxa.PXA,
                (),
                [ThreatSignal.P, ThreatSignal.X, ThreatSignal.A],
                id="PXA-none",
            ),
            pytest.param(
                CS_pxa.pxa,
                CS_pxa.Pxa,
                (PublicStateBasis(signal=ThreatSignal.P),),
                [ThreatSignal.P],
                id="basis-without-evidence",
            ),
            pytest.param(
                CS_pxa.pxa,
                CS_pxa.Pxa,
                (PublicStateBasis(signal=ThreatSignal.X),),
                [ThreatSignal.P],
                id="evidence-free-X-basis-supports-nothing",
            ),
            pytest.param(CS_pxa.Pxa, CS_pxa.Pxa, (), [], id="P-held"),
            pytest.param(CS_pxa.pxa, CS_pxa.pxa, (), [], id="no-claim"),
            pytest.param(
                CS_pxa.Pxa, CS_pxa.PxA, (), [ThreatSignal.A], id="A-new"
            ),
        ],
    )
    def test_unsupported_new_claims(
        self,
        current: CS_pxa,
        reported: CS_pxa,
        bases: tuple[PublicStateBasis, ...],
        expected: list[ThreatSignal],
    ) -> None:
        assert (
            unsupported_signals(_status(current), _status(reported, *bases))
            == expected
        )

    @pytest.mark.spec("RSH-07-010")
    def test_evidence_supports_its_own_signal(self) -> None:
        reported = _status(
            CS_pxa.PxA,
            _basis(_reference("p")),
            _basis(_reference("a"), signal=ThreatSignal.A),
        )
        assert unsupported_signals(_status(CS_pxa.pxa), reported) == []

    @pytest.mark.spec("RSH-07-010")
    def test_evidence_for_x_supports_p(self) -> None:
        reported = _status(
            CS_pxa.PXa, _basis(_reference("x"), signal=ThreatSignal.X)
        )
        assert unsupported_signals(_status(CS_pxa.pxa), reported) == []

    @pytest.mark.spec("RSH-07-010")
    def test_evidence_for_p_does_not_support_x(self) -> None:
        reported = _status(CS_pxa.PXa, _basis(_reference("p")))
        assert unsupported_signals(_status(CS_pxa.pxa), reported) == [
            ThreatSignal.X
        ]


class TestReceivedUnsupportedSignals:
    """The stored received status's claims, against the stored case."""

    def test_a_missing_status_is_a_broken_store(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        dl.create(case)
        with pytest.raises(VultronOwnRecordMissingError):
            received_unsupported_signals(
                dl, CASE_ID, "https://example.org/statuses/missing"
            )

    def test_a_missing_case_is_a_broken_store(
        self, dl: SqliteDataLayer
    ) -> None:
        with pytest.raises(VultronOwnRecordMissingError):
            received_unsupported_signals(
                dl, CASE_ID, "https://example.org/statuses/missing"
            )

    @pytest.mark.spec("RSH-07-010")
    def test_a_status_embedding_no_case_status_claims_nothing(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        from vultron.core.models.participant_status import ParticipantStatus

        status = make(ParticipantStatus, context=CASE_ID)
        dl.create(case)
        dl.create(status)
        assert received_unsupported_signals(dl, CASE_ID, status.id_) == []

    @pytest.mark.spec("RSH-07-010")
    def test_a_stored_unsupported_claim_is_named(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        from test.support.act_clock import ACT_AT
        from vultron.core.models.participant_status import ParticipantStatus

        case.append_case_status(ACT_AT, pxa=CS_pxa.pxa)
        status = make(
            ParticipantStatus,
            context=CASE_ID,
            case_status=_status(CS_pxa.Pxa),
        )
        dl.create(case)
        dl.create(status)
        assert received_unsupported_signals(dl, CASE_ID, status.id_) == [
            ThreatSignal.P
        ]


class TestNewClaims:
    """A new claim is a signal the report sets and the case does not."""

    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.parametrize(
        ("current", "reported", "expected"),
        [
            pytest.param(CS_pxa.pxa, CS_pxa.pxa, [], id="none"),
            pytest.param(CS_pxa.Pxa, CS_pxa.Pxa, [], id="held"),
            pytest.param(
                CS_pxa.Pxa,
                CS_pxa.PXA,
                [ThreatSignal.X, ThreatSignal.A],
                id="held-P-new-X-A",
            ),
        ],
    )
    def test_new_claims(
        self, current: CS_pxa, reported: CS_pxa, expected: list[ThreatSignal]
    ) -> None:
        assert new_claims(_status(current), _status(reported)) == expected

    @pytest.mark.spec("RSH-07-009")
    def test_a_stored_status_names_its_new_claims(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        from test.support.act_clock import ACT_AT
        from vultron.core.models.participant_status import ParticipantStatus

        case.append_case_status(ACT_AT, pxa=CS_pxa.pxa)
        status = make(
            ParticipantStatus,
            context=CASE_ID,
            case_status=_status(CS_pxa.pXa, _basis(_reference("x"))),
        )
        dl.create(case)
        dl.create(status)
        assert received_new_claims(dl, CASE_ID, status.id_) == [ThreatSignal.X]

    @pytest.mark.spec("RSH-07-009")
    def test_a_status_embedding_no_case_status_claims_nothing(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        from vultron.core.models.participant_status import ParticipantStatus

        status = make(ParticipantStatus, context=CASE_ID)
        dl.create(case)
        dl.create(status)
        assert received_new_claims(dl, CASE_ID, status.id_) == []
