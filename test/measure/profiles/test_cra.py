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
"""The EU Cyber Resilience Act profile, entry by entry, against case histories
(ADR-0239, CEH-10)."""

import re

import pytest

from test.measure.profiles._cases import (
    OTHER_VENDOR,
    VENDOR,
    accepted,
    at,
    attacks,
    aware,
    deferred,
    embargo_exit,
    embargo_start,
    fix,
    history,
    public,
)
from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.measure.history import CaseEvent
from vultron.measure.profiles import (
    CRA,
    OrderingCheck,
    ProfileEntry,
    Strength,
    Verdict,
    evaluate_profile,
)

#: The CRA entries a case's recorded events can judge.
JUDGED = (
    "fix-before-public",
    "accepted-before-fix",
    "embargo-before-public",
    "embargo-ends-after-fix",
    "embargo-ends-before-public",
)
#: The CRA entries that need an event no case records.
UNJUDGED = (
    "early-warning",
    "vulnerability-notification",
    "final-report",
    "inform-users",
)

#: A case that goes well: the vendor learns, accepts, fixes under an embargo
#: that ends on its own terms, then the public learns.
_WELL = (
    aware(1),
    accepted(2),
    embargo_start(3),
    fix(4),
    embargo_exit(5),
    public(6),
)
#: A case that goes badly: the public learns first, then attacks are seen,
#: and the vendor defers the report and fixes without ever accepting it (a fix
#: needs the report accepted, deferred or closed first, CSB-18-001).
_BADLY = (aware(1), public(2), attacks(3), deferred(4), fix(5))


def _verdicts(*events: CaseEvent) -> dict[str, Verdict | None]:
    reading = evaluate_profile(CRA, history(*events), VENDOR, as_of=at(50))
    return {v.key: v.verdict for v in reading.verdicts}


def test_the_profile_lists_every_judged_and_unjudged_entry() -> None:
    assert [e.key for e in CRA.entries] == [*JUDGED, *UNJUDGED]


@pytest.mark.spec("CEH-10-001")
@pytest.mark.parametrize(
    ("key", "well", "badly"),
    [
        ("fix-before-public", Verdict.MET, Verdict.MISSED),
        ("accepted-before-fix", Verdict.MET, Verdict.MISSED),
        ("embargo-before-public", Verdict.MET, Verdict.MISSED),
        ("embargo-ends-after-fix", Verdict.MET, Verdict.DOES_NOT_APPLY),
        ("embargo-ends-before-public", Verdict.MET, Verdict.MISSED),
    ],
)
def test_each_judged_entry_against_a_case_that_goes_well_and_one_that_does_not(
    key: str, well: Verdict, badly: Verdict
) -> None:
    """The case that goes badly has no embargo at all, so the entry about
    an embargo ending on its own terms has no case to answer there."""
    assert _verdicts(*_WELL)[key] is well
    assert _verdicts(*_BADLY)[key] is badly


def test_an_embargo_ended_by_a_threat_does_not_meet_the_own_terms_entries() -> (
    None
):
    """An exit forced by attacks is not an exit on the embargo's own terms,
    so neither own-terms entry applies, and public awareness is open."""
    found = _verdicts(
        aware(1),
        embargo_start(2),
        attacks(3),
        embargo_exit(4, TerminationCauseKind.THREAT_SIGNAL),
        public(5),
        accepted(6),
        fix(7),
    )
    assert found["embargo-ends-after-fix"] is Verdict.DOES_NOT_APPLY
    assert found["embargo-ends-before-public"] is Verdict.MISSED
    assert found["embargo-before-public"] is Verdict.MET
    assert found["fix-before-public"] is Verdict.MISSED


def test_public_awareness_another_participant_caused_misses_the_fix_entry() -> (
    None
):
    """Public awareness is one case-wide event, so it misses a vendor's fix
    entry whoever caused it (I-21): a verdict is evidence, not a finding of
    a breach."""
    found = _verdicts(
        aware(1),
        accepted(2),
        accepted(3, OTHER_VENDOR),
        fix(4, OTHER_VENDOR),
        public(5),
        fix(6),
    )
    assert found["fix-before-public"] is Verdict.MISSED


@pytest.mark.spec("CEH-10-007")
@pytest.mark.parametrize("key", UNJUDGED)
@pytest.mark.parametrize("events", [_WELL, _BADLY], ids=["well", "badly"])
def test_an_entry_needing_an_unrecorded_event_gives_no_verdict(
    key: str, events: tuple[CaseEvent, ...]
) -> None:
    """Whatever the case records, the entry names the event it needs and
    gives no verdict, so the crosswalk can propose recording it."""
    reading = evaluate_profile(CRA, history(*events), VENDOR, as_of=at(50))
    found = reading.verdict(key)
    assert found.verdict is None
    assert found.needs == CRA.entry(key).needs
    assert found.needs
    assert found.margin is None


@pytest.mark.spec("CEH-10-007")
@pytest.mark.parametrize(
    ("missing", "keys"),
    [
        (
            "a report to an authority",
            ("early-warning", "vulnerability-notification", "final-report"),
        ),
        ("a warning to some users only", ("inform-users",)),
        ("a mitigation that is not a fix", ("final-report",)),
    ],
)
def test_each_kind_of_missing_event_is_named(
    missing: str, keys: tuple[str, ...]
) -> None:
    """The three kinds of event the case does not record (AC-5) each have
    entries that name them."""
    words = {
        "a report to an authority": "coordinating CSIRT and ENISA",
        "a warning to some users only": "the impacted users only",
        "a mitigation that is not a fix": "a fix or a mitigation",
    }[missing]
    for key in keys:
        assert any(words in e.name for e in CRA.entry(key).needs), key


@pytest.mark.parametrize("entry", CRA.entries, ids=lambda e: e.key)
def test_each_entry_cites_an_article_an_annex_point_or_a_recital(
    entry: ProfileEntry,
) -> None:
    """A duty cites the CRA's enacted text, an expectation a recital."""
    if entry.strength is Strength.EXPECTATION:
        assert re.fullmatch(r"Recital \d+", entry.citation)
    else:
        assert re.fullmatch(
            r"Article \d+\(\d+\)(\([a-z]\))?|Annex [IVX]+, Part [IVX]+, "
            r"point \(\d+\)",
            entry.citation,
        )


def test_the_deadlines_read_the_vendors_claimed_time() -> None:
    """The CRA clock starts at the vendor's own awareness, the claimed time
    on its report, not the CASE_MANAGER's commit stamp (I-51)."""
    for key in ("early-warning", "vulnerability-notification", "final-report"):
        check = CRA.entry(key).check
        assert check is not None
        assert not isinstance(check, OrderingCheck)
        assert check.clock == "claimed"


def test_every_judged_entry_is_an_ordering_and_applies_to_vendors() -> None:
    """No CRA deadline ends on a recorded event, so the judged entries are
    orderings; all of them are the maker's."""
    for key in JUDGED:
        assert isinstance(CRA.entry(key).check, OrderingCheck)
    assert {e.role for e in CRA.entries} == {"vendor"}


@pytest.mark.spec("CEH-10-005")
def test_a_reporter_has_no_case_to_answer_even_for_unjudged_duties() -> None:
    """The role is read before the needed events: a vendor's reporting duty
    does not apply to a reporter, rather than asking it for a report."""
    from test.measure.profiles._cases import REPORTER

    reading = evaluate_profile(
        CRA,
        history(*_BADLY, roles={REPORTER: ("REPORTER",)}),
        REPORTER,
        as_of=at(50),
    )
    for verdict in reading.verdicts:
        assert verdict.verdict is Verdict.DOES_NOT_APPLY, verdict.key
        assert verdict.needs == ()
