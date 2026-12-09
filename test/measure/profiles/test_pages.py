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
"""The duty profiles' generated docs: one command builds them, and a check
fails when a committed fragment differs from its profile (CEH-10-008,
ADR-0128)."""

from datetime import timedelta
from pathlib import Path

import pytest

from vultron.measure.profiles import CRA
from vultron.measure.profiles.pages import (
    FRAGMENTS,
    ROOT,
    VERDICT_MEANING,
    WRITE_COMMAND,
    built_fragments,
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


@pytest.mark.spec("CEH-10-008")
def test_the_committed_fragments_are_current() -> None:
    """The committed fragments equal what the command builds from the
    current profiles; run the command if not."""
    assert stale_fragments() == [], f"run {WRITE_COMMAND}"


@pytest.mark.spec("CEH-10-008")
def test_the_check_fails_when_the_fragment_and_the_profile_differ(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--write", "--root", str(tmp_path)]) == 0
    assert main(["--check", "--root", str(tmp_path)]) == 0
    capsys.readouterr()
    (tmp_path / _CRA_FRAGMENT).write_text("edited by hand\n", encoding="utf-8")
    leftover = _CRA_FRAGMENT.parent / "_old_profile.md"
    (tmp_path / leftover).write_text("old\n", encoding="utf-8")
    assert main(["--check", "--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert f"stale: {_CRA_FRAGMENT}; run {WRITE_COMMAND}" in err
    assert f"leftover: {leftover}; no longer built, delete it" in err


@pytest.mark.spec("CEH-10-008")
def test_a_changed_profile_changes_its_fragment() -> None:
    """The fragment is built from the profile, so a changed entry shows."""
    first = CRA.entries[0]
    changed = CRA.model_copy(
        update={
            "entries": (
                first.model_copy(update={"citation": "Article 99(9)"}),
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
        assert row[1:3] == [entry.strength.value, entry.citation]
        if entry.needs:
            assert row[4].startswith("No verdict: no case records ")
            for event in entry.needs:
                assert event.name in row[4]
        else:
            assert row[4] == "A verdict."


def test_the_cra_fragment_states_its_limits_and_clocks_in_words() -> None:
    rows = {row[0]: row[3] for row in _rows(built_fragments()[_CRA_FRAGMENT])}
    early = rows[CRA.entry("early-warning").summary]
    assert early.startswith(
        r"At most 24 hours from $\evA$ to an early warning"
    )
    assert early.endswith("on the times the senders claim.")
    fix = rows[CRA.entry("fix-before-public").summary]
    assert fix == r"The order $\evF_i \prec \evP$."
    exit_ = rows[CRA.entry("embargo-ends-after-fix").summary]
    assert exit_.endswith(r"Applies once the case records $\evExOwn$.")


@pytest.mark.spec("CEH-10-006")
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
