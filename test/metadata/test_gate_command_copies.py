#!/usr/bin/env python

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
"""Every written copy of the targeted gate is the one canonical command.

The targeted-gate one-liner is written out in about ten agent-facing files
and docs pages.  Nothing tied them together, so the fetch guard fell behind
in a copy twice and only review caught it (#6104).  This module holds the
canonical command, :func:`canonical_gate`, and fails naming each copy that
differs from it (PAD-18-033, #6105).  To change the gate,
change it here; the test then names every copy to update.

**Why a guard and not an include fragment.**  An ``include-markdown``
fragment reaches only the pages mkdocs renders.  Agents read the skills,
``AGENTS.md`` files and ``.github/copilot-instructions.md`` raw, so a
fragment would reach two of the copies and a guard would still be needed to
tie the fragment to the rest.  One guard over every copy is one mechanism.

**What is a copy.**  The scan is keyed on the act, not on a file or skill
name (#5535): a copy is any code block -- a fenced block, a frontmatter
``commands:`` entry, a whole skill script, or an inline code span such as
the root ``AGENTS.md`` Quickstart line -- that derives a gate
(``targeted-tests ... --pytest``) or runs a derived one (``eval "$var"``).
Either act alone makes a block a subject, so a block that keeps one and
drops the other is still read.  Each subject must lie inside a statement run
that equals the canonical command, so a copy is a match or a failure, never
skipped.  ADRs are out of scope: an ADR is a historical record (ADR-0127).

**What may vary.**  Layout only.  A copy may put its statements on one line
joined by ``"; "`` or one per line, end a line with a ``# comment``, wrap
the block in a ``( ... )`` subshell (the human how-to pages do, so a failed
fetch's ``exit 1`` ends the subshell, not the reader's terminal), and add
statements before or after it, such as the
``export VULTRON_AGENTS_PER_CONTAINER=<N>;`` prefix an orchestrator states
(#6797).  The base is ``main`` or one of :data:`BASES`' placeholders, the
same in the fetch and in ``--base``.

**The step-scoped re-derivation.**  Shell state does not persist between an
agent's tool calls, but a fetched ref does.  So a skill step that fetches
the base once may derive the gate again in a later block of the same step
with no fetch of its own (:func:`step_scoped_gate`).  That form is allowed
only in a step named in :data:`STEP_SCOPED`, with its reason, and only
after an earlier block of the same step runs the canonical fetch.  It is
declared, not inferred: a step that is not listed fails, and a listed step
that no longer holds a re-derivation, or no longer fetches first, fails too.

Loose readings, with the direction each is loose in
(``notes/architecture-ratchet-corpus.md``):

- Prose is not read, and an inline code span is read only when it runs a
  derived gate or derives one into a variable (``gate=$(...)``): reading
  every span would **invent** a copy out of a sentence that names the tool
  (```targeted-tests --pytest``` prints the gate).  An inline copy that
  keeps neither form is **missed**.
- The derivation arm matches the tool's own arguments, so a fenced block
  that only shows ``targeted-tests --base origin/main --pytest`` as an
  example would **invent** a failure.  No file holds one today; write such
  an example in prose instead.
- The run arm matches ``eval "$name"``.  A derived gate run some other way
  (``sh -c "$gate"``) is **missed** unless the same block also derives it,
  which the derivation arm reads.
- A trailing `` # comment`` and a lone ``(`` or ``)`` line are dropped.  A
  change hidden in a comment, or an unbalanced subshell, is **missed**.
  Neither can **invent** a failure.
"""

import functools
import os
import re
import shlex
import subprocess
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from test.support.xdist_workers import AGENTS_PER_CONTAINER_ENV
from vultron.metadata.planning.targeted_tests import gate_argv
from vultron.metadata.planning.targeted_tests.selection import Selection

_REPO_ROOT = Path(__file__).parents[2]

#: The bases a copy may name: ``main`` where the base is fixed, and the
#: placeholder each skill uses for a Pull Request's base.  ``pr-execute``
#: reads ``<base_ref>`` from its triage artifact, so it keeps that name.
BASES: tuple[str, ...] = ("main", "<base>", "<base_ref>")

#: The log prefix.  It carries the worktree's directory, because parallel
#: sessions share ``/tmp`` and a fixed name lets one read another's run.
LOGS = 'logs="/tmp/vultron-$(basename "$(git rev-parse --show-toplevel)")"'

#: Runs the derived command into the log and re-raises its status.  The
#: ``eval`` runs the no-test ``echo`` as well as a ``pytest`` (#6852); the
#: status comes last, never through a pipe (#3518).
RUN = (
    '[ "$rc" -eq 0 ] && { eval "$gate" > "$logs-gate.log" 2>&1; rc=$?; '
    'tail -20 "$logs-gate.log"; }; echo "exit: $rc"; (exit $rc)'
)

#: The arguments a step-scoped re-derivation may pass.  ``<scope>`` is
#: ``--base origin/<base_ref>`` or ``--paths <conflicted files>``; ``--add``
#: brings in a CI failure's test file outside the set (PAD-18-013).
STEP_SCOPED_ARGS: tuple[str, ...] = (
    "<scope> --pytest",
    "<scope> --pytest --add <failing test file>",
)


def fetch(base: str) -> str:
    """The fetch statement.

    ``exit 1``, not ``false``: the block has no ``set -e``, so ``false``
    would let the gate run on a stale base and report the gate's status.
    """
    return (
        f"git fetch -q origin {base} || "
        '{ echo "fetch failed — stop and report"; exit 1; }'
    )


def derive(args: str) -> str:
    """The statement that derives the gate command into ``$gate``."""
    return f"gate=$(PYTHONPATH= uv run targeted-tests {args}); rc=$?"


def canonical_gate(base: str) -> tuple[str, ...]:
    """The gate's statements, in order, for *base*."""
    return (LOGS, fetch(base), derive(f"--base origin/{base} --pytest"), RUN)


def step_scoped_gate(args: str) -> tuple[str, ...]:
    """A re-derivation in a step that already fetched the base."""
    return (LOGS, derive(args), RUN)


@dataclass(frozen=True)
class StepScope:
    """A skill step that fetches once and re-derives the gate after."""

    path: str
    heading: str
    reason: str


#: The steps allowed to re-derive the gate without a fetch of their own.
STEP_SCOPED: tuple[StepScope, ...] = (
    StepScope(
        ".agents/skills/pr-execute/SKILL.md",
        "#### Step 3 — Run the local gate",
        "The step fetches the base once, in the block that prints the file "
        "list, then derives the gate in two later blocks: the plain gate and "
        "the `--add` gate for a CI failure outside the set. Each block is one "
        "tool call, so `$gate` and `$logs` are set again in each, but the "
        "fetched `origin/<base_ref>` persists, and a second fetch would add "
        "nothing (#6104 triage).",
    ),
)

_DERIVES = re.compile(r"targeted-tests\b[^;\n]*--pytest")
_RUNS = re.compile(r'\beval "\$\w+"')
_TRAILING_COMMENT = re.compile(r"\s+#\s.*$")
_SEPARATOR = "; "

_PRUNED_NAMES = frozenset({"node_modules", "__pycache__"})
_PRUNED_TOP = frozenset({"plan", "wip_notes", "site"})
_KEPT_HIDDEN = frozenset({".agents", ".github", ".devcontainer"})
_PRUNED_PATHS = frozenset({"docs/adr"})
_SCRIPT_SUFFIXES = (".sh", ".py")


@dataclass(frozen=True)
class Block:
    """One code block: where it is, the step it sits in, and its lines.

    *span* is the block's character range in its file, so a mutation test
    can change this block and not an identical line elsewhere in the file.
    """

    path: str
    line: int
    heading: str
    kind: str
    lines: tuple[str, ...]
    span: tuple[int, int]


@dataclass(frozen=True)
class Copy:
    """A block that derives or runs the gate, and whether it matches."""

    block: Block
    joined: str
    shape: str | None

    def describe(self) -> str:
        return f"{self.block.path}:{self.block.line}: {self.joined}"


def joined(lines: tuple[str, ...]) -> str:
    """*lines* as one ``"; "``-joined statement run, layout removed."""
    statements: list[str] = []
    pending = ""
    for raw in lines:
        line = _TRAILING_COMMENT.sub("", raw).strip()
        if not line or line.startswith("#") or line in ("(", ")"):
            continue
        if line.endswith("\\"):
            pending += line[:-1].rstrip() + " "
            continue
        statements.append(pending + line)
        pending = ""
    if pending:
        statements.append(pending.strip())
    return _SEPARATOR.join(statements)


def _spans(text: str, form: tuple[str, ...]) -> Iterator[tuple[int, int]]:
    """Where *form* occurs in *text* as whole statements."""
    needle = _SEPARATOR.join(form)
    start = text.find(needle)
    while start != -1:
        end = start + len(needle)
        before = text[:start]
        if (not before or before.endswith(_SEPARATOR)) and (
            end == len(text) or text[end:].startswith(_SEPARATOR)
        ):
            yield start, end
        start = text.find(needle, start + 1)


def _subjects(text: str) -> list[int]:
    found = [m.start() for m in _DERIVES.finditer(text)]
    return sorted({*found, *(m.start() for m in _RUNS.finditer(text))})


def _frontmatter_blocks(path: str, text: str) -> Iterator[Block]:
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return
    end = lines.index("---", 1)
    meta = yaml.safe_load("\n".join(lines[1:end])) or {}
    span = (0, len("\n".join(lines[: end + 1])))
    for command in meta.get("commands", []) or []:
        commands = tuple(str(command).splitlines())
        yield Block(path, 1, "frontmatter", "frontmatter", commands, span)


def _is_inline_copy(code: str) -> bool:
    """Whether an inline code span is a written command, not a mention.

    Prose names the tool (```targeted-tests --pytest``` prints the gate), and
    reading that as a copy would invent a failure.  A span is a copy only
    when it runs a derived gate or derives one into a variable.
    """
    return bool(_RUNS.search(code)) or (
        "=$(" in code and bool(_DERIVES.search(code))
    )


def markdown_blocks(path: str, text: str) -> Iterator[Block]:
    """The frontmatter commands, fenced blocks and inline copies of a file."""
    yield from _frontmatter_blocks(path, text)
    heading = ""
    fence: tuple[int, int] | None = None
    body: list[str] = []
    prose: list[tuple[int, int, str]] = []
    offset = 0
    for number, line in enumerate(text.split("\n"), start=1):
        if line.lstrip().startswith("```"):
            yield from _inline_blocks(path, heading, prose)
            prose = []
            if fence is None:
                fence, body = (number, offset + len(line) + 1), []
            else:
                yield Block(
                    path, fence[0], heading, "fence", tuple(body),
                    (fence[1], offset),
                )  # fmt: skip
                fence = None
        elif fence is not None:
            body.append(line)
        elif not line.strip() or line.startswith("#"):
            yield from _inline_blocks(path, heading, prose)
            prose = []
            if line.startswith("#"):
                heading = line.strip()
        else:
            prose.append((number, offset, line))
        offset += len(line) + 1
    yield from _inline_blocks(path, heading, prose)


def _inline_blocks(
    path: str, heading: str, prose: list[tuple[int, int, str]]
) -> Iterator[Block]:
    """The inline copies in one paragraph; a span may cross a line break."""
    if not prose:
        return
    first, base, _ = prose[0]
    paragraph = "\n".join(line for _, _, line in prose)
    for match in re.finditer(r"`([^`]+)`", paragraph):
        code = re.sub(r"\s*\n\s*", " ", match.group(1))
        if _is_inline_copy(code):
            line = first + paragraph.count("\n", 0, match.start())
            span = (base + match.start(1), base + match.end(1))
            yield Block(path, line, heading, "inline", (code,), span)


def blocks_of(path: str, text: str) -> list[Block]:
    """The code blocks of one file, in file order.

    Markdown gives its fences, frontmatter commands and inline copies; a
    skill script is one block, read whole.
    """
    if path.endswith(".md"):
        return sorted(markdown_blocks(path, text), key=lambda b: b.span)
    return [
        Block(path, 1, "", "script", tuple(text.splitlines()), (0, len(text)))
    ]


def _fetches_first(block: Block, earlier: list[Block]) -> bool:
    """Whether a block before *block*, in its step, runs the fetch."""
    return any(
        next(_spans(joined(b.lines), (fetch(base),)), None) is not None
        for b in earlier
        if b.heading == block.heading
        for base in BASES
    )


def _scope_of(block: Block) -> StepScope | None:
    for scope in STEP_SCOPED:
        if (scope.path, scope.heading) == (block.path, block.heading):
            return scope
    return None


def _forms(
    block: Block, earlier: list[Block]
) -> list[tuple[str, tuple[str, ...]]]:
    forms: list[tuple[str, tuple[str, ...]]] = [
        ("canonical", canonical_gate(base)) for base in BASES
    ]
    if _scope_of(block) is not None and _fetches_first(block, earlier):
        forms += [
            ("step-scoped", step_scoped_gate(a)) for a in STEP_SCOPED_ARGS
        ]
    return forms


@functools.cache
def _copies_of(path: str, text: str) -> tuple[Copy, ...]:
    """The copies in one file, cached on its text.

    A mutation test changes one file, so the rest of the corpus is read
    once for the whole module.  The substring test is a necessary condition
    for either act, so it skips no subject.
    """
    if "--pytest" not in text and "eval" not in text:
        return ()
    found: list[Copy] = []
    blocks = blocks_of(path, text)
    for index, block in enumerate(blocks):
        statements = joined(block.lines)
        subjects = _subjects(statements)
        if not subjects:
            continue
        matched: list[tuple[str, int, int]] = [
            (shape, start, end)
            for shape, form in _forms(block, blocks[:index])
            for start, end in _spans(statements, form)
        ]
        covered = all(
            any(start <= s < end for _, start, end in matched)
            for s in subjects
        )
        shapes = sorted({shape for shape, _, _ in matched})
        found.append(Copy(block, statements, shapes[0] if covered else None))
    return tuple(found)


def copies_in(corpus: dict[str, str]) -> list[Copy]:
    """Every block in *corpus* that derives or runs the gate.

    Raises:
        ValueError: when no block does.  A scan that found nothing checked
            nothing, and passing it would hide a scan that lost its files.
    """
    found = [
        c for path in sorted(corpus) for c in _copies_of(path, corpus[path])
    ]
    if not found:
        raise ValueError(
            "no block derives or runs the targeted gate: the scan read no "
            "copy, so it would pass having checked nothing"
        )
    return found


def disagreeing(corpus: dict[str, str]) -> list[str]:
    """Each copy in *corpus* that is not the canonical command, named."""
    return [c.describe() for c in copies_in(corpus) if c.shape is None]


def _walk(root: Path) -> Iterator[Path]:
    for directory, dirs, files in os.walk(root):
        rel = Path(directory).relative_to(root)
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in _PRUNED_NAMES
            and not (d.startswith(".") and d not in _KEPT_HIDDEN)
            and not (rel == Path(".") and d in _PRUNED_TOP)
            and (rel / d).as_posix() not in _PRUNED_PATHS
        )
        for name in files:
            yield Path(directory) / name


def _is_scanned(rel: str) -> bool:
    if rel.endswith(".md") or rel == "Makefile":
        return True
    return rel.startswith(".agents/skills/") and rel.endswith(_SCRIPT_SUFFIXES)


def repo_corpus() -> dict[str, str]:
    """The authored text an agent or developer copies commands from."""
    corpus: dict[str, str] = {}
    for path in _walk(_REPO_ROOT):
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if _is_scanned(rel) and path.is_file():
            corpus[rel] = path.read_text(encoding="utf-8")
    return corpus


_CORPUS = repo_corpus()


# --- The repository -----------------------------------------------------


@pytest.mark.spec("PAD-18-033")
def test_every_gate_copy_is_the_canonical_command() -> None:
    """A copy that differs is named with its file and line (AC-1, #6105)."""
    assert disagreeing(_CORPUS) == []


@pytest.mark.spec("PAD-18-033")
def test_the_scan_finds_each_shape_of_copy() -> None:
    """A non-empty set is not enough: each shape must still be found (#5535).

    The full copies sit in several files, so the scan must find more than
    one of them, and every declared step must still hold a re-derivation.
    """
    copies = copies_in(_CORPUS)
    full = {c.block.path for c in copies if c.shape == "canonical"}
    assert len(full) > 1, full
    scoped = {
        (c.block.path, c.block.heading)
        for c in copies
        if c.shape == "step-scoped"
    }
    for scope in STEP_SCOPED:
        assert (scope.path, scope.heading) in scoped, scope
    kinds = {c.block.kind for c in copies}
    assert {"fence", "frontmatter", "inline"} <= kinds, kinds


def test_each_step_scope_names_a_reason_and_a_real_step() -> None:
    for scope in STEP_SCOPED:
        assert scope.reason.strip(), scope
        text = _CORPUS[scope.path]
        assert scope.heading in text.splitlines(), scope


def test_the_run_tests_skill_names_the_canonical_command() -> None:
    """The skill an agent is sent to for the gate points at this module."""
    text = _CORPUS[".agents/skills/run-tests/SKILL.md"]
    assert "test/metadata/test_gate_command_copies.py" in text


# --- Mutation tests: the check reds on a changed copy (AC-3) ------------


def _mutated(copy: Copy, text: str) -> str:
    """*text* with one statement of *copy*'s block changed, in place.

    In place by the block's span, because two blocks can hold the same
    line, and a text replace would change the first of them, not this one.
    """
    start, end = copy.block.span
    for old, new in (
        ("git fetch -q origin", "git fetch origin"),
        ("tail -20", "tail -5"),
    ):
        at = text.find(old, start, end)
        if at != -1:
            return text[:at] + new + text[at + len(old) :]
    raise AssertionError(f"no statement to change in {copy.describe()}")


def _real_copies() -> list[Copy]:
    return [c for c in copies_in(_CORPUS) if c.shape is not None]


@pytest.mark.parametrize(
    "copy", _real_copies(), ids=lambda c: f"{c.block.path}:{c.block.line}"
)
def test_one_changed_copy_reds_the_check_and_is_named(copy: Copy) -> None:
    path = copy.block.path
    corpus = dict(_CORPUS)
    corpus[path] = _mutated(copy, corpus[path])
    reported = disagreeing(corpus)
    assert [r for r in reported if r.startswith(f"{path}:{copy.block.line}:")]
    assert all(r.startswith(f"{path}:") for r in reported), reported


def test_the_real_copy_list_is_not_empty() -> None:
    """Its own test: an empty parametrize list is one skip and exit 0."""
    assert _real_copies()


def test_an_empty_subject_set_is_refused() -> None:
    with pytest.raises(ValueError, match="checked nothing"):
        copies_in({})
    with pytest.raises(ValueError, match="checked nothing"):
        copies_in({"a.md": "```bash\nuv run ruff check\n```\n"})


def _fenced(*lines: str) -> str:
    return "```bash\n" + "\n".join(lines) + "\n```\n"


_GOOD = canonical_gate("main")


def test_a_block_with_only_the_derivation_is_a_subject() -> None:
    """The derivation arm of the subject test, with the run arm absent."""
    corpus = {"a.md": _fenced(_GOOD[2])}
    assert disagreeing(corpus) == [f"a.md:1: {_GOOD[2]}"]


def test_a_block_with_only_the_run_is_a_subject() -> None:
    """The run arm of the subject test, with the derivation arm absent."""
    corpus = {"a.md": _fenced(_GOOD[0], 'gate="echo hi"; rc=0', _GOOD[3])}
    assert len(disagreeing(corpus)) == 1


def test_a_block_with_neither_act_is_not_a_subject() -> None:
    corpus = {"a.md": _fenced(*_GOOD), "b.md": _fenced(_GOOD[0], _GOOD[1])}
    assert [c.block.path for c in copies_in(corpus)] == ["a.md"]


@pytest.mark.parametrize(
    "layout",
    [
        pytest.param(list(_GOOD), id="one-statement-per-line"),
        pytest.param([_SEPARATOR.join(_GOOD)], id="one-line"),
        pytest.param(
            [_GOOD[0] + "  # one set per worktree", *_GOOD[1:]],
            id="trailing-comment",
        ),
        pytest.param(["(", *(f"  {s}" for s in _GOOD), ")"], id="subshell"),
        pytest.param(
            [f"export {AGENTS_PER_CONTAINER_ENV}=2", *_GOOD],
            id="agent-count-prefix",
        ),
        pytest.param(
            [_SEPARATOR.join(_GOOD[:2]), _SEPARATOR.join(_GOOD[2:])],
            id="two-lines",
        ),
    ],
)
def test_a_layout_change_is_not_a_difference(layout: list[str]) -> None:
    assert disagreeing({"a.md": _fenced(*layout)}) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param("exit 1; }", "false; }", id="fetch-guard-false"),
        pytest.param("git fetch -q", "git fetch", id="fetch-loud"),
        pytest.param("(exit $rc)", "(exit $rc) | tail -5", id="piped"),
        pytest.param("--pytest", "--pytest --add x", id="extra-arg"),
        pytest.param("origin/main", "origin/<base>", id="mixed-bases"),
    ],
)
def test_a_command_change_is_a_difference(old: str, new: str) -> None:
    for layout in (list(_GOOD), [_SEPARATOR.join(_GOOD)]):
        lines = [line.replace(old, new) for line in layout]
        assert lines != layout
        assert len(disagreeing({"a.md": _fenced(*lines)})) == 1, lines


def test_a_missing_fetch_is_a_difference_outside_a_declared_step() -> None:
    form = step_scoped_gate(STEP_SCOPED_ARGS[0])
    assert len(disagreeing({"a.md": _fenced(*form)})) == 1


def _declared_step(*blocks: tuple[str, ...]) -> dict[str, str]:
    scope = STEP_SCOPED[0]
    body = "".join(_fenced(*b) for b in blocks)
    return {scope.path: f"{scope.heading}\n\n{body}"}


@pytest.mark.parametrize("args", STEP_SCOPED_ARGS)
def test_a_declared_step_re_derives_after_its_fetch(args: str) -> None:
    corpus = _declared_step((fetch("<base_ref>"),), step_scoped_gate(args))
    assert disagreeing(corpus) == []


def test_a_declared_step_without_its_fetch_is_a_difference() -> None:
    """The fetch arm of the exception, with the declaration present."""
    corpus = _declared_step(step_scoped_gate(STEP_SCOPED_ARGS[0]))
    assert len(disagreeing(corpus)) == 1


def test_a_fetch_after_the_re_derivation_does_not_count() -> None:
    corpus = _declared_step(
        step_scoped_gate(STEP_SCOPED_ARGS[0]), (fetch("<base_ref>"),)
    )
    assert len(disagreeing(corpus)) == 1


def test_a_fetch_in_another_step_does_not_count() -> None:
    scope = STEP_SCOPED[0]
    text = (
        f"#### Step 2\n\n{_fenced(fetch('<base_ref>'))}\n"
        f"{scope.heading}\n\n{_fenced(*step_scoped_gate(STEP_SCOPED_ARGS[0]))}"
    )
    assert len(disagreeing({scope.path: text})) == 1


def test_an_undeclared_step_that_fetches_first_is_a_difference() -> None:
    """The declaration arm of the exception, with the fetch present."""
    form = step_scoped_gate(STEP_SCOPED_ARGS[0])
    text = f"#### Step 9\n\n{_fenced(fetch('main'))}{_fenced(*form)}"
    assert len(disagreeing({STEP_SCOPED[0].path: text})) == 1


def test_an_inline_copy_is_read_across_a_line_break() -> None:
    one_line = _SEPARATOR.join(_GOOD)
    split = one_line.replace("(exit $rc)", "(exit\n  $rc)")
    assert disagreeing({"a.md": f"- Gate: `{split}` once.\n"}) == []
    broken = split.replace("tail -20", "tail -5")
    assert len(disagreeing({"a.md": f"- Gate: `{broken}` once.\n"})) == 1


def test_an_inline_mention_of_the_tool_is_not_a_copy() -> None:
    text = "The `targeted-tests --pytest` command prints the gate.\n"
    corpus = {"a.md": text + "\n" + _fenced(*_GOOD)}
    assert [c.block.kind for c in copies_in(corpus)] == ["fence"]


def test_an_inline_copy_takes_the_heading_above_it() -> None:
    text = "## One\n\nRun `" + _SEPARATOR.join(_GOOD) + "`.\n\n## Two\n"
    (copy,) = copies_in({"a.md": text})
    assert (copy.block.heading, copy.block.line) == ("## One", 3)


def test_a_skill_script_is_read_whole() -> None:
    script = "#!/bin/sh\n" + derive("--base origin/main --pytest") + "\n"
    assert len(disagreeing({".agents/skills/x/run.sh": script})) == 1


def test_the_frontmatter_command_is_read() -> None:
    command = _SEPARATOR.join(_GOOD).replace("tail -20", "tail -5")
    meta = yaml.safe_dump({"name": "x", "commands": [command]}, width=1000)
    text = f"---\n{meta}---\n"
    assert len(disagreeing({"a.md": text})) == 1


# --- The canonical command does what the rules say ----------------------


def _run_gate(
    tmp_path: Path,
    statements: tuple[str, ...],
    *,
    gate: str = "true",
    derive_exit: int = 0,
    fetch_exit: int = 0,
    prefix: str = "",
) -> subprocess.CompletedProcess[str]:
    """Run *statements* in bash with stand-in ``git`` and ``uv``.

    ``git rev-parse`` names a worktree unique to this test, so the log the
    command writes under ``/tmp`` is this test's alone.  ``uv`` prints
    *gate*, as ``targeted-tests --pytest`` prints the gate command, and
    leaves a marker so a test can tell whether the derivation ran.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    top = f"gate-copies-{uuid.uuid4().hex}"
    (bin_dir / "git").write_text(
        "#!/bin/sh\n"
        f'case "$1" in rev-parse) echo "/x/{top}";; '
        f"fetch) exit {fetch_exit};; esac\n"
    )
    (bin_dir / "uv").write_text(
        f'#!/bin/sh\ntouch "{tmp_path}/derived"\n'
        f"printf '%s\\n' {shlex.quote(gate)}\nexit {derive_exit}\n"
    )
    for tool in bin_dir.iterdir():
        tool.chmod(0o755)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") and k != AGENTS_PER_CONTAINER_ENV
    }
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    # The trap removes the log the command writes, on every exit path,
    # the failed fetch's `exit 1` included.
    cleanup = """trap 'rm -f "$logs-gate.log"' EXIT\n"""
    return subprocess.run(
        ["bash", "-c", cleanup + prefix + "\n".join(statements)],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=30,
        check=False,
    )


def test_a_failed_fetch_stops_before_the_gate(tmp_path: Path) -> None:
    result = _run_gate(tmp_path, _GOOD, fetch_exit=128)
    assert result.returncode == 1
    assert "fetch failed — stop and report" in result.stdout
    assert not (tmp_path / "derived").exists()


def test_a_failed_derivation_reports_its_status(tmp_path: Path) -> None:
    result = _run_gate(tmp_path, _GOOD, gate="", derive_exit=2)
    assert result.returncode == 2
    assert result.stdout.splitlines()[-1] == "exit: 2"


@pytest.mark.parametrize(
    "statements",
    [_GOOD, step_scoped_gate(STEP_SCOPED_ARGS[1])],
    ids=["canonical", "step-scoped"],
)
def test_a_failing_gate_reports_its_status(
    tmp_path: Path, statements: tuple[str, ...]
) -> None:
    runnable = tuple(
        s.replace("<scope>", "--base origin/main").replace(
            "<failing test file>", "test/test_x.py"
        )
        for s in statements
    )
    result = _run_gate(tmp_path, runnable, gate="sh -c 'exit 3'")
    assert result.returncode == 3
    assert result.stdout.splitlines()[-1] == "exit: 3"


def test_the_no_test_echo_passes_and_says_why(tmp_path: Path) -> None:
    """The ``echo`` ``targeted-tests`` prints for an empty set (#6852)."""
    echo = shlex.join(gate_argv(Selection()))
    result = _run_gate(tmp_path, _GOOD, gate=echo)
    assert result.returncode == 0
    assert "no test file maps to this diff" in result.stdout
    assert result.stdout.splitlines()[-1] == "exit: 0"


@pytest.mark.parametrize(
    ("prefix", "seen"),
    [
        pytest.param(
            f"export {AGENTS_PER_CONTAINER_ENV}=2;\n", "2", id="export"
        ),
        pytest.param(f"{AGENTS_PER_CONTAINER_ENV}=2\n", "unset", id="bare"),
    ],
)
def test_the_agent_count_reaches_the_gate_only_when_exported(
    tmp_path: Path, prefix: str, seen: str
) -> None:
    """The ``export`` prefix reaches the ``eval``'d run; a bare one does not.

    ``run-tests`` tells an agent to start the gate with
    ``export VULTRON_AGENTS_PER_CONTAINER=<N>;`` for this reason (#6797).
    """
    probe = f"sh -c 'echo agents=${{{AGENTS_PER_CONTAINER_ENV}-unset}}'"
    result = _run_gate(tmp_path, _GOOD, gate=probe, prefix=prefix)
    assert result.returncode == 0
    assert f"agents={seen}" in result.stdout


@pytest.mark.parametrize(
    "path",
    [
        ".agents/skills/run-tests/SKILL.md",
        ".agents/skills/work-epic-tasks/SKILL.md",
    ],
)
def test_the_agent_count_prefix_is_spelled_with_export(path: str) -> None:
    """The skills that state the prefix name the variable the run reads."""
    assert f"export {AGENTS_PER_CONTAINER_ENV}=<" in _CORPUS[path]
