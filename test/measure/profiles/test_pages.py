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
from vultron.measure.profiles import CRA, PresenceByCloseCheck
from vultron.measure.profiles.pages import (
    EVENT_WORDS,
    FRAGMENTS,
    ISSUES,
    ROOT,
    VERDICT_MEANING,
    WRITE_COMMAND,
    assumed,
    built_fragments,
    judged,
    main,
    plain_duration,
    profile_markdown,
    stale_fragments,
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


def test_the_cra_fragment_lists_every_entry_in_plain_words() -> None:
    rows = _rows(built_fragments()[_CRA_FRAGMENT])
    assert [row[0] for row in rows] == [e.summary for e in CRA.entries]
    for row, entry in zip(rows, CRA.entries, strict=True):
        assert row[1:3] == [
            "; ".join(s.legal_force.value for s in entry.sources),
            "; ".join(s.citation for s in entry.sources),
        ]
        for fact in entry.assumes:
            assert fact.name[1:] in row[4]
        if entry.needs:
            assert row[5].startswith("No verdict: no case event shows ")
            for event in entry.needs:
                assert event.name in row[5]
        elif entry.unlimited:
            assert row[5] == "No verdict: the cited text sets no time limit."
        else:
            assert row[5] == "A verdict."


def test_the_fragment_uses_no_formal_notation() -> None:
    """The crosswalk pages name each event in words (#7226)."""
    text = built_fragments()[_CRA_FRAGMENT]
    assert "$" not in text
    assert "\\ev" not in text


def test_every_ordered_event_has_words() -> None:
    """A second profile may order any event, so each has its words."""
    assert set(EVENT_WORDS) == set(EventKind)


def test_a_missing_fact_links_its_proposal() -> None:
    """An event or an assumption a proposal would have the case hold links
    that proposal's issue."""
    text = built_fragments()[_CRA_FRAGMENT]
    for number in (7271, 7272):
        assert f"([#{number}]({ISSUES}/{number}))" in text


def test_the_cra_fragment_states_its_limits_and_clocks_in_words() -> None:
    rows = {row[0]: row[3] for row in _rows(built_fragments()[_CRA_FRAGMENT])}
    early = rows[CRA.entry("early-warning").summary]
    assert early.startswith(
        "At most 24 hours from the vendor's own awareness that the "
        "vulnerability is actively exploited to an early warning"
    )
    assert "on the times the senders claim." in early
    fix = rows[CRA.entry("fix-before-public").summary]
    assert fix == (
        "The order: fix ready, then public awareness. This check is the "
        "profile's reading of the cited text."
    )
    exit_ = rows[CRA.entry("embargo-ends-after-fix").summary]
    assert (
        "Applies once the case has the event embargo end on its own terms."
        in exit_
    )
    quick = rows[CRA.entry("fix-without-delay").summary]
    assert quick.startswith("No time limit from vendor awareness to fix ready")


@pytest.mark.parametrize(
    ("key", "words"),
    [
        ("time-to-fix", "At most 10 hours from vendor awareness to fix ready"),
        (
            "warning-time",
            "At least 5 hours from fix ready to public awareness",
        ),
        (
            "publication-window",
            "Between 1 hour and 10 hours from fix ready to public awareness",
        ),
    ],
)
def test_each_kind_of_bound_is_written_in_words(key: str, words: str) -> None:
    """A second profile may set a lower bound or both, which no CRA entry
    does."""
    assert judged(PROGRAM.entry(key)).startswith(words)


def test_a_presence_by_close_check_is_written_in_words() -> None:
    """A participant's own second event needs no word on crediting it; a
    case-level one, such as a fix published, does."""
    entry = PROGRAM.entry("time-to-fix").model_copy(
        update={
            "check": PresenceByCloseCheck(once=EventKind.F, then=EventKind.D)
        }
    )
    assert judged(entry) == (
        "Once fix ready is in the case, fix deployed is in it by the case's "
        "close, in either order. A case that closes without it misses."
    )
    assert "names none of them" in judged(CRA.entry("publish-once-fixed"))


def test_an_entry_that_assumes_nothing_says_so() -> None:
    assert assumed(PROGRAM.entry("time-to-fix")) == "Nothing."


@pytest.mark.spec("CEH-11-006")
def test_the_fragment_says_a_verdict_is_not_compliance() -> None:
    """A reader of any profile's page learns what a verdict does not say."""
    for text in built_fragments().values():
        assert text.endswith("\n" + VERDICT_MEANING + "\n")
    assert "not say that a maker is compliant" in VERDICT_MEANING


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
