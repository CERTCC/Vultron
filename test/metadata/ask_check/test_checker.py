"""Both readers run on the item; either one's findings send it back (#6836).

A reader that cannot answer lets the item through with a warning (AC-3).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from test.metadata.ask_check._fakes import (
    MAIN_PATH,
    MAIN_REVISION,
    TIMEOUT,
    FakeModelCall,
    claim,
    cold_finding,
    fake_main_tree,
)
from vultron.metadata.planning.ask_check import (
    CheckReport,
    EmptyTextError,
    FindingReason,
    ItemKind,
    check_text,
)
from vultron.metadata.planning.ask_check.main_tree import (
    MainTree,
    MainTreeError,
)
from vultron.metadata.planning.ask_check.prompts import (
    cold_reader_reasons,
    cold_reader_schema,
)

TEXT = "Should we keep the refusal notice for a participant who left?"


def _check(
    fake: FakeModelCall, kind: ItemKind = ItemKind.QUESTION, text: str = TEXT
) -> CheckReport:
    return check_text(text, kind, model_call=fake, main_tree=fake_main_tree)


def test_clean_item_passes_with_no_warning() -> None:
    report = _check(FakeModelCall())
    assert not report.blocked
    assert report.warnings == ()


def test_cold_reader_sees_only_the_text() -> None:
    fake = FakeModelCall()
    _check(fake)
    cold = fake.request_for(premise=False)
    assert cold.tools == ()
    assert cold.cwd is None
    assert TEXT in cold.prompt


def test_premise_checker_reads_the_snapshot_of_main() -> None:
    fake = FakeModelCall()
    _check(fake)
    premise = fake.request_for(premise=True)
    assert set(premise.tools) == {"Read", "Grep", "Glob"}
    assert premise.cwd == MAIN_PATH
    assert MAIN_REVISION in premise.prompt
    assert TEXT in premise.prompt


@contextmanager
def _no_main() -> Iterator[MainTree]:
    raise MainTreeError("cannot find origin/main: no such ref")
    yield  # pragma: no cover - unreachable; makes this a generator


def test_no_snapshot_of_main_fails_the_premise_reader_with_a_warning() -> None:
    # Never a fallback to a working tree, which may be behind main (#6866).
    fake = FakeModelCall(premise=claim("false"))
    report = check_text(
        TEXT, ItemKind.QUESTION, model_call=fake, main_tree=_no_main
    )
    assert not report.blocked
    assert any("cannot find origin/main" in w for w in report.warnings)
    assert all(not r.tools for r in fake.requests)


def test_a_failed_fetch_is_a_premise_reader_warning() -> None:
    @contextmanager
    def stale_main() -> Iterator[MainTree]:
        yield MainTree(
            MAIN_PATH, MAIN_REVISION, "could not fetch origin/main (x)"
        )

    report = check_text(
        TEXT,
        ItemKind.QUESTION,
        model_call=FakeModelCall(),
        main_tree=stale_main,
    )
    assert report.warnings == (
        "ask-check: the premise checker could not fetch origin/main (x)",
    )


@pytest.mark.parametrize(
    "reason",
    ["no-decision", "no-stakes", "no-higher-level", "jargon", "bare-id"],
)
def test_cold_reader_blocks_on_each_reason(reason: str) -> None:
    report = _check(FakeModelCall(cold=cold_finding(reason)))
    assert report.blocked
    rendered = report.render_findings()
    assert f"[{reason}]" in rendered
    assert "RSH-09" in rendered


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("false", FindingReason.FALSE_PREMISE),
        ("half-true", FindingReason.HALF_TRUE_PREMISE),
    ],
)
def test_premise_checker_blocks_on_false_or_half_true(
    status: str, reason: FindingReason
) -> None:
    report = _check(FakeModelCall(premise=claim(status)))
    assert report.blocked
    (finding,) = report.outcomes[1].findings
    assert finding.reason is reason
    assert finding.evidence == "a.py:1"
    assert "Evidence: a.py:1" in report.render_findings()


@pytest.mark.parametrize("evidence", ["", "  ", None])
def test_blocking_claim_without_evidence_is_a_reader_failure(
    evidence: str | None,
) -> None:
    report = _check(FakeModelCall(premise=claim("false", evidence=evidence)))
    assert not report.blocked
    assert "agreed shape" in report.warnings[0]


def test_unverifiable_claim_may_have_empty_evidence() -> None:
    report = _check(FakeModelCall(premise=claim("unverifiable", evidence="")))
    assert not report.blocked
    assert report.warnings == ()


def test_empty_explanation_is_a_reader_failure() -> None:
    answer = {
        "findings": [{"reason": "jargon", "excerpt": "x", "explanation": ""}]
    }
    report = _check(FakeModelCall(cold=answer))
    assert not report.blocked
    assert "agreed shape" in report.warnings[0]


def test_empty_excerpt_is_kept_as_none() -> None:
    report = _check(
        FakeModelCall(cold=cold_finding("no-decision", excerpt=" "))
    )
    (finding,) = report.outcomes[0].findings
    assert finding.excerpt is None
    assert "[no-decision] does not say what is to be decided. unclear" in (
        report.render_findings()
    )


@pytest.mark.parametrize("status", ["true", "unverifiable"])
def test_true_or_unverifiable_claims_pass(status: str) -> None:
    assert not _check(FakeModelCall(premise=claim(status))).blocked


@pytest.mark.parametrize("which", ["cold", "premise"])
def test_reader_failure_lets_item_through_with_warning(which: str) -> None:
    fake = FakeModelCall(**{which: TIMEOUT})  # type: ignore[arg-type]
    report = _check(fake)
    assert not report.blocked
    (warning,) = report.warnings
    assert "let it through" in warning
    assert "240s" in warning


def test_other_reader_still_blocks_when_one_fails() -> None:
    report = _check(FakeModelCall(cold=TIMEOUT, premise=claim("false")))
    assert report.blocked
    assert len(report.warnings) == 1


def test_malformed_answer_is_a_failure_not_a_pass_or_block() -> None:
    report = _check(FakeModelCall(cold={"verdict": "fine"}))
    assert not report.blocked
    assert "agreed shape" in report.warnings[0]


def test_brief_is_checked_for_wording_only() -> None:
    fake = FakeModelCall()
    _check(fake, ItemKind.BRIEF)
    cold = fake.request_for(premise=False)
    assert "no-decision" not in cold.prompt
    assert "jargon" in cold.prompt
    assert cold.schema == cold_reader_schema(ItemKind.BRIEF)
    assert cold_reader_reasons(ItemKind.BRIEF) == (
        FindingReason.JARGON,
        FindingReason.BARE_ID,
    )


def test_brief_sets_aside_a_decision_reason_but_keeps_valid_findings() -> None:
    answer = {
        "findings": [
            {"reason": "no-decision", "excerpt": "a", "explanation": "x"},
            {"reason": "jargon", "excerpt": "stub door", "explanation": "x"},
        ]
    }
    report = _check(FakeModelCall(cold=answer), ItemKind.BRIEF)
    assert report.blocked
    (finding,) = report.outcomes[0].findings
    assert finding.reason is FindingReason.JARGON
    (warning,) = report.warnings
    assert "set aside" in warning
    assert "no-decision" in warning


def test_brief_with_only_a_stray_reason_passes_with_warning() -> None:
    report = _check(
        FakeModelCall(cold=cold_finding("no-stakes")), ItemKind.BRIEF
    )
    assert not report.blocked
    assert "set aside" in report.warnings[0]


def test_blank_text_is_refused() -> None:
    with pytest.raises(EmptyTextError, match="empty"):
        _check(FakeModelCall(), text="  \n")


def test_quoted_rule_without_example_is_named_jargon_in_prompt() -> None:
    fake = FakeModelCall()
    _check(fake)
    assert "concrete example" in fake.request_for(premise=False).prompt
