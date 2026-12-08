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

"""A multi-party case's per-vendor scores, median and spread (#6069, ADR-0182)."""

from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    DEPLOYER,
    OWNER,
    VENDOR,
    VENDOR_2,
    Ledger,
    exit_embargo,
    publish,
    seat_vendor,
    status,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import RECORDINGS_DIR
from vultron.measure.history import read_case_event_histories
from vultron.measure.scoring import (
    AcrossVendors,
    CaseScoreSummary,
    PartScore,
    ScopeScore,
    UnscoredScope,
    VendorScore,
    score_case,
)
from vultron.measure.sequences import (
    UnprojectableParticipant,
    UnprojectableReason,
    case_state_sequences,
)

_RECORDINGS = sorted(RECORDINGS_DIR.glob("*/case-actor.jsonl"))
_SCORES = ("expected", "best", "worst")
_THREAT = {"kind": "THREAT_SIGNAL", "signals": ["P"]}
_UNSCORED = UnscoredScope(reason="a rule the joint model has")


def _multi_party_ledger() -> Ledger:
    """A vendor that also deploys and fixes, a second vendor that does not,
    and a deployer with no Vendor role; then the case goes public."""
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add_status(OWNER, status("owner-v", OWNER, "VALID"))
    seat_vendor(ledger, VENDOR, "vf", deployer=True)
    ledger.add_status(
        VENDOR, status("v-V", VENDOR, "RECEIVED", vf="Vf", d="d")
    )
    seat_vendor(ledger, VENDOR_2, "Vf")
    ledger.add_status(VENDOR, status("v-Va", VENDOR, "VALID", vf="Vf", d="d"))
    ledger.add_status(
        VENDOR, status("v-Ac", VENDOR, "ACCEPTED", vf="Vf", d="d")
    )
    ledger.add_status(
        VENDOR, status("v-F", VENDOR, "ACCEPTED", vf="VF", d="d")
    )
    ledger.add_status(
        VENDOR, status("v-D", VENDOR, "ACCEPTED", vf="VF", d="D")
    )
    ledger.add_status(
        DEPLOYER,
        status("dep-r", DEPLOYER, "RECEIVED", d="d", roles=("DEPLOYER",)),
    )
    ledger.add_status(
        DEPLOYER,
        status("dep-d", DEPLOYER, "RECEIVED", d="D", roles=("DEPLOYER",)),
    )
    publish(ledger, "Pxa")
    exit_embargo(ledger, cause=_THREAT)
    return ledger


def _two_party_ledger() -> Ledger:
    """One vendor, aware and fixed, and the case goes public."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-Va", VENDOR, "VALID", vf="Vf"))
    ledger.add_status(VENDOR, status("v-Ac", VENDOR, "ACCEPTED", vf="Vf"))
    ledger.add_status(VENDOR, status("v-F", VENDOR, "ACCEPTED", vf="VF"))
    publish(ledger, "Pxa")
    exit_embargo(ledger, cause=_THREAT)
    return ledger


def _vendor(
    participant: str, prefix: str, scope: ScopeScore | UnscoredScope
) -> VendorScore:
    return VendorScore(
        participant=participant,
        sequence=tuple(CSEvent(e) for e in prefix),
        scope=scope,
    )


def _summary(*vendors: VendorScore, **fields: Any) -> CaseScoreSummary:
    return CaseScoreSummary(
        case_id="urn:uuid:case-1",
        vendors=vendors,
        **fields,
    )


# ---------------------------------------------------------------------------
# AC-1: each vendor's score, their median and spread, the unprojectable
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-05-001")
@pytest.mark.spec("CEH-05-006")
def test_each_vendor_is_scored_alone_on_its_own_sequence() -> None:
    history = _multi_party_ledger().history()
    sequences = case_state_sequences(history)
    summary = score_case(history)
    assert summary.case_id == sequences.case_id
    assert [v.sequence for v in summary.vendors] == [
        s.kinds for s in sequences.sequences
    ]
    assert [v.participant for v in summary.vendors] == [VENDOR, VENDOR_2]
    assert ["".join(v.sequence) for v in summary.vendors] == [
        "VFDP",
        "VP",
    ]


@pytest.mark.parametrize("which", _SCORES)
def test_the_summary_reports_each_scores_median_and_spread(which: str) -> None:
    summary = score_case(_multi_party_ledger().history())
    first, second = (getattr(v.total, which) for v in summary.vendors)
    across = getattr(summary, which)
    assert across is not None
    assert first != second
    assert across.median == (first + second) / 2
    assert across.lowest == min(first, second)
    assert across.highest == max(first, second)
    assert across.spread == abs(first - second)


def test_a_vendors_score_has_an_end_part_and_an_embargo_part() -> None:
    """The end part is one walk over every theme but Embargo, the original
    twelve included; the total adds the end part to the embargo part
    (ADR-0200, ADR-0234)."""
    for vendor in score_case(_multi_party_ledger().history()).vendors:
        scope = vendor.scope
        assert isinstance(scope, ScopeScore)
        end, embargo = vendor.end, vendor.embargo
        assert end == PartScore.of((scope.end,))
        assert embargo == PartScore.of((scope.embargo,))
        assert end is not None
        assert embargo is not None
        assert vendor.total == PartScore.of((end, embargo))


@pytest.mark.spec("CEH-05-007")
def test_every_unprojectable_participant_is_listed_with_its_reason() -> None:
    history = _multi_party_ledger().history()
    sequences = case_state_sequences(history)
    summary = score_case(history)
    assert summary.unprojectable == tuple(sequences.unprojectable)
    (deployer,) = [
        u for u in summary.unprojectable if u.participant == DEPLOYER
    ]
    assert deployer.reason is UnprojectableReason.NO_VENDOR_AWARENESS
    assert summary.for_participant(DEPLOYER) is None
    assert summary.for_participant(VENDOR) == summary.vendors[0]


def test_the_summary_serializes_its_medians_and_spreads() -> None:
    summary = score_case(_multi_party_ledger().history())
    dumped = summary.model_dump()
    for which in _SCORES:
        assert set(dumped[which]) == {"median", "lowest", "highest", "spread"}
        for vendor in dumped["vendors"]:
            for part in ("end", "embargo", "total"):
                assert set(vendor[part]) == set(_SCORES)
    assert {u["participant"] for u in dumped["unprojectable"]} >= {DEPLOYER}


# ---------------------------------------------------------------------------
# AC-2: a two-party case reduces to its one vendor's score
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("which", _SCORES)
def test_a_two_party_case_is_its_one_vendors_score_with_zero_spread(
    which: str,
) -> None:
    history = _two_party_ledger().history()
    summary = score_case(history)
    (only,) = case_state_sequences(history).sequences
    (vendor,) = summary.vendors
    assert vendor.sequence == only.kinds
    assert vendor.total is not None
    value = getattr(vendor.total, which)
    across = getattr(summary, which)
    assert across == AcrossVendors(median=value, lowest=value, highest=value)
    assert across.spread == 0


# ---------------------------------------------------------------------------
# The median and spread themselves
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("scores", "median", "spread"),
    [
        ([Fraction(3)], Fraction(3), Fraction(0)),
        ([Fraction(5), Fraction(1), Fraction(2)], Fraction(2), Fraction(4)),
        (
            [Fraction(1), Fraction(4), Fraction(2), Fraction(9)],
            Fraction(3),
            Fraction(8),
        ),
        ([Fraction(1, 3), Fraction(1, 2)], Fraction(5, 12), Fraction(1, 6)),
    ],
)
def test_the_median_is_unweighted_and_the_spread_is_the_range(
    scores: list[Fraction], median: Fraction, spread: Fraction
) -> None:
    across = AcrossVendors.of(scores)
    assert across.median == median
    assert across.spread == spread
    assert isinstance(across.median, Fraction)


def test_a_median_of_no_vendors_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one vendor"):
        AcrossVendors.of([])


def test_a_median_outside_the_range_is_refused() -> None:
    with pytest.raises(ValidationError, match="not between"):
        AcrossVendors(
            median=Fraction(5), lowest=Fraction(1), highest=Fraction(2)
        )


def test_a_case_with_no_vendor_lists_its_participants_and_has_no_median() -> (
    None
):
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add_status(
        DEPLOYER,
        status("dep-d", DEPLOYER, "RECEIVED", d="D", roles=("DEPLOYER",)),
    )
    summary = score_case(ledger.history())
    assert summary.vendors == ()
    assert DEPLOYER in {u.participant for u in summary.unprojectable}
    assert (summary.expected, summary.best, summary.worst) == (
        None,
        None,
        None,
    )


def test_a_vendor_with_no_extended_score_leaves_the_case_with_no_median() -> (
    None
):
    """A median over the other vendors would read as one over all of them."""
    scored = score_case(_two_party_ledger().history()).vendors[0]
    unscored = _vendor(VENDOR_2, "V", _UNSCORED)
    assert (unscored.end, unscored.embargo, unscored.total) == (
        None,
        None,
        None,
    )
    summary = _summary(scored, unscored)
    assert (summary.expected, summary.best, summary.worst) == (
        None,
        None,
        None,
    )


# ---------------------------------------------------------------------------
# One answer per participant
# ---------------------------------------------------------------------------


def test_a_vendor_scored_twice_is_refused() -> None:
    with pytest.raises(ValidationError, match="scored twice"):
        _summary(
            _vendor(VENDOR, "V", _UNSCORED),
            _vendor(VENDOR, "VF", _UNSCORED),
        )


def test_a_participant_both_scored_and_unprojectable_is_refused() -> None:
    with pytest.raises(
        ValidationError,
        match="both scored and reported unprojectable",
    ):
        _summary(
            _vendor(VENDOR, "V", _UNSCORED),
            unprojectable=(
                UnprojectableParticipant(
                    participant=VENDOR,
                    reason=UnprojectableReason.NO_CASE_STATE_EVENTS,
                    detail="no events",
                ),
            ),
        )


@pytest.mark.spec("CEH-05-006")
def test_the_summary_holds_no_case_wide_sequence() -> None:
    """Several vendors' sequences are never combined (CEH-05-006)."""
    fields = set(CaseScoreSummary.model_fields) | set(
        CaseScoreSummary.model_computed_fields
    )
    assert fields == {
        "case_id",
        "vendors",
        "unprojectable",
        "expected",
        "best",
        "worst",
    }


# ---------------------------------------------------------------------------
# Every committed recording
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", _RECORDINGS, ids=lambda p: p.parent.name)
def test_every_recording_summarizes_each_vendor_once(path: Path) -> None:
    (history,) = read_case_event_histories([path]).histories.values()
    sequences = case_state_sequences(history)
    summary = score_case(history)
    assert [v.participant for v in summary.vendors] == [
        s.participant for s in sequences.sequences
    ]
    assert summary.unprojectable == tuple(sequences.unprojectable)
    for which in _SCORES:
        scores = sorted(getattr(v.total, which) for v in summary.vendors)
        across = getattr(summary, which)
        if not scores:
            assert across is None
            continue
        middle = len(scores) // 2
        median = (
            scores[middle]
            if len(scores) % 2
            else (scores[middle - 1] + scores[middle]) / 2
        )
        assert across.median == median
        assert across.spread == scores[-1] - scores[0]
