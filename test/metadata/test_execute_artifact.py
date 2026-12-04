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
"""The execute artifact has one shape, which writer and reader share (#6098).

`pr-execute` writes `.claude/pr-{number}-execute.json`; `pr-verify` reads it.
They drifted once: an artifact with `findings` for `results`, an integer
`schema_version`, outcome values outside the set, and no `merge_state` or
`docs_refresh` block, which `pr-verify` read to the letter as two blocking
flags on a clean PR (PR #6061).

The shape's one home is `pr-execute/REFERENCE.md` § "Execute Artifact
Schema"; :class:`ExecuteArtifact` is its executable form, run by both skills
as `execute-artifact check`. What this module pins, and how each reading is
loose (`notes/architecture-ratchet-corpus.md`):

- The documented example validates, and names every field the model has, so
  the document and the model cannot drift apart in either direction. Extra
  keys in the example are refused by the model's ``extra="forbid"``.
- The "Outcome Values" table is exactly the model's outcome set, and every
  ``outcome:`` value any pipeline skill writes is in it.
- Every dotted artifact path `pr-verify` reads (`execute.…`,
  `merge_state.…`, `docs_refresh.…`) names a model field. A field the reader
  names in bare prose (`sync_commit_ref`) is **missed**.
- Both skills run the check: the writer before it posts, the reader before it
  judges. This reads fenced code lines, so a step that only says so in prose
  is **missed**, as intended.
"""

from __future__ import annotations

import json
import re
import types
import typing
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from pydantic import BaseModel, ValidationError

from test.metadata._agent_docs import code_lines
from test.metadata._script_sandbox import run_script
from vultron.metadata.markdown_tables import iter_sections, iter_tables
from vultron.metadata.planning.execute_artifact import (
    DocsRefresh,
    ExecuteArtifact,
    ExecuteOutcome,
    ExecuteResult,
    MergeState,
    SuiteRuns,
    main,
)

_SKILLS = Path(__file__).parents[2] / ".agents" / "skills"
_REFERENCE = _SKILLS / "pr-execute" / "REFERENCE.md"
_EXECUTE = _SKILLS / "pr-execute" / "SKILL.md"
_VERIFY = _SKILLS / "pr-verify" / "SKILL.md"
_TRIAGE = _SKILLS / "pr-triage" / "SKILL.md"
_SHIP = _SKILLS / "pr-ship" / "SKILL.md"
_SCHEMA_HEADING = "Execute Artifact Schema"


def _section(path: Path, heading: str) -> list[str]:
    for section in iter_sections(path.read_text(encoding="utf-8")):
        if section.heading == heading:
            return [line for _, line in section.lines]
    raise AssertionError(f"{path} has no section {heading!r}")


def _documented_example() -> dict:
    """The JSON block under the schema heading of `pr-execute/REFERENCE.md`."""
    lines = _section(_REFERENCE, _SCHEMA_HEADING)
    start = lines.index("```json") + 1
    end = lines.index("```", start)
    example = json.loads("\n".join(lines[start:end]))
    assert isinstance(example, dict), "the documented example is not an object"
    return example


@pytest.fixture
def example() -> dict:
    return _documented_example()


# --- the document and the model are one shape --------------------------------


def test_the_documented_example_is_a_valid_artifact(example: dict) -> None:
    ExecuteArtifact.model_validate(example)


@pytest.mark.parametrize(
    ("model", "keys"),
    [
        pytest.param(ExecuteArtifact, set, id="top-level"),
        pytest.param(MergeState, lambda e: set(e["merge_state"]), id="merge"),
        pytest.param(DocsRefresh, lambda e: set(e["docs_refresh"]), id="docs"),
        pytest.param(SuiteRuns, lambda e: set(e["suite_runs"]), id="suite"),
        pytest.param(
            ExecuteResult,
            lambda e: {key for result in e["results"] for key in result},
            id="results",
        ),
    ],
)
def test_the_documented_example_names_every_model_field(
    example: dict, model: type[BaseModel], keys: typing.Callable[[dict], set]
) -> None:
    """A field the model has and the example never shows is undocumented."""
    assert set(model.model_fields) - keys(example) == set()


def test_the_outcome_table_is_the_model_outcome_set() -> None:
    text = _REFERENCE.read_text(encoding="utf-8")
    (table,) = [
        t
        for t in iter_tables(text)
        if t.heading == "Outcome Values" and "Value" in t.columns
    ]
    documented = {cell.strip("`") for cell in table.column("Value")}
    assert documented == {outcome.value for outcome in ExecuteOutcome}


_OUTCOME_VALUE = re.compile(r"`outcome: ([a-z-]+)`")


@pytest.mark.parametrize(
    "path", [_EXECUTE, _VERIFY, _SHIP, _REFERENCE], ids=lambda p: p.parent.name
)
def test_every_outcome_a_skill_names_is_in_the_set(path: Path) -> None:
    named = set(_OUTCOME_VALUE.findall(path.read_text(encoding="utf-8")))
    assert named, f"{path} names no `outcome:` value — the pattern went stale"
    assert named - {outcome.value for outcome in ExecuteOutcome} == set()


# `execute.results` sits inside a longer span (`len(execute.results) == …`),
# so a path is read wherever it occurs, not only as a whole code span. The
# lookbehind keeps `pr-{number}-execute.json` out.
_READ_PATH = re.compile(
    r"(?<![\w-])(?:execute\.)?((?:merge_state|docs_refresh)\.[a-z_]+)"
    r"|(?<![\w-])execute\.([a-z_]+(?:\.[a-z_]+)*)"
)


def _model_of(annotation: object) -> type[BaseModel] | None:
    """The model a field holds, through ``X | None`` and ``list[X]``."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    if isinstance(annotation, types.UnionType) or typing.get_origin(
        annotation
    ) in (typing.Union, list):
        for arg in typing.get_args(annotation):
            model = _model_of(arg)
            if model is not None:
                return model
    return None


def _resolves(path: str) -> bool:
    model: type[BaseModel] | None = ExecuteArtifact
    for part in path.split("."):
        if model is None or part not in model.model_fields:
            return False
        model = _model_of(model.model_fields[part].annotation)
    return True


def test_every_artifact_path_pr_verify_reads_is_a_model_field() -> None:
    text = _VERIFY.read_text(encoding="utf-8")
    paths = {a or b for a, b in _READ_PATH.findall(text)}
    assert {"results", "merge_state", "docs_refresh"} <= {
        p.split(".")[0] for p in paths
    }, "pr-verify names no artifact path — the pattern went stale"
    assert sorted(p for p in paths if not _resolves(p)) == []


def test_pr_verify_cites_the_schema_rather_than_restating_it() -> None:
    text = _VERIFY.read_text(encoding="utf-8")
    assert f'§ "{_SCHEMA_HEADING}"' in text
    assert "schema_version ==" not in text, "the reader restates the schema"


_FIX_COMMIT_LISTING = re.compile(r"git log --no-merges[^`]*")


def test_pr_verify_lists_only_the_branchs_own_fix_commits() -> None:
    """After a base merge, a plain range also lists the base's commits.

    `docs_refresh.fix_commits_checked` holds only execute's fix commits, so
    a listing that includes the commits a sync merge brought in reads every
    one of them as unchecked, and a `docs/` page they changed as a false
    `STALE-DOCS-LINE`.
    """
    listings = _FIX_COMMIT_LISTING.findall(_VERIFY.read_text(encoding="utf-8"))
    assert listings, "pr-verify lists no fix commits — the pattern went stale"
    assert [x for x in listings if "--first-parent" not in x] == []


# --- both sides run the one check ---------------------------------------------


def test_pr_execute_checks_the_artifact_before_it_posts() -> None:
    lines = code_lines(_EXECUTE.read_text(encoding="utf-8"))
    check = [
        i for i, line in enumerate(lines) if "execute-artifact check" in line
    ]
    post = [i for i, line in enumerate(lines) if "post-pr-comment.sh" in line]
    assert check, "pr-execute must run the check and the post script"
    assert post, "pr-execute must run the check and the post script"
    assert min(check) < min(post), "the artifact is checked after it is posted"


def test_pr_verify_checks_the_artifact_and_flags_a_malformed_one() -> None:
    text = _VERIFY.read_text(encoding="utf-8")
    assert any("execute-artifact check" in line for line in code_lines(text))
    assert "MALFORMED-EXECUTE" in text


def test_pr_verify_flags_no_block_for_being_absent() -> None:
    """A valid artifact always carries both blocks, so absence is the check's.

    Read to the letter, the old steps raised `UNSYNCED-EXECUTE` and
    `STALE-DOCS-LINE` on an absent block, gating a merge on paperwork.
    """
    text = _VERIFY.read_text(encoding="utf-8")
    assert "`execute.merge_state` is absent" not in text
    assert "If it is absent" not in text


_VERIFY_REFERENCE = _SKILLS / "pr-verify" / "REFERENCE.md"
_FLAG = re.compile(r"\b[A-Z]+(?:-[A-Z]+)+\b")


def _verdict_rows(path: Path) -> dict[str, tuple[str, set[str]]]:
    """Each verdict row's verdict and the flags its condition names."""
    (table,) = [
        t
        for t in iter_tables(path.read_text(encoding="utf-8"))
        if set(t.columns) == {"#", "Condition", "Verdict"}
    ]
    return {
        number: (_FLAG.findall(verdict)[0], set(_FLAG.findall(condition)))
        for number, verdict, condition in zip(
            table.column("#"),
            table.column("Verdict"),
            table.column("Condition"),
            strict=True,
        )
    }


def test_pr_verify_states_one_verdict_table() -> None:
    """The skill's verdict table and its reference's name the same flags.

    The skill's row 5 once omitted `CI-GATE-NOT-GREEN`, so read alone it let
    a red required gate reach `READY-TO-MERGE`.
    """
    skill, reference = _verdict_rows(_VERIFY), _verdict_rows(_VERIFY_REFERENCE)
    assert "MALFORMED-EXECUTE" in skill["5"][1], "the pattern went stale"
    assert skill == reference


# --- the model refuses the drifted shape --------------------------------------


def _drifted() -> dict:
    """The artifact observed on PR #6061, reduced to its defects."""
    return {
        "schema_version": 1,
        "pr_number": 6061,
        "timestamp": "2026-11-06T21:00:00Z",
        "integration_tests_run": False,
        "final_ci_status": "passing",
        "suite_runs": {"full": 0, "targeted": 1},
        "findings": [
            {
                "finding_id": "phase5-x-0",
                "outcome": "partially-fixed",
                "commit_ref": "739f0d3",
                "issue_number": None,
                "skip_reason": None,
                "comment_resolution": None,
            }
        ],
        "execute_comment_url": None,
    }


def test_the_drifted_shape_is_refused_with_every_defect_named() -> None:
    with pytest.raises(ValidationError) as caught:
        ExecuteArtifact.model_validate(_drifted())
    locations = {error["loc"][0] for error in caught.value.errors()}
    assert {
        "schema_version",
        "findings",
        "results",
        "merge_state",
        "docs_refresh",
    } <= locations


@pytest.mark.parametrize("block", ["merge_state", "docs_refresh", "results"])
def test_a_missing_block_is_refused_at_the_writer(
    example: dict, block: str
) -> None:
    del example[block]
    with pytest.raises(ValidationError, match=block):
        ExecuteArtifact.model_validate(example)


@pytest.mark.parametrize(
    "value", ["partially-fixed", "left", "deferred-to-owner"]
)
def test_an_observed_outcome_outside_the_set_is_refused(
    example: dict, value: str
) -> None:
    example["results"][0]["outcome"] = value
    with pytest.raises(ValidationError, match="outcome"):
        ExecuteArtifact.model_validate(example)


def _result(**fields: object) -> dict:
    return {
        "finding_id": "phase5-x-0",
        "outcome": "fixed",
        "commit_ref": "abc1234",
        "issue_number": None,
        "skip_reason": None,
        "comment_resolution": None,
        **fields,
    }


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        pytest.param({"commit_ref": None}, "commit_ref", id="fixed-no-commit"),
        pytest.param(
            {"fix_kind": "pr-body"}, "commit_ref", id="pr-body-with-commit"
        ),
        pytest.param(
            {"outcome": "deferred-ask"}, "issue_number", id="deferral-no-issue"
        ),
        pytest.param(
            {"outcome": "skipped", "commit_ref": None},
            "skip_reason",
            id="skip-no-reason",
        ),
    ],
)
def test_a_result_missing_what_its_outcome_needs_is_refused(
    fields: dict, message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        ExecuteResult.model_validate(_result(**fields))


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({}, id="fixed"),
        pytest.param(
            {"fix_kind": "pr-body", "commit_ref": None}, id="pr-body-fix"
        ),
        pytest.param(
            {"outcome": "deferred-ask", "issue_number": 12}, id="partial-fix"
        ),
        pytest.param({"outcome": "halted", "commit_ref": None}, id="halted"),
        pytest.param(
            {"outcome": "skipped", "commit_ref": None, "skip_reason": "x"},
            id="skipped",
        ),
    ],
)
def test_a_result_with_what_its_outcome_needs_is_accepted(
    fields: dict,
) -> None:
    ExecuteResult.model_validate(_result(**fields))


@pytest.mark.parametrize(
    "url",
    [
        pytest.param(
            "https://github.com/CERTCC/Vultron/pull/99#issuecomment-1",
            id="another-pr",
        ),
        pytest.param(
            "https://github.com/CERTCC/Vultron/pull/1234", id="no-comment"
        ),
        pytest.param(
            "https://github.com/CERTCC/Vultron/pull/1234#issuecomment-...",
            id="placeholder",
        ),
    ],
)
def test_a_comment_url_not_of_this_prs_comment_is_refused(
    example: dict, url: str
) -> None:
    example["execute_comment_url"] = url
    with pytest.raises(ValidationError, match="execute_comment_url"):
        ExecuteArtifact.model_validate(example)


def test_an_artifact_not_yet_posted_has_no_comment_url(example: dict) -> None:
    example["execute_comment_url"] = None
    ExecuteArtifact.model_validate(example)


@pytest.mark.parametrize(
    ("set_field", "field"),
    [
        pytest.param(
            lambda e: e["merge_state"].update(conflict_free="true"),
            "conflict_free",
            id="bool-as-string",
        ),
        pytest.param(
            lambda e: e["merge_state"].update(undrafted=1),
            "undrafted",
            id="bool-as-int",
        ),
        pytest.param(
            lambda e: e.update(pr_number="1234"),
            "pr_number",
            id="pr-as-string",
        ),
        pytest.param(
            lambda e: e["suite_runs"].update(targeted="2"),
            "targeted",
            id="count-as-string",
        ),
        pytest.param(
            lambda e: e["suite_runs"].update(full=False),
            "full",
            id="count-as-bool",
        ),
        pytest.param(
            lambda e: e["results"][3].update(issue_number="1000"),
            "issue_number",
            id="issue-as-string",
        ),
    ],
)
def test_a_value_the_reader_would_not_take_literally_is_refused(
    example: dict, set_field: typing.Callable[[dict], None], field: str
) -> None:
    """`pr-verify` reads `conflict_free` as `true`; `"true"` is not that."""
    set_field(example)
    with pytest.raises(ValidationError, match=field):
        ExecuteArtifact.model_validate(example)


def test_a_finding_with_two_results_is_refused(example: dict) -> None:
    """A repeat hides a missing result from the length-only integrity check."""
    example["results"].append(dict(example["results"][1]))
    with pytest.raises(ValidationError, match="phase8-unused-import-0"):
        ExecuteArtifact.model_validate(example)


def test_a_bad_comment_url_is_reported_beside_other_defects(
    example: dict,
) -> None:
    example["final_ci_status"] = "green"
    example["execute_comment_url"] = (
        "https://github.com/CERTCC/Vultron/pull/99#issuecomment-1"
    )
    with pytest.raises(ValidationError) as caught:
        ExecuteArtifact.model_validate(example)
    locations = {error["loc"][0] for error in caught.value.errors()}
    assert {"final_ci_status", "execute_comment_url"} <= locations


# --- the CLI ----------------------------------------------------------------


def test_check_accepts_a_valid_artifact(
    tmp_path: Path, example: dict, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pr-1234-execute.json"
    path.write_text(json.dumps(example))
    assert main(["check", str(path)]) == 0
    assert "valid" in capsys.readouterr().out


def test_check_names_every_defect_and_the_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pr-6061-execute.json"
    path.write_text(json.dumps(_drifted()))
    assert main(["check", str(path)]) == 1
    err = capsys.readouterr().err
    for field in ("schema_version", "findings", "merge_state", "docs_refresh"):
        assert field in err
    assert _SCHEMA_HEADING in err


def test_check_refuses_text_that_is_not_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pr-1-execute.json"
    path.write_text("{not json")
    assert main(["check", str(path)]) == 1
    assert "not JSON" in capsys.readouterr().err


def test_check_on_a_missing_file_is_a_setup_error(tmp_path: Path) -> None:
    assert main(["check", str(tmp_path / "absent.json")]) == 2


def test_check_refuses_text_that_is_not_utf8(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "pr-1-execute.json"
    path.write_bytes(b"\xff\xfe{")
    assert main(["check", str(path)]) == 1
    assert "not UTF-8" in capsys.readouterr().err


# --- posting a comment returns that comment's URL ----------------------------

_POST = "post-pr-comment.sh"
_URL = "https://github.com/CERTCC/Vultron/pull/7#issuecomment-4242"


def _post(tmp_path: Path, rule: dict) -> CompletedProcess[str]:
    body = tmp_path / "body.md"
    body.write_text("## PR Execute: #7\n")
    return run_script(
        tmp_path, _POST, "7", str(body), cwd=tmp_path, rules=[rule]
    )


def test_the_post_prints_the_url_gh_returned_for_it(tmp_path: Path) -> None:
    result = _post(
        tmp_path, {"match": ["pr comment 7"], "stdout": _URL + "\n"}
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == _URL
    (call,) = [
        json.loads(line)
        for line in (tmp_path / "gh-log.jsonl").read_text().splitlines()
    ]
    assert call[:3] == ["pr", "comment", "7"]
    assert "--body-file" in call


@pytest.mark.parametrize(
    "rule",
    [
        pytest.param({"match": ["pr comment"], "stdout": ""}, id="no-url"),
        pytest.param(
            {
                "match": ["pr comment"],
                "stdout": "https://github.com/CERTCC/Vultron/pull/8"
                "#issuecomment-1\n",
            },
            id="another-pr",
        ),
        pytest.param(
            {"match": ["pr comment"], "exit": 1, "stderr": "HTTP 502"},
            id="gh-failed",
        ),
    ],
)
def test_the_post_records_nothing_it_cannot_tie_to_this_comment(
    tmp_path: Path, rule: dict
) -> None:
    result = _post(tmp_path, rule)
    assert result.returncode == 1
    assert result.stdout == ""


_REVIEW_POST = re.compile(r"(?<![\w./-])gh\s+pr\s+review\b")


@pytest.mark.parametrize(
    "path", [_TRIAGE, _EXECUTE, _VERIFY], ids=lambda p: p.parent.name
)
def test_pipeline_skills_post_through_the_script(path: Path) -> None:
    """`gh pr review --comment` prints no URL, so a captured one was a guess."""
    lines = code_lines(path.read_text(encoding="utf-8"))
    assert any(_POST in line for line in lines)
    assert [line for line in lines if _REVIEW_POST.search(line)] == []
    assert "gh pr review" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "args",
    [
        pytest.param((), id="none"),
        pytest.param(("seven", "body.md"), id="non-numeric-pr"),
        pytest.param(("7", "absent.md"), id="unreadable-body"),
    ],
)
def test_the_post_refuses_bad_arguments_without_calling_gh(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    (tmp_path / "body.md").write_text("x\n")
    result = run_script(tmp_path, _POST, *args, cwd=tmp_path, rules=[])
    assert result.returncode == 2
    assert not (tmp_path / "gh-log.jsonl").exists()
