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
"""Embargo breaches: one per embargo P or X reached while it was in force.

A breach belongs to the case.  What each status said about it is a
perspective kept beside the others, never a count against a participant
(maintainer, 2026-12-08, ADR-0226).
"""

from datetime import datetime

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    CM,
    EMBARGO,
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    basis,
    case_status,
    embargo,
    exit_embargo,
    publish,
    seat_vendor,
    status,
)
from vultron.core.models.public_state_basis import MadePublicBy
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import PublicStateObservation
from vultron.measure.preferences import (
    EmbargoBreach,
    ParticipantPathCounts,
    path_preferences,
)


def _case_with_vendor() -> Ledger:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    return ledger


def _report(
    ledger: Ledger,
    pxa: str,
    bases: list[dict[str, object]] | None = None,
    *,
    actor: str = VENDOR,
) -> int:
    """*actor*'s status reporting *pxa*, stating *bases*."""
    return ledger.add_status(
        actor,
        status(
            f"{actor}-{pxa}",
            actor,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(f"{actor}-cs-{pxa}", pxa, bases=bases),
        ),
    )


def _breaches(ledger: Ledger) -> list[EmbargoBreach]:
    return path_preferences(*ledger.derived()).case.embargo_breaches


def _only(ledger: Ledger) -> EmbargoBreach:
    (breach,) = _breaches(ledger)
    return breach


def _said(breach: EmbargoBreach) -> list[tuple[str | None, object]]:
    """Who reported each perspective, and who it says made it public."""
    return [(p.reporter, p.made_public_by) for p in breach.perspectives]


# ---------------------------------------------------------------------------
# One breach, with every perspective (CEH-08-007, CEH-08-008)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-08-007")
@pytest.mark.spec("CEH-08-008")
def test_a_breach_by_the_senders_own_basis_is_one_case_breach() -> None:
    ledger = _case_with_vendor()
    report = _report(
        ledger, "Pxa", [basis("P", "SENDER", evidence=("https://v.example",))]
    )
    breach = _only(ledger)
    assert breach.embargo_id == EMBARGO
    assert breach.signals == [CSEvent.P]
    assert breach.first_log_index == report
    assert _said(breach) == [(VENDOR, MadePublicBy.SENDER)]
    assert [r.url.href for r in breach.evidence] == ["https://v.example"]


@pytest.mark.spec("CEH-08-007")
@pytest.mark.spec("CEH-08-008")
def test_a_participant_named_by_another_is_a_perspective_not_a_count() -> None:
    """The reporter names the vendor: the breach holds that perspective,
    and no participant's counts change (CEH-08-009)."""
    ledger = _case_with_vendor()
    _report(
        ledger,
        "Pxa",
        [basis("P", "PARTICIPANT", participant=VENDOR)],
        actor=REPORTER,
    )
    breach = _only(ledger)
    (perspective,) = breach.perspectives
    assert perspective.reporter == REPORTER
    assert perspective.basis is not None
    assert perspective.basis.participant == VENDOR
    assert "embargo_breaches" not in ParticipantPathCounts.model_fields


@pytest.mark.spec("CEH-08-009")
def test_a_basis_changes_no_count_but_the_breach() -> None:
    """The same case, with and without bases naming who made it public:
    every participant's counts and every other case count are the same, so
    no basis is counted against anyone."""

    def counts(with_bases: bool) -> tuple[object, dict[str, object]]:
        ledger = _case_with_vendor()
        _report(
            ledger,
            "Pxa",
            [basis("P", "SENDER")] if with_bases else None,
        )
        _report(
            ledger,
            "PXa",
            [basis("P", "PARTICIPANT", participant=VENDOR)]
            if with_bases
            else None,
            actor=REPORTER,
        )
        preferences = path_preferences(*ledger.derived())
        case = preferences.case.model_dump(exclude={"embargo_breaches"})
        return preferences.participants, case

    assert counts(with_bases=True) == counts(with_bases=False)


@pytest.mark.spec("CEH-08-007")
@pytest.mark.spec("CEH-08-008")
def test_an_outside_leak_is_a_breach_with_its_evidence() -> None:
    ledger = _case_with_vendor()
    _report(
        ledger, "Pxa", [basis("P", "OUTSIDE", evidence=("https://news.ex",))]
    )
    breach = _only(ledger)
    assert _said(breach) == [(VENDOR, MadePublicBy.OUTSIDE)]
    assert [r.url.href for r in breach.evidence] == ["https://news.ex"]


@pytest.mark.spec("CEH-08-007")
@pytest.mark.spec("CEH-08-008")
def test_a_status_with_no_basis_is_a_breach_of_unknown_cause() -> None:
    """A case whose participants send no basis measures as today, with the
    cause unknown (RSH-09-015)."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    publish(ledger, "Pxa")
    exit_embargo(ledger, {"kind": "THREAT_SIGNAL", "signals": ["P"]})
    breach = _only(ledger)
    assert _said(breach) == [
        (VENDOR, MadePublicBy.UNKNOWN),
        (CM, MadePublicBy.UNKNOWN),
    ]
    assert breach.evidence == []


@pytest.mark.spec("CEH-08-008")
@pytest.mark.spec("CEH-08-009")
def test_i_posted_it_and_i_saw_it_are_one_breach_side_by_side() -> None:
    """Maintainer, 2026-12-08: "even if participant A says 'I posted it',
    that's still just one of the facts of the evidence for 'it's public'"."""
    ledger = _case_with_vendor()
    _report(
        ledger, "Pxa", [basis("P", "SENDER", evidence=("https://r.example",))]
    )
    _report(
        ledger,
        "Pxa",
        [basis("P", "OUTSIDE", evidence=("https://r.example",))],
        actor=OWNER,
    )
    publish(
        ledger,
        "Pxa",
        bases=[
            basis(
                "P",
                "PARTICIPANT",
                participant=VENDOR,
                evidence=("https://r.example", "https://m.example"),
            )
        ],
    )
    breach = _only(ledger)
    assert _said(breach) == [
        (VENDOR, MadePublicBy.SENDER),
        (OWNER, MadePublicBy.OUTSIDE),
        (CM, MadePublicBy.PARTICIPANT),
    ]
    assert [r.url.href for r in breach.evidence] == [
        "https://r.example",
        "https://m.example",
    ]


@pytest.mark.spec("CEH-08-007")
def test_p_and_x_in_one_embargo_are_one_breach() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    _report(ledger, "PXa", [basis("X", "OUTSIDE")], actor=OWNER)
    breach = _only(ledger)
    assert breach.signals == [CSEvent.P, CSEvent.X]
    # The Case Owner's status raises P with no basis for it, so it reads as
    # unknown beside the vendor's own (RSH-09-015).
    assert [
        (p.signal, p.reporter, p.made_public_by) for p in breach.perspectives
    ] == [
        (CSEvent.P, VENDOR, MadePublicBy.SENDER),
        (CSEvent.P, OWNER, MadePublicBy.UNKNOWN),
        (CSEvent.X, OWNER, MadePublicBy.OUTSIDE),
    ]


@pytest.mark.spec("CEH-08-007")
def test_a_revision_while_p_stood_is_still_one_breach() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    _report(ledger, "Pxa", [basis("P", "OUTSIDE")], actor=OWNER)
    breach = _only(ledger)
    assert breach.embargo_id == EMBARGO
    assert {p.embargo_id for p in breach.perspectives} == {EMBARGO, EMBARGO_2}


@pytest.mark.spec("CEH-08-007")
def test_a_chain_of_revisions_while_p_stood_is_one_breach() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    for embargo_id in (EMBARGO_2, "urn:uuid:embargo-3"):
        ledger.add(
            "activate_embargo_on_case", "Add", OWNER, embargo(embargo_id)
        )
    _report(ledger, "Pxa", [basis("P", "OUTSIDE")], actor=OWNER)
    breach = _only(ledger)
    assert breach.embargo_id == EMBARGO
    assert [p.embargo_id for p in breach.perspectives] == [
        EMBARGO,
        "urn:uuid:embargo-3",
    ]


# ---------------------------------------------------------------------------
# No breach
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-08-007")
def test_an_embargo_started_after_p_was_public_is_not_breached() -> None:
    """P was public between embargoes, so a later restatement of P breaks
    the new embargo no more than the case's creation would."""
    ledger = _case_with_vendor()
    exit_embargo(ledger, {"kind": "END_TIME_REACHED"})
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    _report(ledger, "Pxa", [basis("P", "OUTSIDE")], actor=OWNER)
    assert _breaches(ledger) == []


@pytest.mark.spec("CEH-08-007")
@pytest.mark.spec("CEH-08-008")
def test_a_later_embargo_x_breached_keeps_its_p_observations() -> None:
    """P breached the first embargo and X the second: the second breach is
    X's, and every P or X observation made while it was in force is one of
    its perspectives, though P was public before it started."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    exit_embargo(ledger)
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    restated = _report(ledger, "Pxa", [basis("P", "OUTSIDE")], actor=OWNER)
    x_report = _report(ledger, "PXa", [basis("X", "OUTSIDE")], actor=OWNER)
    first, second = _breaches(ledger)
    assert (first.embargo_id, first.signals) == (EMBARGO, [CSEvent.P])
    assert (second.embargo_id, second.signals) == (EMBARGO_2, [CSEvent.X])
    assert second.first_log_index == x_report
    assert [(p.signal, p.log_index) for p in second.perspectives] == [
        (CSEvent.P, restated),
        (CSEvent.X, x_report),
    ]


@pytest.mark.spec("CEH-08-007")
def test_publication_after_the_embargo_ended_is_no_breach() -> None:
    ledger = _case_with_vendor()
    exit_embargo(ledger, {"kind": "END_TIME_REACHED"})
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    assert _breaches(ledger) == []


@pytest.mark.spec("CEH-08-007")
def test_a_case_created_public_breaks_no_embargo() -> None:
    """The genesis entry seats the default embargo beside P: the
    information was public before any embargo was in force."""
    ledger = Ledger()
    ledger.genesis([], pxa="Pxa")
    assert _breaches(ledger) == []


@pytest.mark.spec("CEH-08-007")
def test_observed_attacks_alone_break_no_embargo() -> None:
    """A does not make the information public (VP-09-003)."""
    ledger = _case_with_vendor()
    _report(ledger, "pxA", [basis("A", evidence=("https://ids.example",))])
    assert _breaches(ledger) == []


# ---------------------------------------------------------------------------
# The record refuses what does not hold together
# ---------------------------------------------------------------------------


def _perspectives() -> list[PublicStateObservation]:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    _report(ledger, "pXa", [basis("X", "OUTSIDE")], actor=OWNER)
    return ledger.history().observations


@pytest.mark.spec("CEH-08-008")
def test_a_breach_refuses_signals_its_perspectives_do_not_report() -> None:
    first, second = _perspectives()
    for signals, perspectives, match in (
        ([CSEvent.X, CSEvent.P], [first, second], "the signals are"),
        ([CSEvent.P, CSEvent.X], [first], "each signal has a perspective"),
    ):
        with pytest.raises(ValidationError, match=match):
            EmbargoBreach(
                embargo_id=EMBARGO,
                signals=signals,
                first_reported_at=first.committed_at,
                first_log_index=first.log_index,
                perspectives=perspectives,
            )


@pytest.mark.spec("CEH-08-008")
def test_a_breach_refuses_an_embargo_its_first_report_was_not_under() -> None:
    first, second = _perspectives()
    with pytest.raises(ValidationError, match="in force at the first report"):
        EmbargoBreach(
            embargo_id=EMBARGO_2,
            signals=[CSEvent.P, CSEvent.X],
            first_reported_at=first.committed_at,
            first_log_index=first.log_index,
            perspectives=[first, second],
        )


@pytest.mark.spec("CEH-08-008")
def test_a_breach_refuses_an_attacks_or_embargo_free_perspective() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "PxA", [basis("P", "SENDER")])
    exit_embargo(ledger)
    _report(ledger, "Pxa", [basis("P", "OUTSIDE")], actor=OWNER)
    p, a, late = ledger.history().observations
    assert (a.signal, late.embargo_id) == (CSEvent.A, None)
    for extra, match in ((a, "P or X only"), (late, "embargo then in force")):
        with pytest.raises(ValidationError, match=match):
            EmbargoBreach(
                embargo_id=EMBARGO,
                signals=[CSEvent.P],
                first_reported_at=p.committed_at,
                first_log_index=p.log_index,
                perspectives=[p, extra],
            )


@pytest.mark.spec("CEH-08-008")
def test_a_breach_refuses_a_first_report_that_is_not_its_first() -> None:
    first, second = _perspectives()
    with pytest.raises(ValidationError, match="first perspective"):
        EmbargoBreach(
            embargo_id=EMBARGO,
            signals=[CSEvent.P, CSEvent.X],
            first_reported_at=datetime.fromisoformat("2026-01-01T00:00:00Z"),
            first_log_index=second.log_index,
            perspectives=[first, second],
        )
    with pytest.raises(ValidationError, match="log-index order"):
        EmbargoBreach(
            embargo_id=EMBARGO,
            signals=[CSEvent.P, CSEvent.X],
            first_reported_at=second.committed_at,
            first_log_index=second.log_index,
            perspectives=[second, first],
        )
