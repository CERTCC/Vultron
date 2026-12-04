"""The case shadow tool's words: what it shows speaks of options and case
advice, never of moves, and names no issue (#6888 AC-3).

Every string literal in ``vultron/shadow/`` and in the hindsight package
that is not a docstring is checked, and so is every reason the case advice
gives that a page or a hindsight note shows.  Identifiers are left to the
renaming task: a word joined to another by ``_`` is not a word on its own.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from vultron import shadow
from vultron.measure.advice import (
    CHANCE_EVENT,
    DOMINATED_BY_HARM_FREE,
    HARM_NOTE,
    HELP_TEXT,
    KEEPS_EVERY_STATE,
    hindsight,
)

#: A word naming a move.
_MOVE_WORD = re.compile(r"\bmov(e|es|ed|ing)\b", re.IGNORECASE)

#: An issue number, such as ``#6732``; a colour such as ``#440154`` has
#: more digits and is none.
_ISSUE_NUMBER = re.compile(r"(?<![\w#])#\d{3,5}\b")


def _package_dir(module: object) -> Path:
    (path,) = module.__path__  # type: ignore[attr-defined]
    return Path(path)


def _bare_strings(tree: ast.AST) -> set[int]:
    """The ids of the string constants that stand alone as a statement:
    docstrings, module, class, function and attribute ones alike."""
    bare: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            bare.add(id(node.value))
    return bare


def _strings(root: Path) -> list[tuple[str, str]]:
    """Each string literal under *root* that is not a docstring, with where
    it is."""
    found: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bare = _bare_strings(tree)
        found.extend(
            (f"{path.name}:{node.lineno}", node.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in bare
        )
    return found


@pytest.mark.parametrize(
    "root",
    [_package_dir(shadow), _package_dir(hindsight)],
    ids=["vultron/shadow", "the hindsight package"],
)
def test_no_string_the_tool_shows_names_a_move_or_an_issue(root: Path) -> None:
    strings = _strings(root)
    assert strings
    offending = [
        (where, text)
        for where, text in strings
        if _MOVE_WORD.search(text) or _ISSUE_NUMBER.search(text)
    ]
    assert offending == []


@pytest.mark.parametrize(
    "reason",
    [
        CHANCE_EVENT,
        DOMINATED_BY_HARM_FREE,
        HARM_NOTE,
        HELP_TEXT,
        KEEPS_EVERY_STATE,
    ],
    ids=[
        "chance event",
        "dominated by harm-free",
        "harm note",
        "help text",
        "keeps every state",
    ],
)
def test_no_reason_the_advice_shows_names_a_move_or_an_issue(
    reason: str,
) -> None:
    assert not _MOVE_WORD.search(reason)
    assert not _ISSUE_NUMBER.search(reason)


def test_the_guards_catch_a_move_and_an_issue_number() -> None:
    """The patterns are not vacuous: they catch what they look for, and
    leave an identifier and a colour alone."""
    assert _MOVE_WORD.search("💬 not a move")
    assert _MOVE_WORD.search("Moves with no band")
    assert _ISSUE_NUMBER.search("a publication from a leak (#6732).")
    assert not _MOVE_WORD.search("move_label")
    assert not _MOVE_WORD.search("Could not remove it")
    assert not _ISSUE_NUMBER.search("#440154")
