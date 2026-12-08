#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this
#    project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Wrap the Python comment and docstring lines that ruff's ``W505`` reports.

Ruff holds every comment and docstring line to the hard ceiling
:data:`~vultron.metadata.line_length.DOC_LINE_CEILING`, pyproject's
``[tool.ruff.lint.pycodestyle] max-doc-length`` (PD-10-007). This
script finds the lines over that ceiling with ruff itself, so it reads the
same files and the same doc lines as ``ruff check``, and splits each one into
lines of at most :data:`~vultron.metadata.line_length.LINE_LIMIT` characters:
every line it writes is new, and the added-line guard holds a new line to that
limit (PD-10-002). Only the reported line is split; the lines around it are
left as they are.

A comment keeps its marker (``#``, ``#:``) on each piece. A docstring piece
keeps the line's indent, and a list item or a Google-style ``name: text``
entry gets a hanging indent, so the item still reads as one. A line the
script cannot split without changing what it shows is reported and left
alone: a code sample in a ``::`` literal block, a fenced block or a doctest,
a table or tree diagram aligned with runs of spaces or box-drawing
characters, and a comment carrying a pragma (``# noqa``, ``# type:`` …).

The script is idempotent: a tree with no line over the ceiling is left
unchanged, so it can run again after a rebase onto a newer ``main``. It
exits 1 when it reported a line it could not split, so the caller fixes that
line by hand.

Usage:
    uv run python scripts/wrap_doc_lines.py [PATH ...]
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess  # nosec B404 - runs a fixed ruff command only
import sys
import textwrap
import tokenize
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from vultron.metadata.line_length import DOC_LINE_CEILING, LINE_LIMIT

_REPO_ROOT = Path(__file__).resolve().parent.parent

#: A comment line: indent, marker, the space after it, then the text.
_COMMENT_RE = re.compile(r"^(\s*)(#[#:!]*)(\s*)(.*?)\s*$")

#: A list item at the start of a line's text, given a hanging indent.
_BULLET_RE = re.compile(r"^(?:[-*+•]|\d+[.)])\s+")

#: A Google-style section header, such as ``Args:`` or ``Raises:``.
_SECTION_RE = re.compile(
    r"^\s*(?:Args|Arguments|Parameters|Other Parameters|Keyword Args|"
    r"Keyword Arguments|Returns|Return|Yields|Raises|Warns|Attributes):\s*$"
)

#: An entry of a Google-style section: ``name: text`` or ``name (type): text``.
_ENTRY_RE = re.compile(r"^\*{0,2}[A-Za-z_][\w.]*(?: \([^)]*\))?: ")

#: The hanging indent of a Google-style section entry's continuation lines.
_ENTRY_HANG = 4

#: A line that opens or closes a fenced code block.
_FENCE_RE = re.compile(r"^\s*```[\w+-]*\s*$")

#: A pragma comment inside a comment's text, which must stay last on its line.
_PRAGMA_RE = re.compile(
    r"#\s*(?:noqa|type:|nosec|pragma|pyright:|fmt:|ruff:|isort:)",
    re.IGNORECASE,
)

#: Text aligned in columns: a run of three spaces inside it, or a box glyph.
_ALIGNED_RE = re.compile(r"\S {3,}\S|[│├└┌┐┘┬┴┼─]")


@dataclass(frozen=True)
class Report:
    """One line the script could not split, with the reason."""

    path: str
    row: int
    reason: str

    def __str__(self) -> str:
        return f"{self.path}:{self.row}: not wrapped ({self.reason})"


class Unwrappable(ValueError):
    """A line cannot be split without changing what it shows."""


def flagged_rows(
    repo_root: Path, limit: int, paths: Sequence[str] = (".",)
) -> dict[str, list[int]]:
    """The rows ruff's ``W505`` reports at *limit*, keyed by relative path.

    Ruff runs with the tree's own configuration, so it reads the files that
    ``ruff check`` reads and honours a ``# noqa: W505``; only the rule and the
    limit are fixed here, so the script works whatever the tree sets them to.

    Raises:
        RuntimeError: ruff fails or cannot parse a file.
    """
    proc = subprocess.run(  # nosec B603 - fixed ruff argv
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--exit-zero",
            "--select",
            "W505",
            "--config",
            "lint.ignore=[]",
            "--config",
            f"lint.pycodestyle.max-doc-length={limit}",
            "--output-format",
            "json",
            *paths,
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ruff check failed: {proc.stderr.strip()}")
    root = repo_root.resolve()
    rows: dict[str, list[int]] = {}
    for found in json.loads(proc.stdout):
        rel = Path(found["filename"]).resolve().relative_to(root).as_posix()
        if found["code"] != "W505":
            raise RuntimeError(f"{rel}: {found['message']}")
        rows.setdefault(rel, []).append(found["location"]["row"])
    return rows


def _wrap(text: str, first: str, rest: str) -> list[str]:
    """*text* split at whitespace into lines of at most :data:`LINE_LIMIT`.

    A word longer than the room left stays whole on its own line, which no
    check counts as overlong: nothing past the limit can be wrapped.
    """
    pieces = textwrap.TextWrapper(
        width=LINE_LIMIT,
        initial_indent=first,
        subsequent_indent=rest,
        break_long_words=False,
        break_on_hyphens=False,
        expand_tabs=False,
        replace_whitespace=False,
    ).wrap(text)
    if any(piece.endswith("\\") for piece in pieces[:-1]):
        raise Unwrappable("a piece would end in a backslash")
    return pieces


def _hang(text: str) -> str:
    """The hanging indent a list item in *text* gives its continuation lines."""
    bullet = _BULLET_RE.match(text)
    return " " * len(bullet.group(0)) if bullet else ""


def wrap_comment(line: str) -> list[str]:
    """A comment *line* split into pieces that each keep its marker.

    Raises:
        Unwrappable: the comment is aligned or carries a second ``#``.
    """
    match = _COMMENT_RE.match(line)
    if match is None:
        raise Unwrappable("not a comment line")
    indent, marker, space, text = match.groups()
    if _PRAGMA_RE.search(text):
        raise Unwrappable("a pragma")
    if _ALIGNED_RE.search(text):
        raise Unwrappable("aligned text")
    prefix = f"{indent}{marker}{space or ' '}"
    return _wrap(text, prefix, prefix + _hang(text))


def _in_code(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` is code: a literal block, fence or doctest."""
    line = doc_lines[index]
    stripped = line.strip()
    if stripped.startswith((">>>", "... ")):
        return True
    before = doc_lines[:index]
    if sum(bool(_FENCE_RE.match(ln)) for ln in before) % 2:
        return True
    indent = len(line) - len(line.lstrip())
    for prior in reversed(before):
        if prior.strip() and len(prior) - len(prior.lstrip()) < indent:
            return prior.rstrip().endswith("::")
    return False


def _in_section(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` is an entry of a Google-style section."""
    line = doc_lines[index]
    indent = len(line) - len(line.lstrip())
    for prior in reversed(doc_lines[:index]):
        if not prior.strip():
            return False
        prior_indent = len(prior) - len(prior.lstrip())
        if prior_indent < indent:
            return bool(_SECTION_RE.match(prior))
    return False


def wrap_docstring_line(
    doc_lines: list[str], index: int, *, opens: bool
) -> list[str]:
    """``doc_lines[index]``, a docstring line, split into indented pieces.

    *doc_lines* are the docstring's lines, for the context the line sits in;
    *opens* says the line holds the opening quotes, which stay on the first
    piece while the rest take the line's indent.

    Raises:
        Unwrappable: the line is code or aligned text.
    """
    line = doc_lines[index].rstrip()
    if _in_code(doc_lines, index):
        raise Unwrappable("a code sample")
    if _ALIGNED_RE.search(line.strip()):
        raise Unwrappable("aligned text")
    indent = line[: len(line) - len(line.lstrip())]
    text = line.strip()
    hang = ""
    if not opens:
        hang = _hang(text)
        if _ENTRY_RE.match(text) and _in_section(doc_lines, index):
            hang += " " * _ENTRY_HANG
    return _wrap(text, indent, indent + hang)


def _docstring_spans(source: str) -> list[tuple[int, int]]:
    """The ``(first, last)`` rows of every string token in *source*."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [
        (tok.start[0], tok.end[0])
        for tok in tokens
        if tok.type == tokenize.STRING
    ]


def wrap_file(path: Path, rel: str, rows: Sequence[int]) -> list[Report]:
    """Split each of *rows* in *path*, in place, and report what it skipped.

    A row is a standalone comment or a line of a docstring, as ruff's
    ``W505`` reads them; anything else is reported.
    """
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    spans = _docstring_spans(source)
    reports: list[Report] = []
    for row in sorted(set(rows), reverse=True):
        line = lines[row - 1]
        ending = line[len(line.rstrip("\r\n")) :]
        try:
            pieces = _wrap_row(lines, spans, row)
        except Unwrappable as err:
            reports.append(Report(rel, row, str(err)))
            continue
        lines[row - 1 : row] = [piece + ending for piece in pieces]
    new_source = "".join(lines)
    if new_source != source:
        path.write_text(new_source, encoding="utf-8")
    return sorted(reports, key=lambda r: r.row)


def _wrap_row(
    lines: list[str], spans: list[tuple[int, int]], row: int
) -> list[str]:
    """The pieces of line *row* (1-based) of the file *lines*.

    Raises:
        Unwrappable: the row cannot be split, or is not a doc line.
    """
    line = lines[row - 1].rstrip("\r\n")
    for first, last in spans:
        if first <= row <= last:
            doc = [ln.rstrip("\r\n") for ln in lines[first - 1 : last]]
            opens = row == first
            if opens and not re.match(r"^\s*[rRuU]?(\"\"\"|''')", line):
                raise Unwrappable("the docstring opens mid-line")
            return wrap_docstring_line(doc, row - first, opens=opens)
    if line.lstrip().startswith("#"):
        return wrap_comment(line)
    raise Unwrappable("neither a comment nor a docstring line")


def wrap_tree(repo_root: Path, paths: Sequence[str] = (".",)) -> list[Report]:
    """Wrap every doc line over the ceiling under *paths*; report the rest."""
    reports: list[Report] = []
    for rel, rows in sorted(
        flagged_rows(repo_root, DOC_LINE_CEILING, paths).items()
    ):
        reports.extend(wrap_file(repo_root / rel, rel, rows))
    return reports


def main(argv: Sequence[str] | None = None) -> int:
    """Wrap the tree's doc lines; exit 1 when a line was left for a person."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "paths", nargs="*", default=["."], help="paths for ruff to read"
    )
    parser.add_argument(
        "--repo-root", type=Path, default=_REPO_ROOT, help=argparse.SUPPRESS
    )
    args = parser.parse_args(argv)
    reports = wrap_tree(args.repo_root, args.paths)
    for report in reports:
        print(report, file=sys.stderr)
    return 1 if reports else 0


if __name__ == "__main__":
    sys.exit(main())
