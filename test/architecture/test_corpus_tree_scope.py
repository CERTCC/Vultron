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
"""The corpus holds a parsed tree for one test module, not for the session.

An xdist worker lives for the whole run, and ``--dist loadgroup`` hands it
tests from nearly every module, so a tree cache held for the session grew a
worker past its memory budget (#6944).  The root ``conftest.py`` releases the
trees when each module ends; inside a module the tests share one parse
(TB-13-004).

Spec: TB-14-012 (``specs/testability.yaml``).
"""

import ast
import sys
from collections.abc import Callable, Iterator

import pytest

from test import conftest
from test.architecture import _corpus

_FIXTURE = "_release_corpus_trees_after_each_module"

#: A corpus file every checkout has.
_FILE = _corpus.REPO_ROOT / "test" / "architecture" / "_corpus.py"


def test_a_module_shares_one_parse() -> None:
    """Two reads before a release get the same tree object."""
    assert _corpus.tree_of(_FILE) is _corpus.tree_of(_FILE)


def test_release_drops_every_tree_and_definition() -> None:
    """After a release the cache holds nothing, and the next read parses
    the file again into an equal tree."""
    before = _corpus.tree_of(_FILE)
    assert _corpus.function_definition(_corpus.release_trees) is not None

    _corpus.release_trees()

    assert not _corpus._ast_cache
    assert not _corpus._definitions
    after = _corpus.tree_of(_FILE)
    assert after is not before
    assert ast.dump(after) == ast.dump(before)


@pytest.fixture
def root_release(
    request: pytest.FixtureRequest,
) -> Callable[[], Iterator[None]]:
    """The root conftest's registered release fixture, checked for scope.

    Read through pytest's fixture manager, a private API with no public
    equivalent (``test_sender_sequence_hold_timer_lifetime.py`` does the
    same): a pytest upgrade that changes it fails this fixture loudly.
    """
    assert _FIXTURE in request.fixturenames, "the release is not autouse"
    fixture_defs = request._fixturemanager.getfixturedefs(
        _FIXTURE, request.node
    )
    assert fixture_defs is not None
    (fixture_def,) = fixture_defs
    assert fixture_def.scope == "module"
    return fixture_def.func


def test_the_root_conftest_releases_the_trees_when_a_module_ends(
    root_release: Callable[[], Iterator[None]],
) -> None:
    """The fixture pytest runs at each module's end empties the cache."""
    _corpus.tree_of(_FILE)
    steps = root_release()
    next(steps)
    assert _corpus._ast_cache, "the release ran at setup, not at teardown"
    with pytest.raises(StopIteration):
        next(steps)
    assert not _corpus._ast_cache


def test_the_release_imports_no_corpus_that_is_not_loaded(
    root_release: Callable[[], Iterator[None]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run that never read the corpus ends a module without importing it.

    The corpus reads every source, docs and prose file when imported, so
    the release looks the module up and does nothing when it is absent.
    """
    held = _corpus.tree_of(_FILE)
    monkeypatch.delitem(sys.modules, "test.architecture._corpus")
    steps = root_release()
    next(steps)
    with pytest.raises(StopIteration):
        next(steps)
    assert "test.architecture._corpus" not in sys.modules
    assert _corpus._ast_cache[_FILE] is held


def test_collection_end_releases_the_trees_parsed_at_import(
    request: pytest.FixtureRequest,
) -> None:
    """Trees parsed while test modules were imported do not wait for the
    first module's end."""
    _corpus.tree_of(_FILE)
    conftest.pytest_collection_finish(request.session)
    assert not _corpus._ast_cache


def test_a_one_pass_read_caches_nothing() -> None:
    """``keep=False`` parses a file without holding its tree."""
    _corpus.release_trees()
    tree = _corpus.tree_of(_FILE, keep=False)
    assert isinstance(tree, ast.Module)
    assert _FILE not in _corpus._ast_cache
    scanned = dict(_corpus.all_trees(_FILE, keep=False))
    assert _FILE in scanned
    assert not _corpus._ast_cache


def test_a_one_pass_read_reuses_a_tree_already_cached() -> None:
    """``keep=False`` never parses twice what the module already holds."""
    held = _corpus.tree_of(_FILE)
    assert _corpus.tree_of(_FILE, keep=False) is held
    found = dict(
        _corpus.files_mentioning("def release_trees", under=_FILE, keep=False)
    )
    assert found[_FILE] is held


def test_definition_at_reads_the_module_parse() -> None:
    """A definition named by place is the node in the module's shared tree,
    so a ratchet that keeps a place parses nothing a second time."""
    line = _corpus.release_trees.__code__.co_firstlineno
    node = _corpus.definition_at(_FILE, line)
    assert node.name == "release_trees"
    assert any(n is node for n in ast.walk(_corpus.tree_of(_FILE)))
    with pytest.raises(KeyError):
        _corpus.definition_at(_FILE, 1)


def test_modules_under_leaves_out_package_inits() -> None:
    """``modules_under`` lists paths, never an ``__init__.py``."""
    under = _corpus.REPO_ROOT / "test" / "architecture"
    modules = _corpus.modules_under(under)
    assert _FILE in modules
    assert all(path.name != "__init__.py" for path in modules)
    assert set(modules) < set(_corpus.paths_under(under))
