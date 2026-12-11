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

"""A recorded case's defensive facts, as the case scores read them (#6909).

No committed recording admits a case reference, so each case here is a
hand-built ledger (``test/measure/history/test_defense.py``).
"""

from __future__ import annotations

import pytest

from test.measure.history.builders import (
    VENDOR,
    Ledger,
    add_reference,
    case_reference,
    publish,
    seat_vendor,
    status,
)
from vultron.measure.baselines import (
    Availability,
    Defenses,
    Event,
    EventKind,
)
from vultron.measure.scoring import (
    CaseRecord,
    ScopeScore,
    TermScore,
    score_case,
)
from vultron.measure.sequences import case_state_sequences
from vultron.measure.standing import case_standing
from vultron.measure.standing.desiderata import DesideratumStatus

K = EventKind

_F_BEFORE_M = r"$\evF \prec \evM$"
_F_BEFORE_P = r"$\evF \prec \evP$"
_FALLBACK = r"$(\evF \lor \evM) \prec \evP$"


def _ledger(
    *, mitigation_first: bool = False, fix_after_public: bool = False
) -> Ledger:
    """One vendor validates, accepts and fixes, then the case goes public;
    with *mitigation_first*, a private mitigation is admitted before the
    fix, and with *fix_after_public* the fix comes only after P."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-Va", VENDOR, "VALID", vf="Vf"))
    ledger.add_status(VENDOR, status("v-Ac", VENDOR, "ACCEPTED", vf="Vf"))
    if mitigation_first:
        add_reference(ledger, case_reference("urn:uuid:ref-m", "mitigation"))
    if fix_after_public:
        publish(ledger, "Pxa")
    ledger.add_status(VENDOR, status("v-F", VENDOR, "ACCEPTED", vf="VF"))
    if not fix_after_public:
        publish(ledger, "Pxa")
    return ledger


def _term(ledger: Ledger, notation: str) -> TermScore:
    (vendor,) = score_case(ledger.history()).vendors
    assert isinstance(vendor.scope, ScopeScore)
    (term,) = [t for t in vendor.scope.end.terms if t.notation == notation]
    return term


@pytest.mark.spec("CEH-12-007")
def test_a_recorded_fix_first_earns_the_original_and_its_fallback() -> None:
    """The case records a fix before P and no mitigation ever."""
    ledger = _ledger()
    history = ledger.history()
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.position(Event(K.MITIGATION), (VENDOR,)) is None
    assert _term(ledger, _FALLBACK).met == 1
    assert _term(ledger, _F_BEFORE_P).met == 1


@pytest.mark.spec("CEH-12-013")
def test_a_recorded_case_scores_no_fix_first_desideratum() -> None:
    """``F ≺ M`` is contested, so no case score holds it (#7281)."""
    (vendor,) = score_case(_ledger().history()).vendors
    assert isinstance(vendor.scope, ScopeScore)
    assert _F_BEFORE_M not in {t.notation for t in vendor.scope.end.terms}


@pytest.mark.spec("CEH-12-007")
def test_the_record_reads_each_defensive_fact_at_its_entry() -> None:
    ledger = _ledger()
    private = add_reference(
        ledger, case_reference("urn:uuid:ref-dt", "signature")
    )
    public = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-m",
            "mitigation",
            visibility="public_not_disclosing",
            publisher=VENDOR,
        ),
    )
    history = ledger.history()
    record = CaseRecord(history, case_state_sequences(history).sequences)
    vendors = (VENDOR,)
    assert record.position(Event(K.DETECTION), vendors) == private
    assert record.position(Event(K.DETECTION_PUBLISHED), vendors) is None
    # A public mitigation with none before it makes it available at once.
    assert record.position(Event(K.MITIGATION), vendors) == public
    assert record.position(Event(K.MITIGATION_PUBLISHED), vendors) == public
    assert record.state((record.path(VENDOR),)).defenses == Defenses(
        mitigation=Availability.PUBLISHED,
        detection=Availability.AVAILABLE,
    )


@pytest.mark.spec("CEH-12-007")
def test_fix_published_is_read_at_its_entry() -> None:
    ledger = _ledger()
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-p", "patch", visibility="public_not_disclosing"
        ),
    )
    history = ledger.history()
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.position(Event(K.FIX_PUBLISHED), (VENDOR,)) == at
    state = record.state((record.path(VENDOR),))
    assert state.defenses.fix_published


@pytest.mark.spec("CEH-12-007")
@pytest.mark.spec("CEH-12-016")
def test_a_standing_reads_a_group_and_its_defensive_facts() -> None:
    """The case's standing names a group's members, in event-kind order,
    and reads the recorded mitigation: the fix comes only after P, so the
    mitigation alone meets the fallback, and ``F ≺ P`` is broken."""
    ledger = _ledger(mitigation_first=True, fix_after_public=True)
    record = case_standing(ledger.case_ledger())
    (vendor,) = [p for p in record.participants if p.desiderata]
    by_notation = {d.notation: d for d in vendor.desiderata}
    fallback = by_notation[_FALLBACK]
    assert fallback.before == (K.F, K.MITIGATION)
    assert fallback.after is K.P
    assert fallback.status is DesideratumStatus.MET
    assert by_notation[_F_BEFORE_P].status is DesideratumStatus.BROKEN
    assert _F_BEFORE_M not in by_notation
    # Without the mitigation, the same late fix breaks the fallback too.
    late = case_standing(_ledger(fix_after_public=True).case_ledger())
    (alone,) = [p for p in late.participants if p.desiderata]
    statuses = {d.notation: d.status for d in alone.desiderata}
    assert statuses[_FALLBACK] is DesideratumStatus.BROKEN
