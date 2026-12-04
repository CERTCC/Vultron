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
"""Reading the agent-facing Markdown that guards over commands check.

Shared by the modules that ask what a written command does:
``test_gate_ceiling.py`` (the gate's ceiling, its heavy-check slot, and that
no gate runs the whole suite) and ``test_draft_pr_wiring.py`` (the draft life
cycle of a Pull Request), and the modules that read a skill's numbered
workflow steps (``test_claim_scripts.py``, ``test_deciding_and_queuing.py``),
and ``test_gate_command_copies.py``, which reads fences, prose paragraphs and
decoded frontmatter commands to find each copy of the gate command.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import yaml


def skill_steps(text: str) -> dict[str, str]:
    """A skill's ``### N.`` workflow steps, keyed by number, as written."""
    steps: dict[str, str] = {}
    for chunk in text.split("\n### ")[1:]:
        number, _, body = chunk.partition(".")
        steps[number.strip()] = body
    return steps


@dataclass(frozen=True)
class Part:
    """A fenced block or a prose paragraph of a Markdown file.

    *line* is the file line of the opening fence, or of the paragraph's first
    line; *heading* is the nearest heading above it, as written; *span* is
    the character range of *lines* in the file, so a caller can change this
    part and not an identical line elsewhere.
    """

    kind: Literal["fence", "prose"]
    line: int
    heading: str
    lines: tuple[str, ...]
    span: tuple[int, int]


def _frontmatter_end(lines: list[str]) -> int:
    """The 1-based line of a closed frontmatter's closing ``---``, or 0."""
    if not lines or lines[0].removesuffix("\r") != "---":
        return 0
    for number, line in enumerate(lines[1:], start=2):
        if line.removesuffix("\r") == "---":
            return number
    return 0


def markdown_parts(text: str) -> list[Part]:
    """The fenced blocks and prose paragraphs of *text*, in file order.

    A fence opens and closes on a line starting with three backticks.  A
    ``~~~`` fence, an indented code block, and a four-backtick fence holding
    a three-backtick one are not told apart from prose or from each other.
    A closed YAML frontmatter is skipped, so a backtick line in it cannot
    open a fence (:func:`frontmatter_commands` reads it); an unclosed one is
    prose.  A line's trailing ``\\r`` is dropped.
    """
    parts: list[Part] = []
    heading = ""
    fence: tuple[int, int] | None = None
    body: list[str] = []
    prose: list[tuple[int, int, str]] = []

    def flush() -> None:
        if prose:
            start, end = prose[0][1], prose[-1][1] + len(prose[-1][2])
            lines = tuple(line for _, _, line in prose)
            parts.append(
                Part("prose", prose[0][0], heading, lines, (start, end))
            )
            prose.clear()

    raw_lines = text.split("\n")
    skip = _frontmatter_end(raw_lines)
    offset = sum(len(raw) + 1 for raw in raw_lines[:skip])
    for number, raw in enumerate(raw_lines[skip:], start=skip + 1):
        line = raw.removesuffix("\r")
        if line.lstrip().startswith("```"):
            flush()
            if fence is None:
                fence, body = (number, offset + len(raw) + 1), []
            else:
                span = (fence[1], offset)
                parts.append(
                    Part("fence", fence[0], heading, tuple(body), span)
                )
                fence = None
        elif fence is not None:
            body.append(line)
        elif not line.strip() or line.startswith("#"):
            flush()
            if line.startswith("#"):
                heading = line.strip()
        else:
            prose.append((number, offset, line))
        offset += len(raw) + 1
    flush()
    if fence is not None:
        # An unclosed fence runs to the end of the file, as renderers read it.
        span = (fence[1], len(text))
        parts.append(Part("fence", fence[0], heading, tuple(body), span))
    return parts


class FrontmatterError(ValueError):
    """A file's YAML frontmatter cannot be read; the message names the file."""


def frontmatter_commands(text: str, path: str = "<text>") -> list[str]:
    """The ``commands:`` entries of *text*'s YAML frontmatter, decoded.

    Raises:
        FrontmatterError: when the frontmatter is not YAML, is not a
            mapping, or has a ``commands:`` that is not a list, naming
            *path*, so a broken file is reported rather than read as empty.
    """
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return []
    end = lines.index("---", 1)
    try:
        meta = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError as exc:
        raise FrontmatterError(
            f"{path}: frontmatter is not YAML: {exc}"
        ) from exc
    if meta is None:
        return []
    if not isinstance(meta, dict):
        raise FrontmatterError(f"{path}: frontmatter is not a mapping")
    commands = meta.get("commands") or []
    if not isinstance(commands, list):
        raise FrontmatterError(
            f"{path}: frontmatter `commands:` is not a list"
        )
    return [str(command) for command in commands]


def code_lines(text: str) -> list[str]:
    """The lines of *text* an agent runs: frontmatter ``commands:`` and fences.

    Prose and inline code are left out on purpose. A guard that read them
    would invent a violation out of the sentence forbidding one — "never run
    ``gh pr ready`` here" reads as running it.
    """
    lines = text.splitlines()
    code: list[str] = []
    in_frontmatter = bool(lines) and lines[0] == "---"
    in_commands = False
    for index, line in enumerate(lines):
        if not in_frontmatter:
            break
        if index and line == "---":
            in_frontmatter = False
        elif not line.startswith(" "):
            in_commands = line.startswith("commands:")
        elif in_commands:
            code.append(line)
    fences = (p for p in markdown_parts(text) if p.kind == "fence")
    return code + [line for part in fences for line in part.lines]
