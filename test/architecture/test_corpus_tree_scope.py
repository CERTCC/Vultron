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
"""The corpus keeps no parsed tree past the call that parsed it (#6959).

An xdist worker lives for the whole run, and a tree cache, even one held
for a single test module, was most of a busy worker's peak memory (#6944).
Each tree query now parses on demand and keeps nothing, so a tree lives
only as long as the caller holds it; what outlives a call is the fact
record (``_fact_record.py``) or a path.

Spec: TB-13-014, TB-14-012 (``specs/testability.yaml``).
"""

import ast
import weakref
from collections.abc import Callable

import pytest

from test.architecture import _corpus

#: A corpus file every checkout has.
_FILE = _corpus.REPO_ROOT / "test" / "architecture" / "_corpus.py"

#: A fragment ``_FILE`` contains, for the prefiltered query.
_FRAGMENT = "def tree_of"

#: Each tree query, asked of :data:`_FILE`, giving one tree or node.
_QUERIES: dict[str, Callable[[], ast.AST]] = {
    "tree_of": lambda: _corpus.tree_of(_FILE),
    "files_mentioning": lambda: dict(
        _corpus.files_mentioning(_FRAGMENT, under=_FILE)
    )[_FILE],
    "all_trees": lambda: dict(_corpus.all_trees(_FILE))[_FILE],
    "trees_of": lambda: dict(_corpus.trees_of([_FILE]))[_FILE],
    "definition_at": lambda: _corpus.definition_at(
        _FILE, _corpus.tree_of.__code__.co_firstlineno
    ),
    "function_definition": lambda: _function_definition(_corpus.tree_of),
}


def _function_definition(fn: object) -> ast.AST:
    node = _corpus.function_definition(fn)
    assert node is not None
    return node


def _held_trees() -> list[str]:
    """The names of corpus globals that hold a tree or a node, directly or
    in a container."""
    held = []
    for name, value in vars(_corpus).items():
        values = (
            list(value.values())
            if isinstance(value, dict)
            else list(value)
            if isinstance(value, (list, set, tuple, frozenset))
            else [value]
        )
        if any(isinstance(item, ast.AST) for item in values):
            held.append(name)
    return held


@pytest.mark.spec("TB-13-014", "TB-14-012")
@pytest.mark.parametrize("query", _QUERIES.values(), ids=_QUERIES)
def test_a_tree_query_keeps_no_tree(query: Callable[[], ast.AST]) -> None:
    """The tree a query gives is freed once its caller drops it, and the
    next ask parses again.  A tree holds no cycle, so dropping the last
    reference frees it at once, with no collection."""
    first = query()
    assert isinstance(first, ast.AST)
    gone = weakref.ref(first)
    dump = ast.dump(first)
    del first
    assert gone() is None, "the corpus still holds the tree it parsed"
    again = query()
    assert ast.dump(again) == dump


@pytest.mark.spec("TB-13-014", "TB-14-012")
def test_no_corpus_global_holds_a_tree() -> None:
    """After every query has run, no corpus global holds a tree or a node,
    so no other cache has taken the old one's place."""
    for query in _QUERIES.values():
        query()
    assert _held_trees() == []


def test_the_global_scan_sees_a_held_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Control: a tree cache in the corpus is what the check above finds."""
    monkeypatch.setattr(
        _corpus, "_tree_cache", {_FILE: _corpus.tree_of(_FILE)}, raising=False
    )
    assert _held_trees() == ["_tree_cache"]


def test_definition_at_finds_a_definition_by_its_lines() -> None:
    """A definition named by place is found by its ``def`` line, or its
    first decorator's; any other line is a ``KeyError``."""
    line = _corpus.tree_of.__code__.co_firstlineno
    node = _corpus.definition_at(_FILE, line)
    assert node.name == "tree_of"
    decorated = _corpus._cached_path.__wrapped__.__code__.co_firstlineno
    assert _corpus.definition_at(_FILE, decorated).name == "_cached_path"
    with pytest.raises(KeyError):
        _corpus.definition_at(_FILE, 1)


def test_trees_of_parses_only_the_paths_it_is_given() -> None:
    """``trees_of`` yields the named files, in order, and skips a path that
    does not parse."""
    other = _corpus.REPO_ROOT / "test" / "architecture" / "_fact_record.py"
    missing = _corpus.REPO_ROOT / "test" / "architecture" / "no_such_file.py"
    assert [path for path, _ in _corpus.trees_of([other, missing, _FILE])] == [
        other,
        _FILE,
    ]


def test_modules_under_leaves_out_package_inits() -> None:
    """``modules_under`` lists paths, never an ``__init__.py``."""
    under = _corpus.REPO_ROOT / "test" / "architecture"
    modules = _corpus.modules_under(under)
    assert _FILE in modules
    assert all(path.name != "__init__.py" for path in modules)
    assert set(modules) < set(_corpus.paths_under(under))


def test_function_place_names_a_definition_without_a_parse() -> None:
    """A live function's place is its file and first line, and the per-file
    index holds its node there; a prefilter the file fails gives ``None``."""
    place = _corpus.function_place(_corpus.tree_of)
    assert place == (_FILE, _corpus.tree_of.__code__.co_firstlineno)
    assert place is not None
    path, line = place
    assert _corpus.definitions_by_line(path)[line].name == "tree_of"
    assert (
        _corpus.function_place(_corpus.tree_of, ("no such fragment here",))
        is None
    )
