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
"""The EU CRA Profile, entry by entry, against case histories (ADR-0239,
CEH-11)."""

import re

import pytest

from test.measure.profiles._cases import (
    OTHER_VENDOR,
    VENDOR,
    accepted,
    at,
    attacks,
    aware,
    case_closed,
    deferred,
    deployed,
    embargo_exit,
    embargo_start,
    event,
    fix,
    history,
    public,
)
from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.measure.history import CaseEvent, EventKind as RecordKind
from vultron.measure.profiles import (
    CRA,
    LegalForce,
    LimitCheck,
    OrderingCheck,
    PresenceByCloseCheck,
    ProfileEntry,
    Verdict,
    evaluate_profile,
)

#: The CRA entries a case's events can judge.
JUDGED = (
    "fix-before-public",
    "vendor-before-public",
    "deployed-before-public",
    "accepted-before-fix",
    "embargo-before-public",
    "embargo-ends-after-fix",
    "embargo-ends-before-public",
)
#: The CRA entry judged by whether an event is on the record by the close.
PRESENCE_BY_CLOSE = ("publish-once-fixed",)
#: The CRA entries whose text sets no time limit.
UNLIMITED = (
    "fix-without-delay",
    "disseminate-without-delay",
)
#: The CRA entries that need an event no case holds.
UNJUDGED = (
    "early-warning",
    "vulnerability-notification",
    "final-report",
    "inform-users",
)

#: A case that goes well: the vendor learns, accepts, fixes under an embargo,
#: the fix is deployed, the embargo ends on its own terms, then the public
#: learns.
_WELL = (
    aware(1),
    accepted(2),
    embargo_start(3),
    fix(4),
    deployed(5),
    embargo_exit(6),
    public(7),
)
#: A case that goes badly: the public learns first, then attacks are seen,
#: and the vendor defers the report and fixes without ever accepting it (a fix
#: needs the report accepted, deferred or closed first, CSB-18-001).
_BADLY = (aware(1), public(2), attacks(3), deferred(4), fix(5))


def _verdicts(*events: CaseEvent) -> dict[str, Verdict | None]:
    reading = evaluate_profile(CRA, history(*events), VENDOR, as_of=at(50))
    return {v.key: v.verdict for v in reading.verdicts}


def test_the_profile_lists_every_judged_and_unjudged_entry() -> None:
    assert [e.key for e in CRA.entries] == [
        *JUDGED,
        *PRESENCE_BY_CLOSE,
        *UNLIMITED,
        *UNJUDGED,
    ]


@pytest.mark.spec("CEH-11-001")
@pytest.mark.parametrize(
    ("key", "well", "badly"),
    [
        ("fix-before-public", Verdict.MET, Verdict.MISSED),
        ("vendor-before-public", Verdict.MET, Verdict.MET),
        ("deployed-before-public", Verdict.MET, Verdict.MISSED),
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
    an embargo ending on its own terms has no case to answer there; its
    vendor still learned before the public did."""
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


@pytest.mark.spec("CEH-11-007")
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


@pytest.mark.spec("CEH-11-007")
@pytest.mark.parametrize(
    ("missing", "keys"),
    [
        (
            "a report to an authority",
            ("early-warning", "vulnerability-notification", "final-report"),
        ),
        ("a warning to some users only", ("inform-users",)),
        (
            "the vendor's own awareness",
            ("early-warning", "vulnerability-notification", "final-report"),
        ),
    ],
)
def test_each_kind_of_missing_event_is_named(
    missing: str, keys: tuple[str, ...]
) -> None:
    """Each kind of event no case holds has entries that name it.  A
    mitigation is a case event (CEH-04-029), but the final report's start is
    the later of it and the vendor's own awareness, which is not."""
    words = {
        "a report to an authority": "coordinating CSIRT and ENISA",
        "a warning to some users only": "the impacted users only",
        "the vendor's own awareness": "the vendor's own awareness",
    }[missing]
    for key in keys:
        assert any(words in e.name for e in CRA.entry(key).needs), key


_CITATIONS = {
    LegalForce.RECITAL: r"Recital \d+",
    LegalForce.BINDING_PROVISION: (
        r"Article \d+\(\d+\)(\([a-z]\))?|Annex [IVX]+, Part [IVX]+, "
        r"point \(\d+\)"
    ),
    LegalForce.COMMISSION_GUIDANCE: r"Commission guidance, paragraphs \d+-\d+",
}


@pytest.mark.parametrize("entry", CRA.entries, ids=lambda e: e.key)
def test_each_entry_cites_its_texts_with_their_legal_force(
    entry: ProfileEntry,
) -> None:
    """A binding provision cites an article or an annex point, a recital a
    recital, the Commission's guidance its paragraphs."""
    for source in entry.sources:
        assert re.fullmatch(_CITATIONS[source.legal_force], source.citation)


@pytest.mark.parametrize("key", [*JUDGED, *PRESENCE_BY_CLOSE])
def test_every_ordering_is_the_profiles_reading(key: str) -> None:
    """The CRA states no ordering of case events, so each ordering entry is
    marked as the profile's reading of its text."""
    assert CRA.entry(key).reading


@pytest.mark.spec("CEH-11-009")
@pytest.mark.parametrize("entry", CRA.entries, ids=lambda e: e.key)
def test_each_entry_assumes_the_vendor_is_a_party_the_cra_binds(
    entry: ProfileEntry,
) -> None:
    """No case holds that the vendor is a manufacturer under the CRA, so
    every entry assumes it and links the proposal to record it (#7272)."""
    party = entry.assumes[0]
    assert party.name.startswith("the vendor is a manufacturer under the CRA")
    assert party.proposal == 7272


@pytest.mark.spec("CEH-11-009")
def test_an_assumption_leaves_the_verdict_as_the_events_give_it() -> None:
    """A verdict is read as if each assumption were true: assumptions do
    not turn a judged entry into one with no verdict."""
    assert CRA.entry("accepted-before-fix").assumes
    assert _verdicts(*_WELL)["accepted-before-fix"] is Verdict.MET


@pytest.mark.spec("CEH-11-010")
@pytest.mark.parametrize("key", UNLIMITED)
@pytest.mark.parametrize("events", [_WELL, _BADLY], ids=["well", "badly"])
def test_an_obligation_with_no_time_limit_gives_no_verdict(
    key: str, events: tuple[CaseEvent, ...]
) -> None:
    """The CRA's "without delay" sets no number, and the profile states
    none: the entry is listed, with no verdict."""
    reading = evaluate_profile(CRA, history(*events), VENDOR, as_of=at(50))
    found = reading.verdict(key)
    assert (found.verdict, found.unlimited, found.needs) == (None, True, ())


_PUBLISHED = event(
    RecordKind.FIX_PUBLISHED, 8, reference_id="https://example.org/advisory"
)


@pytest.mark.spec("CEH-11-011")
@pytest.mark.parametrize(
    ("events", "roles", "expected"),
    [
        pytest.param(
            (*_WELL, _PUBLISHED, case_closed(9)), None, Verdict.MET, id="met"
        ),
        pytest.param(
            (*_WELL, case_closed(8)), None, Verdict.MISSED, id="missed"
        ),
        pytest.param(_WELL, None, Verdict.OPEN, id="open"),
        pytest.param(
            (aware(1), case_closed(2)),
            None,
            Verdict.DOES_NOT_APPLY,
            id="closed-without-a-fix",
        ),
        pytest.param(
            (*_WELL, _PUBLISHED, case_closed(9)),
            {VENDOR: ("VENDOR",), OTHER_VENDOR: ("VENDOR",)},
            Verdict.UNKNOWN,
            id="several-vendors",
        ),
    ],
)
def test_annex_i_part_ii_point_4_asks_for_a_publication_by_the_close(
    events: tuple[CaseEvent, ...],
    roles: dict[str, tuple[str, ...]] | None,
    expected: Verdict,
) -> None:
    """Point (4) sets no number but asks whether the fixed vulnerability is
    published at all, which the case's fix published shows; it names no
    vendor, so a case with several cannot credit it (#6909)."""
    entry = CRA.entry("publish-once-fixed")
    assert isinstance(entry.check, PresenceByCloseCheck)
    assert [s.legal_force for s in entry.sources] == [
        LegalForce.BINDING_PROVISION
    ]
    assert entry.reading
    reading = evaluate_profile(
        CRA, history(*events, roles=roles), VENDOR, as_of=at(50)
    )
    assert reading.verdict("publish-once-fixed").verdict is expected


def test_the_deadlines_read_the_vendors_claimed_time() -> None:
    """The CRA clock starts at the vendor's own awareness, not at the
    case's first report of attacks, and reads the claimed time, not the
    CASE_MANAGER's commit stamp (I-51; Commission guidance 213-214)."""
    for key in ("early-warning", "vulnerability-notification", "final-report"):
        check = CRA.entry(key).check
        assert isinstance(check, LimitCheck)
        assert check.clock == "claimed"
        assert "the vendor's own awareness" in check.start.name


def test_every_judged_entry_is_an_ordering_and_applies_to_vendors() -> None:
    """No CRA deadline ends on an event a case holds, so the judged entries
    are orderings and one presence-by-close check; all of them are the maker's."""
    for key in JUDGED:
        assert isinstance(CRA.entry(key).check, OrderingCheck)
    for key in PRESENCE_BY_CLOSE:
        assert isinstance(CRA.entry(key).check, PresenceByCloseCheck)
    assert {e.role for e in CRA.entries} == {"vendor"}


@pytest.mark.spec("CEH-11-005")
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
