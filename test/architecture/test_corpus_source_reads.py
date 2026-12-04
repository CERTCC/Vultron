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
"""The corpus's reads skip a file they cannot decode.

Every cache in ``_corpus`` fills on a ratchet's first query, so an exception
escaping one read would fail every ratchet that asks.  A non-UTF-8 file
raises ``UnicodeDecodeError``, which is not an ``OSError``, so the read must
catch both.

Spec: TB-13-001, TB-13-010 (``specs/testability.yaml``).
"""

import ast
from pathlib import Path

import pytest

from test.architecture import _corpus


def test_a_non_utf8_file_is_skipped_not_raised(tmp_path: Path) -> None:
    """A file that is not UTF-8 is left out of the cache, and nothing raises.

    One case covers all three caches: ``_read_into`` ignores the extension,
    and ``test_every_corpus_read_goes_through_the_shared_helper`` pins that
    each cache reads through it.
    """
    bad = tmp_path / "module.py"
    bad.write_bytes(b"x = '\xff\xfe'\n")
    cache: dict[Path, str] = {}
    _corpus._read_into(cache, bad)
    assert cache == {}


def test_a_missing_file_is_skipped_not_raised(tmp_path: Path) -> None:
    """A file that vanished between listing and reading is left out."""
    cache: dict[Path, str] = {}
    _corpus._read_into(cache, tmp_path / "gone.py")
    assert cache == {}


def test_a_readable_file_is_cached(tmp_path: Path) -> None:
    """The counter-case: a UTF-8 file is cached with its text unchanged.

    Without it, the two skip tests above would pass against a read that
    cached nothing at all.
    """
    good = tmp_path / "module.py"
    good.write_text("value = 'é'\n", encoding="utf-8")
    cache: dict[Path, str] = {}
    _corpus._read_into(cache, good)
    assert cache == {good: "value = 'é'\n"}


def test_every_corpus_read_goes_through_the_shared_helper() -> None:
    """``_corpus`` reads file text only inside ``_read_into``.

    The tests above pin the helper; this pins that every read uses it, so
    a read that went back to its own ``try``/``except OSError`` would fail
    here rather than at the next non-UTF-8 file.
    """
    corpus_path = Path(_corpus.__file__)
    tree = _corpus.parse_inline(
        _corpus.source_of(corpus_path), corpus_path.name
    )
    helper = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_read_into"
    )
    inside = {id(node) for node in ast.walk(helper)}
    stray = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and _corpus.callee_name(node.func) == "read_text"
        and id(node) not in inside
    ]
    assert stray == [], f"read_text outside _read_into at lines {stray}"


#: A listed corpus file every checkout has.
_LISTED = _corpus.REPO_ROOT / "test" / "architecture" / "_corpus.py"


def test_a_listed_file_that_cannot_be_read_is_tried_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read that fails leaves the file out and is not repeated."""
    calls: list[Path] = []

    def failing(cache: dict[Path, str], path: Path) -> None:
        calls.append(path)

    monkeypatch.delitem(_corpus._source_cache, _LISTED, raising=False)
    monkeypatch.setattr(_corpus, "_unreadable", set())
    monkeypatch.setattr(_corpus, "_read_into", failing)
    assert _corpus._source(_LISTED) is None
    assert _corpus._source(_LISTED) is None
    assert calls == [_LISTED]
    with pytest.raises(KeyError):
        _corpus.source_of(_LISTED)
    # Listing reads no text, so the file is listed, but every text and tree
    # query leaves it out.
    assert _LISTED in _corpus.paths_under(_LISTED.parent)
    assert _LISTED not in dict(_corpus.all_sources(_LISTED.parent))
    assert not list(_corpus.sources_mentioning("def ", under=_LISTED))
    monkeypatch.delitem(_corpus._ast_cache, _LISTED, raising=False)
    assert _corpus.function_definition(_corpus.release_trees) is None
    # With a prefilter the unread text is never searched: without the
    # guard, ``in None`` raises ``TypeError``.
    assert (
        _corpus.function_definition(
            _corpus.release_trees, mentioning=("def ",)
        )
        is None
    )


def test_an_unlisted_file_is_never_read(tmp_path: Path) -> None:
    """Only listed files are read: a path outside the corpus has no text,
    no tree and no one-pass parse, though it exists and parses."""
    outside = tmp_path / "module.py"
    outside.write_text("value = 1\n", encoding="utf-8")
    assert _corpus._source(outside) is None
    assert _corpus.parse_once(outside) is None
    with pytest.raises(KeyError):
        _corpus.source_of(outside)


def test_a_one_pass_parse_keeps_neither_text_nor_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``parse_once`` parses a listed file and caches nothing."""
    monkeypatch.delitem(_corpus._source_cache, _LISTED, raising=False)
    monkeypatch.delitem(_corpus._ast_cache, _LISTED, raising=False)
    tree = _corpus.parse_once(_LISTED)
    assert isinstance(tree, ast.Module)
    assert _LISTED not in _corpus._source_cache
    assert _LISTED not in _corpus._ast_cache


def test_a_one_pass_parse_reuses_a_held_tree() -> None:
    """A tree the module already holds is returned, not parsed again."""
    held = _corpus.tree_of(_LISTED)
    assert _corpus.parse_once(_LISTED) is held


@pytest.mark.parametrize("text", [None, "def broken(:\n"])
def test_a_one_pass_parse_skips_what_does_not_read_or_parse(
    text: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable file and one that does not parse both give ``None``."""
    monkeypatch.delitem(_corpus._ast_cache, _LISTED, raising=False)
    monkeypatch.setattr(_corpus, "read_once", lambda path: text)
    assert _corpus.parse_once(_LISTED) is None
