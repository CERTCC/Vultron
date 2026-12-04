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
"""Tests for ``pr-body-lint`` (:mod:`vultron.metadata.planning.pr_body_lint`).

One class per rule, a check that ``pr-body-guide.md`` lists exactly the tool's
rules, the CLI's fact gathering, and the skills that run it.

Specs: PAD-20-001 through PAD-20-005, PD-03-013, PD-03-014.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from test.metadata._git_repo import commit_all, commit_base, git, head_sha
from vultron.metadata.planning.pr_body_lint import (
    BODY_LIMIT,
    DECISIONS_PLACEHOLDER,
    DOCS_PLACEHOLDER,
    MAINTAINER_DOC_FILES,
    MAINTAINER_DOC_PREFIXES,
    RULES,
    TOOLING_FILES,
    TOOLING_PREFIXES,
    BodyFacts,
    PrType,
    Stage,
    is_maintainer_doc,
    lint_body,
    main,
    undocumented_tooling,
)
from vultron.metadata.planning.pr_body_lint.facts import _PAYLOAD_FIELDS

REPO_ROOT = Path(__file__).parents[2]
SKILLS = REPO_ROOT / ".agents" / "skills"

MANIFEST = """Spec manifest
Loaded (floor): PAD-18-001
Loaded (cross-cutting): ARCH, CS
Loaded (selected): SR-12 — the backstop
Considered, skipped: PAD-15 — bundle selection untouched"""

QUESTIONS = "Questions: asked 0, filed 0"

ATTRIBUTION = "🤖 Generated with [Claude Code](https://claude.com/claude-code)"


def _body(
    *,
    top: str = "- Closes #1\n- Closes #2",
    summary: str = "Adds a thing.\n\nIssues: closed 2, opened 0\n" + QUESTIONS,
    decisions: str | None = "None.",
    specs: str | None = MANIFEST,
    amended: str | None = None,
    docs: str | None = "Docs: no docs impact — internal tooling only",
    verification: str | None = "- All tests pass",
    tail: str = ATTRIBUTION,
) -> str:
    parts = [top, f"## Summary\n\n{summary}"]
    if decisions is not None:
        parts.append(f"## Decisions I made\n\n{decisions}")
    parts.append("## Changes\n\n- a change")
    if specs is not None:
        parts.append(f"## Specs\n\n{specs}")
    if amended is not None:
        parts.append(f"## Spec amended\n\n{amended}")
    if docs is not None:
        parts.append(f"## Docs\n\n{docs}")
    if verification is not None:
        parts.append(f"## Verification\n\n{verification}")
    parts.append(tail)
    return "\n\n".join(parts) + "\n"


IMPL = BodyFacts(pr_type=PrType.IMPLEMENTATION, py_changed=True)
FINAL = BodyFacts(
    pr_type=PrType.IMPLEMENTATION, py_changed=True, stage=Stage.FINAL
)
DOCS = BodyFacts(pr_type=PrType.DOCS, py_changed=False)


def _ids(text: str, facts: BodyFacts = IMPL) -> list[str]:
    return [f.rule_id for f in lint_body(text, facts)]


def test_a_well_formed_body_has_no_findings() -> None:
    assert lint_body(_body(), FINAL) == []


def test_a_well_formed_docs_body_has_no_findings() -> None:
    body = _body(
        summary="Edits a note.", specs=None, docs=None, verification=None
    )
    assert lint_body(body, DOCS) == []


@pytest.mark.spec("PAD-20-001", "PAD-20-006")
class TestGuideListsTheRules:
    """pr-body-guide.md's rule table and ``RULES`` are one list."""

    @staticmethod
    def _guide_rows() -> list[tuple[str, str]]:
        guide = (SKILLS / "shared" / "pr-body-guide.md").read_text()
        return re.findall(r"^\| (PRB-\d\d) \| ([a-z-]+) \|", guide, re.M)

    def test_every_rule_is_in_the_guide(self) -> None:
        assert [(r.rule_id, r.name) for r in RULES] == self._guide_rows()

    def test_rule_ids_are_unique_and_ordered(self) -> None:
        ids = [r.rule_id for r in RULES]
        assert ids == sorted(set(ids))

    @pytest.mark.parametrize(
        "path",
        sorted(
            {
                *TOOLING_PREFIXES,
                *TOOLING_FILES,
                *MAINTAINER_DOC_PREFIXES,
                *MAINTAINER_DOC_FILES,
            }
        ),
    )
    def test_every_prb_12_path_is_in_the_guide(self, path: str) -> None:
        """The guide's PRB-12 path lists name every path the tool uses."""
        guide = (SKILLS / "shared" / "pr-body-guide.md").read_text()
        assert f"`{path}`" in guide


@pytest.mark.spec("PAD-20-001")
class TestClosesFirst:
    def test_a_closing_reference_after_the_opening_block_is_found(
        self,
    ) -> None:
        body = _body(
            summary="Adds a thing; fixes #9.\n\nIssues: closed 2, opened 0\n"
            + QUESTIONS
        )
        assert _ids(body) == ["PRB-01"]

    @pytest.mark.parametrize(
        "ref",
        [
            "closes: #9",
            "fixes CERTCC/Vultron#9",
            "resolves https://github.com/CERTCC/Vultron/issues/9",
        ],
    )
    def test_every_form_github_closes_on_is_found(self, ref: str) -> None:
        body = _body(
            summary=f"Adds a thing; {ref}.\n\nIssues: closed 2, opened 0\n"
            + QUESTIONS
        )
        assert _ids(body) == ["PRB-01"]

    def test_a_reference_in_inline_code_is_not_a_closing_reference(
        self,
    ) -> None:
        body = _body(
            summary="Writes `Fixes #9` for you.\n\nIssues: closed 2, opened 0\n"
            + QUESTIONS
        )
        assert _ids(body) == []

    def test_closing_references_below_a_heading_are_found(self) -> None:
        body = "## Summary\n\n- Closes #1\n\n## Changes\n\n- x\n"
        assert "PRB-01" in _ids(body, DOCS)

    def test_a_reference_in_a_code_fence_is_not_a_closing_reference(
        self,
    ) -> None:
        body = _body(verification="```text\nCloses #5\n```")
        assert _ids(body) == []

    def test_a_nested_fence_does_not_end_the_outer_block(self) -> None:
        fence = "````md\n```\nCloses #5\n```\n## Not a section\n````"
        assert _ids(_body(verification=fence)) == []

    def test_an_html_comment_before_the_closes_lines_is_ignored(self) -> None:
        body = _body(top="<!-- note -->\n- Closes #1")
        assert _ids(body) == []


@pytest.mark.spec("PAD-20-001")
class TestClosesOnePerLine:
    def test_two_references_on_one_line_are_found(self) -> None:
        assert _ids(_body(top="- Closes #1, closes #2")) == ["PRB-02"]

    def test_a_reference_without_the_bullet_is_found(self) -> None:
        assert _ids(_body(top="Closes #1")) == ["PRB-02"]

    def test_fixes_and_resolves_bullets_pass(self) -> None:
        assert _ids(_body(top="- Fixes #1\n- Resolves #2")) == []


@pytest.mark.spec("PAD-20-001")
class TestRequiredSections:
    def test_missing_summary_and_changes_are_found(self) -> None:
        body = "- Closes #1\n\n## Decisions I made\n\nNone.\n"
        found = lint_body(body, DOCS)
        assert [f.rule_id for f in found] == ["PRB-03", "PRB-03"]

    def test_a_heading_inside_a_fence_is_not_a_section(self) -> None:
        body = (
            "- Closes #1\n\n```md\n## Summary\n\n## Changes\n```\n\n"
            "## Decisions I made\n\nNone.\n"
        )
        assert _ids(body, DOCS) == ["PRB-03", "PRB-03"]


@pytest.mark.spec("PAD-20-001", "PAD-21-011")
class TestDecisionsSection:
    """PRB-15: every PR lists the decisions its work made."""

    def test_an_implementation_body_without_it_is_found(self) -> None:
        assert _ids(_body(decisions=None), FINAL) == ["PRB-15"]

    def test_a_docs_body_without_it_is_found(self) -> None:
        body = _body(
            summary="Edits a note.",
            decisions=None,
            specs=None,
            docs=None,
            verification=None,
        )
        assert _ids(body, DOCS) == ["PRB-15"]

    def test_an_empty_section_is_found(self) -> None:
        assert _ids(_body(decisions="")) == ["PRB-15"]

    def test_a_section_of_only_a_comment_is_empty(self) -> None:
        assert _ids(_body(decisions="<!-- or None. -->")) == ["PRB-15"]

    def test_none_passes(self) -> None:
        assert _ids(_body(decisions="None.")) == []

    def test_the_placeholder_passes_before_the_push(self) -> None:
        placeholder = f"- {DECISIONS_PLACEHOLDER}; or write None.>"
        assert _ids(_body(decisions=placeholder)) == []

    def test_the_placeholder_is_refused_at_the_final_stage(self) -> None:
        placeholder = f"- {DECISIONS_PLACEHOLDER}; or write None.>"
        assert _ids(_body(decisions=placeholder), FINAL) == ["PRB-15"]

    def test_a_decision_quoting_the_placeholder_passes_at_the_final_stage(
        self,
    ) -> None:
        quoted = f"- Made PRB-15 refuse `{DECISIONS_PLACEHOLDER}` at final."
        assert _ids(_body(decisions=quoted), FINAL) == []

    def test_a_fenced_placeholder_passes_at_the_final_stage(self) -> None:
        fenced = f"- Example below.\n\n```text\n- {DECISIONS_PLACEHOLDER}\n```"
        assert _ids(_body(decisions=fenced), FINAL) == []

    @pytest.mark.parametrize(
        "path", [("create-pr", "SKILL.md"), ("shared", "pr-body-guide.md")]
    )
    def test_each_template_writes_the_placeholder_the_rule_knows(
        self, path: tuple[str, str]
    ) -> None:
        template = SKILLS.joinpath(*path).read_text()
        assert template.count(f"- {DECISIONS_PLACEHOLDER}") == 2

    def test_listed_and_queued_decisions_pass(self) -> None:
        decisions = (
            "- Kept the old field name, since nothing reads the new one.\n"
            "- **Queued, holds this PR:** rewrote a spec rule's reason."
        )
        assert _ids(_body(decisions=decisions)) == []


@pytest.mark.spec("PAD-20-001")
class TestIssuesLine:
    def test_an_implementation_summary_without_it_is_found(self) -> None:
        summary = "Adds a thing.\n\n" + QUESTIONS
        assert _ids(_body(summary=summary)) == ["PRB-04"]

    def test_it_must_end_the_summary_but_for_the_questions_line(self) -> None:
        summary = "Issues: closed 1, opened 0\n\nAdds a thing.\n" + QUESTIONS
        assert _ids(_body(summary=summary)) == ["PRB-04"]

    def test_a_listed_opened_issue_passes(self) -> None:
        summary = (
            "Adds a thing.\n\nIssues: closed 2, opened 1 (#4402 debt)\n"
            + QUESTIONS
        )
        assert _ids(_body(summary=summary)) == []

    def test_a_docs_pr_needs_none(self) -> None:
        assert _ids(_body(summary="Edits a note.", specs=None), DOCS) == []


@pytest.mark.spec("PAD-20-001")
class TestQuestionsLine:
    def test_an_implementation_summary_without_it_is_found(self) -> None:
        summary = "Adds a thing.\n\nIssues: closed 2, opened 0"
        assert _ids(_body(summary=summary)) == ["PRB-13"]

    def test_it_must_come_after_the_issues_line(self) -> None:
        summary = (
            "Adds a thing.\n\n" + QUESTIONS + "\nIssues: closed 2, opened 0"
        )
        assert _ids(_body(summary=summary)) == ["PRB-13"]

    def test_a_summary_of_only_the_line_lacks_the_issues_line(self) -> None:
        assert _ids(_body(summary=QUESTIONS)) == ["PRB-04"]

    def test_counts_with_a_note_pass(self) -> None:
        summary = (
            "Adds a thing.\n\nIssues: closed 2, opened 0\n"
            "Questions: asked 2, filed 1 (#4402 out of scope)"
        )
        assert _ids(_body(summary=summary)) == []

    def test_a_docs_pr_needs_none(self) -> None:
        assert _ids(_body(summary="Edits a note.", specs=None), DOCS) == []


@pytest.mark.spec("PAD-20-001")
class TestSpecsManifest:
    def test_a_missing_section_is_found(self) -> None:
        assert _ids(_body(specs=None)) == ["PRB-05"]

    def test_a_bare_id_list_is_found_once_per_missing_line(self) -> None:
        assert _ids(_body(specs="PAD-18-001, SR-12")) == ["PRB-05"] * 4

    def test_an_id_range_is_found(self) -> None:
        specs = MANIFEST.replace("ARCH, CS", "ARCH-01..03")
        assert _ids(_body(specs=specs)) == ["PRB-05"]

    def test_a_manifest_in_a_fence_or_bullets_passes(self) -> None:
        bulleted = "\n".join(f"- {ln}" for ln in MANIFEST.splitlines())
        assert _ids(_body(specs=f"```text\n{MANIFEST}\n```")) == []
        assert _ids(_body(specs=bulleted)) == []

    def test_a_docs_pr_needs_none(self) -> None:
        assert _ids(_body(summary="x", specs=None), DOCS) == []


@pytest.mark.spec("PAD-20-008")
class TestManifestVerbatim:
    def _facts(self, manifest: str) -> BodyFacts:
        return BodyFacts(
            pr_type=PrType.IMPLEMENTATION, py_changed=True, manifest=manifest
        )

    def test_the_pasted_manifest_passes(self) -> None:
        assert lint_body(_body(), self._facts(MANIFEST)) == []

    def test_a_retyped_line_is_found(self) -> None:
        retyped = MANIFEST.replace("PAD-18-001", "PAD-18-001, PAD-18-008")
        found = lint_body(_body(), self._facts(retyped))
        assert [f.rule_id for f in found] == ["PRB-06"]
        assert "PAD-18-008" in found[0].message


@pytest.mark.spec("PAD-20-001")
class TestVerificationSection:
    def test_missing_when_python_changed_is_found(self) -> None:
        assert _ids(_body(verification=None)) == ["PRB-07"]

    def test_not_needed_when_no_python_changed(self) -> None:
        facts = BodyFacts(pr_type=PrType.IMPLEMENTATION, py_changed=False)
        assert _ids(_body(verification=None), facts) == []


@pytest.mark.spec("PAD-20-005")
@pytest.mark.spec("PD-03-013")
class TestDocsLine:
    def test_a_missing_line_is_found(self) -> None:
        assert _ids(_body(docs=None)) == ["PRB-08"]

    def test_the_placeholder_passes_before_the_push(self) -> None:
        assert _ids(_body(docs=DOCS_PLACEHOLDER), IMPL) == []

    def test_the_placeholder_fails_at_the_final_stage(self) -> None:
        assert _ids(_body(docs=DOCS_PLACEHOLDER), FINAL) == ["PRB-08"]

    @pytest.mark.parametrize(
        "line",
        [
            "Docs: updated docs/a.md, docs/b.md",
            "Docs: no docs impact — internal refactor",
            "Docs: deferred to #12",
            "Docs: updated docs/a.md; deferred to #12",
        ],
    )
    def test_final_forms_pass(self, line: str) -> None:
        assert _ids(_body(docs=line), FINAL) == []

    @pytest.mark.parametrize(
        "line", ["Docs: none needed", "Docs: no docs impact", "Docs: n/a"]
    )
    def test_other_forms_fail_at_the_final_stage(self, line: str) -> None:
        assert _ids(_body(docs=line), FINAL) == ["PRB-08"]

    def test_the_maintainer_only_form_fails_with_no_tooling_gap(self) -> None:
        """It says nothing about ``docs/`` pages, so it is final only on a
        PR with a maintainer-docs gap (PRB-12)."""
        body = _body(docs="Docs: no maintainer docs impact — flags unchanged")
        found = lint_body(body, FINAL)
        assert [f.rule_id for f in found] == ["PRB-08"]
        assert (
            "no maintainer docs impact"
            not in found[0].message.split("form:")[1]
        )

    def test_a_docs_pr_closing_a_work_item_needs_the_line(self) -> None:
        facts = BodyFacts(
            pr_type=PrType.DOCS, py_changed=False, closes_work_item=True
        )
        body = _body(summary="x", specs=None, docs=None, verification=None)
        assert _ids(body, facts) == ["PRB-08"]


@pytest.mark.spec("PD-03-014")
class TestMaintainerDocs:
    """PRB-12: a tooling diff without a maintainer doc names its follow-up."""

    TOOLING = (".agents/skills/x/run.sh",)

    def _facts(
        self,
        stage: Stage = Stage.FINAL,
        pr_type: PrType = PrType.DOCS,
        tooling: tuple[str, ...] = TOOLING,
    ) -> BodyFacts:
        return BodyFacts(
            pr_type=pr_type,
            py_changed=pr_type is PrType.IMPLEMENTATION,
            stage=stage,
            undocumented_tooling=tooling,
        )

    def _docs_body(self, docs: str | None) -> str:
        return _body(summary="x", specs=None, docs=docs, verification=None)

    @pytest.mark.parametrize(
        "line",
        [
            "Docs: deferred to #12",
            "Docs: updated docs/a.md; deferred to #12",
            "Docs: no maintainer docs impact — the script's flags are "
            "unchanged",
            "Docs: no docs impact — internal; no maintainer docs impact — "
            "the flags are unchanged",
        ],
    )
    @pytest.mark.parametrize("pr_type", list(PrType))
    def test_a_named_follow_up_or_reason_passes(
        self, line: str, pr_type: PrType
    ) -> None:
        body = _body(docs=line)
        assert _ids(body, self._facts(pr_type=pr_type)) == []

    @pytest.mark.parametrize("pr_type", list(PrType))
    def test_the_reader_facing_verdict_alone_is_found(
        self, pr_type: PrType
    ) -> None:
        """``no docs impact`` judges ``docs/`` pages, not maintainer docs."""
        body = _body(docs="Docs: no docs impact — internal refactor")
        assert _ids(body, self._facts(pr_type=pr_type)) == ["PRB-12"]

    def test_an_updated_line_with_no_follow_up_is_found(self) -> None:
        body = self._docs_body("Docs: updated docs/reference/a.md")
        found = lint_body(body, self._facts())
        assert [f.rule_id for f in found] == ["PRB-12"]
        assert ".agents/skills/x/run.sh" in found[0].message

    def test_a_missing_line_on_a_docs_pr_is_found_before_the_push(
        self,
    ) -> None:
        facts = self._facts(stage=Stage.PRE_PUSH)
        assert _ids(self._docs_body(None), facts) == ["PRB-12"]

    def test_a_missing_line_is_left_to_prb_08_when_that_rule_applies(
        self,
    ) -> None:
        facts = self._facts(pr_type=PrType.IMPLEMENTATION)
        assert _ids(_body(docs=None), facts) == ["PRB-08"]

    def test_the_placeholder_is_left_to_prb_08(self) -> None:
        facts = self._facts(pr_type=PrType.IMPLEMENTATION)
        assert _ids(_body(docs=DOCS_PLACEHOLDER), facts) == ["PRB-08"]

    def test_the_placeholder_on_a_docs_pr_is_found_at_the_final_stage(
        self,
    ) -> None:
        """PRB-08 does not cover this PR, so PRB-12 reports it itself."""
        body = self._docs_body(DOCS_PLACEHOLDER)
        assert _ids(body, self._facts()) == ["PRB-12"]

    @pytest.mark.parametrize("pr_type", list(PrType))
    def test_a_reason_that_mentions_a_deferral_is_found(
        self, pr_type: PrType
    ) -> None:
        """A clause counts only at the line start or after ``; ``."""
        body = _body(
            docs="Docs: no docs impact — work was deferred to #3 earlier"
        )
        assert _ids(body, self._facts(pr_type=pr_type)) == ["PRB-12"]

    @pytest.mark.parametrize(
        "line",
        [
            "Docs: lol deferred to #3",
            "Docs: pending check-docs-sync; deferred to #3",
        ],
    )
    def test_a_docs_pr_line_in_no_final_form_is_found_once(
        self, line: str
    ) -> None:
        """PRB-08 does not judge a docs PR's line, so PRB-12 checks its form."""
        found = lint_body(self._docs_body(line), self._facts())
        assert [f.rule_id for f in found] == ["PRB-12"]
        assert "is not a final `Docs:` form" in found[0].message

    def test_the_line_is_not_judged_before_the_push(self) -> None:
        facts = self._facts(stage=Stage.PRE_PUSH)
        body = self._docs_body("Docs: updated docs/reference/a.md")
        assert _ids(body, facts) == []

    def test_no_tooling_gap_needs_no_line(self) -> None:
        facts = self._facts(tooling=())
        assert _ids(self._docs_body(None), facts) == []

    def test_a_long_file_list_is_shortened(self) -> None:
        tooling = tuple(f"scripts/s{i}.py" for i in range(5))
        body = self._docs_body("Docs: updated docs/reference/a.md")
        (found,) = lint_body(body, self._facts(tooling=tooling))
        assert "and 2 more" in found.message


@pytest.mark.spec("PD-03-014")
class TestUndocumentedTooling:
    @pytest.mark.parametrize(
        "path",
        [
            ".github/workflows/ci.yml",
            ".github/scripts/x.sh",
            ".github/actions/a/action.yml",
            ".agents/skills/build/script.sh",
            "vultron/metadata/planning/tool.py",
            "scripts/velocity.py",
            ".devcontainer/devcontainer.json",
            "docker/Dockerfile",
            ".pre-commit-config.yaml",
            "mdlint.sh",
            "Makefile",
            "start-dev.sh",
            ".githooks/pre-commit",
        ],
    )
    def test_a_tooling_file_alone_is_a_gap(self, path: str) -> None:
        assert undocumented_tooling([path, "vultron/core/x.py"]) == (path,)

    @pytest.mark.parametrize(
        "doc",
        [
            "docs/developer/how-to/x.md",
            "docs/agents/issue-tracker.md",
            "notes/spec-authoring-rules.md",
            "vultron/metadata/AGENTS.md",
            "AGENTS.md",
            ".agents/skills/build/SKILL.md",
            "CONTRIBUTING.md",
            "README-DEV.md",
            ".devcontainer/README.md",
            ".github/copilot-instructions.md",
            ".github/instructions/python.instructions.md",
        ],
    )
    def test_a_maintainer_doc_in_the_diff_closes_the_gap(
        self, doc: str
    ) -> None:
        assert is_maintainer_doc(doc)
        assert undocumented_tooling(["scripts/velocity.py", doc]) == ()

    @pytest.mark.parametrize(
        "path",
        [
            "docs/reference/a.md",
            "README.md",
            "vultron/core/x.py",
            "x/Makefile",
        ],
    )
    def test_other_files_are_neither(self, path: str) -> None:
        assert not is_maintainer_doc(path)
        assert undocumented_tooling([path]) == ()


@pytest.mark.spec("PAD-20-001")
class TestSpecAmended:
    def _facts(self, stage: Stage = Stage.PRE_PUSH) -> BodyFacts:
        return BodyFacts(
            pr_type=PrType.IMPLEMENTATION,
            py_changed=True,
            amended_ids=("PAD-18-001", "PAD-18-008"),
            stage=stage,
        )

    def test_a_missing_section_is_found(self) -> None:
        assert _ids(_body(), self._facts()) == ["PRB-09"]

    def test_a_missing_block_is_found(self) -> None:
        amended = "### PAD-18-001\n\n- Before: a\n- After: b\n- Reason: c"
        found = lint_body(_body(amended=amended), self._facts())
        assert [f.message for f in found] == [
            "`## Spec amended` has no `### PAD-18-008` block"
        ]

    def test_a_block_heading_in_a_fence_is_not_a_block(self) -> None:
        amended = (
            "### PAD-18-001\n\n- Before: a\n- After: b\n- Reason: c\n\n"
            "```text\n### PAD-18-008\n```"
        )
        found = lint_body(_body(amended=amended), self._facts())
        assert [f.message for f in found] == [
            "`## Spec amended` has no `### PAD-18-008` block"
        ]

    def test_a_todo_passes_before_the_push_and_fails_after(self) -> None:
        amended = (
            "### PAD-18-001\n\n- Before: <TODO — x>\n\n"
            "### PAD-18-008\n\n- Before: a"
        )
        assert _ids(_body(amended=amended), self._facts()) == []
        final = self._facts(Stage.FINAL)
        assert _ids(_body(amended=amended), final) == ["PRB-09"]


@pytest.mark.spec("PAD-20-001")
class TestAttributionLast:
    def test_text_after_the_attribution_is_found(self) -> None:
        assert _ids(_body(tail=f"{ATTRIBUTION}\n\nOne more thing.")) == [
            "PRB-10"
        ]

    def test_no_attribution_line_is_not_a_finding(self) -> None:
        assert _ids(_body(tail="Thanks.")) == []

    def test_trailing_blank_lines_are_ignored(self) -> None:
        assert _ids(_body(tail=f"{ATTRIBUTION}\n\n\n")) == []


PART_OF = "- Part of #5758"


@pytest.mark.spec("PAD-04-008", "PAD-20-001")
class TestPartOfUnlinked:
    """A split's Part PR must not close its issue (#4805, PR #6267)."""

    @staticmethod
    def _facts(
        branch: str | None = "task/5758a-instant-reads",
        refs: tuple[int, ...] = (),
    ) -> BodyFacts:
        return BodyFacts(
            pr_type=PrType.IMPLEMENTATION,
            py_changed=True,
            head_branch=branch,
            closing_refs=refs,
        )

    def test_a_part_pr_on_a_sibling_branch_is_clean(self) -> None:
        assert _ids(_body(top=PART_OF), self._facts()) == []

    def test_a_part_pr_on_the_claim_branch_is_found(self) -> None:
        facts = self._facts(branch="task/5758-instant-reads")
        findings = lint_body(_body(top=PART_OF), facts)
        assert [f.rule_id for f in findings] == ["PRB-14"]
        assert "task/5758a-<slug>" in findings[0].message

    def test_a_closing_reference_github_added_is_found(self) -> None:
        """The live PR's refs catch any linked branch, whatever its name."""
        facts = self._facts(branch="feature/whatever", refs=(5758,))
        findings = lint_body(_body(top=PART_OF), facts)
        assert [f.rule_id for f in findings] == ["PRB-14"]
        assert "closingIssuesReferences" in findings[0].message

    def test_both_signals_report_once(self) -> None:
        facts = self._facts(branch="task/5758-instant-reads", refs=(5758,))
        assert _ids(_body(top=PART_OF), facts) == ["PRB-14"]

    @pytest.mark.parametrize(
        "branch",
        ["task/57580-other", "task/5758", "5758-no-prefix", None],
    )
    def test_a_branch_of_another_issue_or_shape_is_not_a_claim(
        self, branch: str | None
    ) -> None:
        assert _ids(_body(top=PART_OF), self._facts(branch=branch)) == []

    def test_a_closing_reference_to_another_issue_is_not_found(self) -> None:
        facts = self._facts(refs=(1,))
        assert _ids(_body(top=f"- Closes #1\n{PART_OF}"), facts) == []

    def test_each_part_of_issue_is_judged(self) -> None:
        top = f"{PART_OF}\n- Part of #6000"
        findings = lint_body(_body(top=top), self._facts(refs=(5758, 6000)))
        assert [f.rule_id for f in findings] == ["PRB-14", "PRB-14"]

    def test_part_of_in_code_is_not_a_reference(self) -> None:
        summary = (
            "Splits say `Part of #5758`.\n\nIssues: closed 0, opened 0\n"
            + QUESTIONS
        )
        body = _body(top="- Closes #1", summary=summary)
        facts = self._facts(branch="task/5758-instant-reads", refs=(5758,))
        assert _ids(body, facts) == []

    def test_part_of_in_a_fence_is_not_a_reference(self) -> None:
        summary = (
            "Example:\n\n```text\nPart of #5758\n```\n\n"
            "Issues: closed 0, opened 0\n" + QUESTIONS
        )
        body = _body(top="- Closes #1", summary=summary)
        facts = self._facts(refs=(5758,))
        assert _ids(body, facts) == []


@pytest.mark.spec("PAD-20-001")
class TestBodyLength:
    """GitHub refuses a body over its limit, after the push (#5163)."""

    @staticmethod
    def _sized(length: int) -> str:
        body = _body(verification="- All tests pass\n- ")
        return body.replace(
            "- \n\n", "- " + "x" * (length - len(body)) + "\n\n"
        )

    def test_a_body_over_the_limit_is_found(self) -> None:
        body = self._sized(BODY_LIMIT + 1)
        assert len(body) == BODY_LIMIT + 1
        (finding,) = lint_body(body, IMPL)
        assert finding.rule_id == "PRB-11"
        assert f"{BODY_LIMIT + 1:,} characters" in finding.message

    def test_a_body_at_the_limit_is_not_a_finding(self) -> None:
        body = self._sized(BODY_LIMIT)
        assert len(body) == BODY_LIMIT
        assert _ids(body) == []

    def test_the_limit_holds_at_the_final_stage_too(self) -> None:
        assert _ids(self._sized(BODY_LIMIT + 1), FINAL) == ["PRB-11"]


# --- CLI ---------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository on branch ``work``, one ``.py`` commit past ``base``.

    ``origin/base`` names the base too, as ``--pr-json`` derives it.
    """
    (tmp_path / "README.md").write_text("x\n")
    commit_base(tmp_path)
    git(tmp_path, "update-ref", "refs/remotes/origin/base", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    (tmp_path / "tool.py").write_text("x = 1\n")
    commit_all(tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def docs_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Like :func:`repo`, but the ``work`` commit changes no ``.py``."""
    (tmp_path / "README.md").write_text("x\n")
    commit_base(tmp_path)
    git(tmp_path, "update-ref", "refs/remotes/origin/base", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    (tmp_path / "README.md").write_text("y\n")
    commit_all(tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _view(root: Path, body: str, **extra: object) -> None:
    """Write the ``gh pr view`` payload of the PR at *root*'s ``HEAD``."""
    view: dict[str, object] = {
        "body": body,
        "baseRefName": "base",
        "headRefName": "work",
        "headRefOid": head_sha(root),
        "closingIssuesReferences": [],
    }
    view.update(extra)
    (root / "view.json").write_text(json.dumps(view))


class _FakeRunner:
    """Stands in for ``bash spec-amendments.sh``."""

    def __init__(self, amended: str = "", amend_rc: int = 0) -> None:
        self.amended, self.amend_rc = amended, amend_rc
        self.calls: list[list[str]] = []

    def __call__(
        self, argv: Sequence[str], cwd: Path
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(argv))
        return subprocess.CompletedProcess(
            list(argv), self.amend_rc, self.amended, "boom"
        )


@pytest.mark.spec("PAD-20-002")
class TestCli:
    def test_a_clean_body_exits_0(self, repo: Path) -> None:
        (repo / "body.md").write_text(_body())
        assert (
            main(["--body", "body.md", "--base", "base"], run=_FakeRunner())
            == 0
        )

    def test_python_in_the_diff_makes_it_an_implementation_pr(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "body.md").write_text(_body(specs=None, verification=None))
        assert (
            main(["--body", "body.md", "--base", "base"], run=_FakeRunner())
            == 1
        )
        out = capsys.readouterr().out
        assert "PRB-05 specs-manifest" in out
        assert "PRB-07 verification-section" in out

    def test_amended_ids_come_from_spec_amendments(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "body.md").write_text(_body())
        run = _FakeRunner(
            amended="PAD-18-001\tchanged\tstatement\n", amend_rc=1
        )
        assert main(["--body", "body.md", "--base", "base"], run=run) == 1
        assert "PRB-09" in capsys.readouterr().out
        assert run.calls[0][-2:] == ["base", "HEAD"]

    def test_a_spec_amendments_load_error_exits_2(self, repo: Path) -> None:
        (repo / "body.md").write_text(_body())
        run = _FakeRunner(amend_rc=2)
        assert main(["--body", "body.md", "--base", "base"], run=run) == 2

    def test_an_unresolvable_base_exits_2(self, repo: Path) -> None:
        (repo / "body.md").write_text(_body())
        assert (
            main(["--body", "body.md", "--base", "nope"], _FakeRunner()) == 2
        )

    def test_a_missing_body_file_exits_2(self, repo: Path) -> None:
        assert (
            main(["--body", "missing.md", "--base", "base"], run=_FakeRunner())
            == 2
        )

    @pytest.mark.spec("PAD-20-008")
    def test_the_manifest_file_is_checked_verbatim(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "body.md").write_text(_body())
        (repo / "manifest.txt").write_text(MANIFEST + "\nLoaded (extra): X\n")
        argv = [
            "--body",
            "body.md",
            "--base",
            "base",
            "--manifest",
            "manifest.txt",
        ]
        assert main(argv, run=_FakeRunner()) == 1
        assert "PRB-06" in capsys.readouterr().out

    def test_a_pr_payload_supplies_body_and_base(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _view(repo, _body(docs=DOCS_PLACEHOLDER))
        run = _FakeRunner()
        argv = ["--pr-json", "view.json", "--stage", "final"]
        assert main(argv, run=run) == 1
        assert "PRB-08" in capsys.readouterr().out
        assert run.calls[0][-2:] == ["origin/base", "HEAD"]

    def test_a_branch_without_python_is_a_docs_pr(
        self, docs_repo: Path
    ) -> None:
        _view(docs_repo, _body(specs=None, verification=None))
        argv = ["--pr-json", "view.json", "--stage", "final"]
        assert main(argv, run=_FakeRunner()) == 0

    def test_the_files_come_from_the_branch_not_the_payload(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """GitHub's ``files`` list stops at 100: a capped list is not read."""
        capped = [{"path": f"notes/n{i}.md"} for i in range(100)]
        _view(repo, _body(specs=None, verification=None), files=capped)
        argv = ["--pr-json", "view.json", "--stage", "final"]
        assert main(argv, run=_FakeRunner()) == 1
        assert "PRB-07 verification-section" in capsys.readouterr().out

    def test_an_uncommitted_python_file_is_not_part_of_the_pr(
        self, docs_repo: Path
    ) -> None:
        (docs_repo / "scratch.py").write_text("x = 2\n")
        (docs_repo / "body.md").write_text(
            _body(specs=None, verification=None)
        )
        argv = ["--body", "body.md", "--base", "base"]
        assert main(argv, run=_FakeRunner()) == 0

    def test_a_checkout_not_at_the_pr_head_exits_2(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _view(repo, _body(), headRefOid="0" * 40)
        assert main(["--pr-json", "view.json"], run=_FakeRunner()) == 2
        assert "not the PR's head" in capsys.readouterr().err

    @pytest.mark.parametrize(
        "payload", ["not json", "[]", '{"files": []}', '{"body": "x"}']
    )
    def test_a_malformed_payload_exits_2(
        self, repo: Path, payload: str
    ) -> None:
        (repo / "view.json").write_text(payload)
        assert main(["--pr-json", "view.json"], run=_FakeRunner()) == 2

    @pytest.mark.spec("PD-03-014")
    def test_a_tooling_file_without_a_maintainer_doc_is_found(
        self, docs_repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (docs_repo / "scripts").mkdir()
        (docs_repo / "scripts" / "run.sh").write_text("true\n")
        commit_all(docs_repo)
        _view(docs_repo, _body(specs=None, docs=None, verification=None))
        argv = ["--pr-json", "view.json", "--stage", "final"]
        assert main(argv, run=_FakeRunner()) == 1
        assert "PRB-12" in capsys.readouterr().out

    @pytest.mark.spec("PAD-04-008")
    def test_a_part_pr_whose_payload_closes_its_issue_is_found(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The PR #6267 shape: `Part of #N`, and GitHub closes #N anyway."""
        _view(
            repo,
            _body(top=PART_OF),
            headRefName="task/5758-instant-reads",
            closingIssuesReferences=[{"number": 5758}],
        )
        argv = ["--pr-json", "view.json", "--stage", "final"]
        assert main(argv, run=_FakeRunner()) == 1
        assert "PRB-14" in capsys.readouterr().out

    @pytest.mark.spec("PAD-04-008")
    def test_the_pre_push_body_is_judged_on_the_checked_out_branch(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        git(repo, "checkout", "-q", "-b", "task/5758-instant-reads")
        (repo / "body.md").write_text(_body(top=PART_OF))
        argv = ["--body", "body.md", "--base", "base"]
        assert main(argv, run=_FakeRunner()) == 1
        assert "PRB-14" in capsys.readouterr().out
        git(repo, "checkout", "-q", "-b", "task/5758a-instant-reads")
        assert main(argv, run=_FakeRunner()) == 0

    @pytest.mark.parametrize(
        "extra",
        [
            {"closingIssuesReferences": None},
            {"closingIssuesReferences": [{"number": "5758"}]},
            {"closingIssuesReferences": [5758]},
            {"headRefName": None},
        ],
    )
    def test_a_payload_without_closing_refs_exits_2(
        self,
        repo: Path,
        extra: dict[str, None] | dict[str, list[dict]] | dict[str, list[int]],
    ) -> None:
        """No silent pass: a payload missing the refs is a setup error."""
        _view(repo, _body(), **extra)
        assert main(["--pr-json", "view.json"], run=_FakeRunner()) == 2

    def test_list_rules_prints_every_rule(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["--list-rules"]) == 0
        out = capsys.readouterr().out.splitlines()
        assert [ln.split()[0] for ln in out] == [r.rule_id for r in RULES]

    def test_body_or_pr_is_required(self) -> None:
        with pytest.raises(SystemExit):
            main([])


# --- the skills that run the gates ---------------------------------------------


def _section(path: Path, start: str, end: str) -> str:
    text = path.read_text()
    return text[text.index(start) : text.index(end, text.index(start))]


class TestSkillsRunTheGates:
    @pytest.mark.spec("PAD-20-002", "PAD-20-007", "PAD-20-008")
    @pytest.mark.spec("PAD-20-003")
    def test_create_pr_runs_the_gates_before_the_push(self) -> None:
        gate = _section(
            SKILLS / "create-pr" / "SKILL.md",
            "### 3b — Pre-push body and spec gates",
            "## Phase 4",
        )
        assert "spec-lint --changed-since origin/main" in gate
        assert "spec-backstop --manifest <manifest>" in gate
        assert "pr-body-lint --body /tmp/pr-body-<issue>.md" in gate
        assert "--manifest <manifest>" in gate

    @pytest.mark.spec("PAD-20-002")
    def test_create_pr_opens_the_pr_from_the_linted_file(self) -> None:
        push = _section(
            SKILLS / "create-pr" / "SKILL.md", "## Phase 4", "## Constraints"
        )
        assert "--body-file /tmp/pr-body-<issue>.md" in push

    @pytest.mark.spec("PAD-20-004")
    def test_pr_triage_runs_it_first_in_its_body_phase(self) -> None:
        phase = _section(
            SKILLS / "pr-triage" / "SKILL.md",
            "### Phase 3 — PR Body Format",
            "### Phase 4",
        )
        first_step = phase.split("```bash", 1)[1].split("```", 1)[0]
        assert "gh pr view <number>" in first_step
        assert f"--json {_PAYLOAD_FIELDS}" in first_step
        assert "pr-body-lint --pr-json - --stage final" in first_step

    @pytest.mark.spec("PAD-20-005")
    def test_check_docs_sync_has_the_caller_lint_the_final_body(self) -> None:
        text = (SKILLS / "check-docs-sync" / "SKILL.md").read_text()
        assert "pr-body-lint --pr-json - --stage final" in text

    @pytest.mark.spec("PAD-20-002")
    @pytest.mark.parametrize(
        ("label", "facts"),
        [("implementation", IMPL), ("docs", DOCS)],
    )
    def test_create_pr_scaffolds_pass_the_pre_push_stage(
        self, label: str, facts: BodyFacts
    ) -> None:
        """A body create-pr composes, its placeholders filled, is clean."""
        text = (SKILLS / "create-pr" / "SKILL.md").read_text()
        start = text.index(f"For `{label}`:")
        scaffold = text[start:].split("```markdown\n", 1)[1].split("\n```", 1)
        filled = (
            scaffold[0]
            .replace("#N", "#1")
            .replace("<N>", "1")
            .replace("<M>", "0")
            .replace("<A>", "0")
            .replace("<F>", "0")
            .replace("<Spec manifest from deepen-context, verbatim>", MANIFEST)
        )
        assert lint_body(filled, facts) == []
