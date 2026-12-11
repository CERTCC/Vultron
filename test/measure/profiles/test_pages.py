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
"""The benchmark profiles' generated docs: one command builds them, and a check
fails when a committed fragment differs from its profile (CEH-11-008,
ADR-0128)."""

from datetime import timedelta
from pathlib import Path

import pytest

from test.measure.profiles._cases import PROGRAM
from vultron.measure.baselines import EventKind
from vultron.measure.profiles import CRA, LimitCheck, PresenceByCloseCheck
from vultron.measure.profiles.pages import (
    EVENT_WORDS,
    FRAGMENTS,
    ISSUES,
    NO,
    READING_MARK,
    ROOT,
    TIMED,
    VERDICT_MEANING,
    WRITE_COMMAND,
    YES,
    assumed,
    assumptions,
    built_fragments,
    judged,
    main,
    plain_duration,
    profile_markdown,
    shows,
    stale_fragments,
    why_not,
)
from vultron.metadata.base import excluded_docs_spec, mkdocs_config

(_CRA_FRAGMENT,) = FRAGMENTS


def _rows(text: str) -> list[list[str]]:
    """The body rows of the fragment's only table."""
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    return [[c.strip() for c in row.split("|")[1:-1]] for row in rows[1:]]


@pytest.mark.spec("CEH-11-008")
def test_the_committed_fragments_are_current() -> None:
    """The committed fragments equal what the command builds from the
    current profiles; run the command if not."""
    assert stale_fragments() == [], f"run {WRITE_COMMAND}"


@pytest.mark.spec("CEH-11-008")
def test_the_check_fails_when_the_fragment_and_the_profile_differ(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--write", "--root", str(tmp_path)]) == 0
    assert main(["--check", "--root", str(tmp_path)]) == 0
    capsys.readouterr()
    (tmp_path / _CRA_FRAGMENT).write_text("edited by hand\n", encoding="utf-8")
    leftover = _CRA_FRAGMENT.parent / "_profile_old.md"
    (tmp_path / leftover).write_text("old\n", encoding="utf-8")
    assert main(["--check", "--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert f"stale: {_CRA_FRAGMENT}; run {WRITE_COMMAND}" in err
    assert f"leftover: {leftover}; no longer built, delete it" in err


@pytest.mark.spec("CEH-11-008")
def test_a_changed_profile_changes_its_fragment() -> None:
    """The fragment is built from the profile, so a changed entry shows."""
    first = CRA.entries[0]
    changed = CRA.model_copy(
        update={
            "entries": (
                first.model_copy(
                    update={
                        "sources": (
                            first.sources[0].model_copy(
                                update={"citation": "Article 99(9)"}
                            ),
                        )
                    }
                ),
                *CRA.entries[1:],
            )
        }
    )
    assert profile_markdown(changed) != built_fragments()[_CRA_FRAGMENT]
    assert "Article 99(9)" in profile_markdown(changed)


_COLUMNS = ("shows", "summary", "checks", "sources", "assumes")
"""The fragment's columns, by what each holds."""


def _cra_rows() -> list[dict[str, str]]:
    rows = _rows(built_fragments()[_CRA_FRAGMENT])
    return [dict(zip(_COLUMNS, row, strict=True)) for row in rows]


@pytest.mark.spec("CEH-11-009")
def test_the_cra_fragment_lists_every_entry_in_plain_words() -> None:
    """One row per entry, in order, with each source and its legal force,
    a yes or no on whether a case holds evidence, each missing event named and each
    assumption's number pointing at the list below the table."""
    text = built_fragments()[_CRA_FRAGMENT]
    numbered = assumptions(CRA)
    rows = _cra_rows()
    assert [row["summary"] for row in rows] == [e.summary for e in CRA.entries]
    for row, entry in zip(rows, CRA.entries, strict=True):
        for source in entry.sources:
            assert source.citation in row["sources"]
        mark = NO if entry.needs else TIMED if entry.unlimited else YES
        assert row["shows"].startswith(mark)
        if mark == TIMED:
            assert "no deadline" in row["shows"]
            assert "the cited text sets no time limit" in row["checks"]
        for event in entry.needs:
            assert event.name in row["checks"]
        cited = {int(n) for n in row["assumes"].split(", ")}
        assert cited == {numbered.index(f) + 1 for f in entry.assumes}
    for n, fact in enumerate(numbered, start=1):
        assert f"\n{n}. " in text
        assert fact.name[1:] in text


@pytest.mark.parametrize(
    ("key", "symbols"),
    [("fix-before-public", "F ≺ P"), ("fix-without-delay", "V → F")],
)
def test_an_event_with_a_symbol_prints_it_beside_its_words(
    key: str, symbols: str
) -> None:
    entry = CRA.entry(key)
    assert symbols in judged(entry)
    for end in symbols.split()[::2]:
        assert EVENT_WORDS[EventKind(end)] in judged(entry).lower()


def test_an_event_without_a_symbol_prints_its_words_alone() -> None:
    assert "(" not in judged(CRA.entry("embargo-before-public"))


def test_the_profiles_own_reading_is_marked() -> None:
    for entry in CRA.entries:
        assert (READING_MARK in judged(entry)) is entry.reading


def test_the_fragment_explains_its_marks_before_the_table() -> None:
    text = built_fragments()[_CRA_FRAGMENT]
    table = text.index("| ")
    for mark in (YES, TIMED, NO, "≺", "→", READING_MARK):
        assert -1 < text.find(mark) < table, mark


def test_the_fragment_uses_no_formal_notation() -> None:
    """The crosswalk pages name each event in words (#7226); a symbol only
    sits beside them, and no LaTeX."""
    text = built_fragments()[_CRA_FRAGMENT]
    assert "$" not in text
    assert "\\" not in text


def test_every_ordered_event_has_words() -> None:
    """A second profile may order any event, so each has its words."""
    assert set(EVENT_WORDS) == set(EventKind)


def test_a_missing_fact_links_its_proposal() -> None:
    """An event or an assumption a proposal would have the case hold links
    that proposal's issue."""
    text = built_fragments()[_CRA_FRAGMENT]
    for number in (7271, 7272):
        assert f"([#{number}]({ISSUES}/{number}))" in text


def test_a_limit_names_its_duration_and_clock() -> None:
    early = judged(CRA.entry("early-warning"))
    assert plain_duration(timedelta(hours=24)) in early
    assert "the times the senders report" in early
    assert EVENT_WORDS[EventKind.A] in early


@pytest.mark.parametrize(
    ("key", "words"),
    [
        ("time-to-fix", "at most 10 hours"),
        ("warning-time", "at least 5 hours"),
        ("publication-window", "between 1 hour and 10 hours"),
    ],
)
def test_each_kind_of_bound_is_written_in_words(key: str, words: str) -> None:
    """A second profile may set a lower bound or both, which no CRA entry
    does."""
    assert words in judged(PROGRAM.entry(key)).lower()


def test_a_case_level_presence_check_says_it_can_be_unknown() -> None:
    """A participant's own second event needs no word on crediting it; a
    case-level one, such as a fix published, does."""
    entry = PROGRAM.entry("time-to-fix").model_copy(
        update={
            "check": PresenceByCloseCheck(once=EventKind.F, then=EventKind.D)
        }
    )
    assert "unknown" not in judged(entry)
    assert "unknown" in judged(CRA.entry("publish-once-fixed"))


def test_an_entry_needing_an_event_and_setting_no_number_names_both() -> None:
    """An entry can lack an event and a number at once; the table gives
    the "no" mark and both reasons (CEH-11-007, CEH-11-010)."""
    entry = CRA.entry("early-warning")
    assert isinstance(entry.check, LimitCheck)
    both = entry.model_copy(
        update={"check": entry.check.model_copy(update={"at_most": None})}
    )
    assert both.needs
    assert both.unlimited
    assert shows(both).startswith(NO)
    reasons = why_not(both)
    for event in both.needs:
        assert event.name in reasons
    assert "sets no time limit" in reasons


def test_an_entry_that_assumes_nothing_says_so() -> None:
    assert assumed(PROGRAM.entry("time-to-fix"), []) == "None"


@pytest.mark.spec("CEH-11-006")
def test_the_fragment_says_a_verdict_is_not_compliance() -> None:
    """A reader of any profile's page learns what a verdict does not say."""
    for text in built_fragments().values():
        assert text.endswith("\n" + VERDICT_MEANING + "\n")
    assert "not say that a maker is compliant" in VERDICT_MEANING
    assert "consistent" in VERDICT_MEANING


@pytest.mark.parametrize(
    ("length", "words"),
    [
        (timedelta(hours=24), "24 hours"),
        (timedelta(hours=72), "72 hours"),
        (timedelta(days=14), "14 days"),
        (timedelta(days=7), "7 days"),
        (timedelta(hours=1), "1 hour"),
        (timedelta(minutes=90), "90 minutes"),
        (timedelta(seconds=5), "5 seconds"),
        (timedelta(days=7, hours=1), "169 hours"),
    ],
)
def test_a_limit_is_written_as_the_sources_write_deadlines(
    length: timedelta, words: str
) -> None:
    assert plain_duration(length) == words


def test_no_fragment_is_built_as_a_page_of_its_own() -> None:
    """A fragment reaches a reader only through the page that includes it,
    so the docs build leaves it out (``exclude_docs``)."""
    excluded = excluded_docs_spec(mkdocs_config(ROOT))
    for path in built_fragments():
        assert excluded.match_file(path.relative_to("docs").as_posix()), path
