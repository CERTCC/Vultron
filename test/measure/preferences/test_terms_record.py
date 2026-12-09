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
"""What the terms check judges, and the record it keeps (CEH-09).

It judges proposals and the Case Owner's acceptances and rejections, from a
real ledger through :func:`path_preferences`; never a participant's consent
answer, a cancellation or the embargo the case's creation seated.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    CM,
    EMBARGO_2,
    EMBARGO_3,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    consent,
    embargo,
    seat_vendor,
)
from test.measure.preferences._terms_support import TermsHistory, day
from vultron.measure.history import EventKind
from vultron.measure.preferences import (
    CasePathCounts,
    DurationUndefined,
    EmbargoDuration,
    EmbargoTermsMark,
    TermsDecision,
    TermsMark,
    TermsRelation,
    TermsRule,
    path_preferences,
)

P, A, R = TermsDecision.PROPOSE, TermsDecision.ACCEPT, TermsDecision.REJECT
E1, E2 = "urn:uuid:embargo-1", "urn:uuid:embargo-2"


def _ledger() -> Ledger:
    """The default embargo seated at creation; a reporter's revision the
    vendor declines and the Case Owner rejects; a proposal past one year
    the CASE_MANAGER cancels."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add(
        "invite_to_embargo_on_case",
        "Invite",
        REPORTER,
        embargo(EMBARGO_2, "2026-03-01T00:00:00+00:00"),
    )
    ledger.add(
        "update_embargo_consent",
        "Update",
        CM,
        consent(VENDOR, "DECLINED", EMBARGO_2),
    )
    ledger.add(
        "reject_embargo_proposal_on_case",
        "Update",
        OWNER,
        {**embargo(EMBARGO_2), "status": "REJECTED"},
    )
    ledger.add(
        "invite_to_embargo_on_case",
        "Invite",
        REPORTER,
        embargo(EMBARGO_3, "2027-06-01T00:00:00+00:00"),
    )
    ledger.add(
        "undo_invite_to_embargo_on_case",
        "Undo",
        CM,
        {"id": "urn:uuid:invite-3", "type": "Invite", "object": EMBARGO_3},
    )
    return ledger


@pytest.mark.spec("CEH-09-001")
def test_a_real_ledger_marks_its_proposals_and_the_owners_rejection() -> None:
    ledger = _ledger()
    history = ledger.history()
    assert history.of_kind(EventKind.CONSENT_DECLINED)
    assert history.of_kind(EventKind.EMBARGO_CANCELLED)
    marks = path_preferences(history).case.terms_marks
    assert [(m.decision, m.embargo_id, m.rule, m.mark) for m in marks] == [
        (P, EMBARGO_2, TermsRule.EXTENSION, TermsMark.NO_MARK),
        (R, EMBARGO_2, TermsRule.REJECT_EXTENSION, TermsMark.NO_MARK),
        (P, EMBARGO_3, TermsRule.PAST_ONE_YEAR, TermsMark.BAD),
    ]
    assert [m.decided_by for m in marks] == [REPORTER, OWNER, REPORTER]


@pytest.mark.spec("CEH-09-011")
def test_a_consent_answer_a_cancellation_and_the_seated_default_get_no_mark() -> (
    None
):
    """``pec.decline`` decides only whether the vendor is bound, a
    cancellation judges no terms, and the default embargo was no decision
    on a proposal: none is in the marks."""
    history = _ledger().history()
    marked = {m.log_index for m in path_preferences(history).case.terms_marks}
    unjudged = history.of_kind(
        EventKind.CONSENT_DECLINED,
        EventKind.EMBARGO_CANCELLED,
        EventKind.EMBARGO_START,
    )
    assert unjudged
    assert marked.isdisjoint(e.log_index for e in unjudged)


@pytest.mark.spec("CEH-09-016")
def test_path_preferences_passes_the_threshold_on() -> None:
    case = TermsHistory()
    case.aware()
    case.fixed()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    case.propose(E2, day(40))
    history = case.history()
    lenient = path_preferences(history).case.terms_mark_of(P, E2)
    strict = path_preferences(
        history, extension_threshold=timedelta(days=7)
    ).case.terms_mark_of(P, E2)
    assert lenient is not None
    assert lenient.mark is TermsMark.NO_MARK
    assert strict is not None
    assert strict.mark is TermsMark.BAD
    with pytest.raises(ValueError, match="extension threshold"):
        path_preferences(history, extension_threshold=timedelta(days=-1))


def test_terms_mark_of_finds_a_decision_or_none() -> None:
    case = TermsHistory()
    case.propose(E1, day(30))
    counts = path_preferences(case.history()).case
    found = counts.terms_mark_of(P, E1)
    assert found is not None
    assert found.embargo_id == E1
    assert counts.terms_mark_of(R, E1) is None


def _record(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "decision": P,
        "embargo_id": E1,
        "log_index": 3,
        "committed_at": day(0),
        "view_log_index": 3,
        "end_time": day(30),
        "relation": TermsRelation.FIRST,
        "fixes_ready": False,
        "past_one_year": False,
        "rule": TermsRule.FIRST_PROPOSAL,
        "mark": TermsMark.GOOD,
    }
    return {**fields, **overrides}


def test_a_well_formed_record_is_accepted() -> None:
    assert EmbargoTermsMark(**_record()).added is None


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"view_log_index": 4}, "the view comes after the decision"),
        (
            {"decision": A, "view_log_index": 2},
            "judged at its own entry",
        ),
        ({"in_force": E2}, "no embargo in force"),
        ({"in_force_end_time": day(9)}, "has no end time"),
        ({"end_time": None, "past_one_year": True}, "state their end time"),
        ({"decision": R}, "does not judge a reject"),
        (
            {"rule": TermsRule.NOT_LISTED, "mark": TermsMark.BAD},
            "gives no mark",
        ),
        ({"past_one_year": True}, "past-one-year rows"),
        ({"small": True}, "only an extension is small"),
        (
            {
                "quorum_agreed": True,
                "relation": TermsRelation.EXTENSION,
                "in_force": E2,
                "rule": TermsRule.EXTENSION,
            },
            "a proposal is never quorum-agreed",
        ),
    ],
)
def test_a_record_refuses_facts_that_disagree(
    overrides: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        EmbargoTermsMark(**_record(**overrides))


def test_a_case_holds_one_mark_per_decision_on_an_embargo() -> None:
    mark = EmbargoTermsMark(**_record())
    with pytest.raises(ValidationError, match="one terms mark per decision"):
        CasePathCounts(
            duration=EmbargoDuration(undefined=DurationUndefined.NO_EMBARGO),
            terms_marks=[mark, mark],
        )
