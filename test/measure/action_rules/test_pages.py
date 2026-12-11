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


"""The action rules' generated docs: one command builds them, and a check
fails when the committed ones are stale (#6676 AC-5)."""

import re
from enum import StrEnum
from pathlib import Path

import pytest

from test.measure.action_rules.builders import (
    ACTION_RULES_GROUP,
    checking,
    extension_rule,
)
from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.action_rules import (
    ACTION_OPTIONS,
    MatchStatus,
    Outcome,
    Position,
    RulePattern,
    authored_rules,
    case_advice_desiderata,
    check_expectations,
    covered_rules,
    expectation_results,
    expectations,
    rule_kind,
    walk_position,
    walk_prefixes,
)
from vultron.measure.action_rules.grouping import distinct_keys
from vultron.measure.action_rules.pages import (
    AUTHORED_TABLE,
    COVERED_TABLE,
    EXPECTATIONS,
    NO_FAILED_EXPECTATION,
    NO_MATCHED_POSITION,
    ROOT,
    WRITE_COMMAND,
    authored_table_markdown,
    built_fragments,
    expectations_markdown,
    main,
    stale_fragments,
)
from vultron.measure.action_rules.premises import PREMISE_TEXT, TAKEN_AS_GIVEN

pytestmark = ACTION_RULES_GROUP

_PAGE = ROOT / "docs/topics/measuring_cvd/expectations_and_good_practices.md"
_OTHER_USES = ROOT / "docs/topics/other_uses/action_rules.md"


def _pattern_of(math: str) -> str:
    """The ``vfdpxa`` pattern a table cell's math spells."""
    return math.strip("$").replace(r"\cdot", ".").replace(" ", "")


def _rows(text: str, heading: str | None = None) -> list[list[str]]:
    """The body rows of the table under *heading*, or of the only table."""
    if heading is not None:
        text = text.split(f"### {heading}\n", 1)[1].split("\n### ", 1)[0]
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    return [
        [c.strip() for c in re.split(r"(?<!\\)\|", row)[1:-1]]
        for row in rows[1:]
    ]


@pytest.mark.spec("SHD-05-008")
def test_the_command_writes_every_fragment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--write", "--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    for path in (EXPECTATIONS, AUTHORED_TABLE, COVERED_TABLE):
        assert (tmp_path / path).read_text(encoding="utf-8") == (
            built_fragments()[path]
        )
        assert f"wrote {path}" in out
    assert main(["--check", "--root", str(tmp_path)]) == 0


@pytest.mark.spec("SHD-05-009")
def test_the_check_names_a_stale_or_missing_fragment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--write", "--root", str(tmp_path)])
    capsys.readouterr()
    (tmp_path / EXPECTATIONS).write_text("edited by hand\n", encoding="utf-8")
    (tmp_path / AUTHORED_TABLE).unlink()
    (tmp_path / COVERED_TABLE).write_text("edited by hand\n", encoding="utf-8")
    assert main(["--check", "--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert f"stale: {EXPECTATIONS}; run {WRITE_COMMAND}" in err
    assert f"stale: {AUTHORED_TABLE}" in err
    assert f"stale: {COVERED_TABLE}" in err


@pytest.mark.spec("SHD-05-009")
def test_the_committed_fragments_are_current() -> None:
    """The committed fragments equal what the command builds from the
    current case advice and authored rules; run the command if not."""
    assert stale_fragments() == [], f"run {WRITE_COMMAND}"


@pytest.mark.spec("SHD-06-004")
def test_the_pages_are_in_the_nav_and_include_their_fragments() -> None:
    """The expectations page includes the expectations fragment, and the
    other-uses page the authored and covered tables."""
    nav = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert "'topics/measuring_cvd/expectations_and_good_practices.md'" in nav
    page = _PAGE.read_text(encoding="utf-8")
    assert f'{{% include-markdown "./{EXPECTATIONS.name}" %}}' in page
    other = _OTHER_USES.read_text(encoding="utf-8")
    assert f'{{% include-markdown "./{AUTHORED_TABLE.name}" %}}' in other
    assert f'{{% include-markdown "./{COVERED_TABLE.name}" %}}' in other


@pytest.mark.spec("SHD-05-006")
def test_the_covered_table_holds_each_covered_rule_and_its_desiderata() -> (
    None
):
    rows = _rows(built_fragments()[COVERED_TABLE])
    covered = covered_rules()
    assert len(rows) == len(covered)
    catalog = case_advice_desiderata()
    for row, entry in zip(rows, covered, strict=True):
        rule = entry.rule
        assert _pattern_of(row[0].split("<br/>")[0]) == rule.pattern.cs
        for state in rule.pattern.rm or ():
            assert state.name in row[0]
        assert _pattern_of(row[1]) == entry.source.pattern
        assert row[2] == rule.roles_label
        assert (
            row[3] == entry.source.action.name.replace("_", " ").capitalize()
        )
        assert row[4] == rule.reason
        if rule.option is not None:
            assert row[5] == f"`{rule.option}`"
        else:
            assert isinstance(rule.action, Actions)
            assert row[5] == f"`{ACTION_OPTIONS[rule.action]}`, the first time"
        assert row[6] == ", ".join(
            catalog[d].notation for d in entry.desiderata
        )


@pytest.mark.spec("SHD-06-005")
def test_the_authored_table_holds_one_row_for_each_carried_over_rule() -> None:
    rows = _rows(built_fragments()[AUTHORED_TABLE])
    carried = [
        (n, r) for n, r in enumerate(authored_rules(), start=1) if r.source
    ]
    assert len(rows) == len(carried)
    catalog = case_advice_desiderata()
    for row, (number, rule) in zip(rows, carried, strict=True):
        assert row[0] == str(number)
        assert _pattern_of(row[1].split("<br/>")[0]) == rule.pattern.cs
        for part in (rule.pattern.rm, rule.pattern.em, rule.pattern.proposal):
            for state in part or ():
                assert state.name in row[1]
        source = rule.source
        assert source is not None
        assert _pattern_of(row[2]) == source.pattern
        assert row[3] == rule.roles_label
        action = source.action if rule.option is not None else rule.action
        assert isinstance(action, Actions)
        assert row[4] == action.name.replace("_", " ").capitalize()
        assert row[5] == rule.reason.replace("|", r"\|")
        for desideratum in rule.desiderata:
            assert catalog[desideratum].notation in row[6]
        if rule.option is not None:
            assert row[7] == f"`{rule.option}`"


def test_a_pattern_with_other_parts_shows_them_beside_its_cs_part() -> None:
    rows = _rows(built_fragments()[AUTHORED_TABLE])
    (first, *_) = rows
    assert first[1].startswith("$")
    assert "<br/>EM ACTIVE, REVISE" in first[1]


def _covered(cell: str, position: Position) -> bool:
    """Whether a Where cell's patterns hold *position*."""
    for part in cell.split("<br/>"):
        cs, *rest = part.split(" · ")
        pattern = RulePattern(
            cs=cs.strip("`"),
            rm=_states(RM, rest, "RM"),
            em=_states(EM, rest, "EM"),
        )
        if pattern.match(position).status is MatchStatus.MATCHED:
            return True
    return False


def _states[S: StrEnum](
    enum: type[S], parts: list[str], title: str
) -> frozenset[S] | None:
    for part in parts:
        if part.startswith(f"{title} "):
            names = part.removeprefix(f"{title} ").split(", ")
            return frozenset(enum[n] for n in names)
    return None


@pytest.mark.spec("SHD-05-041")
@pytest.mark.spec("SHD-05-043")
def test_the_page_lists_each_expectations_result_at_every_matched_position() -> (
    None
):
    """Every expectation has rows, and each of its results is in a row whose
    patterns hold the result's position; no expectation fails today, and
    the failures section says so."""
    text = built_fragments()[EXPECTATIONS]
    rows = _rows(text, "Every expectation, rule by rule")
    rules = authored_rules()
    for rule in expectations():
        label = f"Rule {rules.index(rule) + 1}"
        mine = [r for r in rows if r[0] == label]
        assert mine, label
        results = [r for r in expectation_results() if r.rule is rule]
        if not results:
            assert [r[4] for r in mine] == [NO_MATCHED_POSITION]
        for result in results:
            assert any(
                result.label in row[4] and _covered(row[5], result.position)
                for row in mine
            ), (label, result.position, result.label)
    failures = text.split("### Failed expectations")[1].split("###")[0]
    assert failures.strip() == NO_FAILED_EXPECTATION


@pytest.mark.spec("SHD-05-043")
def test_the_page_flags_each_failure_with_the_issue_it_cites(
    open_blind_spot: int,
) -> None:
    """A failure citing an open blind-spot issue is listed among the failed
    expectations, flagged, with that issue (SHD-05-042)."""
    rule = checking(extension_rule(), blind_spot=open_blind_spot)
    results = check_expectations([rule], walk_prefixes())
    assert any(r.outcome is Outcome.BLIND_SPOT for r in results)
    every = distinct_keys(walk_position(p) for p in walk_prefixes())
    text = expectations_markdown(results, [rule], every)
    failed = _rows(text, "Failed expectations")
    assert failed
    assert all(r[4].startswith("⚠️") for r in failed)
    assert all(f"#{open_blind_spot}" in r[4] for r in failed)


@pytest.mark.spec("SHD-05-052")
def test_the_page_shows_each_asserted_desideratum_with_its_premises() -> None:
    """Each asserted desideratum is shown taken as given, with every premise
    in full words and never its key, on the rules table and the
    expectations page."""
    catalog = case_advice_desiderata()
    asserting = [r for r in authored_rules() if r.asserted]
    assert asserting
    fragments = built_fragments()
    rules = authored_rules()
    table = {row[0]: row for row in _rows(fragments[AUTHORED_TABLE])}
    expected = _rows(
        fragments[EXPECTATIONS], "Every expectation, rule by rule"
    )
    for rule in asserting:
        number = str(rules.index(rule) + 1)
        cells = [table[number][6]] + [
            r[3] for r in expected if r[0] == f"Rule {number}"
        ]
        for cell in cells:
            for goal in rule.asserted:
                notation = catalog[goal.desideratum].notation
                assert f"{notation} {TAKEN_AS_GIVEN}" in cell, cell
                for key in goal.premises:
                    assert PREMISE_TEXT[key] in cell
                    assert key.name not in cell
                    assert key.value not in cell


@pytest.mark.spec("SHD-05-040")
def test_the_authored_table_gives_each_rules_kind() -> None:
    rows = _rows(built_fragments()[AUTHORED_TABLE])
    carried = [r for r in authored_rules() if r.source is not None]
    assert [row[-1] for row in rows] == [str(rule_kind(r)) for r in carried]


@pytest.mark.spec("SHD-05-046")
@pytest.mark.spec("SHD-06-005")
def test_the_rules_table_shows_what_each_rule_claims() -> None:
    """A rule's desiderata cell lists those it serves, then those it
    breaks nowhere after "breaks no goal:"."""
    catalog = case_advice_desiderata()
    (close, *_) = [r for r in authored_rules() if r.option == "rm.close"]
    broken_nowhere = ", ".join(catalog[d].notation for d in close.breaks_none)
    assert f"| breaks no goal: {broken_nowhere} |" in authored_table_markdown(
        [close]
    )
    both = close.model_copy(update={"desiderata": ("D≺P",)})
    assert (
        f"| {catalog['D≺P'].notation}; breaks no goal: {broken_nowhere} |"
        in authored_table_markdown([both])
    )
