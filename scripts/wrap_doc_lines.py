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
limit (PD-10-002). Only the reported line is split, with the lines below it
that finish its sentence; the rest are left as they are.

A comment keeps its marker (``#``, ``#:``) on each piece. A docstring piece
keeps the line's indent, and a list item, a Google-style ``name: text``
entry, a reST field or a ``.. note::`` directive gets a hanging indent, so
the item still reads as one. A line the script cannot split without changing
what it shows is reported and left alone: a code sample in a ``::`` literal
block, a directive such as ``.. code-block::`` or an ``Example:`` section,
a fenced block (```` ``` ```` or ``~~~``) or a doctest and its output,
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
import re
import sys
import textwrap
import tokenize
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from vultron.metadata.line_length import (
    DOC_LINE_CEILING,
    LINE_LIMIT,
    ruff_doc_rows,
)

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

#: The hanging indent of a Google-style section entry's or a reST field's
#: continuation lines.
_ENTRY_HANG = 4

#: The indent of a reST directive's content under ``.. name::``.
_DIRECTIVE_HANG = 3

#: A line that opens or closes a fenced code block, with its fence marker.
_FENCE_RE = re.compile(r"^\s*(```|~~~)[\w+-]*\s*$")

#: A line that opens a literal block: a ``::`` paragraph end, a directive, or a
#: Google-style ``Example:`` section, whose body is code without a ``::``.
_LITERAL_OPENER_RE = re.compile(r"::\s*$|^\s*\.\. [\w-]+::|^\s*Examples?:\s*$")

#: A reST field (``:param x: text``), continued under a hanging indent.
_FIELD_RE = re.compile(r"^:[^:\s][^:]*: ")

#: A reST directive with text after it (``.. note:: text``), whose content
#: continues three spaces in.
_DIRECTIVE_RE = re.compile(r"^\.\. [\w-]+:: ")

#: A line that is block markup, never prose to pull up: a heading underline
#: or a reST table row or border.
_BLOCK_MARKUP_RE = re.compile(r"^(?:[=\-~^*+#`'\"]{3,}|[|+])")

#: Comment text that reads as commented-out code, never prose to pull up.
_CODE_LIKE_RE = re.compile(r"[=(){}\[\]]")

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


#: Text that ends a sentence or a paragraph, after which no line is pulled up.
_SENTENCE_END = (".", ":", ";", "!", "?", '"""', "'''")


def _comment_tail(
    lines: Sequence[str], index: int, head: tuple[str, str, str]
) -> list[str]:
    """The texts of the comment lines after ``lines[index]`` that end its sentence.

    A split leaves the reported line's last words on a short line of their own,
    so the lines that finish the same sentence are pulled up and wrapped with
    it. They must carry the same indent, marker and spacing after it (*head*)
    and hold plain prose: not blank, not code, a list item, a pragma or
    aligned text.
    """
    texts: list[str] = []
    prev = _COMMENT_RE.match(lines[index])
    last = prev.group(4) if prev else ""
    for line in lines[index + 1 :]:
        if last.endswith(_SENTENCE_END):
            break
        match = _COMMENT_RE.match(line)
        if match is None:
            break
        indent, marker, space, text = match.groups()
        if (
            (indent, marker, space) != head
            or not text
            or _CODE_LIKE_RE.search(text)
            or _BULLET_RE.match(text)
            or _PRAGMA_RE.search(text)
            or _ALIGNED_RE.search(text)
        ):
            break
        texts.append(text)
        last = text
    return texts


def wrap_comment(lines: Sequence[str], index: int) -> tuple[list[str], int]:
    """Comment ``lines[index]`` split into pieces that each keep its marker.

    Returns the pieces and how many lines they replace: the reported line and
    any lines that finish its sentence (:func:`_comment_tail`).

    Raises:
        Unwrappable: the comment is aligned or carries a pragma.
    """
    match = _COMMENT_RE.match(lines[index])
    if match is None:
        raise Unwrappable("not a comment line")
    indent, marker, space, text = match.groups()
    if _PRAGMA_RE.search(text):
        raise Unwrappable("a pragma")
    if _ALIGNED_RE.search(text):
        raise Unwrappable("aligned text")
    prefix = f"{indent}{marker}{space or ' '}"
    tail = _comment_tail(lines, index, (indent, marker, space))
    pieces = _wrap(" ".join([text, *tail]), prefix, prefix + _hang(text))
    return pieces, 1 + len(tail)


def _indent(line: str) -> int:
    """The width of *line*'s leading whitespace."""
    return len(line) - len(line.lstrip())


def _in_doctest(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` is a doctest prompt or its output.

    A doctest runs from a ``>>>`` line to the next blank line, so a line is
    doctest output when a line above it in the same unbroken run is a prompt.
    """
    for line in reversed(doc_lines[: index + 1]):
        if not line.strip():
            return False
        if line.lstrip().startswith(">>>"):
            return True
    return False


def _in_literal_block(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` sits in a ``::`` literal block or directive.

    Walking up, each line less indented than every line seen so far encloses
    the one below it. The line is code when one of its enclosing lines ends a
    paragraph with ``::`` or opens a directive (``.. code-block:: python``), so
    a line nested deeper inside a literal block is code too.
    """
    floor = _indent(doc_lines[index])
    for prior in reversed(doc_lines[:index]):
        if not prior.strip() or _indent(prior) >= floor:
            continue
        if _LITERAL_OPENER_RE.search(prior):
            return True
        floor = _indent(prior)
    return False


def _in_fence(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` sits inside a fenced block.

    A fence closes only on its own marker, so a ```` ``` ```` line inside a
    ``~~~`` block is code, not a fence.
    """
    marker: str | None = None
    for line in doc_lines[:index]:
        match = _FENCE_RE.match(line)
        if match is None:
            continue
        if marker is None:
            marker = match.group(1)
        elif match.group(1) == marker:
            marker = None
    return marker is not None


def _in_code(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` is code: a literal block, fence or doctest."""
    return (
        _in_doctest(doc_lines, index)
        or _in_fence(doc_lines, index)
        or _in_literal_block(doc_lines, index)
    )


def _in_section(doc_lines: list[str], index: int) -> bool:
    """Whether ``doc_lines[index]`` is an entry of a Google-style section."""
    line = doc_lines[index]
    indent = _indent(line)
    for prior in reversed(doc_lines[:index]):
        if not prior.strip():
            return False
        if _indent(prior) < indent:
            return bool(_SECTION_RE.match(prior))
    return False


def _docstring_tail(
    doc_lines: list[str], index: int, indent: int
) -> list[str]:
    """The texts of the docstring lines after ``doc_lines[index]`` that end its sentence.

    As :func:`_comment_tail`: each must sit at *indent*, the indent of the
    split's later pieces, and hold plain prose, not a list item, a field, a
    directive, a fence, a section header, block markup or aligned text.
    """
    texts: list[str] = []
    last = doc_lines[index].strip()
    for line in doc_lines[index + 1 :]:
        text = line.strip()
        if (
            last.endswith(_SENTENCE_END)
            or not text
            or _indent(line) != indent
            or text.startswith(('"""', "'''", "..", ">>>", ":"))
            or _BULLET_RE.match(text)
            or _FENCE_RE.match(line)
            or _BLOCK_MARKUP_RE.match(text)
            or _ALIGNED_RE.search(text)
            or _SECTION_RE.match(line)
        ):
            break
        texts.append(text)
        last = text
    return texts


def wrap_docstring_line(
    doc_lines: list[str], index: int, *, opens: bool
) -> tuple[list[str], int]:
    """``doc_lines[index]``, a docstring line, split into indented pieces.

    *doc_lines* are the docstring's lines, for the context the line sits in;
    *opens* says the line holds the opening quotes, which stay on the first
    piece while the rest take the line's indent. Returns the pieces and how
    many lines they replace: the line and any lines that finish its sentence
    (:func:`_docstring_tail`).

    Raises:
        Unwrappable: the line is code or aligned text.
    """
    line = doc_lines[index].rstrip()
    if _in_code(doc_lines, index):
        raise Unwrappable("a code sample")
    if _ALIGNED_RE.search(line.strip()):
        raise Unwrappable("aligned text")
    indent = line[: _indent(line)]
    text = line.strip()
    hang = ""
    if not opens:
        hang = _hang(text)
        if _FIELD_RE.match(text) or (
            _ENTRY_RE.match(text) and _in_section(doc_lines, index)
        ):
            hang += " " * _ENTRY_HANG
        elif _DIRECTIVE_RE.match(text):
            hang += " " * _DIRECTIVE_HANG
    rest = indent + hang
    tail = _docstring_tail(doc_lines, index, len(rest))
    return _wrap(" ".join([text, *tail]), indent, rest), 1 + len(tail)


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
    ``W505`` reads them; anything else is reported. Rows are taken top down,
    and a row already pulled into the split above it is not split again.
    """
    source = path.read_text(encoding="utf-8", newline="")
    lines = source.splitlines(keepends=True)
    reports: list[Report] = []
    offset = 0
    done_through = 0
    for row in sorted(set(rows)):
        if row <= done_through:
            continue
        at = row + offset
        line = lines[at - 1]
        ending = line[len(line.rstrip("\r\n")) :]
        try:
            pieces, used = _wrap_row(
                lines, _docstring_spans("".join(lines)), at
            )
        except Unwrappable as err:
            reports.append(Report(rel, row, str(err)))
            continue
        lines[at - 1 : at - 1 + used] = [piece + ending for piece in pieces]
        done_through = row + used - 1
        offset += len(pieces) - used
    new_source = "".join(lines)
    if new_source != source:
        path.write_text(new_source, encoding="utf-8", newline="")
    return reports


def _wrap_row(
    lines: list[str], spans: list[tuple[int, int]], row: int
) -> tuple[list[str], int]:
    """The pieces of line *row* (1-based) of *lines*, and the lines they replace.

    Raises:
        Unwrappable: the row cannot be split, or is not a doc line.
    """
    plain = [ln.rstrip("\r\n") for ln in lines]
    line = plain[row - 1]
    for first, last in spans:
        if first <= row <= last:
            opens = row == first
            if opens and not re.match(r"^\s*[rRuU]?(\"\"\"|''')", line):
                raise Unwrappable("a string opened mid-line")
            doc = plain[first - 1 : last]
            return wrap_docstring_line(doc, row - first, opens=opens)
    if line.lstrip().startswith("#"):
        return wrap_comment(plain, row - 1)
    raise Unwrappable("neither a comment nor a docstring line")


def wrap_tree(repo_root: Path, paths: Sequence[str] = (".",)) -> list[Report]:
    """Wrap every doc line over the ceiling under *paths*; report the rest.

    Ruff reads the tree's own configuration (:func:`ruff_doc_rows` with
    ``isolated=False``), so the lines found are the ones ``ruff check`` fails.

    Raises:
        SyntaxError: ruff cannot parse a file.
        RuntimeError: ruff is not installed or fails.
    """
    found = ruff_doc_rows(
        repo_root, paths, limit=DOC_LINE_CEILING, isolated=False
    )
    reports: list[Report] = []
    for rel, rows in sorted(found.items()):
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
