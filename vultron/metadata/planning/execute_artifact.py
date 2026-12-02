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
"""``execute-artifact``: the one shape of ``pr-execute``'s artifact.

``pr-execute`` writes ``.claude/pr-{number}-execute.json`` and ``pr-verify``
reads it. The shape is documented once, in
``.agents/skills/pr-execute/REFERENCE.md`` § "Execute Artifact Schema", and
:class:`ExecuteArtifact` is that section in executable form;
``test/metadata/test_execute_artifact.py`` holds the two equal. Both skills
run the check, so a writer that drifts is stopped before it posts, and a
reader is never left to guess what a missing key meant (#6098)::

    execute-artifact check .claude/pr-1234-execute.json

The check reports every violation at once, each with its field path.

Exit codes: 0 = valid; 1 = not a valid execute artifact (not UTF-8 text, not
JSON, or the wrong shape); 2 = the file cannot be read.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from vultron.primitives import NonEmptyString

#: A count, refused when written as a string or a boolean: lax validation
#: would read ``"2"`` as ``2``, and the reader would not (#6098).
Count = Annotated[StrictInt, Field(ge=0)]

#: A PR or issue number, under the same strictness as :data:`Count`.
Number = Annotated[StrictInt, Field(gt=0)]

SCHEMA_DOC = (
    '.agents/skills/pr-execute/REFERENCE.md § "Execute Artifact Schema"'
)


class _Record(BaseModel):
    """A local tooling record: every key named, none extra.

    A plain ``BaseModel`` under ``vultron/metadata/``, never a protocol
    object. ``extra="forbid"`` is what turns a renamed key (``findings``
    for ``results``) into an error instead of a silently absent field.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)


class ExecuteOutcome(StrEnum):
    """What execute did with one triage finding (REFERENCE.md § "Outcome Values")."""

    FIXED = "fixed"
    DEFERRED_ASK = "deferred-ask"
    HALTED = "halted"
    SKIPPED = "skipped"


class FixKind(StrEnum):
    """Where a ``fixed`` result's change lives."""

    CODE = "code"
    PR_BODY = "pr-body"


class SuiteRuns(_Record):
    """The local suite runs the PR has cost (PAD-18-006, PAD-18-016)."""

    full: Count
    targeted: Count


class MergeState(_Record):
    """Execute's Phase 5 merge-state result, which ``UNSYNCED-EXECUTE`` reads."""

    base_ref: NonEmptyString
    conflict_free: StrictBool
    merge_required: StrictBool
    merge_reason: Literal["conflicting", "behind", "deferred"] | None
    overlap_paths: list[NonEmptyString]
    sync_commit_ref: NonEmptyString | None
    conflicts_resolved: list[NonEmptyString]
    mergeable_after_sync: Literal["MERGEABLE", "CONFLICTING", "UNKNOWN"]
    merge_state_status_after_sync: NonEmptyString
    undrafted: StrictBool


class DocsRefresh(_Record):
    """Execute's Phase 3b record, which ``STALE-DOCS-LINE`` reads."""

    fix_commits_checked: list[NonEmptyString]
    pages_updated: list[NonEmptyString]
    docs_commit_refs: list[NonEmptyString]
    docs_line: NonEmptyString | None


class ExecuteResult(_Record):
    """One triage finding's outcome.

    Each outcome carries what ``pr-verify`` checks it against: a ``fixed``
    code change its commit, a ``fixed`` PR-body change no commit, a
    ``deferred-ask`` the issue the remainder went to, and a ``skipped`` its
    reason. Every violated rule is reported, not only the first (EH-07-001).
    """

    finding_id: NonEmptyString
    outcome: ExecuteOutcome
    commit_ref: NonEmptyString | None
    issue_number: Number | None
    skip_reason: NonEmptyString | None
    comment_resolution: NonEmptyString | None
    fix_kind: FixKind = FixKind.CODE

    @model_validator(mode="after")
    def _outcome_carries_its_evidence(self) -> Self:
        problems: list[str] = []
        if self.outcome is ExecuteOutcome.FIXED:
            if self.fix_kind is FixKind.CODE and self.commit_ref is None:
                problems.append("a fixed code change needs its commit_ref")
            if (
                self.fix_kind is FixKind.PR_BODY
                and self.commit_ref is not None
            ):
                problems.append(
                    "a fixed pr-body change has no commit: commit_ref must be "
                    "null"
                )
        if (
            self.outcome is ExecuteOutcome.DEFERRED_ASK
            and self.issue_number is None
        ):
            problems.append(
                "a deferred-ask result needs the issue_number the work went to"
            )
        if self.outcome is ExecuteOutcome.SKIPPED and self.skip_reason is None:
            problems.append("a skipped result needs its skip_reason")
        if problems:
            raise ValueError(f"{self.finding_id}: " + "; ".join(problems))
        return self


_COMMENT_URL = re.compile(
    r"https://github\.com/[^/\s]+/[^/\s]+/pull/(?P<pr>\d+)#issuecomment-\d+"
)


class ExecuteArtifact(_Record):
    """``.claude/pr-{number}-execute.json``, as ``pr-execute`` writes it.

    ``merge_state`` and ``docs_refresh`` are required: execute runs both
    phases that fill them on every PR, and a reader that met an absent block
    could only guess what it meant. ``execute_comment_url`` is ``None`` until
    the summary is posted, and then the URL of that comment on this PR.

    Booleans and numbers are strict: ``"true"`` is not ``true`` to the
    reader, so it is not ``true`` here either. Each rule below is a field
    validator, so a broken rule is reported beside every other broken field
    rather than only once they all pass (EH-07-001).
    """

    schema_version: Literal["1.0"]
    pr_number: Number
    timestamp: AwareDatetime
    integration_tests_run: StrictBool
    final_ci_status: Literal["passing", "failing", "timeout"]
    suite_runs: SuiteRuns
    merge_state: MergeState
    docs_refresh: DocsRefresh
    results: list[ExecuteResult]
    execute_comment_url: NonEmptyString | None

    @field_validator("results")
    @classmethod
    def _one_result_per_finding(
        cls, results: list[ExecuteResult]
    ) -> list[ExecuteResult]:
        seen: set[str] = set()
        repeated: list[str] = []
        for result in results:
            if result.finding_id in seen and result.finding_id not in repeated:
                repeated.append(result.finding_id)
            seen.add(result.finding_id)
        if repeated:
            raise ValueError(
                "each triage finding has one result; repeated finding_id: "
                + ", ".join(repeated)
            )
        return results

    @field_validator("execute_comment_url")
    @classmethod
    def _comment_url_is_this_prs_comment(
        cls, url: str | None, info: ValidationInfo
    ) -> str | None:
        if url is None:
            return url
        match = _COMMENT_URL.fullmatch(url)
        # An invalid pr_number is reported on its own field; the URL is then
        # judged by its shape alone.
        pr_number = info.data.get("pr_number")
        if match is None or (
            pr_number is not None and int(match.group("pr")) != pr_number
        ):
            raise ValueError(
                f"execute_comment_url {url!r} is not a comment on PR "
                f"#{pr_number if pr_number is not None else '<pr_number>'}: "
                "record the URL post-pr-comment.sh printed for the comment "
                "just posted"
            )
        return url


def _location(loc: tuple[int | str, ...]) -> str:
    return ".".join(str(part) for part in loc) or "<artifact>"


def check(path: Path) -> list[str]:
    """Every reason *path* is not a valid execute artifact; empty if valid.

    Raises:
        OSError: If *path* cannot be read.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [f"not UTF-8 text: {exc}"]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [f"not JSON: {exc}"]
    try:
        ExecuteArtifact.model_validate(data)
    except ValidationError as exc:
        return [
            f"{_location(error['loc'])}: {error['msg']}"
            for error in exc.errors()
        ]
    return []


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="execute-artifact",
        description="Check pr-execute's artifact against its one schema.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check_cmd = sub.add_parser("check", help="validate an execute artifact")
    check_cmd.add_argument("path", type=Path, help="the artifact file")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the exit code (see the module docstring)."""
    args = _parser().parse_args(argv)
    try:
        problems = check(args.path)
    except OSError as exc:
        print(
            f"execute-artifact: cannot read {args.path}: {exc}",
            file=sys.stderr,
        )
        return 2
    if problems:
        print(
            f"execute-artifact: {args.path} is not a valid execute artifact "
            f"({SCHEMA_DOC}):",
            file=sys.stderr,
        )
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print(f"valid={args.path}")
    return 0


def cli() -> None:
    """Console-script wrapper: ``sys.exit(main())``."""
    sys.exit(main())
