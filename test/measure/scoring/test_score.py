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

"""Scoring a vendor's case on the one-vendor walk (#6068, ADR-0182, ADR-0234)."""

from fractions import Fraction
from pathlib import Path

import pytest
from pydantic import ValidationError

from test.measure.history.builders import VENDOR, Ledger, publish, seat_vendor
from test.support.fresh_imports import loaded_under
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import RECORDINGS_DIR
from vultron.measure import scoring
from vultron.measure.baselines import (
    ONE_VENDOR_MODEL,
    ORIGINAL,
    Event,
    EventKind,
    baseline,
    replay,
)
from vultron.measure.history import read_case_event_histories
from vultron.measure.scoring import (
    UnscoredScope,
    VendorScore,
    model,
    scope,
    score_case,
    walk_score,
)
from vultron.measure.sequences import Placement, case_state_sequences

# ---------------------------------------------------------------------------
# A vendor's sequence must be a valid case-state history prefix
# ---------------------------------------------------------------------------


@pytest.mark.spec("CSB-17-005")
@pytest.mark.parametrize(
    ("events", "why"),
    [
        ("FV", "'F' cannot fire"),
        ("XA", "ephemeral"),
        ("VV", "more than once"),
    ],
)
def test_a_vendor_score_refuses_a_sequence_that_is_not_a_prefix(
    events: str, why: str
) -> None:
    with pytest.raises(ValidationError) as caught:
        VendorScore(
            participant=VENDOR,
            sequence=tuple(CSEvent(e) for e in events),
            scope=UnscoredScope(reason="not walked"),
        )
    assert why in str(caught.value)
    assert f"{events} is not a valid case-state history prefix" in str(
        caught.value
    )


# ---------------------------------------------------------------------------
# Per-vendor sequences
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-05-005")
@pytest.mark.spec("CEH-05-009")
def test_a_vendor_sequence_keeps_its_implied_events() -> None:
    """Recorded ``V, X, A``: ``pX`` forces ``P``, so the projection implies
    it and the vendor's sequence is ``VXPA``."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    publish(ledger, "pXa")
    publish(ledger, "pXA")
    (sequence,) = case_state_sequences(ledger.history()).sequences
    assert Placement.IMPLIED in {m.placement for m in sequence.events}

    (scored,) = score_case(ledger.history()).vendors
    assert scored.participant == VENDOR
    assert "".join(scored.sequence) == "VXPA"


_RECORDINGS = sorted(RECORDINGS_DIR.glob("*/case-actor.jsonl"))


@pytest.mark.spec("CEH-05-005")
@pytest.mark.parametrize("path", _RECORDINGS, ids=lambda p: p.parent.name)
def test_every_vendor_of_a_recording_gets_a_score_and_a_range(
    path: Path,
) -> None:
    (history,) = read_case_event_histories([path]).histories.values()
    sequences = case_state_sequences(history).sequences
    vendors = score_case(history).vendors
    assert [v.participant for v in vendors] == [
        s.participant for s in sequences
    ]
    for sequence, scored in zip(sequences, vendors, strict=True):
        assert scored.sequence == sequence.kinds
        if scored.total is not None:
            total = scored.total
            assert total.worst <= total.expected <= total.best


def test_some_recording_has_a_vendor_to_score() -> None:
    assert any(
        case_state_sequences(h).sequences
        for path in _RECORDINGS
        for h in read_case_event_histories([path]).histories.values()
    )


# ---------------------------------------------------------------------------
# The scorer never reaches the legacy case-state package
# ---------------------------------------------------------------------------


def test_the_scorer_loads_no_legacy_case_state_module() -> None:
    """``notes/case-state-model.md``: new code validates through
    ``vultron.core.states.cs_invariants``, never ``vultron.core.case_states``.

    Indirect imports count too, so ask a fresh interpreter.
    """
    modules = [m.__name__ for m in (scoring, model, scope)]
    assert loaded_under(modules, ["vultron.core.case_states"]) == []


# ---------------------------------------------------------------------------
# The worked examples of judging_against_chance.md
# ---------------------------------------------------------------------------


def _vendor(kind: EventKind) -> Event:
    return Event(kind, 1)


_K = EventKind
#: The vendor is aware, has validated and accepted the report, and has a
#: fix ready; nothing else has happened.
_FIX_READY = (_K.V, _K.VALIDATED, _K.ACCEPTED, _K.F)


def test_the_docs_complete_history_example_holds() -> None:
    """A history that meets all twelve scores the sum of their weights."""
    total = sum((1 - baseline(d) for d in ORIGINAL), Fraction(0))
    assert total == Fraction(127, 16)
    assert round(float(total), 2) == 7.94


@pytest.mark.parametrize(
    ("steps", "worst", "expected", "best"),
    [
        (_FIX_READY, 3.81, 5.77, 7.94),
        ((*_FIX_READY, _K.D), 6.60, 7.33, 7.94),
    ],
)
def test_the_docs_worked_example_holds(
    steps: tuple[EventKind, ...], worst: float, expected: float, best: float
) -> None:
    """Pins the figures of the example "A case in which the vendor has a fix
    ready", the twelve scored on the one-vendor walk."""
    prefix = replay(ONE_VENDOR_MODEL, [_vendor(k) for k in steps])
    result = walk_score(prefix, ORIGINAL)
    assert round(float(result.worst), 2) == worst
    assert round(float(result.expected), 2) == expected
    assert round(float(result.best), 2) == best
