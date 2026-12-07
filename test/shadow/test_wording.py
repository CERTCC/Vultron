"""The case shadow tool's words: what it shows speaks of options and case
advice, never of moves, and names no issue (#6888 AC-3).

Every string literal in ``vultron/shadow/`` and in the hindsight package
that is not a docstring is checked, and so is every reason the case advice
gives that a page or a hindsight note shows.  Identifiers are left to the
renaming task: a word joined to another by ``_`` is not a word on its own.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from test.shadow.wording import ISSUE_NUMBER, MOVE_WORD
from vultron import shadow
from vultron.measure import standing
from vultron.measure.action_rules import authored_rules
from vultron.measure.action_rules.compare import NO_STATE_CHANGE
from vultron.measure.advice import (
    CHANCE_EVENT,
    DOMINATED_BY_HARM_FREE,
    HARM_NOTE,
    HELP_TEXT,
    KEEPS_EVERY_STATE,
    hindsight,
)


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
    """Each string literal in *root*, a package directory or one module,
    that is not a docstring, with where it is."""
    found: list[tuple[str, str]] = []
    paths = sorted(root.rglob("*.py")) if root.is_dir() else [root]
    for path in paths:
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


#: The standing model's modules, whose reasons an option with no band carries
#: onto the page and into a hindsight note.
_STANDING = _package_dir(standing)


@pytest.mark.parametrize(
    "root",
    [
        _package_dir(shadow),
        _package_dir(hindsight),
        _STANDING / "read.py",
        _STANDING / "joint.py",
    ],
    ids=[
        "vultron/shadow",
        "the hindsight package",
        "standing reasons",
        "joint-step reasons",
    ],
)
def test_no_string_the_tool_shows_names_a_move_or_an_issue(root: Path) -> None:
    strings = _strings(root)
    assert strings
    offending = [
        (where, text)
        for where, text in strings
        if MOVE_WORD.search(text) or ISSUE_NUMBER.search(text)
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
    assert not MOVE_WORD.search(reason)
    assert not ISSUE_NUMBER.search(reason)


def test_no_authored_rule_reason_names_a_move_or_an_issue() -> None:
    """The action-rule tables on the page show each rule's reason."""
    reasons = [rule.reason for rule in authored_rules()]
    assert reasons
    assert [r for r in reasons if ISSUE_NUMBER.search(r)] == []
    assert [r for r in reasons if MOVE_WORD.search(r)] == []
    assert not MOVE_WORD.search(NO_STATE_CHANGE)


def test_the_guards_catch_a_move_and_an_issue_number() -> None:
    """The patterns are not vacuous: they catch what they look for, and
    leave an identifier and a colour alone."""
    assert MOVE_WORD.search("💬 not a move")
    assert MOVE_WORD.search("Moves with no band")
    assert ISSUE_NUMBER.search("a publication from a leak (#6732).")
    assert not MOVE_WORD.search("move_label")
    assert not MOVE_WORD.search("Could not remove it")
    assert not ISSUE_NUMBER.search("#440154")
